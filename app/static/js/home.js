import { SVG, ago, api, digits, el, num, pageLink, signed } from './core.js';

const spark = (values) => {
  const W = 180, H = 44, top = Math.max(1, ...values), x = (i) => 2 + (i * (W - 4)) / (values.length - 1), y = (v) => H - 3 - (v * (H - 6)) / top;
  return SVG('svg', { viewBox: `0 0 ${W} ${H}`, class: 'spark', role: 'img', 'aria-label': 'روند کلیک روزانه' }, SVG('path', { d: values.map((v, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)} ${y(v).toFixed(1)}`).join(''), fill: 'none', stroke: '#5f5b16', 'stroke-width': 2, 'stroke-linejoin': 'round' }));
};
const pct = (now, before) => (before ? el('bdi', { cls: now < before ? 'down' : 'up' }, signed(((now - before) / before) * 100, '٪')) : '');

export async function home({ root, state }) {
  root.replaceChildren(el('h1', { style: 'margin-bottom:1rem' }, 'همهٔ پروژه‌ها'), el('p', { cls: 'muted' }, 'در حال خواندن داده‌ها'));
  const { projects } = await api('GET', '/api/overview');
  const known = Object.fromEntries(state.projects.map((p) => [p.slug, p])), viewer = state.user.role === 'viewer';
  const real = projects.filter((p) => !known[p.slug].sample);
  // پروژهٔ هشداردار اول، بعد پرترافیک‌ترین
  const rows = (real.length ? real : projects).sort((a, b) => (b.alerts?.length || 0) - (a.alerts?.length || 0) || (b.totals?.current.clicks || 0) - (a.totals?.current.clicks || 0));
  root.replaceChildren(el('h1', { style: 'margin-bottom:1rem' }, 'همهٔ پروژه‌ها'), el('div', { cls: 'sites' }, rows.map((p) => {
    const project = known[p.slug], t = p.totals;
    return el('section', { cls: 'panel site' }, el('div', {}, el('h2', {}, el('a', { href: `#/${p.slug}/${viewer || t ? 'dashboard' : 'start'}` }, project.name)), el('bdi', { cls: 'muted small ltr' }, project.site_url.replace(/^(sc-domain:|https?:\/\/)/, '').replace(/\/$/, '')),
      p.fetched_at && el('p', { cls: 'muted small' }, `داده: ${ago(p.fetched_at)}`)),
    t ? [el('div', {}, el('span', { cls: 'muted small' }, 'کلیک دوره'), el('strong', { cls: 'big' }, num(t.current.clicks)), pct(t.current.clicks, t.previous.clicks)),
      el('div', {}, el('span', { cls: 'muted small' }, 'هفتهٔ اخیر'), el('strong', { cls: 'big' }, num(p.week?.current)), p.week ? pct(p.week.current, p.week.previous) : ''),
      p.daily.length > 1 ? spark(p.daily) : el('span')] : el('p', { cls: 'muted wide' }, project.gsc ? 'هنوز داده‌ای گرفته نشده است.' : 'سرچ کنسول ندارد؛ مسیر شروع از صفر.'),
    el('div', { cls: 'notes' }, p.alerts?.map((a) => el('p', { cls: 'down' }, digits(a.text))), p.auto_error && !viewer && el('p', { cls: 'small muted' }, `به‌روزرسانی خودکار کامل نشد: ${p.auto_error}`),
      p.top?.length > 0 && el('p', {}, 'اول این‌ها: ', p.top.map((a, i) => [i ? '، ' : '', pageLink(a.url, a.label)])),
      t && el('a', { href: `#/${p.slug}/actions` }, `${num(p.open)} اقدام باز`, p.doing ? `، ${num(p.doing)} در حال انجام` : '')));
  })), state.user.role === 'admin' && !real.length ? el('p', {}, rows.length ? 'این پروژه نمونه است. ' : 'هنوز پروژه‌ای نیست. ', el('a', { href: '#/new' }, 'پروژهٔ واقعی خودتان را بسازید')) : !rows.length ? el('p', { cls: 'muted' }, 'هنوز پروژه‌ای برای شما باز نشده است؛ از مدیر بخواهید.') : '');
}
