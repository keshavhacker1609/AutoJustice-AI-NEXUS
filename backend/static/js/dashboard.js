/* Officer workspace: overview, cases, identity checks, repeated suspects, officers, audit log, settings, account. */
import { stageLine } from '/static/js/stages.js';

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
const filters = { q: '', risk_level: '', status: '', category: '', view: '', mine: false, overdue: false, unread: false, needs_review: false, edited_evidence: false, offset: 0 };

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
const lower = (s) => (s || '').replace(/^./, (c) => c.toLowerCase());

/** Time left to respond, or how late. Empty once an officer has acted. */
function deadline(r) {
  const answered = r.responded ?? Boolean(r.responded_at);
  if (!r.due_at || answered || ['CLOSED', 'ARCHIVED'].includes(r.status)) return '';
  const hours = (new Date(r.due_at) - Date.now()) / 3600000, size = Math.abs(hours);
  const text = size < 1 ? 'under 1 hour' : size < 48 ? `${Math.round(size)} hour${Math.round(size) === 1 ? '' : 's'}` : `${Math.round(size / 24)} days`;
  return hours < 0 ? html`<span class="late">Overdue by ${text}</span>` : `Within ${text}`;
}

const list = (items, empty) => items && items.length ? html`<ul class="plain">${items.map((i) => html`<li>${i.charAt(0).toUpperCase() + i.slice(1)}</li>`)}</ul>` : html`<p class="muted small">${empty}</p>`;

function caseTable(rows, empty) {
  if (!rows.length) return html`<div class="table-wrap"><p class="empty">${empty}</p></div>`;
  return html`<div class="table-wrap"><table>
    <thead><tr><th>Case</th><th>Priority</th><th>Category</th><th>Complainant</th><th>Status</th><th>Respond</th><th>Officer</th><th>Received</th></tr></thead>
    <tbody>${rows.map((r) => html`<tr data-case="${r.id}" class="${r.risk_level || ''}">
      <td class="nowrap"><a href="#case/${r.id}">${r.case_number}</a>${r.is_priority ? html`<div class="sub">Pinned</div>` : ''}</td>
      <td>${priorityTag(r.risk_level)}</td>
      <td>${r.crime_category || 'Processing'}<div class="sub">${r.crime_subcategory !== r.crime_category ? r.crime_subcategory : ''}</div></td>
      <td>${r.complainant_name}${r.registered ? '' : html`<div class="sub late">Identity not confirmed</div>`}</td>
      <td>${statusLabel(r.status)}<div class="sub">${r.unread_messages ? html`<strong>${r.unread_messages} unread message${r.unread_messages === 1 ? '' : 's'}</strong>` : r.fake_recommendation === 'GENUINE' ? '' : DETAIL[r.fake_recommendation]}</div></td>
      <td class="nowrap">${deadline(r)}</td>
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
  countIdentity(s.identity_checks);
  if (me.role === 'admin') api('/api/admin/settings').then(({ fields }) => {
    const missing = fields.filter((f) => ['station_address', 'station_phone', 'station_state', 'grievance_contact'].includes(f.key) && !f.value);
    if (missing.length) main.querySelector('.stats')?.insertAdjacentHTML('beforebegin', html`<p class="note warn">Citizens cannot see these station details yet: ${missing.map((f) => lower(f.label.split(':')[0])).join(', ')}. <a href="#settings">Add them</a></p>`);
  }).catch(() => {});
  const top = Math.max(1, ...s.top_crime_categories.map((c) => c.count));
  main.innerHTML = html`
    <div class="work-head"><div><h1>Overview</h1><p class="muted">Open cases, updated ${new Date().toLocaleTimeString('en-IN', { timeStyle: 'short' })}</p></div></div>
    <div class="stats">
      <a class="${s.overdue ? 'HIGH' : ''}" href="#cases" data-filter="overdue=1"><strong>${s.overdue}</strong>Response overdue</a>
      <a href="#cases" data-filter="risk_level=HIGH"><strong>${s.risk_distribution.high}</strong>High priority, open</a>
      <a href="#identity"><strong>${s.identity_checks}</strong>Identity documents to check</a>
      <a href="#cases" data-filter="unread=1"><strong>${s.unread_messages}</strong>Unread messages</a>
      <a href="#cases" data-filter="status=UNDER_INVESTIGATION"><strong>${s.under_investigation}</strong>Under investigation</a>
    </div>
    <p class="summary-line"><a href="#cases" data-filter="">${s.total_reports} registered or urgent</a><a href="#cases" data-filter="view=awaiting">${s.awaiting_identity} waiting for identity</a><a href="#cases" data-filter="needs_review=1">${s.fake_flagged} need more detail</a></p>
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
      <label>Show<select name="view">${[['', 'Registered and urgent'], ['awaiting', 'Waiting for identity'], ['all', 'Everything']].map(([v, t]) => html`<option value="${v}" ${raw(filters.view === v ? 'selected' : '')}>${t}</option>`)}</select></label>
      ${select('risk_level', 'Priority', [['HIGH', 'High'], ['MEDIUM', 'Medium'], ['LOW', 'Low']])}
      ${select('status', 'Status', [['COMPLAINT_REGISTERED', 'Awaiting review'], ['TRIAGED', 'Held for a check'], ['UNDER_INVESTIGATION', 'Under investigation'], ['CLOSED', 'Closed'], ['ARCHIVED', 'Transferred']])}
      ${select('category', 'Category', CATEGORIES.map((c) => [c, c]))}
      ${check('mine', 'Assigned to me')}${check('overdue', 'Overdue')}${check('unread', 'Unread messages')}${check('needs_review', 'Needs review')}${check('edited_evidence', 'Evidence may be edited')}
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
  const [r, notes, why, mail, linked] = await Promise.all([api(`/api/reports/${id}`), api(`/api/cases/${id}/notes`), api(`/api/dashboard/explain/${id}`), api(`/api/cases/${id}/messages`), api(`/api/cases/${id}/linked`)]);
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
      <span class="muted small">Received ${when(r.created_at)}</span> <span class="small">${r.due_at && deadline(r) ? html`Respond: ${typeof deadline(r) === 'string' ? lower(deadline(r)) : deadline(r)}` : ''}</span></p></div>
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
    <div id="stages"></div>
    ${r.registered_at ? '' : html`<p class="note warn">Not registered: the complainant's identity is not confirmed. ${r.risk_level === 'HIGH' ? 'This case is urgent, so work on it can begin.' : ''}
      ${canEdit ? html`<button class="btn link" data-action="confirm-person">Confirm identity in person</button>` : ''}</p>`}
    ${r.status === 'PROCESSING' ? html`<p class="note">This complaint is still being processed. <button class="btn link" data-action="reload">Refresh</button></p>` : ''}
    ${r.closure_reason ? html`<p class="note">Closed: ${r.closure_reason}</p>` : ''}
    ${r.is_forwarded ? html`<p class="note">Transferred to ${r.forwarded_to_station}.</p>` : ''}
    <div class="case-grid"><div>
      <section class="panel"><h2>Complaint</h2>${facts([['Complainant chose', REPORTED[r.reported_type]], ['Date of incident', r.incident_date], ['Place or platform', r.incident_location]])}
        <p class="statement" style="margin-top:12px">${markLeads(r.incident_description, e)}</p></section>
      <section class="panel"><h2>Leads</h2>${leads.length ? facts(leads) : html`<p class="muted">No phone numbers, accounts, links or amounts were found in the complaint.</p>`}</section>
      ${linked.length ? html`<section class="panel"><h2>Other cases with the same suspect details</h2><ul class="entries">${linked.map((c) => html`<li><a href="#case/${c.id}"><span><strong>${c.case_number}</strong><span class="opening">${c.shared.join(', ')}</span></span><span class="state">${c.category}<span class="small muted">${statusLabel(c.status)}</span></span></a></li>`)}</ul></section>` : ''}
      <section class="panel"><h2>Evidence</h2>${r.evidence_files.length ? r.evidence_files.map(evidenceItem) : html`<p class="muted">No files were submitted.</p>`}
        ${r.evidence_files.length ? html`<p style="margin:12px 0 0"><button class="btn" data-action="integrity">Check files against recorded hashes</button></p><div id="integrity"></div>` : ''}</section>
      <section class="panel"><h2>Messages with the complainant</h2>
        ${mail.messages.length ? html`<ol class="messages">${mail.messages.map((m) => html`<li class="${m.from_citizen ? '' : 'mine'}"><p>${m.body}</p><span class="small muted">${m.from_citizen ? r.complainant_name : m.officer || 'Officer'}, ${when(m.created_at)}${!m.from_citizen && m.read_at ? '. Read' : ''}</span></li>`)}</ol>` : html`<p class="muted">No messages yet.</p>`}
        ${canEdit && mail.can_send ? html`<form id="messageForm"><label for="message">Write to the complainant</label><textarea id="message" name="body" style="min-height:80px" maxlength="3000" required></textarea>
          <p class="hint">They get an email saying a message is waiting, without its contents.</p><button class="btn">Send message</button></form>` : ''}
        ${mail.can_send ? '' : html`<p class="muted small">This person has no account yet. Use their phone number or email.</p>`}</section>
      <section class="panel"><h2>Notes</h2>
        ${notes.length ? notes.map((n) => html`<div class="remark"><p>${n.note_text}</p><div class="muted small">${n.officer_name || 'Officer'}, ${when(n.created_at)}${n.is_internal ? '' : '. Visible to complainant'}</div></div>`) : html`<p class="muted">No notes yet.</p>`}
        ${canEdit ? html`<form id="noteForm" style="margin-top:14px"><label for="note">Add a note</label><textarea id="note" name="note" style="min-height:80px" maxlength="5000" required></textarea>
          <label style="font-weight:400;margin:8px 0"><input type="checkbox" name="public">Show this note to the complainant on the tracking page</label><button class="btn">Add note</button></form>` : ''}</section>
    </div><aside>
      <section class="panel"><h3>Complainant</h3>${facts([['Name', r.complainant_name], ['Phone', r.complainant_phone || 'Not given'], ['Email', r.complainant_email], ['Address', r.complainant_address || 'Not given'],
        ['Identity', identityText(r)], ['Contact', r.complainant ? [r.complainant.email_verified && 'Email confirmed', r.complainant.phone_verified && 'Mobile confirmed'].filter(Boolean).join(', ') : ''],
        ['Other complaints', r.complainant?.other_complaints || ''], ['Officer', r.assigned_officer || 'Unassigned']])}</section>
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
  document.getElementById('stages').append(stageLine({ status: r.status, registered: Boolean(r.registered_at), station: r.forwarded_to_station }));
}

function identityText(r) {
  if (r.digilocker_verified) return `DigiLocker: ${r.digilocker_name}`;
  const p = r.complainant;
  if (p?.identity === 'VERIFIED') return p.last4 ? `${p.document} ending ${p.last4}, confirmed by ${p.confirmed_by}` : `Confirmed by ${p.confirmed_by}`;
  return p?.identity === 'PENDING' ? 'Document waiting to be checked' : r.registered_at ? 'Confirmed in person' : 'Not confirmed';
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
    <div class="field"><label for="pw">Temporary password</label><p class="hint">At least 10 characters. The officer must replace it at the first sign-in.</p><input id="pw" name="password" type="password" required minlength="10" maxlength="72" autocomplete="new-password"></div>` },
    (body) => api('/api/auth/officers', { method: 'POST', body })),
  'confirm-person': () => ask({ title: 'Confirm identity in person', text: 'Use this when you have met the complainant and seen an original document. The complaint is then registered.', submit: 'Confirm and register', body: reasonField('Document you saw', 'For example: driving licence, original seen at the station') },
    ({ reason }) => api(`/api/admin/cases/${current.id}/confirm-in-person`, { method: 'POST', body: { approve: true, note: reason } })),
  'open-document': async (el) => {
    const card = el.closest('[data-person]'), blob = await attempt(() => api(`/api/admin/identity/${card.dataset.person}/document`, { as: 'blob' }));
    if (!blob) return;
    const url = URL.createObjectURL(blob), holder = card.querySelector('.document');
    holder.replaceChildren(el.dataset.pdf ? Object.assign(document.createElement('iframe'), { src: url, title: 'Identity document' }) : Object.assign(document.createElement('img'), { src: url, alt: 'Identity document' }));
    card.querySelectorAll('[data-decide]').forEach((b) => { b.disabled = false; });
  },
  'confirm-identity': (el) => {
    const { id, name, reused } = el.dataset;
    ask({ title: `Confirm ${name}`, text: 'The complaint is registered and the document image is deleted.', submit: 'Confirm identity', body: reused ? reasonField('This document is also used on another account. Why is that acceptable?') : '' },
      ({ reason = '' }) => decide(id, true, reason));
  },
  'refuse-identity': (el) => ask({ title: `Refuse the document from ${el.dataset.name}`, submit: 'Refuse', danger: true, body: reasonField('What is wrong?', 'The person will see this and can send the document again.') }, ({ reason }) => decide(el.dataset.id, false, reason)),
  'reset-officer': (el) => ask({ title: `Reset sign-in for ${el.dataset.name}`, text: 'For a lost phone or a forgotten password. They are signed out everywhere, and two-step sign-in is turned off until they set it up again.', submit: 'Reset', danger: true },
    async () => { const { temporary_password: password } = await api(`/api/auth/officers/${el.dataset.id}/reset`, { method: 'POST' }); setTimeout(() => reveal('Temporary password', `Give this to ${el.dataset.name} in person. It is shown once.`, [password])); }),
  'restore-officer': (el) => again(() => api(`/api/auth/officers/${el.dataset.id}/reactivate`, { method: 'PUT' }), 'Account active again.'),
  'verify-audit': async () => {
    const r = await attempt(() => api('/api/admin/audit/verify', { method: 'POST' }));
    if (!r) return;
    const box = document.getElementById('auditResult');
    box.className = `note ${r.intact ? r.keyed ? 'ok' : 'warn' : 'error'}`;
    box.textContent = r.intact ? `${r.checked.toLocaleString('en-IN')} entries checked. None was changed or removed.${r.other_key ? ` ${r.other_key} older entries were sealed with an earlier key; only their order was checked.` : ''}${r.keyed ? '' : ' Set DATA_KEY so that the seal cannot be recalculated by someone with database access.'}`
      : `${r.problem} The ${r.checked} entries before it are unchanged.`;
    box.hidden = false;
  },
  'two-step': () => ask({ title: 'Turn on two-step sign-in', submit: 'Continue', body: passwordField() }, async ({ password }) => { const setup = await api('/api/auth/two-step/start', { method: 'POST', body: { password } }); setTimeout(() => scanCode(setup)); }),
  'two-step-off': () => ask({ title: 'Turn off two-step sign-in', submit: 'Turn off', danger: true, body: passwordField() }, ({ password }) => api('/api/auth/two-step/off', { method: 'POST', body: { password } })),
  'sign-out-all': async () => { const r = await attempt(() => api('/api/auth/sign-out-everywhere', { method: 'POST' }), 'Every other session has been signed out.'); if (r) keepSession(r); },
  'remove-officer': (el) => ask({ title: `Deactivate ${el.dataset.name}`, text: 'They will no longer be able to sign in. Their past work is kept.', submit: 'Deactivate', danger: true },
    () => api(`/api/auth/officers/${el.dataset.id}/deactivate`, { method: 'PUT' })),
};

const passwordField = () => html`<div class="field"><label for="confirmPassword">Your password</label><input id="confirmPassword" name="password" type="password" autocomplete="current-password" required></div>`;
const decide = (id, approve, note) => api(`/api/admin/identity/${id}/decision`, { method: 'POST', body: { approve, note } });
const keepSession = (result) => sessionStorage.setItem('aj_token', result.access_token);

/** Something shown once, such as recovery codes. */
function reveal(title, text, values) {
  dialog.innerHTML = html`<h2>${title}</h2><p class="muted">${text}</p><ul class="codes">${values.map((v) => html`<li class="mono">${v}</li>`)}</ul><div class="actions"><button class="btn" data-copy>Copy</button><button class="btn primary" data-close>I have saved this</button></div>`;
  dialog.querySelector('[data-copy]').onclick = () => navigator.clipboard.writeText(values.join('\n')).then(() => toast('Copied.'), () => toast('Copying is blocked here. Select the text instead.', true));
  dialog.querySelector('[data-close]').onclick = () => { dialog.close(); route(); };
  dialog.showModal();
}

function scanCode(setup) {
  ask({ title: 'Scan this with your authenticator app', submit: 'Turn on', body: html`<div class="qr">${raw(setup.qr)}</div><p class="small muted">Cannot scan? Enter this key in the app: <span class="mono">${setup.secret}</span></p>
    <div class="field"><label for="firstCode">Code shown in the app</label><input class="code" id="firstCode" name="code" inputmode="numeric" autocomplete="one-time-code" maxlength="6" required></div>` },
    async ({ code }) => { const { recovery_codes: codes } = await api('/api/auth/two-step/confirm', { method: 'POST', body: { code } }); setTimeout(() => reveal('Recovery codes', 'Each code works once if you lose your phone. Print them or keep them somewhere safe.', codes)); });
}

/* Identity checks */
function countIdentity(n) {
  const badge = document.getElementById('identityCount');
  badge.textContent = n;
  badge.hidden = !n;
}

async function identityChecks() {
  const people = await api('/api/admin/identity');
  countIdentity(people.length);
  const line = (ok, yes, no) => html`<li class="${ok ? 'yes' : 'no'}">${ok ? yes : no}</li>`;
  main.innerHTML = html`<div class="work-head"><div><h1>Identity checks</h1><p class="muted">Compare each document with the details typed. A complaint is registered when you confirm the person, and the image is then deleted.</p></div></div>
    ${people.length ? people.map((p) => html`<article class="panel person" data-person="${p.id}">
      <div class="document">${canEdit ? html`<button class="btn" data-action="open-document" ${raw(p.is_pdf ? 'data-pdf="1"' : '')}>Open document</button><span class="small muted">Opening it is recorded</span>` : html`<span class="small muted">Your account cannot open documents</span>`}</div>
      <div><h2>${p.name}</h2>${facts([['Document', `${p.document}, ending ${p.last4}`], ['Email', p.email], ['Mobile', p.phone || 'Not confirmed'], ['Sent', when(p.submitted_at)]])}
        <ul class="checks">${line(p.checks.number_on_document, 'The number typed appears on the document', 'The number could not be read on the document. Compare it yourself')}
          ${line(p.checks.name_on_document, 'The name typed appears on the document', 'The name could not be read on the document. Compare it yourself')}
          ${line(!p.checks.used_by_others, 'Not used on any other account', 'The same document is used on another account')}</ul>
        ${p.complaints.length ? html`<p class="small">Waiting: ${p.complaints.map((c) => html`<a href="#case/${c.id}">${c.case_number}</a> ${c.risk_level === 'HIGH' ? priorityTag('HIGH') : ''} `)}</p>` : ''}
        ${canEdit ? html`<div class="actions"><button class="btn primary" data-decide disabled data-action="confirm-identity" data-id="${p.id}" data-name="${p.name}" ${raw(p.checks.used_by_others ? 'data-reused="1"' : '')}>Confirm identity</button>
          <button class="btn" data-decide disabled data-action="refuse-identity" data-id="${p.id}" data-name="${p.name}">Refuse</button></div>` : ''}</div></article>`)
      : html`<div class="table-wrap"><p class="empty">No documents are waiting.</p></div>`}`;
}

/* Repeated suspects */
const LEAD_KIND = { phone: 'Phone number', upi: 'UPI ID', link: 'Link or username', email: 'Email', transaction: 'Transaction' };
async function suspects() {
  const rows = await api('/api/admin/repeated-leads');
  main.innerHTML = html`<div class="work-head"><div><h1>Repeated suspects</h1><p class="muted">Phone numbers, UPI IDs, links and accounts named in more than one complaint.</p></div></div>
    ${rows.length ? html`<div class="table-wrap"><table><thead><tr><th>Detail</th><th>Type</th><th class="num">Cases</th><th class="num">Reported loss</th><th>Latest</th><th>Cases</th></tr></thead><tbody>${rows.map((r) => html`<tr>
      <td><strong>${r.value}</strong></td><td>${LEAD_KIND[r.kind] || r.kind}</td><td class="num">${r.cases}</td><td class="num">${r.reported_loss ? `Rs ${r.reported_loss.toLocaleString('en-IN')}` : ''}</td><td class="nowrap">${when(r.latest)}</td>
      <td>${r.examples.map((c) => html`<a class="nowrap" href="#case/${c.id}">${c.case_number}</a> `)}</td></tr>`)}</tbody></table></div>` : html`<div class="table-wrap"><p class="empty">No detail appears in more than one complaint yet.</p></div>`}`;
}

/* Settings */
async function settingsPage() {
  const { fields, states, documents } = await api('/api/admin/settings');
  const control = (f) => {
    const id = `set-${f.key}`;
    if (f.kind === 'provisions') return html`${Object.entries(f.value).map(([category, lines]) => html`<div class="field"><label for="p-${category}">${category}</label><textarea id="p-${category}" data-category="${category}" style="min-height:96px">${lines.join('\n')}</textarea></div>`)}`;
    if (f.kind === 'documents') return html`<fieldset class="field"><legend>${f.label}</legend>${documents.map((d) => html`<label class="check"><input type="checkbox" data-document value="${d.value}" ${raw(f.value.includes(d.value) ? 'checked' : '')}>${d.label}</label>`)}</fieldset>`;
    if (f.kind === 'switch') return html`<label class="check"><input type="checkbox" data-key="${f.key}" ${raw(f.value ? 'checked' : '')}>${f.label}</label>`;
    if (f.kind === 'state') return html`<div class="field"><label for="${id}">${f.label}</label><select id="${id}" data-key="${f.key}">${['', ...states].map((s) => html`<option value="${s}" ${raw(s === f.value ? 'selected' : '')}>${s || 'Not set'}</option>`)}</select></div>`;
    return html`<div class="field"><label for="${id}">${f.label}</label><input id="${id}" data-key="${f.key}" ${raw(f.kind === 'number' ? 'type="number" min="1"' : '')} value="${f.value}"></div>`;
  };
  const groups = [...new Set(fields.map((f) => f.group))];
  main.innerHTML = html`<div class="work-head"><div><h1>Settings</h1><p class="muted">Changes take effect at once and are recorded in the audit log.</p></div></div>
    <form id="settingsForm" class="settings">${groups.map((g) => html`<section class="panel"><h2>${g}</h2>${g === 'Legal provisions' ? html`<p class="hint">One per line. These are suggestions to officers, so check them with your legal adviser.</p>` : ''}<div class="${g === 'Legal provisions' ? '' : 'setting-grid'}">${fields.filter((f) => f.group === g).map(control)}</div></section>`)}
    <div class="save-bar"><button class="btn primary">Save changes</button></div></form>`;
}

async function saveSettings(form) {
  const changes = {};
  form.querySelectorAll('[data-key]').forEach((i) => { changes[i.dataset.key] = i.type === 'checkbox' ? i.checked : i.type === 'number' ? Number(i.value) : i.value; });
  changes.identity_documents = [...form.querySelectorAll('[data-document]:checked')].map((i) => i.value);
  changes.provisions = Object.fromEntries([...form.querySelectorAll('[data-category]')].map((i) => [i.dataset.category, i.value.split('\n')]));
  const result = await attempt(() => api('/api/admin/settings', { method: 'PUT', body: changes }));
  if (result) toast(result.changed.length ? 'Settings saved.' : 'Nothing was changed.');
}

/* Officers, audit log, account */
async function officers() {
  const rows = await api('/api/auth/officers'), admin = me.role === 'admin';
  main.innerHTML = html`<div class="work-head"><h1>Officers</h1>${admin ? html`<button class="btn primary" data-action="add-officer">Add officer</button>` : ''}</div>
    <div class="table-wrap"><table><thead><tr><th>Name</th><th>Username</th><th>Badge</th><th>Access</th><th>Two-step</th><th>Last signed in</th>${admin ? html`<th></th>` : ''}</tr></thead><tbody>${rows.map((o) => html`<tr>
      <td>${[o.rank, o.full_name].filter(Boolean).join(' ')}</td><td>${o.username}</td><td>${o.badge_number || ''}</td><td>${o.is_active ? ROLES[o.role] || o.role : 'Deactivated'}</td><td>${o.totp_enabled ? 'On' : html`<span class="muted">Off</span>`}</td><td>${o.last_login ? when(o.last_login) : 'Never'}</td>
      ${admin ? html`<td>${o.id === me.id ? '' : o.is_active ? html`<div class="row-actions"><button class="btn link" data-action="reset-officer" data-id="${o.id}" data-name="${o.full_name}">Reset sign-in</button><button class="btn link" data-action="remove-officer" data-id="${o.id}" data-name="${o.full_name}">Deactivate</button></div>`
        : html`<button class="btn link" data-action="restore-officer" data-id="${o.id}">Reactivate</button>`}</td>` : ''}</tr>`)}</tbody></table></div>`;
}

async function audit() {
  const rows = await api('/api/dashboard/audit-log?limit=200');
  const words = (a) => a.replace(/_/g, ' ').toLowerCase().replace(/^./, (c) => c.toUpperCase());
  const details = (d) => d ? Object.entries(d).filter(([k, v]) => v !== null && !k.endsWith('_id')).map(([k, v]) => `${k.replace(/_/g, ' ')}: ${typeof v === 'object' ? JSON.stringify(v) : v}`).join(', ') : '';
  main.innerHTML = html`<div class="work-head"><div><h1>Audit log</h1><p class="muted">Latest 200 entries. Each entry is sealed with the one before it, so a later change can be found.</p></div>${me.role === 'admin' ? html`<button class="btn" data-action="verify-audit">Check for tampering</button>` : ''}</div><p id="auditResult" role="status" hidden></p>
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
      ${health.secret_key_temporary ? html`<p class="note warn">SECRET_KEY is not set, so everyone is signed out at each restart.</p>` : ''}
      ${facts([['Email', mail],['Text messages', health.sms_enabled ? 'On; a confirmed mobile number is needed to register a complaint' : 'Off; mobile numbers are not confirmed'], ['Stored files', health.files_encrypted ? 'Encrypted' : 'Not encrypted; set DATA_KEY'], ['Text recognition', health.text_recognition ? 'Working' : 'Not available; text in images is not read'], ['External service', health.assistant_enabled ? 'On; uncertain complaints and evidence images are sent to Google Gemini' : 'Off; complaints are not sent outside this server']])}
      ${me.role === 'admin' ? html`<p style="margin:16px 0 0"><button class="btn" data-action="test-email">Send test email to me</button></p>` : ''}</section>
    <section class="panel" style="max-width:460px"><h2>Two-step sign-in</h2><p class="muted">${profile.totp_enabled ? 'On. You need your phone as well as your password.' : 'Off. A code from an app on your phone protects this account if your password is stolen.'}</p>
      <div class="actions" style="margin-top:0">${profile.totp_enabled ? profile.two_step_required ? '' : html`<button class="btn" data-action="two-step-off">Turn off</button>` : html`<button class="btn primary" data-action="two-step">Turn on</button>`}<button class="btn" data-action="sign-out-all">Sign out other sessions</button></div></section>
    <section class="panel" style="max-width:460px"><h2>Change password</h2><form id="passwordForm">
      <div class="field"><label for="old">Current password</label><input id="old" name="current_password" type="password" autocomplete="current-password" required></div>
      <div class="field"><label for="new">New password</label><p class="hint">At least 10 characters.</p><input id="new" name="new_password" type="password" autocomplete="new-password" minlength="10" maxlength="72" required></div>
      <button class="btn primary">Change password</button></form></section>
    <section class="panel" style="max-width:460px"><h2>Email address</h2><form id="emailForm"><div class="field"><label for="myEmail">Your email</label><input id="myEmail" name="email" type="email" value="${profile.email || ''}" required></div><button class="btn">Save</button></form></section>`;
}

/* Routing and events */
const views = { overview, cases, identity: identityChecks, suspects, officers, audit, settings: settingsPage, account, case: caseFile };

/** A new account must be secured before any case can be opened. */
let secured = false;
async function mustSecure() {
  if (secured) return false;
  const profile = await api('/api/auth/me');
  document.querySelector('.workspace').classList.toggle('locked', Boolean(profile.must_change_password || (profile.two_step_required && !profile.totp_enabled)));
  if (profile.must_change_password) {
    main.innerHTML = html`<section class="panel secure"><h1>Choose your own password</h1><p class="muted">The password you were given works only once. Choose a new one to continue.</p><form id="passwordForm" data-first="1">
      <div class="field"><label for="old">Password you were given</label><input id="old" name="current_password" type="password" autocomplete="current-password" required></div>
      <div class="field"><label for="new">New password</label><p class="hint">At least 10 characters.</p><input id="new" name="new_password" type="password" autocomplete="new-password" minlength="10" maxlength="72" required></div>
      <button class="btn primary">Save and continue</button></form></section>`;
    return true;
  }
  if (profile.two_step_required && !profile.totp_enabled) {
    main.innerHTML = html`<section class="panel secure"><h1>Turn on two-step sign-in</h1><p class="muted">Your station requires a code from your phone as well as your password. Any authenticator app works.</p><button class="btn primary" data-action="two-step">Set it up</button></section>`;
    return true;
  }
  secured = true;
  return false;
}

async function route() {
  const [name, id] = (location.hash.slice(1) || 'overview').split('/');
  const view = views[name] ? name : 'overview';
  document.querySelectorAll('.side a').forEach((a) => {
    const active = a.hash === `#${view === 'case' ? 'cases' : view}`;
    if (active) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current');
  });
  try { if (await mustSecure()) return; await views[view](id); } catch (error) {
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
  if (button?.disabled) return;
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
  } else if (form.id === 'messageForm') {
    again(() => api(`/api/cases/${current.id}/messages`, { method: 'POST', body: { body: data.get('body') } }), 'Message sent.');
  } else if (form.id === 'settingsForm') {
    saveSettings(form);
  } else if (form.id === 'emailForm') {
    attempt(() => api('/api/auth/me/email', { method: 'PUT', body: { email: data.get('email') } }), 'Email saved.');
  } else if (form.id === 'passwordForm') {
    const result = await attempt(() => api('/api/auth/change-password', { method: 'POST', body: Object.fromEntries(data) }), 'Password changed. Other sessions were signed out.');
    if (result) { keepSession(result); form.reset(); if (form.dataset.first) route(); }
  }
});

document.getElementById('who').textContent = me.name || '';
document.getElementById('navSettings').hidden = me.role !== 'admin';
document.getElementById('signOut').addEventListener('click', signOut);
window.addEventListener('hashchange', () => { route(); window.scrollTo(0, 0); main.focus({ preventScroll: true }); });
setInterval(() => { if ((location.hash.slice(1) || 'overview') === 'overview' && !document.hidden && !dialog.open) route(); }, 60000);
route();
