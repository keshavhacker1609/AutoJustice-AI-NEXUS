/* Complaint form: verify contact, collect details, upload evidence, submit. */
import { initI18n, t } from '/static/js/i18n.js';

const $ = (id) => document.getElementById(id);
const MAX_MB = Number(document.body.dataset.maxMb);
const MAX_FILES = Number(document.body.dataset.maxFiles);
const DRAFT_KEY = 'complaint_draft';
const STEPS = 5;
const ACCOUNT_KEY = 'aj_citizen';
const DRAFT_FIELDS = ['name', 'contactPhone', 'address', 'date', 'location', 'description'];

const state = { step: 1, account: null, type: '', emailToken: null, email: '', phoneToken: null, phone: '', digilockerToken: null, files: [], receipt: null };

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
  document.querySelectorAll('[data-step]').forEach((section) => { section.hidden = Number(section.dataset.step) !== step; });
  showProgress();
  showMessage('');
  if (step === 2) showPrompts();
  if (step === STEPS) buildReview();
  if (focus) {
    const heading = document.querySelector(`[data-step="${step}"] h2`);
    heading.tabIndex = -1;
    heading.focus({ preventScroll: true });
    $('form').scrollIntoView({ block: 'start', behavior: 'instant' });
  }
}

function showProgress() {
  $('stepText').textContent = `${t('step')} ${state.step} / ${STEPS}`;
  $('stepBar').style.width = `${state.step / STEPS * 100}%`;
}

/* Incident type: sets the advice and what the statement should mention */
const ADVICE = { money: 'advice_money', scam: 'advice_money', threat: 'advice_threat', account: 'advice_account', identity: 'advice_identity', child: 'advice_child' };

function chooseType(type) {
  state.type = type;
  const input = document.querySelector(`[name="incident_type"][value="${type}"]`);
  if (!input) { state.type = ''; return; }
  input.checked = true;
  $('advice').textContent = ADVICE[type] ? t(ADVICE[type]) : '';
  $('advice').hidden = !ADVICE[type];
  showMessage('');
  updateSheet();
}

/* Leads: a quick local look at the text, only to guide the writer. The server does its own analysis. */
const LEADS = [
  ['amount', /(?:₹|\brs\.?|\binr)\s?\d[\d,]*(?:\.\d+)?(?:\s?(?:lakhs?|crores?|thousand|k)\b)?|\b\d[\d,]*(?:\.\d+)?\s?(?:lakhs?|crores?|rupees|rupaye|हजार|लाख|रुपये)/gi],
  ['upi', /\b[\w.-]{2,}@[a-z][a-z0-9]{1,20}\b(?!\.[a-z])/gi],
  ['phone', /(?<![\w@.])(?:\+?91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}(?!\d)/g],
  ['link', /\bhttps?:\/\/[^\s<>"]+|\bwww\.[^\s<>"]+|\b(?:[a-z0-9-]+\.)+(?:com|in|org|net|xyz|online|site|shop|top|info|app|live)\b(?:\/[^\s]*)?|(?<![\w.])@[a-z0-9_.]{3,30}\b/gi],
  ['txn', /\b\d{12}\b|\b(?:utr|txn|transaction)\s?(?:id|no\.?|number)?\s?:?\s?[a-z]*\d[a-z0-9]{7,}/gi],
];

function findLeads(text) {
  const found = {};
  let rest = text;
  for (const [kind, pattern] of LEADS) {
    found[kind] = [...new Set((rest.match(pattern) || []).map((m) => m.trim()))];
    rest = rest.replace(pattern, ' ');
  }
  return found;
}

const PROMPTS = {
  money: ['when', 'amount', 'contact', 'txn'], scam: ['when', 'amount', 'contact', 'txn'], threat: ['when', 'contact', 'demand'],
  account: ['when', 'which'], identity: ['when', 'link'], child: ['contact', 'which'], other: ['when', 'contact'],
};
const PLATFORM = /whats\s?app|telegram|insta|facebook|gmail|email|twitter|snapchat|youtube|website|server|computer|laptop|phone|account|game|व्हाट्सएप|फेसबुक|खाता/i;

function showPrompts() {
  const text = $('description').value, leads = findLeads(text);
  const met = {
    when: Boolean($('date').value) || /\b\d{1,2}[/.-]\d{1,2}\b|\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b|yesterday|today|kal\b|aaj\b|आज|कल/i.test(text),
    amount: leads.amount.length > 0, contact: leads.phone.length + leads.upi.length + leads.link.length > 0, txn: leads.txn.length > 0,
    demand: leads.amount.length > 0 || /want|demand|ask|maang|मांग/i.test(text), link: leads.link.length > 0, which: PLATFORM.test(text),
  };
  $('prompts').replaceChildren(...(PROMPTS[state.type] || PROMPTS.other).map((key) => {
    const item = Object.assign(document.createElement('li'), { textContent: t(`prompt_${key}`), className: met[key] ? 'met' : '' });
    if (met[key]) item.append(Object.assign(document.createElement('span'), { className: 'visually-hidden', textContent: ' ✓' }));
    return item;
  }));
}

function updateSheet() {
  const text = $('description').value.trim();
  const date = $('date').value && new Date(`${$('date').value}T00:00`).toLocaleDateString('en-IN', { day: 'numeric', month: 'long', year: 'numeric' });
  $('sType').textContent = state.type ? t(`type_${state.type}`) : '';
  $('sWhen').textContent = [date, $('location').value.trim()].filter(Boolean).join(', ');
  $('sStory').textContent = text;
  $('sFound').replaceChildren(...Object.values(findLeads(text)).flat().slice(0, 12).map((v) => Object.assign(document.createElement('mark'), { textContent: v })));
  const files = usableFiles();
  $('sFiles').textContent = files.length ? `${files.length} ${t(files.length === 1 ? 'file_one' : 'file_many')}` : '';
  $('sContact').textContent = [$('name').value.trim(), state.email].filter(Boolean).join(', ');
}

const mobile = (value) => value.replace(/\D/g, '').replace(/^91(?=\d{10}$)/, '').replace(/^0(?=\d{10}$)/, '');

const today = () => new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 10);

const validators = {
  1: () => {
    if (!state.type) showMessage(t('err_choose'));
    return Boolean(state.type);
  },
  2: () => fieldError($('description'), $('description').value.trim().length < 20 ? t('err_desc_short') : '')
    && fieldError($('date'), $('date').value > today() ? t('err_date_future') : ''),
  3: () => {
    if (state.files.some((f) => f.checking)) { showMessage(t('err_files_checking')); return false; }
    return true;
  },
  4: () => {
    const phone = mobile($('contactPhone').value);
    if (!fieldError($('name'), $('name').value.trim().length < 2 ? t('err_name_required') : '')) return false;
    if (!state.emailToken && !state.account) {
      if ($('emailCodeField').hidden) fieldError($('email'), t('err_verify_email')); else fieldError($('emailCode'), t('err_otp_required'));
      return false;
    }
    return fieldError($('contactPhone'), phone && !/^[6-9]\d{9}$/.test(phone) ? t('err_phone') : '');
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
      updateSheet();
    } catch (error) {
      fieldError(code, error.message);
    } finally {
      verify.disabled = false;
    }
  });
  code.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); verify.click(); } });
  input.addEventListener('keydown', (e) => { if (e.key === 'Enter' && !send.disabled) { e.preventDefault(); send.click(); } });
}

/** Someone already signed in does not verify the same address again. */
async function useAccount() {
  const token = sessionStorage.getItem(ACCOUNT_KEY);
  if (!token) return;
  try {
    const me = await request('/api/citizen/me', { headers: { Authorization: `Bearer ${token}` } });
    state.account = token;
    state.email = me.email;
    $('emailField').hidden = true;
    $('emailDone').textContent = `${t('signed_in_as')} ${me.email}`;
    $('emailDone').hidden = false;
    $('useOther').hidden = false;
    if (me.full_name) $('name').value = me.full_name;
    if (['PENDING', 'VERIFIED'].includes(me.identity.status)) $('name').readOnly = true;
    if (me.phone && !$('contactPhone').value) $('contactPhone').value = me.phone;
    if (me.address && !$('address').value) $('address').value = me.address;
    updateSheet();
  } catch { sessionStorage.removeItem(ACCOUNT_KEY); }
}

function resetEmail() {
  state.emailToken = null;
  state.account = null;
  $('useOther').hidden = true;
  $('name').readOnly = false;
  $('email').readOnly = false;
  $('emailField').hidden = false;
  $('emailCodeField').hidden = true;
  $('emailDone').hidden = true;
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
    let thumb;
    if (!entry.problem && /^image\/(png|jpeg|webp|gif)$/.test(entry.file.type)) {
      entry.preview ||= URL.createObjectURL(entry.file);
      thumb = Object.assign(document.createElement('img'), { className: 'thumb', src: entry.preview, alt: '' });
    } else {
      thumb = Object.assign(document.createElement('span'), { className: 'thumb', textContent: entry.file.name.split('.').pop().slice(0, 4).toUpperCase() });
    }
    const name = Object.assign(document.createElement('span'), { className: 'name', textContent: entry.file.name });
    if (entry.problem) name.append(Object.assign(document.createElement('div'), { className: 'field-error', textContent: `${t('will_not_send')} ${entry.problem}` }));
    const size = Object.assign(document.createElement('span'), { className: 'muted nowrap size', textContent: entry.checking ? t('checking') : formatSize(entry.file.size) });
    const remove = Object.assign(document.createElement('button'), { type: 'button', className: 'btn link', textContent: t('remove') });
    remove.setAttribute('aria-label', `${t('remove')} ${entry.file.name}`);
    remove.addEventListener('click', () => { if (entry.preview) URL.revokeObjectURL(entry.preview); state.files = state.files.filter((f) => f !== entry); renderFiles(); });
    item.append(thumb, name, size, remove);
    return item;
  }));
  updateSheet();
}

const formatSize = (bytes) => bytes < 1024 * 1024 ? `${Math.max(1, Math.round(bytes / 1024))} KB` : `${(bytes / 1024 / 1024).toFixed(1)} MB`;
const usableFiles = () => state.files.filter((f) => !f.problem).map((f) => f.file);

/* Review and submit */
function buildReview() {
  const rows = [
    ['sheet_type', state.type && t(`type_${state.type}`)], ['full_name', $('name').value], ['email_label', state.email], ['mobile_label', $('contactPhone').value], ['address_label', $('address').value],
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
  if (state.step !== STEPS) return;
  if (!$('declare').checked) { showMessage(t('err_declare')); return; }
  const form = new FormData();
  if (state.emailToken) form.append('otp_session_token', state.emailToken);
  form.append('consent', 'true');
  if (state.phoneToken) form.append('phone_otp_token', state.phoneToken);
  if (state.digilockerToken) form.append('digilocker_session_token', state.digilockerToken);
  form.append('incident_type', state.type);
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
    state.receipt = await request('/api/reports/submit', { method: 'POST', body: form, headers: state.account ? { Authorization: `Bearer ${state.account}` } : {} });
    sessionStorage.removeItem(DRAFT_KEY);
    sessionStorage.setItem(ACCOUNT_KEY, state.receipt.citizen_token);
    showReceipt();
  } catch (error) {
    button.disabled = false;
    button.textContent = t('submit_btn');
    if (error.status === 401) { goTo(4); resetEmail(); }
    showMessage(error.message);
  }
}

function showReceipt() {
  const r = state.receipt;
  $('wizard').hidden = true;
  $('caseNumber').textContent = r.case_number;
  $('hash').textContent = r.content_hash;
  $('nextStep').hidden = !r.outstanding.length;
  $('nextDone').hidden = Boolean(r.outstanding.length);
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
  try { sessionStorage.setItem(DRAFT_KEY, JSON.stringify({ type: state.type, ...Object.fromEntries(DRAFT_FIELDS.map((f) => [f, $(f).value])) })); } catch { /* storage unavailable */ }
}
function restoreDraft() {
  try {
    const draft = JSON.parse(sessionStorage.getItem(DRAFT_KEY) || '{}');
    DRAFT_FIELDS.forEach((f) => { if (typeof draft[f] === 'string') $(f).value = draft[f]; });
    return draft.type || '';
  } catch { return ''; }
}

function updateCounter() { $('counter').textContent = `${$('description').value.length.toLocaleString('en-IN')} / 5,000`; }

initI18n();
const asked = new URLSearchParams(location.search).get('type');
const saved = restoreDraft();
if (asked || saved) chooseType(asked || saved);
updateCounter();
updateSheet();
$('date').max = today();
setupVerification('email', 'email');
setupVerification('phone', 'phone');
setupDigilocker();

document.querySelectorAll('[name="incident_type"]').forEach((input) => input.addEventListener('change', () => { chooseType(input.value); saveDraft(); }));
$('emailChange').addEventListener('click', resetEmail);
$('useOther').addEventListener('click', resetEmail);
useAccount();
$('form').addEventListener('input', () => { updateCounter(); updateSheet(); showPrompts(); saveDraft(); });
$('form').addEventListener('submit', submit);
$('form').addEventListener('keydown', (e) => { if (e.key === 'Enter' && e.target.tagName === 'INPUT') e.preventDefault(); });
$('files').addEventListener('change', (e) => addFiles([...e.target.files]));
['dragover', 'dragleave', 'drop'].forEach((kind) => $('drop').addEventListener(kind, (e) => {
  e.preventDefault();
  $('drop').classList.toggle('over', kind === 'dragover');
  if (kind === 'drop') addFiles([...e.dataTransfer.files]);
}));
$('download').addEventListener('click', downloadAcknowledgement);
document.querySelectorAll('[data-next]').forEach((b) => b.addEventListener('click', () => { if (validators[state.step]()) goTo(state.step + 1); }));
document.querySelectorAll('[data-back]').forEach((b) => b.addEventListener('click', () => goTo(state.step - 1)));
document.addEventListener('languagechange', () => {
  showProgress(); renderFiles(); showPrompts();
  if (state.type) chooseType(state.type);
  if (state.step === STEPS) buildReview();
});
// Someone who chose on the front page goes straight to writing, unless there is urgent advice to read first.
goTo(asked && state.type && !ADVICE[state.type] ? 2 : 1, false);
if ('serviceWorker' in navigator) navigator.serviceWorker.register('/sw.js').catch(() => {});
