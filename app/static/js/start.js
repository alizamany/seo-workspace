import { api, busy, digits, el, go, num } from './core.js';
import { composer, features, quick, ready } from './composer.js';
import { enter } from './flow.js';

export async function start({ root, project, state, reload }) {
  const { mode, steps, plan } = await api('GET', `/api/projects/${project.slug}/workflow`);
  const next = steps.find((s) => !s.done && !s.passed), at = steps.indexOf(next), left = steps.filter((s) => !s.done && !s.passed).length;
  // پروژهٔ از صفر یک کار مشخص دارد: ادامه از همان مرحله‌ای که مانده است
  const resume = mode === 'new' && next && el('section', { cls: 'panel spot' }, el('div', {}, el('p', { cls: 'muted small' }, `مرحلهٔ ${num(at + 1)} از ${num(steps.length)}`), el('h2', {}, next.title), el('p', {}, next.how), next.started && el('p', { cls: 'muted small' }, digits(next.state))),
    el('button', { cls: 'btn main', onclick: () => enter(project.slug, next) }, next.started || at ? 'ادامهٔ کار' : 'شروع'));
  const books = ready(state.playbooks, project);
  const hello = el('section', { cls: 'hello' }, el('h1', {}, 'برای ', el('b', {}, project.name), ' چه کار کنیم؟'),
    el('p', {}, 'تسک را بنویسید؛ با دادهٔ همین پروژه برای مدل آماده می‌شود.'),
    composer({ project, sample: 'مثلاً: برای سه دستهٔ اصلی Title و Meta تازه پیشنهاد بده' }), quick(project.slug, books.slice(0, 4)));
  // پروژه‌هایی که پیش از دو مسیر ساخته شده‌اند، تا مسیرشان معلوم نشود مرحله و پرسش درستی ندارند
  const path = !mode && state.user.role === 'admin' && el('section', { cls: 'panel' }, el('h2', {}, 'این پروژه در چه وضعیتی است؟'), el('p', { cls: 'muted small' }, 'مرحله‌ها، پرسش‌ها و تسک‌های پیشنهادی با همین جواب عوض می‌شوند و بعداً در «زمینه و قوانین» قابل تغییر است.'),
    el('div', { cls: 'row', style: 'margin-top:.8rem' }, [['optimize', 'سایت فعال است؛ بهینه‌سازی'], ['new', 'از صفر شروع می‌شود']].map(([key, title], i) => el('button', { cls: `btn${i ? '' : ' main'}`, onclick: busy(async () => { await api('PUT', `/api/projects/${project.slug}`, { mode: key }); await reload(); dispatchEvent(new Event('hashchange')); }) }, title))));
  const list = el('ol', { cls: 'steps' }, steps.map((s) => el('li', { cls: s.done ? 'done' : s === next ? 'next' : null },
    el('div', {}, el('strong', {}, s.title), el('p', { cls: 'muted small' }, s.how)),
    el('span', { cls: 'small' }, digits(s.done ? `انجام شد: ${s.state}` : s.passed ? `رد شده: ${s.state}` : s.state)),
    el('button', { cls: `btn${s === next && !resume ? ' main' : ''}`, 'aria-label': `رفتن به ${s.title}`, onclick: () => enter(project.slug, s) }, s.done ? 'مرور' : s.passed ? 'تکمیل' : s === next ? 'ادامه' : 'رفتن'))));
  root.replaceChildren(...[resume, path, hello, !resume && features(project.slug, books.slice(4, 8)),
    el('header', { cls: 'row spread', style: 'margin-bottom:.7rem' }, el('h2', {}, 'مرحله‌های پروژه'), el('span', { cls: 'muted small' }, left ? `${num(steps.length - left)} از ${num(steps.length)} مرحله انجام شده` : 'همهٔ مرحله‌ها انجام شده است')), list,
    plan === 'content-plan' && el('p', {}, el('button', { cls: 'link', onclick: () => go(project.slug, 'pack', { playbook: plan }) }, 'ساخت برنامهٔ ۹۰روزه از همین داده‌ها'))].filter(Boolean));
}
