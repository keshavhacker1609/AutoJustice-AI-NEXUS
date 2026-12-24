/* The line every complaint follows: received, registered, investigated, closed. */
import { t } from '/static/js/i18n.js';

export function stageLine({ status, registered, station }) {
  const transferred = status === 'ARCHIVED';
  const labels = ['stage_received', registered ? 'stage_registered' : 'stage_waiting', 'stage_investigation', 'stage_closed'].map(t);
  if (transferred) labels.splice(2, 2, `${t('stage_transferred')} ${station}`);
  const reached = transferred ? 2 : status === 'CLOSED' ? 3 : status === 'UNDER_INVESTIGATION' ? 2 : 1;
  const line = document.createElement('ol');
  line.className = 'stages';
  labels.forEach((label, i) => {
    const item = Object.assign(document.createElement('li'), { textContent: label });
    const waiting = i === 1 && !registered;
    if (waiting) item.className = 'waiting'; else if (i <= reached && !(i === 1 && !registered)) item.className = 'done';
    if (i === reached) item.setAttribute('aria-current', 'step');
    line.append(item);
  });
  return line;
}
