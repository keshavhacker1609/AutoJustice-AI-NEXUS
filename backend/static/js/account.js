/* Citizen account: sign in by code, confirm identity, follow complaints, write to the officer. */
import { initI18n, t } from '/static/js/i18n.js';
import { stageLine } from '/static/js/stages.js';

const $ = (id) => document.getElementById(id);
const KEY = 'aj_citizen';
const token = () => sessionStorage.getItem(KEY);

/** Small element builder. Text is always set as text, never as HTML. */
function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(props)) {
    if (name.startsWith('on')) node.addEventListener(name.slice(2), value);
    else if (name in node && name !== 'list') node[name] = value;
    else node.setAttribute(name, value);
  }
  node.append(...children.flat().filter((c) => c !== null && c !== undefined && c !== false));
  return node;
}

async function request(url, options = {}) {
  const headers = { ...options.headers };
  if (token()) headers.Authorization = `Bearer ${token()}`;
  if (options.json) { headers['Content-Type'] = 'application/json'; options.body = JSON.stringify(options.json); }
  let response;
  try { response = await fetch(url, { ...options, headers }); } catch { throw new Error(t('err_offline')); }
  if (response.status === 401 && token()) { leave(); throw new Error(t('session_ended')); }
  if (options.blob && response.ok) return response.blob();
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : t('err_generic'));
  return data;
}

function leave() {
  sessionStorage.removeItem(KEY);
  history.replaceState(null, '', '/account');
  show();
}

const when = (v) => new Date(v).toLocaleString('en-IN', { dateStyle: 'medium', timeStyle: 'short' });

async function save(blob, name) {
  const link = el('a', { href: URL.createObjectURL(blob), download: name });
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 10000);
}

/** Run a form's action with its button disabled, and show a problem next to it. */
function handle(form, action) {
  const error = el('p', { className: 'field-error', role: 'alert', hidden: true });
  form.append(error);
  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    const button = form.querySelector('.btn.primary, .btn');
    error.hidden = true;
    button.disabled = true;
    try { await action(); } catch (problem) { error.textContent = problem.message; error.hidden = false; }
    button.disabled = false;
  });
  return form;
}

/* Sign in */
function signInError(text) { $('signInError').textContent = text || ''; $('signInError').hidden = !text; }

$('emailForm').addEventListener('submit', async (event) => {
  event.preventDefault();
  signInError('');
  $('send').disabled = true;
  try {
    await request('/api/auth/send-otp', { method: 'POST', json: { email: $('email').value.trim() } });
    $('codeForm').hidden = false;
    $('code').value = '';
    $('code').focus();
    let left = 60;
    const timer = setInterval(() => {
      $('send').textContent = left > 0 ? `${t('resend_in')} ${left}` : t('resend_otp_btn');
      if (left-- <= 0) { clearInterval(timer); $('send').disabled = false; }
    }, 1000);
  } catch (error) { signInError(error.message); $('send').disabled = false; }
});

$('codeForm').addEventListener('submit', async (event) => {
  event.preventDefault();
  signInError('');
  try {
    const email = $('email').value.trim();
    const checked = await request('/api/auth/verify-otp', { method: 'POST', json: { email, otp: $('code').value.trim() } });
    const session = await request('/api/citizen/session', { method: 'POST', json: { email_token: checked.session_token } });
    sessionStorage.setItem(KEY, session.token);
    $('codeForm').hidden = true;
    show();
  } catch (error) { signInError(error.message); }
});

/* Identity */
function identityPanel(me) {
  const { status, type, last4, note } = me.identity;
  if (status === 'VERIFIED') {
    return el('section', { className: 'panel verified' }, el('h2', {}, t('id_verified')),
      el('p', { className: 'muted', style: 'margin:0' }, last4 ? `${type}, ${t('id_ending')} ${last4}` : t('id_verified_text')));
  }
  if (status === 'PENDING') {
    return el('section', { className: 'panel pending' }, el('h2', {}, t('id_pending')), el('p', { style: 'margin:0' }, `${t('id_pending_text')} (${type}, ${t('id_ending')} ${last4})`));
  }
  const kind = el('select', { id: 'kind', required: true }, el('option', { value: '' }, t('id_choose')), me.documents.map((d) => el('option', { value: d.value }, d.label)));
  const number = el('input', { id: 'number', required: true, maxLength: 40, autocomplete: 'off' });
  const name = el('input', { id: 'docName', required: true, minLength: 2, maxLength: 255, value: me.full_name || '', autocomplete: 'name' });
  const file = el('input', { id: 'document', type: 'file', required: true, accept: '.jpg,.jpeg,.png,.webp,.pdf' });
  const consent = el('input', { type: 'checkbox', required: true });
  const form = el('form', {},
    el('div', { className: 'field two' },
      el('div', {}, el('label', { htmlFor: 'kind' }, t('id_document')), kind),
      el('div', {}, el('label', { htmlFor: 'number' }, t('id_number')), number)),
    el('div', { className: 'field' }, el('label', { htmlFor: 'docName' }, t('id_name')), name),
    el('div', { className: 'field' }, el('label', { htmlFor: 'document' }, t('id_photo')), el('p', { className: 'hint' }, t('id_photo_hint')), file),
    el('label', { className: 'check' }, consent, el('span', {}, t('id_consent'), ' ', el('a', { href: '/privacy', target: '_blank', rel: 'noopener' }, t('privacy_nav')))),
    el('div', { className: 'actions' }, el('button', { className: 'btn primary' }, t('id_send'))));
  handle(form, async () => {
    const data = new FormData();
    data.append('kind', kind.value);
    data.append('number', number.value);
    data.append('full_name', name.value.trim());
    data.append('consent', consent.checked);
    data.append('document', file.files[0]);
    await request('/api/citizen/identity', { method: 'POST', body: data });
    show();
  });
  return el('section', { className: 'panel needed', id: 'identity' }, el('h2', {}, t('id_title')), el('p', { className: 'muted' }, t('id_intro')),
    note && el('p', { className: 'note warn' }, `${t('id_rejected')} ${note}`), form);
}

function phonePanel(me) {
  const phone = el('input', { id: 'phone', type: 'tel', inputMode: 'numeric', required: true, maxLength: 14, value: me.phone || '', autocomplete: 'tel-national' });
  const code = el('input', { id: 'phoneCode', className: 'code', inputMode: 'numeric', maxLength: 6, required: true, autocomplete: 'one-time-code' });
  const second = el('form', { className: 'field', hidden: true }, el('label', { htmlFor: 'phoneCode' }, t('enter_otp_label')), el('div', { className: 'inline' }, code, el('button', { className: 'btn primary' }, t('verify_otp_btn'))));
  const first = el('form', { className: 'field' }, el('label', { htmlFor: 'phone' }, t('mobile_label')), el('div', { className: 'inline' }, phone, el('button', { className: 'btn' }, t('send_otp_btn'))));
  handle(first, async () => { await request('/api/auth/send-otp', { method: 'POST', json: { phone: phone.value } }); second.hidden = false; code.focus(); });
  handle(second, async () => {
    const checked = await request('/api/auth/verify-otp', { method: 'POST', json: { phone: phone.value, otp: code.value.trim() } });
    await request('/api/citizen/phone', { method: 'POST', json: { phone_token: checked.session_token } });
    show();
  });
  return el('section', { className: 'panel needed' }, el('h2', {}, t('verify_phone')), first, second);
}

/* Complaints */
async function listView() {
  const [me, complaints] = await Promise.all([request('/api/citizen/me'), request('/api/citizen/complaints')]);
  $('who').textContent = me.email;
  const rows = complaints.map((c) => el('li', {}, el('a', { href: `#${c.id}` },
    el('span', {}, el('strong', {}, c.case_number), c.unread ? el('span', { className: 'tag new' }, `${c.unread} ${t(c.unread === 1 ? 'msg_new_one' : 'msg_new_many')}`) : null,
      el('span', { className: 'opening' }, c.opening)),
    el('span', { className: 'state' }, t(c.status === 'CLOSED' || c.status === 'ARCHIVED' ? 'stage_closed' : c.status === 'UNDER_INVESTIGATION' ? 'stage_investigation' : c.registered ? 'stage_registered' : 'stage_waiting'),
      el('span', { className: 'small muted' }, when(c.created_at))))));
  return [me.outstanding.includes('phone') && phonePanel(me), identityPanel(me),
    el('h2', { className: 'list-title' }, t('complaints_title')),
    rows.length ? el('ul', { className: 'entries' }, rows) : el('p', { className: 'muted' }, t('complaints_none'))];
}

async function detailView(id) {
  const c = await request(`/api/citizen/complaints/${id}`);
  const files = c.files.map((f) => el('li', {}, el('span', {}, f.name), el('span', { className: 'mono muted' }, `SHA-256 ${f.sha256}`)));
  const messages = c.messages.map((m) => el('li', { className: m.from_citizen ? 'mine' : '' }, el('p', {}, m.body), el('span', { className: 'small muted' }, `${t(m.from_citizen ? 'msg_you' : 'msg_officer')}, ${when(m.created_at)}`)));

  const body = el('textarea', { id: 'body', required: true, minLength: 2, maxLength: 3000 });
  const write = handle(el('form', {}, el('label', { htmlFor: 'body' }, t('msg_write')), body, el('div', { className: 'actions' }, el('button', { className: 'btn primary' }, t('msg_send')))),
    async () => { await request(`/api/citizen/complaints/${id}/messages`, { method: 'POST', json: { body: body.value } }); show(); });
  const more = el('input', { id: 'more', type: 'file', multiple: true, required: true });
  const result = el('p', { className: 'note warn', hidden: true });
  const add = handle(el('form', {}, el('label', { htmlFor: 'more' }, t('files_add')), el('p', { className: 'hint' }, `JPG, PNG, WEBP, PDF, TXT, MP4, MOV. ${document.body.dataset.maxMb} MB.`),
    el('div', { className: 'inline' }, more, el('button', { className: 'btn' }, t('files_send')))), async () => {
    const data = new FormData();
    [...more.files].forEach((f) => data.append('files', f));
    const answer = await request(`/api/citizen/complaints/${id}/evidence`, { method: 'POST', body: data });
    if (answer.rejected.length) { result.textContent = `${t('files_not_accepted')} ${answer.rejected.join('; ')}`; result.hidden = false; } else show();
  });
  const fact = (label, value) => value ? [el('dt', {}, t(label)), el('dd', {}, value)] : [];
  return [
    el('p', { className: 'small' }, el('a', { href: '#' }, t('back_list'))),
    el('div', { className: 'record' }, el('p', { className: 'case-number' }, c.case_number), stageLine(c),
      !c.registered && el('p', { className: 'note warn' }, t('not_registered'), ' ', el('a', { href: '#' }, t('id_title')))),
    c.closure_reason && el('p', { className: 'note' }, `${t('closed_because')} ${c.closure_reason}`),
    el('section', { className: 'panel' }, el('h2', {}, t('msg_title')), messages.length ? el('ol', { className: 'messages' }, messages) : el('p', { className: 'muted' }, t('msg_none')), c.can_add && write),
    el('section', { className: 'panel' }, el('h2', {}, t('sheet_title')), el('dl', { className: 'facts' }, fact('incident_date_label', c.incident_date), fact('incident_location_label', c.location), fact('station', c.station)),
      el('p', { className: 'statement' }, c.description),
      el('button', { className: 'btn', type: 'button', onclick: async () => save(await request(`/api/citizen/complaints/${id}/acknowledgement`, { blob: true }), `Acknowledgement_${c.case_number}.pdf`) }, t('download_ack'))),
    el('section', { className: 'panel' }, el('h2', {}, t('step_evidence')), files.length ? el('ul', { className: 'filed' }, files) : el('p', { className: 'muted' }, t('files_none')), c.can_add && add, result),
  ].filter(Boolean);
}

async function show() {
  const signedIn = Boolean(token());
  $('signIn').hidden = signedIn;
  $('account').hidden = !signedIn;
  if (!signedIn) return;
  const id = location.hash.slice(1);
  try { $('view').replaceChildren(...(await (id ? detailView(id) : listView())).filter(Boolean)); } catch (error) {
    if (token()) $('view').replaceChildren(el('p', { className: 'note error' }, error.message)); else signInError(error.message);
  }
}

$('signOut').addEventListener('click', leave);
$('signOutAll').addEventListener('click', async () => { try { await request('/api/citizen/sign-out-everywhere', { method: 'POST' }); } finally { leave(); } });
$('exportData').addEventListener('click', async () => save(new Blob([JSON.stringify(await request('/api/citizen/export'), null, 2)], { type: 'application/json' }), 'my-data.json'));
window.addEventListener('hashchange', () => { show(); window.scrollTo(0, 0); });
document.addEventListener('languagechange', show);
initI18n();
show();
