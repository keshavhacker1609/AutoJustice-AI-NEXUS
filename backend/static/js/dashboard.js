/* Officer workspace: overview, case list, case file, officers, audit log, account. */
const main = document.getElementById('main');
const dialog = document.getElementById('dialog');
const me = JSON.parse(sessionStorage.getItem('aj_officer') || '{}');
const canEdit = me.role !== 'read_only';
const PAGE_SIZE = 25;

const STATUS = {
  PENDING: 'Received', PROCESSING: 'Processing', TRIAGED: 'Awaiting review', COMPLAINT_REGISTERED: 'Awaiting review',
  UNDER_INVESTIGATION: 'Under investigation', CLOSED: 'Closed', ARCHIVED: 'Transferred',
  INVESTIGATING: 'Under investigation', RESOLVED: 'Closed', FIR_GENERATED: 'Awaiting review',
};
const DETAIL = { GENUINE: 'Enough detail to act on', REVIEW: 'Needs review', REJECT: 'Not usable as submitted' };
const CATEGORIES = ['Child Safety', 'Cyber Fraud', 'Data Breach', 'Extortion', 'Financial Crime', 'Identity Theft', 'Impersonation', 'Online Harassment', 'Other Cybercrime'];
const ROLES = { admin: 'Administrator', officer: 'Officer', read_only: 'Read only' };
const filters = { q: '', risk_level: '', status: '', category: '', mine: false, needs_review: false, edited_evidence: false, offset: 0 };

/* Safe templating: every ${value} is escaped unless wrapped in raw() */
class Raw { constructor(html) { this.html = html; } toString() { return this.html; } }
const raw = (html) => new Raw(html);
const escapeHtml = (v) => String(v ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const render = (v) => Array.isArray(v) ? v.map(render).join('') : v instanceof Raw ? v.html : v === false || v == null ? '' : escapeHtml(v);
const html = (strings, ...values) => raw(strings.reduce((out, s, i) => out + s + (i < values.length ? render(values[i]) : ''), ''));

/* Server */
function signOut() { sessionStorage.clear(); location.replace('/login'); }

async function api(url, { method = 'GET', body, as = 'json' } = {}) {
  const headers = { Authorization: `Bearer ${sessionStorage.getItem('aj_token')}` };
  if (body) headers['Content-Type'] = 'application/json';
  let response;
  try {
    response = await fetch(url, { method, headers, body: body && JSON.stringify(body) });
  } catch { throw new Error('Cannot reach the server. Check your connection.'); }
  if (response.status === 401) { signOut(); throw new Error('Your session has ended.'); }
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw new Error(typeof data.detail === 'string' ? data.detail : Array.isArray(data.detail) ? data.detail.map((d) => d.msg).join('. ') : 'Something went wrong. Please try again.');
  }
  if (as === 'response') return response;
  return as === 'blob' ? response.blob() : response.json();
}

let toastTimer;
function toast(text, error = false) {
  const box = document.getElementById('toast');
  box.textContent = text;
  box.className = error ? 'toast error' : 'toast';
  box.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { box.hidden = true; }, 5000);
}

async function attempt(action, done) {
  try { const result = await action(); if (done) toast(done); return result; } catch (error) { toast(error.message, true); return null; }
}

async function saveFile(url, name) {
  const blob = await api(url, { as: 'blob' });
  const link = Object.assign(document.createElement('a'), { href: URL.createObjectURL(blob), download: name });
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 10000);
}

/* Formatting */
const when = (v) => v ? new Date(v).toLocaleString('en-IN', { dateStyle: 'medium', timeStyle: 'short' }) : 'Not recorded';
const statusLabel = (s) => STATUS[s] || s;
const priorityTag = (level) => level ? html`<span class="tag ${level}">${level[0] + level.slice(1).toLowerCase()}</span>` : html`<span class="tag">Pending</span>`;
const facts = (rows) => html`<dl class="facts">${rows.filter(([, v]) => v !== null && v !== undefined && v !== '').map(([k, v]) => html`<dt>${k}</dt><dd>${v}</dd>`)}</dl>`;
const list = (items, empty) => items && items.length ? html`<ul class="plain">${items.map((i) => html`<li>${i.charAt(0).toUpperCase() + i.slice(1)}</li>`)}</ul>` : html`<p class="muted small">${empty}</p>`;

function caseTable(rows, empty) {
  if (!rows.length) return html`<div class="table-wrap"><p class="empty">${empty}</p></div>`;
  return html`<div class="table-wrap"><table>
    <thead><tr><th>Case</th><th>Priority</th><th>Category</th><th>Complainant</th><th>Status</th><th>Detail</th><th>Officer</th><th>Received</th></tr></thead>
    <tbody>${rows.map((r) => html`<tr data-case="${r.id}" class="${r.risk_level || ''}">
      <td class="nowrap"><a href="#case/${r.id}">${r.case_number}</a>${r.is_priority ? html`<div class="sub">Pinned</div>` : ''}</td>
      <td>${priorityTag(r.risk_level)}</td>
      <td>${r.crime_category || 'Processing'}<div class="sub">${r.crime_subcategory !== r.crime_category ? r.crime_subcategory : ''}</div></td>
      <td>${r.complainant_name}</td>
      <td><span class="tag">${statusLabel(r.status)}</span></td>
      <td>${DETAIL[r.fake_recommendation] || ''}</td>
      <td>${r.assigned_officer || html`<span class="muted">Unassigned</span>`}</td>
      <td class="nowrap">${when(r.created_at)}</td></tr>`)}</tbody></table></div>`;
}

/* Overview */
function dailyChart(days) {
  const width = 560, height = 190, left = 28, bottom = 22, top = 16;
  const max = Math.max(4, ...days.map((d) => d.total));
  const step = (width - left) / days.length, bar = Math.min(22, step - 8), y = (v) => top + (height - top - bottom) * (1 - v / max);
  const label = (d) => new Date(`${d}T00:00:00`).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' });
  return html`<svg class="chart" viewBox="0 0 ${width} ${height}" role="img" aria-label="Complaints received per day over the last 14 days">
    ${[0, Math.round(max / 2), max].map((v) => html`<line x1="${left}" x2="${width}" y1="${y(v)}" y2="${y(v)}" stroke="#e3e7ec"/><text x="${left - 6}" y="${y(v) + 4}" text-anchor="end">${v}</text>`)}
    ${days.map((d, i) => { const x = left + i * step + (step - bar) / 2, h = y(0) - y(d.total), r = Math.min(4, h);
      return html`<g><title>${label(d.date)}: ${d.total} received, ${d.high} high priority</title><rect class="hit" x="${left + i * step}" y="${top}" width="${step}" height="${height - top - bottom}"/>
        ${d.total ? html`<path class="bar" d="M${x},${y(0)}v${-(h - r)}q0,${-r} ${r},${-r}h${bar - 2 * r}q${r},0 ${r},${r}v${h - r}z"/>` : ''}
        ${d.total && (d.total === max || i === days.length - 1) ? html`<text x="${x + bar / 2}" y="${y(d.total) - 5}" text-anchor="middle">${d.total}</text>` : ''}
        ${i % 3 === 1 ? html`<text x="${x + bar / 2}" y="${height - 6}" text-anchor="middle">${label(d.date)}</text>` : ''}</g>`; })}
  </svg>
  <details class="small"><summary>Show as table</summary><table><thead><tr><th>Day</th><th>Received</th><th>High priority</th></tr></thead>
    <tbody>${days.map((d) => html`<tr><td>${label(d.date)}</td><td>${d.total}</td><td>${d.high}</td></tr>`)}</tbody></table></details>`;
}

async function overview() {
  const s = await api('/api/dashboard/stats');
  const top = Math.max(1, ...s.top_crime_categories.map((c) => c.count));
  main.innerHTML = html`
    <div class="work-head"><div><h1>Overview</h1><p class="muted">Open cases, updated ${new Date().toLocaleTimeString('en-IN', { timeStyle: 'short' })}</p></div></div>
    <div class="stats">
      <a class="HIGH" href="#cases" data-filter="risk_level=HIGH"><strong>${s.risk_distribution.high}</strong>High priority, open</a>
      <a class="MEDIUM" href="#cases" data-filter="risk_level=MEDIUM"><strong>${s.risk_distribution.medium}</strong>Medium priority, open</a>
      <a href="#cases" data-filter="needs_review=1"><strong>${s.fake_flagged}</strong>Need more detail or review</a>
      <a href="#cases" data-filter="status=UNDER_INVESTIGATION"><strong>${s.under_investigation}</strong>Under investigation</a>
      <a href="#cases" data-filter=""><strong>${s.total_reports}</strong>All complaints</a>
    </div>
    <div class="grid2">
      <section class="panel"><h3>Complaints received, last 14 days</h3>${dailyChart(s.daily_submissions)}</section>
      <section class="panel"><h3>Complaints by category</h3>${s.top_crime_categories.length ? html`<div class="bars">${s.top_crime_categories.map((c) => html`
        <span>${c.category}</span><span class="track"><span class="fill" style="width:${(c.count / top * 100).toFixed(1)}%"></span></span><span>${c.count}</span>`)}</div>` : html`<p class="empty">No complaints yet.</p>`}</section>
    </div>
    <h2>Next to review</h2><p class="muted small">Pinned and high priority first, then newest.</p>
    ${caseTable(s.recent_reports, 'Nothing is waiting for review.')}`;
}

/* Case list */
async function cases() {
  const select = (name, label, options) => html`<label>${label}<select name="${name}"><option value="">Any</option>${options.map(([v, t]) => html`<option value="${v}" ${raw(filters[name] === v ? 'selected' : '')}>${t}</option>`)}</select></label>`;
  const check = (name, label) => html`<label class="check"><input type="checkbox" name="${name}" ${raw(filters[name] ? 'checked' : '')}>${label}</label>`;
  main.innerHTML = html`
    <div class="work-head"><h1>Cases</h1><button class="btn" data-action="export">Export to CSV</button></div>
    <form class="filters" id="filters">
      <label>Search<input type="search" name="q" value="${filters.q}" placeholder="Case number, name, phone, text"></label>
      ${select('risk_level', 'Priority', [['HIGH', 'High'], ['MEDIUM', 'Medium'], ['LOW', 'Low']])}
      ${select('status', 'Status', [['TRIAGED', 'Awaiting review, no report'], ['COMPLAINT_REGISTERED', 'Awaiting review, report ready'], ['UNDER_INVESTIGATION', 'Under investigation'], ['CLOSED', 'Closed'], ['ARCHIVED', 'Transferred']])}
      ${select('category', 'Category', CATEGORIES.map((c) => [c, c]))}
      ${check('mine', 'Assigned to me')}${check('needs_review', 'Needs review')}${check('edited_evidence', 'Evidence may be edited')}
      <button class="btn">Apply</button><button type="button" class="btn link" data-action="clear">Clear</button>
    </form><div id="list"></div>`;
  await loadCases();
}

async function loadCases() {
  const query = new URLSearchParams({ limit: PAGE_SIZE, offset: filters.offset });
  Object.entries(filters).forEach(([k, v]) => { if (v && k !== 'offset') query.set(k, v); });
  const response = await api(`/api/reports/?${query}`, { as: 'response' });
  const total = Number(response.headers.get('X-Total-Count')), rows = await response.json();
  const box = document.getElementById('list');
  if (!box) return;
  box.innerHTML = html`${caseTable(rows, 'No cases match these filters.')}
    ${total ? html`<div class="pager"><button class="btn" data-action="prev" ${raw(filters.offset ? '' : 'disabled')}>Previous</button>
      <span>${filters.offset + 1} to ${filters.offset + rows.length} of ${total}</span>
      <button class="btn" data-action="next" ${raw(filters.offset + rows.length < total ? '' : 'disabled')}>Next</button></div>` : ''}`;
}

/* Case file */
let current = null;
const REPORTED = { money: 'Money left the account', scam: 'Paid and was cheated', threat: 'Threatened', account: 'Account or computer hacked', identity: 'Impersonated', child: 'Child at risk', other: 'Something else' };

/** The statement with every extracted lead marked where it occurs. */
function markLeads(text, entities) {
  const digits = (v) => v.replace(/\D/g, '').slice(-10).split('').join('[\\s-]?');
  const literal = (v) => v.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const amount = (entities.financial_amount || '').replace(/^Rs /, '').split('').filter((c) => c !== ',').join(',?');
  const parts = [...(entities.contact_numbers || []).filter((v) => v.length >= 10).map(digits), ...[...(entities.upi_ids || []), ...(entities.urls_links || []), ...(entities.transaction_ids || []), ...(entities.emails || []), entities.suspect].filter(Boolean).map(literal)];
  if (amount) parts.push(`(?:₹|rs\\.?|inr)?\\s?${amount}`);
  if (!parts.length) return text;
  return text.split(new RegExp(`(${parts.join('|')})`, 'gi')).map((piece, i) => i % 2 ? html`<mark>${piece}</mark>` : html`${piece}`);
}

function integrityText(file) {
  if (file.tamper_score == null) return 'Not checked for editing';
  return file.tamper_score >= 0.7 ? 'Identified as synthetic' : file.tamper_score >= 0.3 ? 'Signs of editing' : 'No sign of editing';
}

function evidenceItem(file) {
  const exif = Object.entries(file.exif_data || {}).slice(0, 12);
  return html`<div class="evidence">
    <div style="display:flex;gap:12px;flex-wrap:wrap"><strong style="flex:1;overflow-wrap:anywhere">${file.original_filename}</strong>
      ${['image', 'video', 'pdf'].includes(file.file_type) ? html`<button class="btn link" data-action="view-file" data-id="${file.id}" data-kind="${file.file_type}">View</button>` : ''}
      <button class="btn link" data-action="save-file" data-id="${file.id}" data-name="${file.original_filename}">Download</button></div>
    <div class="muted small">${Math.max(1, Math.round((file.file_size_bytes || 0) / 1024)).toLocaleString('en-IN')} KB. ${integrityText(file)}.</div>
    ${(file.tamper_flags || []).length ? list(file.tamper_flags.map((f) => f.replace(/^(INFO|EDITED|SYNTHETIC): /, '').replace(/^./, (c) => c.toUpperCase()))) : ''}
    ${file.gps_lat != null ? html`<div class="small">Location in file: ${file.gps_lat}, ${file.gps_lon}</div>` : ''}
    <div data-preview="${file.id}"></div>
    ${file.ocr_text ? html`<details><summary class="small">Text read from this file (${Math.round((file.ocr_confidence || 0) * 100)}% confidence)</summary><pre>${file.ocr_text}</pre></details>` : ''}
    ${exif.length ? html`<details><summary class="small">File metadata</summary><pre>${exif.map(([k, v]) => `${k}: ${v}`).join('\n')}</pre></details>` : ''}
    <div class="mono muted">SHA-256 ${file.sha256_hash}</div></div>`;
}

async function caseFile(id) {
  const [r, notes, why] = await Promise.all([api(`/api/reports/${id}`), api(`/api/cases/${id}/notes`), api(`/api/dashboard/explain/${id}`)]);
  current = r;
  const e = r.entities || {}, join = (v) => (v || []).join(', ');
  const extra = Object.entries(e.evidence_leads || {}).map(([k, v]) => [`In evidence: ${k.replace(/_/g, ' ')}`, join(v)]);
  const leads = [['Suspect', e.suspect], ['Amount', e.financial_amount], ['Payment channel', e.financial_vector], ['Platform', e.platform], ['Phone numbers', join(e.contact_numbers)],
    ['UPI IDs', join(e.upi_ids)], ['Transactions', join(e.transaction_ids)], ['Links and usernames', join(e.urls_links)], ['Emails', join(e.emails)], ['Banks', join(e.banks)], ...extra].filter(([, v]) => v);
  const open = !['CLOSED', 'ARCHIVED', 'PROCESSING'].includes(r.status);
  const outside = why.points_to_check.some((p) => p.includes('consider transfer'));

  main.innerHTML = html`
    <p class="small"><a href="#cases">Back to cases</a></p>
    <div class="work-head"><div><h1>${r.case_number}</h1>
      <p style="margin:0">${priorityTag(r.risk_level)} <span class="tag">${statusLabel(r.status)}</span> ${r.officer_finding ? html`<span class="tag">Officer finding: ${r.officer_finding === 'GENUINE' ? 'genuine' : 'false'}</span>` : ''}
      <span class="muted small">Received ${when(r.created_at)}</span></p></div>
      <div class="actionbar">
        ${canEdit && open && r.status !== 'UNDER_INVESTIGATION' ? html`<button class="btn primary" data-action="investigate">Start investigation</button>` : ''}
        ${canEdit && r.status === 'CLOSED' ? html`<button class="btn primary" data-action="${r.officer_finding === 'FALSE' ? 'genuine' : 'reopen'}">Reopen case</button>` : ''}
        ${canEdit && !r.is_forwarded ? html`<button class="btn" data-action="assign">${r.assigned_officer ? 'Reassign' : 'Assign officer'}</button>` : ''}
        ${r.fir_path || canEdit ? html`<button class="btn" data-action="report">${r.fir_path ? 'Download report' : 'Prepare report'}</button>` : ''}
        ${canEdit ? html`<details class="menu"><summary class="btn">More</summary><div>
          <button data-action="pin">${r.is_priority ? 'Unpin case' : 'Pin to top'}</button>
          ${r.fir_path ? html`<button data-action="refresh-report">Update report</button>` : ''}
          ${open ? html`${r.officer_finding !== 'GENUINE' ? html`<button data-action="genuine">Mark as genuine</button>` : ''}<button data-action="transfer">Transfer to another state</button>
            <button data-action="close">Close case</button><button class="danger" data-action="false">Mark as false</button>` : ''}</div></details>` : ''}</div></div>
    ${r.status === 'PROCESSING' ? html`<p class="note">This complaint is still being processed. <button class="btn link" data-action="reload">Refresh</button></p>` : ''}
    ${r.closure_reason ? html`<p class="note">Closed: ${r.closure_reason}</p>` : ''}
    ${r.is_forwarded ? html`<p class="note">Transferred to ${r.forwarded_to_station}.</p>` : ''}
    <div class="case-grid"><div>
      <section class="panel"><h2>Complaint</h2>${facts([['Complainant chose', REPORTED[r.reported_type]], ['Date of incident', r.incident_date], ['Place or platform', r.incident_location]])}
        <p class="statement" style="margin-top:12px">${markLeads(r.incident_description, e)}</p></section>
      <section class="panel"><h2>Leads</h2>${leads.length ? facts(leads) : html`<p class="muted">No phone numbers, accounts, links or amounts were found in the complaint.</p>`}</section>
      <section class="panel"><h2>Evidence</h2>${r.evidence_files.length ? r.evidence_files.map(evidenceItem) : html`<p class="muted">No files were submitted.</p>`}
        ${r.evidence_files.length ? html`<p style="margin:12px 0 0"><button class="btn" data-action="integrity">Check files against recorded hashes</button></p><div id="integrity"></div>` : ''}</section>
      <section class="panel"><h2>Notes</h2>
        ${notes.length ? notes.map((n) => html`<div class="remark"><p>${n.note_text}</p><div class="muted small">${n.officer_name || 'Officer'}, ${when(n.created_at)}${n.is_internal ? '' : '. Visible to complainant'}</div></div>`) : html`<p class="muted">No notes yet.</p>`}
        ${canEdit ? html`<form id="noteForm" style="margin-top:14px"><label for="note">Add a note</label><textarea id="note" name="note" style="min-height:80px" maxlength="5000" required></textarea>
          <label style="font-weight:400;margin:8px 0"><input type="checkbox" name="public">Show this note to the complainant on the tracking page</label><button class="btn">Add note</button></form>` : ''}</section>
    </div><aside>
      <section class="panel"><h3>Complainant</h3>${facts([['Name', r.complainant_name], ['Phone', r.complainant_phone || 'Not given'], ['Email', r.complainant_email], ['Address', r.complainant_address || 'Not given'],
        ['Identity', r.digilocker_verified ? `DigiLocker: ${r.digilocker_name}` : 'Email verified only'], ['Officer', r.assigned_officer || 'Unassigned']])}</section>
      <section class="panel"><h3>Assessment</h3>
        ${facts([['Category', why.category], ['Type', why.subcategory !== why.category ? why.subcategory : ''], ['Detail', DETAIL[why.detail_assessment]], ['State', r.detected_state]])}
        <h3 style="margin-top:14px">Why this priority</h3>${list(why.risk_reasons, 'Not recorded.')}
        <h3 style="margin-top:14px">Why this category</h3>${list(why.category_reasons, 'No clear indicator; please confirm.')}
        <h3 style="margin-top:14px">Points to check</h3>${list(why.points_to_check, 'None.')}
        ${outside ? html`<p class="small muted">Confirm the place of the incident before transferring.</p>` : ''}
        <h3 style="margin-top:14px">Ask the complainant for</h3>${list(why.missing_details, 'Nothing further identified.')}
        <h3 style="margin-top:14px">Provisions to consider</h3>${list(r.bns_sections, 'None suggested. Mark the case genuine once the facts are confirmed.')}
        <p class="small muted" style="margin:14px 0 0">Automated and advisory. The officer decides.</p></section>
    </aside></div>`;
}

/* Dialogs */
function ask({ title, text, body = '', submit, danger = false }, onSubmit) {
  dialog.innerHTML = html`<form method="dialog"><h2>${title}</h2>${text ? html`<p class="muted">${text}</p>` : ''}${body}
    <p class="field-error" role="alert" hidden></p><div class="actions"><button class="btn ${danger ? 'danger' : 'primary'}" value="ok">${submit}</button><button type="button" class="btn" data-cancel>Cancel</button></div></form>`;
  const form = dialog.querySelector('form'), error = dialog.querySelector('.field-error');
  dialog.querySelector('[data-cancel]').onclick = () => dialog.close();
  form.onsubmit = async (event) => {
    event.preventDefault();
    const button = form.querySelector('[value="ok"]');
    button.disabled = true;
    try { await onSubmit(Object.fromEntries(new FormData(form))); dialog.close(); route(); } catch (problem) { error.textContent = problem.message; error.hidden = false; }
    button.disabled = false;
  };
  dialog.showModal();
}
const reasonField = (label, hint = '') => html`<div class="field"><label for="reason">${label}</label>${hint ? html`<p class="hint">${hint}</p>` : ''}<textarea id="reason" name="reason" required minlength="5" maxlength="1000"></textarea></div>`;

const setStatus = (status, reason) => api(`/api/cases/${current.id}/status`, { method: 'PATCH', body: { status, reason } });
const again = async (action, done) => { if (await attempt(action, done)) route(); };

const actions = {
  reload: () => route(),
  'test-email': async () => {
    const result = await attempt(() => api('/api/auth/test-email', { method: 'POST' }));
    if (result) { toast(result.sent ? `Sent to ${result.to}. Check your inbox.` : 'The test email could not be sent. See the reason under System.', !result.sent); route(); }
  },
  prev: () => { filters.offset = Math.max(0, filters.offset - PAGE_SIZE); attempt(loadCases); },
  next: () => { filters.offset += PAGE_SIZE; attempt(loadCases); },
  clear: (refresh = true) => { Object.keys(filters).forEach((k) => { filters[k] = typeof filters[k] === 'boolean' ? false : k === 'offset' ? 0 : ''; }); if (refresh) route(); },
  export: () => {
    const query = new URLSearchParams();
    ['risk_level', 'status'].forEach((k) => { if (filters[k]) query.set(k, filters[k]); });
    attempt(() => saveFile(`/api/cases/export/csv?${query}`, `cases_${new Date().toISOString().slice(0, 10)}.csv`));
  },
  investigate: () => again(() => setStatus('UNDER_INVESTIGATION'), 'Investigation started. The complainant will be notified.'),
  reopen: () => again(() => setStatus('TRIAGED', 'Reopened'), 'Case reopened.'),
  pin: () => again(() => api(`/api/cases/${current.id}/priority`, { method: 'POST' })),
  report: async () => {
    if (!current.fir_path && !(await attempt(() => api(`/api/reports/${current.id}/generate-fir`, { method: 'POST' })))) return;
    await attempt(() => saveFile(`/api/reports/${current.id}/fir/download`, `ComplaintReport_${current.case_number}.pdf`));
    if (!current.fir_path) route();
  },
  'refresh-report': () => attempt(() => api(`/api/reports/${current.id}/generate-fir`, { method: 'POST' }), 'Report updated with the latest case details.'),
  close: () => ask({ title: 'Close this case', submit: 'Close case', body: reasonField('Reason', 'The complainant will see this.') }, ({ reason }) => setStatus('CLOSED', reason)),
  genuine: () => again(() => api(`/api/cases/${current.id}/unflag-fake`, { method: 'POST' }), 'Marked as genuine.'),
  false: () => ask({ title: 'Mark this complaint as false', text: 'This closes the case and counts against the complainant. The complainant is not notified automatically.', submit: 'Mark as false', danger: true, body: reasonField('Findings that support this') },
    ({ reason }) => api(`/api/cases/${current.id}/flag-fake?${new URLSearchParams({ reason })}`, { method: 'POST' })),
  assign: async () => {
    const officers = await attempt(() => api('/api/auth/officers'));
    if (officers) ask({ title: 'Assign officer', submit: 'Assign', body: html`<div class="field"><label for="officer">Officer</label><select id="officer" name="officer_id">${officers.filter((o) => o.role !== 'read_only').map((o) => html`<option value="${o.id}" ${raw(o.id === current.assigned_officer_id ? 'selected' : '')}>${[o.rank, o.full_name].filter(Boolean).join(' ')}</option>`)}</select></div>` },
      (body) => api(`/api/cases/${current.id}/assign`, { method: 'POST', body }));
  },
  transfer: async () => {
    const place = await attempt(() => api(`/api/cases/${current.id}/jurisdiction`));
    if (place) ask({ title: 'Transfer to another state', text: `${place.reason} The local copy will be closed to further changes.`, submit: 'Transfer', body: html`<div class="field"><label for="state">State or union territory</label><select id="state" name="target_state" required><option value="">Select</option>${place.states.filter((s) => s !== place.host_state).map((s) => html`<option ${raw(s === place.detected_state ? 'selected' : '')}>${s}</option>`)}</select></div>${reasonField('Reason')}` },
      (values) => api(`/api/cases/${current.id}/forward?${new URLSearchParams(values)}`, { method: 'POST' }));
  },
  integrity: async () => {
    const result = await attempt(() => api(`/api/reports/${current.id}/verify-integrity`));
    if (result) document.getElementById('integrity').innerHTML = html`<p class="note ${result.all_intact ? 'ok' : 'error'}" style="margin-top:12px">${result.all_intact ? 'All files match the hashes recorded when they were received.' : result.results.filter((r) => r.status !== 'INTACT').map((r) => `${r.file}: ${r.status === 'TAMPERED' ? 'has changed since it was received' : 'missing from storage'}`).join('. ')}</p>`;
  },
  'save-file': (el) => attempt(() => saveFile(`/api/reports/${current.id}/evidence/${el.dataset.id}`, el.dataset.name)),
  'view-file': async (el) => {
    const holder = main.querySelector(`[data-preview="${el.dataset.id}"]`);
    if (holder.childElementCount) { holder.replaceChildren(); el.textContent = 'View'; return; }
    const blob = await attempt(() => api(`/api/reports/${current.id}/evidence/${el.dataset.id}`, { as: 'blob' }));
    if (!blob) return;
    const url = URL.createObjectURL(blob);
    if (el.dataset.kind === 'pdf') { window.open(url, '_blank', 'noopener'); return; }
    holder.append(Object.assign(document.createElement(el.dataset.kind === 'video' ? 'video' : 'img'), { src: url, controls: true, alt: 'Evidence file' }));
    el.textContent = 'Hide';
  },
  'add-officer': () => ask({ title: 'Add an officer', submit: 'Add officer', body: html`
    <div class="field"><label for="full_name">Full name</label><input id="full_name" name="full_name" required minlength="2"></div>
    <div class="field two"><div><label for="rank">Rank</label><input id="rank" name="rank"></div><div><label for="badge">Badge number</label><input id="badge" name="badge_number"></div></div>
    <div class="field two"><div><label for="uname">Username</label><input id="uname" name="username" required minlength="3" pattern="[A-Za-z0-9_.\\-]+" autocomplete="off"></div>
      <div><label for="role">Access</label><select id="role" name="role"><option value="officer">Officer</option><option value="read_only">Read only</option><option value="admin">Administrator</option></select></div></div>
    <div class="field"><label for="pw">Temporary password</label><p class="hint">At least 10 characters. Ask the officer to change it after signing in.</p><input id="pw" name="password" type="password" required minlength="10" maxlength="72" autocomplete="new-password"></div>` },
    (body) => api('/api/auth/officers', { method: 'POST', body })),
  'remove-officer': (el) => ask({ title: `Deactivate ${el.dataset.name}`, text: 'They will no longer be able to sign in. Their past work is kept.', submit: 'Deactivate', danger: true },
    () => api(`/api/auth/officers/${el.dataset.id}/deactivate`, { method: 'PUT' })),
};

/* Officers, audit log, account */
async function officers() {
  const rows = await api('/api/auth/officers'), admin = me.role === 'admin';
  main.innerHTML = html`<div class="work-head"><h1>Officers</h1>${admin ? html`<button class="btn primary" data-action="add-officer">Add officer</button>` : ''}</div>
    <div class="table-wrap"><table><thead><tr><th>Name</th><th>Username</th><th>Badge</th><th>Access</th><th>Last signed in</th>${admin ? html`<th></th>` : ''}</tr></thead><tbody>${rows.map((o) => html`<tr>
      <td>${[o.rank, o.full_name].filter(Boolean).join(' ')}</td><td>${o.username}</td><td>${o.badge_number || ''}</td><td>${ROLES[o.role] || o.role}</td><td>${o.last_login ? when(o.last_login) : 'Never'}</td>
      ${admin ? html`<td>${o.id !== me.id ? html`<button class="btn link" data-action="remove-officer" data-id="${o.id}" data-name="${o.full_name}">Deactivate</button>` : ''}</td>` : ''}</tr>`)}</tbody></table></div>`;
}

async function audit() {
  const rows = await api('/api/dashboard/audit-log?limit=200');
  const words = (a) => a.replace(/_/g, ' ').toLowerCase().replace(/^./, (c) => c.toUpperCase());
  const details = (d) => d ? Object.entries(d).filter(([k, v]) => v !== null && !k.endsWith('_id')).map(([k, v]) => `${k.replace(/_/g, ' ')}: ${typeof v === 'object' ? JSON.stringify(v) : v}`).join(', ') : '';
  main.innerHTML = html`<div class="work-head"><div><h1>Audit log</h1><p class="muted">Latest 200 entries.</p></div></div>
    <div class="table-wrap"><table><thead><tr><th>Time</th><th>Action</th><th>By</th><th>Case</th><th>Details</th></tr></thead><tbody>${rows.map((l) => html`<tr>
      <td class="nowrap">${when(l.timestamp)}</td><td>${words(l.action)}</td><td>${l.actor || ''}</td><td>${l.report_id ? html`<a href="#case/${l.report_id}">Open</a>` : ''}</td><td class="small">${details(l.details)}</td></tr>`)}</tbody></table></div>`;
}

async function account() {
  const [health, profile] = await Promise.all([api('/api/dashboard/system-health'), api('/api/auth/me')]);
  const mail = !health.email_enabled ? 'Off. Complaints cannot be filed.' : health.email_ok === false ? `Failing. ${health.email_reason}` : health.email_ok ? 'Working' : 'Not used since the last restart';
  main.innerHTML = html`<h1>My account</h1><p class="muted">${me.name}, ${ROLES[me.role] || me.role}</p>
    <section class="panel" style="max-width:620px"><h2>System</h2>${health.email_enabled && health.email_ok !== false ? '' : html`<p class="note error">Citizens cannot verify their email, so they cannot file complaints. ${health.email_advice || 'Set BREVO_API_KEY; the steps are in SETUP.md.'}</p>`}
      ${health.email_owner_only ? html`<p class="note error">Codes reach only the owner of the Resend account, not the public, even if a test succeeds. Set BREVO_API_KEY, or verify a domain with Resend.</p>` : ''}
      ${health.storage_temporary ? html`<p class="note warn">Evidence files are on temporary storage and are erased when the server restarts.</p>` : ''}
      ${facts([['Email', mail],['Text recognition', health.text_recognition ? 'Working' : 'Not available; text in images is not read'], ['External service', health.assistant_enabled ? 'On; uncertain complaints and evidence images are sent to Google Gemini' : 'Off; complaints are not sent outside this server']])}
      ${me.role === 'admin' ? html`<p style="margin:16px 0 0"><button class="btn" data-action="test-email">Send test email to me</button></p>` : ''}</section>
    <section class="panel" style="max-width:460px"><h2>Change password</h2><form id="passwordForm">
      <div class="field"><label for="old">Current password</label><input id="old" name="current_password" type="password" autocomplete="current-password" required></div>
      <div class="field"><label for="new">New password</label><p class="hint">At least 10 characters.</p><input id="new" name="new_password" type="password" autocomplete="new-password" minlength="10" maxlength="72" required></div>
      <button class="btn primary">Change password</button></form></section>
    <section class="panel" style="max-width:460px"><h2>Email address</h2><form id="emailForm"><div class="field"><label for="myEmail">Your email</label><input id="myEmail" name="email" type="email" value="${profile.email || ''}" required></div><button class="btn">Save</button></form></section>`;
}

/* Routing and events */
const views = { overview, cases, officers, audit, account, case: caseFile };

async function route() {
  const [name, id] = (location.hash.slice(1) || 'overview').split('/');
  const view = views[name] ? name : 'overview';
  document.querySelectorAll('.side a').forEach((a) => {
    const active = a.hash === `#${view === 'case' ? 'cases' : view}`;
    if (active) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current');
  });
  try { await views[view](id); } catch (error) {
    main.innerHTML = html`<p class="note error">${error.message}</p><button class="btn" data-action="reload">Try again</button>`;
  }
}

document.getElementById('quickSearch').addEventListener('submit', (event) => {
  event.preventDefault();
  actions.clear(false);
  filters.q = document.getElementById('quick').value.trim();
  if (location.hash === '#cases') route(); else location.hash = 'cases';
});

document.addEventListener('click', (event) => {
  document.querySelectorAll('.menu[open]').forEach((m) => { if (!m.contains(event.target) || event.target.closest('.menu button')) m.open = false; });
  const filter = event.target.closest('[data-filter]');
  if (filter) {
    Object.keys(filters).forEach((k) => { filters[k] = typeof filters[k] === 'boolean' ? false : k === 'offset' ? 0 : ''; });
    new URLSearchParams(filter.dataset.filter).forEach((v, k) => { filters[k] = typeof filters[k] === 'boolean' ? true : v; });
    return;
  }
  const button = event.target.closest('[data-action]');
  if (button) { actions[button.dataset.action](button); return; }
  const row = event.target.closest('tr[data-case]');
  if (row && !event.target.closest('a') && !String(getSelection())) location.hash = `case/${row.dataset.case}`;
});

main.addEventListener('submit', async (event) => {
  event.preventDefault();
  const form = event.target, data = new FormData(form);
  if (form.id === 'filters') {
    Object.keys(filters).forEach((k) => { filters[k] = typeof filters[k] === 'boolean' ? data.has(k) : k === 'offset' ? 0 : (data.get(k) || '').trim(); });
    attempt(loadCases);
  } else if (form.id === 'noteForm') {
    again(() => api(`/api/cases/${current.id}/notes`, { method: 'POST', body: { note_text: data.get('note'), is_internal: !data.has('public') } }), 'Note added.');
  } else if (form.id === 'emailForm') {
    attempt(() => api('/api/auth/me/email', { method: 'PUT', body: { email: data.get('email') } }), 'Email saved.');
  } else if (form.id === 'passwordForm') {
    if (await attempt(() => api('/api/auth/change-password', { method: 'POST', body: Object.fromEntries(data) }), 'Password changed.')) form.reset();
  }
});

document.getElementById('who').textContent = me.name || '';
document.getElementById('signOut').addEventListener('click', signOut);
window.addEventListener('hashchange', () => { route(); window.scrollTo(0, 0); main.focus({ preventScroll: true }); });
setInterval(() => { if ((location.hash.slice(1) || 'overview') === 'overview' && !document.hidden && !dialog.open) route(); }, 60000);
route();
