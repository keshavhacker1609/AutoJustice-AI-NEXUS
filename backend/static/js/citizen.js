/* Complaint form: verify contact, collect details, upload evidence, submit. */
import { initI18n, t } from '/static/js/i18n.js';

const $ = (id) => document.getElementById(id);
const MAX_MB = Number(document.body.dataset.maxMb);
const MAX_FILES = Number(document.body.dataset.maxFiles);
const DRAFT_KEY = 'complaint_draft';
const DRAFT_FIELDS = ['name', 'contactPhone', 'address', 'date', 'location', 'description'];

const state = { step: 1, emailToken: null, email: '', phoneToken: null, phone: '', digilockerToken: null, files: [], receipt: null };

async function request(url, options = {}) {
  let response;
  try {
    response = await fetch(url, options);
  } catch {
    throw new Error(t('err_offline'));
  }
  const body = (response.headers.get('content-type') || '').includes('json') ? await response.json() : null;
  if (!response.ok) {
    const detail = body && typeof body.detail === 'string' ? body.detail : t('err_generic');
    throw Object.assign(new Error(detail), { status: response.status });
  }
  return body;
}

const postJson = (url, data) => request(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) });

/* Messages */
function showMessage(text) {
  $('message').textContent = text || '';
  $('message').hidden = !text;
  if (text) $('message').scrollIntoView({ block: 'center' });
}

function fieldError(input, text) {
  const holder = input.closest('.field > div, .field') || input.parentElement;
  const error = holder.querySelector('.field-error') || input.closest('.field').querySelector('.field-error');
  input.setAttribute('aria-invalid', text ? 'true' : 'false');
  if (error) {
    error.textContent = text || '';
    error.hidden = !text;
  }
  if (text) input.focus();
  return !text;
}

/* Steps */
function goTo(step, focus = true) {
  state.step = step;
  document.querySelectorAll('[data-step]').forEach((s) => { s.hidden = Number(s.dataset.step) !== step; });
  document.querySelectorAll('#steps li').forEach((li, i) => {
    li.className = i + 1 < step ? 'done' : i + 1 === step ? 'current' : '';
    if (i + 1 === step) li.setAttribute('aria-current', 'step'); else li.removeAttribute('aria-current');
  });
  showMessage('');
  if (step === 5) buildReview();
  if (focus) {
    const heading = document.querySelector(`[data-step="${step}"] h2`);
    heading.tabIndex = -1;
    heading.focus({ preventScroll: true });
    window.scrollTo({ top: 0 });
  }
}

const mobile = (value) => value.replace(/\D/g, '').replace(/^91(?=\d{10}$)/, '').replace(/^0(?=\d{10}$)/, '');

const validators = {
  1: () => Boolean(state.emailToken),
  2: () => {
    const phone = mobile($('contactPhone').value);
    return fieldError($('name'), $('name').value.trim().length < 2 ? t('err_name_required') : '')
      && fieldError($('contactPhone'), phone && !/^[6-9]\d{9}$/.test(phone) ? t('err_phone') : '');
  },
  3: () => {
    const today = new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 10);
    return fieldError($('date'), $('date').value > today ? t('err_date_future') : '')
      && fieldError($('description'), $('description').value.trim().length < 20 ? t('err_desc_short') : '');
  },
  4: () => {
    if (state.files.some((f) => f.checking)) { showMessage(t('err_files_checking')); return false; }
    return true;
  },
};

/* Contact verification */
function setupVerification(kind, field) {
  const input = $(kind), send = $(`${kind}Send`), codeField = $(`${kind}CodeField`), code = $(`${kind}Code`), verify = $(`${kind}Verify`);
  if (!input) return;
  let timer = null;

  function waitToResend() {
    let left = 60;
    clearInterval(timer);
    send.disabled = true;
    const tick = () => {
      send.textContent = left > 0 ? `${t('resend_in')} ${left}` : t('resend_otp_btn');
      if (left-- <= 0) { clearInterval(timer); send.disabled = false; }
    };
    tick();
    timer = setInterval(tick, 1000);
  }

  send.addEventListener('click', async () => {
    const value = kind === 'phone' ? mobile(input.value) : input.value.trim();
    const valid = kind === 'phone' ? /^[6-9]\d{9}$/.test(value) : /^[^@\s]+@[^@\s]+\.[^@\s]{2,}$/.test(value);
    if (!fieldError(input, valid ? '' : t(kind === 'phone' ? 'err_phone' : 'err_email_invalid'))) return;
    send.disabled = true;
    try {
      await postJson('/api/auth/send-otp', { [field]: value });
      input.readOnly = true;
      codeField.hidden = false;
      code.value = '';
      code.focus();
      waitToResend();
    } catch (error) {
      send.disabled = false;
      fieldError(input, error.message);
    }
  });

  verify.addEventListener('click', async () => {
    const value = kind === 'phone' ? mobile(input.value) : input.value.trim();
    if (!fieldError(code, /^\d{6}$/.test(code.value.trim()) ? '' : t('err_otp_required'))) return;
    verify.disabled = true;
    try {
      const result = await postJson('/api/auth/verify-otp', { [field]: value, otp: code.value.trim() });
      clearInterval(timer);
      state[`${kind}Token`] = result.session_token;
      state[kind] = value;
      codeField.hidden = true;
      $(`${kind}Field`).hidden = true;
      $(`${kind}Done`).textContent = `${value} ${t('verified')}`;
      $(`${kind}Done`).hidden = false;
      if (kind === 'phone') { $('contactPhone').value = value; $('contactPhone').readOnly = true; }
      if (kind === 'email') { $('verifyNext').disabled = false; $('verifyNext').focus(); }
    } catch (error) {
      fieldError(code, error.message);
    } finally {
      verify.disabled = false;
    }
  });
  code.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); verify.click(); } });
  input.addEventListener('keydown', (e) => { if (e.key === 'Enter' && !send.disabled) { e.preventDefault(); send.click(); } });
}

function resetEmail() {
  state.emailToken = null;
  $('email').readOnly = false;
  $('emailField').hidden = false;
  $('emailCodeField').hidden = true;
  $('emailDone').hidden = true;
  $('verifyNext').disabled = true;
  $('email').focus();
}

function setupDigilocker() {
  if (!$('digilocker')) return;
  $('digilocker').addEventListener('click', async () => {
    const popup = window.open('', 'digilocker', 'width=520,height=680');
    try {
      const { auth_url: url } = await request('/api/digilocker/auth-url');
      if (popup) popup.location = url; else window.location.href = url;
    } catch (error) {
      if (popup) popup.close();
      showMessage(error.message);
    }
  });
  window.addEventListener('message', (event) => {
    if (event.origin !== window.location.origin || !event.data || event.data.type !== 'digilocker') return;
    if (!event.data.ok) { showMessage(t('err_generic')); return; }
    state.digilockerToken = event.data.session_token;
    $('digilocker').hidden = true;
    $('digilockerDone').textContent = `${event.data.name} ${t('verified')}`;
    $('digilockerDone').hidden = false;
    if (!$('name').value) $('name').value = event.data.simulated ? '' : event.data.name;
  });
}

/* Evidence */
async function addFiles(list) {
  showMessage('');
  for (const file of list) {
    if (state.files.some((f) => f.file.name === file.name && f.file.size === file.size)) continue;
    if (state.files.length >= MAX_FILES) { showMessage(`${t('err_too_many_files')} ${MAX_FILES}`); break; }
    const entry = { file, checking: true, problem: '' };
    state.files.push(entry);
    renderFiles();
    if (file.size > MAX_MB * 1024 * 1024) {
      entry.problem = `${t('err_file_size')} ${MAX_MB} MB`;
    } else {
      try {
        // The first bytes are enough to check the type; the full file goes up once, on submit.
        const form = new FormData();
        form.append('file', file.slice(0, 2048), file.name);
        const result = await request('/api/reports/validate-evidence', { method: 'POST', body: form });
        entry.problem = result.valid ? '' : result.problem;
      } catch { /* checked again on submit */ }
    }
    entry.checking = false;
    renderFiles();
  }
  $('files').value = '';
}

function renderFiles() {
  $('fileList').replaceChildren(...state.files.map((entry) => {
    const item = document.createElement('li');
    const name = Object.assign(document.createElement('span'), { className: 'name', textContent: entry.file.name });
    if (entry.problem) name.append(Object.assign(document.createElement('div'), { className: 'field-error', textContent: `${t('will_not_send')} ${entry.problem}` }));
    const size = Object.assign(document.createElement('span'), { className: 'muted nowrap', textContent: entry.checking ? t('checking') : formatSize(entry.file.size) });
    const remove = Object.assign(document.createElement('button'), { type: 'button', className: 'btn link', textContent: t('remove') });
    remove.setAttribute('aria-label', `${t('remove')} ${entry.file.name}`);
    remove.addEventListener('click', () => { state.files = state.files.filter((f) => f !== entry); renderFiles(); });
    item.append(name, size, remove);
    return item;
  }));
}

const formatSize = (bytes) => bytes < 1024 * 1024 ? `${Math.max(1, Math.round(bytes / 1024))} KB` : `${(bytes / 1024 / 1024).toFixed(1)} MB`;
const usableFiles = () => state.files.filter((f) => !f.problem).map((f) => f.file);

/* Review and submit */
function buildReview() {
  const rows = [
    ['full_name', $('name').value], ['email_label', state.email], ['mobile_label', $('contactPhone').value], ['address_label', $('address').value],
    ['incident_date_label', $('date').value], ['incident_location_label', $('location').value], ['desc_label', $('description').value.trim()],
    ['step_evidence', usableFiles().map((f) => f.name).join('\n')],
  ];
  $('review').replaceChildren(...rows.flatMap(([label, value]) => [
    Object.assign(document.createElement('dt'), { textContent: t(label) }),
    Object.assign(document.createElement('dd'), { textContent: value || t('not_given') }),
  ]));
}

async function submit(event) {
  event.preventDefault();
  if (state.step !== 5) return;
  if (!$('declare').checked) { showMessage(t('err_declare')); return; }
  const form = new FormData();
  form.append('otp_session_token', state.emailToken);
  if (state.phoneToken) form.append('phone_otp_token', state.phoneToken);
  if (state.digilockerToken) form.append('digilocker_session_token', state.digilockerToken);
  form.append('complainant_name', $('name').value.trim());
  form.append('complainant_phone', mobile($('contactPhone').value));
  form.append('complainant_address', $('address').value.trim());
  form.append('incident_date', $('date').value);
  form.append('incident_location', $('location').value.trim());
  form.append('incident_description', $('description').value.trim());
  usableFiles().forEach((file) => form.append('evidence_files', file));

  const button = $('submit');
  button.disabled = true;
  button.textContent = t('submitting');
  showMessage('');
  try {
    state.receipt = await request('/api/reports/submit', { method: 'POST', body: form });
    sessionStorage.removeItem(DRAFT_KEY);
    showReceipt();
  } catch (error) {
    button.disabled = false;
    button.textContent = t('submit_btn');
    if (error.status === 401) { goTo(1); resetEmail(); }
    showMessage(error.message);
  }
}

function showReceipt() {
  const r = state.receipt;
  $('wizard').hidden = true;
  $('aside').hidden = true;
  $('caseNumber').textContent = r.case_number;
  $('hash').textContent = r.content_hash;
  $('trackLink').href = `/track/${encodeURIComponent(r.case_number)}`;
  if (r.files_rejected.length) {
    $('rejected').textContent = `${t('files_not_accepted')} ${r.files_rejected.join('; ')}`;
    $('rejected').hidden = false;
  }
  $('receipt').hidden = false;
  $('receipt').focus();
  window.scrollTo({ top: 0 });
}

async function downloadAcknowledgement() {
  const r = state.receipt;
  $('download').disabled = true;
  try {
    const response = await fetch(`/api/reports/track/${r.case_number}/acknowledgement`, { headers: { 'X-Case-Token': r.access_token } });
    if (!response.ok) throw new Error();
    const url = URL.createObjectURL(await response.blob());
    Object.assign(document.createElement('a'), { href: url, download: `Acknowledgement_${r.case_number}.pdf` }).click();
    setTimeout(() => URL.revokeObjectURL(url), 10000);
  } catch {
    $('rejected').textContent = t('err_generic');
    $('rejected').hidden = false;
  }
  $('download').disabled = false;
}

/* Draft: kept for this browser tab only, never the verification tokens */
function saveDraft() {
  try { sessionStorage.setItem(DRAFT_KEY, JSON.stringify(Object.fromEntries(DRAFT_FIELDS.map((f) => [f, $(f).value])))); } catch { /* storage unavailable */ }
}
function restoreDraft() {
  try { Object.entries(JSON.parse(sessionStorage.getItem(DRAFT_KEY) || '{}')).forEach(([f, v]) => { if (DRAFT_FIELDS.includes(f)) $(f).value = v; }); } catch { /* ignore */ }
}

function updateCounter() { $('counter').textContent = `${$('description').value.length.toLocaleString('en-IN')} / 5,000`; }

initI18n();
restoreDraft();
updateCounter();
setupVerification('email', 'email');
setupVerification('phone', 'phone');
setupDigilocker();
$('emailChange').addEventListener('click', resetEmail);
$('description').addEventListener('input', updateCounter);
$('form').addEventListener('input', saveDraft);
$('form').addEventListener('submit', submit);
$('form').addEventListener('keydown', (e) => { if (e.key === 'Enter' && e.target.tagName === 'INPUT') e.preventDefault(); });
$('files').addEventListener('change', (e) => addFiles([...e.target.files]));
$('download').addEventListener('click', downloadAcknowledgement);
document.querySelectorAll('[data-next]').forEach((b) => b.addEventListener('click', () => { if (validators[state.step]()) goTo(state.step + 1); }));
document.querySelectorAll('[data-back]').forEach((b) => b.addEventListener('click', () => goTo(state.step - 1)));
document.addEventListener('languagechange', () => { renderFiles(); if (state.step === 5) buildReview(); });
goTo(1, false);
if ('serviceWorker' in navigator) navigator.serviceWorker.register('/sw.js').catch(() => {});
