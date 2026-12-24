import { SVG, ago, api, badge, digits, el, host, num, pageLink, signed } from './core.js';
import { composer, quick, ready, recent } from './composer.js';

const spark = (values) => {
  const W = 180, H = 44, top = Math.max(1, ...values), x = (i) => 2 + (i * (W - 4)) / (values.length - 1), y = (v) => H - 3 - (v * (H - 6)) / top;
  return SVG('svg', { viewBox: `0 0 ${W} ${H}`, class: 'spark', role: 'img', 'aria-label': 'روند کلیک روزانه' }, SVG('path', { d: values.map((v, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)} ${y(v).toFixed(1)}`).join(''), fill: 'none', stroke: '#8c8332', 'stroke-width': 2, 'stroke-linejoin': 'round' }));
};
const pct = (now, before) => (before ? el('bdi', { cls: now < before ? 'down' : 'up' }, signed(((now - before) / before) * 100, '٪')) : '');

export async function home({ root, state }) {
  const viewer = state.user.role === 'viewer', now = recent(state.projects), tasks = el('div'), list = el('div', { cls: 'sites' }, el('p', { cls: 'muted wait' }, 'در حال خواندن داده‌ها'));
  const offer = (p) => tasks.replaceChildren(quick(p.slug, ready(state.playbooks, p).slice(0, 4)));
  if (now) offer(now);
  root.replaceChildren(...[!viewer && now && el('section', { cls: 'hello' }, el('h1', {}, 'امروز روی کدام سایت ', el('b', {}, 'کار کنیم؟')), el('p', {}, 'تسک را بنویسید؛ با دادهٔ همان پروژه برای Claude، GPT یا Gemini آماده می‌شود.'),
    composer({ project: now, projects: state.projects, changed: offer, sample: 'مثلاً: صفحه‌های نزدیک صفحهٔ اول را اولویت‌بندی کن' }), tasks),
  el(viewer || !now ? 'h1' : 'h2', { style: 'margin-bottom:.7rem' }, 'همهٔ پروژه‌ها'), list].filter(Boolean));
  const { projects } = await api('GET', '/api/overview');
  const known = Object.fromEntries(state.projects.map((p) => [p.slug, p])), real = projects.filter((p) => !known[p.slug].sample);
  // پروژهٔ هشداردار اول، بعد پرترافیک‌ترین
  const rows = (real.length ? real : projects).sort((a, b) => (b.alerts?.length || 0) - (a.alerts?.length || 0) || (b.totals?.current.clicks || 0) - (a.totals?.current.clicks || 0));
  list.replaceChildren(...rows.map((p) => {
    const project = known[p.slug], t = p.totals;
    return el('section', { cls: 'site' }, el('div', { cls: 'titled' }, badge(project.name), el('div', {}, el('h2', {}, el('a', { href: `#/${p.slug}/${viewer || t ? 'dashboard' : 'start'}` }, project.name)), el('bdi', { cls: 'muted small ltr' }, host(project)),
      p.fetched_at && el('p', { cls: 'muted small' }, `داده: ${ago(p.fetched_at)}`))),
    t ? [el('div', {}, el('span', { cls: 'muted small' }, 'کلیک دوره'), el('strong', { cls: 'big' }, num(t.current.clicks)), pct(t.current.clicks, t.previous.clicks)),
      el('div', {}, el('span', { cls: 'muted small' }, 'هفتهٔ اخیر'), el('strong', { cls: 'big' }, num(p.week?.current)), p.week ? pct(p.week.current, p.week.previous) : ''),
      p.daily.length > 1 ? spark(p.daily) : el('span')] : el('p', { cls: 'muted wide' }, project.gsc ? 'هنوز داده‌ای گرفته نشده است.' : 'سرچ کنسول ندارد؛ مسیر شروع از صفر.'),
    el('div', { cls: 'notes' }, p.alerts?.map((a) => el('p', { cls: 'down' }, a.tab ? el('a', { href: `#/${p.slug}/${a.tab}` }, digits(a.text)) : digits(a.text))), p.auto_error && !viewer && el('p', { cls: 'small muted' }, `به‌روزرسانی خودکار کامل نشد: ${p.auto_error}`),
      p.words && el('p', {}, el('a', { href: `#/${p.slug}/ranks` }, `${num(p.words.first)} از ${num(p.words.words)} کلمهٔ هدف در صفحهٔ اول`), p.words.before !== null && p.words.before !== p.words.first && el('span', { cls: 'muted' }, ` (۲۸ روز قبل ${num(p.words.before)})`)),
      p.top?.length > 0 && el('p', {}, 'اول این‌ها: ', p.top.map((a, i) => [i ? '، ' : '', pageLink(a.url, a.label)])),
      t && el('a', { href: `#/${p.slug}/actions` }, `${num(p.open)} اقدام باز`, p.doing ? `، ${num(p.doing)} در حال انجام` : '')));
  }));
  list.hidden = !rows.length;
  if (state.user.role === 'admin' && !real.length) root.append(el('p', {}, rows.length ? 'این پروژه نمونه است. ' : 'هنوز پروژه‌ای نیست. ', el('a', { href: '#/new' }, 'پروژهٔ واقعی خودتان را بسازید')));
  else if (!rows.length) root.append(el('p', { cls: 'muted' }, 'هنوز پروژه‌ای برای شما باز نشده است؛ از مدیر بخواهید.'));
}
