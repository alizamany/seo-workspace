import { api, app, badge, el, go, host, link as address, logo, num, popup } from './core.js';
import { icon } from './icons.js';
import { account, firstSetup, join, signIn, users } from './account.js';
import { actions } from './actions.js';
import { audit } from './audit.js';
import { consent } from './connect.js';
import { dashboard } from './dashboard.js';
import { data } from './data.js';
import { follow } from './follow.js';
import { keywords } from './keywords.js';
import { map } from './map.js';
import { THEN, pack, playbooks } from './pack.js';
import { remember } from './composer.js';
import { guide, leave } from './flow.js';
import { home as overview } from './home.js';
import { docs } from './projects.js';
import { intake, newProject } from './intake.js';
import { links } from './links.js';
import { report } from './report.js';
import { backup } from './backup.js';
import { reportage } from './reportage.js';
import { review } from './review.js';
import { briefs } from './calendar.js';
import { content } from './content.js';
import { site } from './site.js';
import { launch } from './stages.js';
import { structure } from './structure.js';
import { connections } from './connections.js';
import { start } from './start.js';
import { ranks } from './ranks.js';
import { sales } from './sales.js';
import { speed } from './speed.js';

// عضو سوم می‌گوید تب برای کدام پروژه نشان داده شود
const gsc = (p) => p.gsc;
const TABS = { start: ['شروع پروژه', start], intake: ['پرسش‌ها', intake, () => false], dashboard: ['داشبورد', dashboard, gsc], ranks: ['رتبه‌ها', ranks, gsc, 'کلمه‌های هدف در گوگل کجا هستند، چه عوض شده و کار بعدی هرکدام چیست.'], sales: ['فروش و لید', sales, (p) => !p.no_domain, 'هر صفحه از بازدید گوگل چند سفارش، تماس یا فرم آورده و نسبت به قبل چه شده است.'], actions: ['اقدام‌ها', actions, gsc], review: ['بررسی صفحه‌ها', review, gsc], audit: ['ممیزی فنی', audit, null, 'مشکل‌های فنی که جلوی دیده شدن صفحه‌های باارزش را می‌گیرند، به ترتیب اهمیت و با راه‌حل هرکدام.'], speed: ['سرعت', speed, (p) => !p.no_domain, 'صفحه‌های سایت برای کاربران واقعی چقدر سریع باز می‌شوند و این سرعت در طول زمان چه تغییری کرده است.'], links: ['لینک داخلی', links, gsc], report: ['گزارش کارفرما', report, gsc], keywords: ['کلمات کلیدی', keywords], map: ['کیورد مپ', map], structure: ['ساختار سایت', structure, (p) => p.mode === 'new'], site: ['ساخت در سایت', site, (p) => p.mode === 'new'], briefs: ['تقویم و بریف‌ها', briefs], content: ['محتوا و انتشار', content], launch: ['راه‌اندازی', launch, () => false], follow: ['پیگیری', follow, () => true, 'هر صفحهٔ منتشرشده تا رسیدن به نتیجه زیر نظر می‌ماند و کار بعدی‌اش اینجاست.'], reportage: ['رپورتاژ', reportage], playbooks: ['پلی‌بوک‌ها', playbooks], pack: ['بستهٔ زمینه', pack], docs: ['زمینه و قوانین', docs], data: ['داده‌ها', data, gsc] };
// نقش «فقط دیدن» همین هشت بخش را دارد؛ سرور هم جداگانه همین را اجرا می‌کند
const VIEWER = ['dashboard', 'ranks', 'sales', 'actions', 'review', 'speed', 'report', 'follow'];
const PAGES = { home: [overview, 'viewer'], new: [newProject, 'admin'], connections: [connections, 'editor'], connect: [consent, 'viewer'], users: [users, 'admin'], backup: [backup, 'admin'], account: [account, 'viewer'] };
const RANK = { viewer: 0, editor: 1, admin: 2 }, ROLES = { admin: 'مدیر', editor: 'همکار', viewer: 'فقط دیدن' };
const allowed = (role) => RANK[state.user.role] >= RANK[role];
const main = document.getElementById('main'), side = document.getElementById('side');
let state, serial = 0;
const WIDTHS = { narrow: 'باریک', medium: 'متوسط', wide: 'پهن' };
const setWidth = (value) => { main.dataset.width = WIDTHS[value] ? value : 'medium'; };
setWidth(localStorage.getItem('width'));
const widthPicker = () => el('div', { cls: 'width', role: 'group', 'aria-label': 'پهنای صفحه' }, el('span', {}, 'پهنای صفحه'), el('div', { cls: 'seg' }, Object.entries(WIDTHS).map(([key, title]) =>
  el('button', { type: 'button', 'aria-pressed': String(main.dataset.width === key), onclick: (e) => {
    setWidth(key);
    localStorage.setItem('width', key);
    for (const b of e.currentTarget.parentNode.children) b.setAttribute('aria-pressed', String(b === e.currentTarget));
    dispatchEvent(new Event('resize'));
  } }, title))));
const reload = async () => { state = await api('GET', '/api/state'); drawSide(); };
const home = (p) => (!allowed('editor') || (p.gsc && p.mode !== 'new' && p.mode) ? 'dashboard' : 'start');
const parse = () => {
  const [path, query] = location.hash.replace(/^#\/?/, '').split('?');
  const [slug, tab] = path.split('/');
  return { slug, tab: TABS[tab] ? tab : 'start', params: Object.fromEntries(new URLSearchParams(query)) };
};

// بخش‌های پروژه به ترتیب کار؛ در پروژهٔ از صفر، تحلیل بعد از محتوا می‌آید چون هنوز داده‌ای ندارد
const GROUPS = { analyse: ['تحلیل', 'dashboard', 'ranks', 'sales', 'actions', 'review', 'audit', 'speed', 'links', 'report'], words: ['کلمات و ساختار', 'keywords', 'map', 'structure', 'site'], text: ['محتوا', 'briefs', 'content', 'launch', 'follow', 'reportage'], tools: ['ابزارها', 'playbooks', 'pack', 'docs', 'data'] };
const groups = (project) => [['', 'start', 'intake'], ...(project.mode === 'new' ? ['words', 'text', 'analyse', 'tools'] : ['analyse', 'words', 'text', 'tools']).map((key) => GROUPS[key])];
const item = (href, name, title, current, more) => el('a', { cls: 'item', href, 'aria-current': current ? 'page' : null }, icon(name), el('span', {}, title), more);
const group = (title, ...items) => { const list = items.flat().filter(Boolean); return list.length > 0 && el('div', { cls: 'group' }, title && el('h2', {}, title), list); };
/** بخش‌هایی که این کاربر در این پروژه می‌بیند، گروه‌به‌گروه. */
const sections = (project, tab, params, flat) => groups(project).map(([title, ...keys]) => {
  const items = keys.filter((key) => (allowed('editor') || VIEWER.includes(key)) && (!TABS[key][2] || TABS[key][2](project) || key === tab))
    .map((key) => item(`#/${project.slug}/${key}${params.view ? `?${new URLSearchParams({ view: params.view })}` : ''}`, key, TABS[key][0], key === tab));
  if (!title || flat || !items.length) return group(title, items);
  const kept = `group:${title}`, open = keys.includes(tab) || (localStorage.getItem(kept) ?? String(title !== 'ابزارها')) === 'true';
  // فقط کلیک خود کاربر به یاد می‌ماند، نه گروهی که چون بخش بازش آنجاست باز شده است
  return el('details', { cls: 'group', open }, el('summary', { onclick: (e) => localStorage.setItem(kept, String(!e.currentTarget.parentNode.open)) }, title), items);
});
const projects = (now) => state.projects.map((p) => el('a', { cls: 'proj', href: `#/${p.slug}/${home(p)}`, 'aria-current': p.slug === now ? 'true' : null }, badge(p.name), el('span', {}, p.name, el('small', {}, host(p)))));

function drawSide() {
  const { slug, tab: open, params } = parse(), project = state.projects.find((p) => p.slug === slug), { user } = state;
  // نوشتن بریف و بازبینی نقشه در صفحهٔ بسته انجام می‌شود ولی جزو همان بخش‌هاست
  const tab = (open === 'pack' && { brief: 'briefs', map: 'map', structure: 'structure', site: 'site', content: 'content' }[params.step]) || open;
  const page = (key, title, more) => allowed(PAGES[key][1]) && item(`#/${key}`, key, title, slug === key, more);
  const menu = el('button', { cls: 'btn menu', 'aria-expanded': 'false', onclick: () => menu.setAttribute('aria-expanded', String(side.classList.toggle('open'))) }, 'منو');
  const linked = [state.mcp, state.signal, state.triboon].filter(Boolean).length + state.apps.length + Object.keys(state.models).length;
  const about = (title, note) => el('span', {}, el('strong', {}, title), el('small', {}, note));
  side.classList.remove('open');
  side.replaceChildren(el('div', { cls: 'brand' }, el('a', { href: '#/home', 'aria-label': 'SEO Workspace، همهٔ پروژه‌ها' }, logo(), 'SEO Workspace'), menu), el('div', { cls: 'drawer' },
    el('nav', { 'aria-label': 'بخش‌ها' }, ...[group('', page('home', 'همهٔ پروژه‌ها'), !project && page('new', 'پروژهٔ تازه')),
      ...(project ? [...popup(el('button', { type: 'button', cls: 'box', 'aria-label': `پروژهٔ ${project.name}؛ عوض کردن پروژه` }, badge(project.name), about(project.name, host(project)), icon('updown')), el('div', { cls: 'list' }, projects(slug)), allowed('admin') && el('div', { cls: 'foot' }, page('new', 'پروژهٔ تازه'))), ...sections(project, tab, params)]
        : [group('پروژه‌ها', projects())]),
      group(project ? '' : 'تنظیمات', page('connections', 'اتصال‌ها', linked > 0 && el('small', {}, `${num(linked)} وصل`)))].filter(Boolean)),
    ...popup(el('button', { type: 'button', cls: 'box me', 'aria-label': 'حساب و ظاهر' }, badge(user.name || 'من', 'round'), about(user.name || 'اجرای لوکال', ROLES[user.role]), icon('updown')),
      widthPicker(), el('div', { cls: 'foot' }, user.username && page('account', 'حساب من'), user.username && page('users', 'کاربران'), page('backup', 'نسخهٔ پشتیبان'),
        user.username && el('button', { type: 'button', cls: 'item', onclick: async () => { await api('POST', '/api/logout').catch(() => {}); gate(); } }, icon('out'), el('span', {}, 'خروج'))))));
}

/** ورود، دعوت و اولین تنظیم حساب؛ ستون کناری تا بعد از ورود خالی است. */
async function gate() {
  state = null;
  serial += 1;
  const { slug, params } = parse(), root = el('div');
  document.body.classList.add('out');
  side.replaceChildren();
  main.replaceChildren(root);
  document.title = 'ورود | SEO Workspace';
  const done = async () => { if (parse().slug === 'join') history.replaceState(null, '', '#/'); await begin(); };
  return slug === 'join' && params.t ? join({ root, token: params.t, done }) : signIn({ root, done });
}

async function begin() {
  try {
    state = await api('GET', '/api/state');
  } catch (error) {
    if (error.status === 401) return gate();
    throw error;
  }
  if (state.user.must_change) {
    const root = el('div');
    document.body.classList.add('out');
    main.replaceChildren(root);
    return firstSetup({ root, user: state.user, done: begin });
  }
  document.body.classList.remove('out');
  return render();
}

async function render() {
  const mine = ++serial;
  leave();
  const { slug, tab, params } = parse();
  const page = PAGES[slug], known = state.projects.find((p) => p.slug === slug);
  if (page ? !allowed(page[1]) : !known) {
    location.replace('#/home');
    return;
  }
  if (known && !allowed('editor') && !VIEWER.includes(tab)) {
    location.replace(`#/${slug}/dashboard`);
    return;
  }
  drawSide();
  const root = el('div');
  main.classList.toggle('calm', page ? slug !== 'home' : tab === 'start');
  if (page) {
    main.replaceChildren(root);
    document.title = 'SEO Workspace';
    try { return await page[0]({ root, state, reload, params }); } catch (error) { if (mine === serial) root.replaceChildren(el('div', { cls: 'notice bad' }, error.message)); }
    return;
  }
  const project = known;
  remember(slug);
  const view = params.view ? { view: params.view } : {};
  document.title = `${project.name} | SEO Workspace`;
  root.append(el('p', { cls: 'muted' }, 'در حال خواندن داده‌ها'));
  const stage = allowed('editor') ? await guide({ project, tab, params }).catch(() => null) : null;
  if (mine !== serial) return;
  main.replaceChildren(
    el('nav', { cls: 'tabs', 'aria-label': 'بخش‌های پروژه' }, sections(project, tab, params, true)),
    ...(stage ? [stage.head] : tab === 'start' ? [] : [el('div', { cls: 'head' }, el('div', {}, el('h1', {}, TABS[tab][0]), TABS[tab][3] && el('p', { cls: 'muted' }, TABS[tab][3])),
      tab !== 'pack' && allowed('editor') && el('button', { cls: 'btn', onclick: () => go(slug, 'pack', view) }, icon('pack'), 'Build Context Pack'))]), root, ...(stage ? [stage.dock] : []));
  news();
  try {
    await TABS[tab][1]({ root, project, state, params, reload });
  } catch (error) {
    if (mine === serial) root.replaceChildren(el('div', { cls: 'notice bad' }, error.message));
  }
}

/** جوابی که از کانکتور رسیده؛ صفحهٔ باز بدون اجازهٔ کاربر عوض نمی‌شود تا کار نیمه‌تمامش از دست نرود. */
let checked = 0;
async function news() {
  const { slug } = parse(), key = `news:${slug}`;
  if (!state || !allowed('editor') || !state.projects.some((p) => p.slug === slug)) return;
  checked = Date.now();
  const { last } = await api('GET', `/api/projects/${slug}/news`).catch(() => ({}));
  if (last === undefined || parse().slug !== slug) return;
  main.querySelector('.news')?.remove();
  const known = localStorage.getItem(key), done = () => localStorage.setItem(key, last?.id || '');
  if (known === null) return done();
  if (!last || last.id === known) return;
  const book = state.playbooks.find((b) => b.id === last.playbook), [tab, step] = (!last.held && THEN[last.playbook]) || [];
  const target = last.playbook === 'page-content' && last.cluster ? address(slug, 'content', { id: last.cluster, step: state.projects.find((p) => p.slug === slug).mode === 'new' && 'content' }) : tab ? address(slug, tab, state.projects.find((p) => p.slug === slug).mode === 'new' ? { step } : {})
    : address(slug, 'pack', { playbook: last.playbook, cluster: last.cluster, reportage: last.reportage, medium: last.medium, ...(!last.reportage && /^https?:/.test(last.subject) ? { url: last.subject } : {}) });
  const bar = el('div', { cls: 'notice news', role: 'status' }, el('span', {}, el('strong', {}, `جواب ${last.by} رسید: ${book?.title || 'تسک'}`), last.subject && [' برای ', el('bdi', {}, last.subject)], last.held && '. این مرحله را تأیید کرده‌اید، پس چیزی عوض نشد و فقط متنش ذخیره شد'),
    el('span', { cls: 'row' }, el('button', { cls: 'btn main', onclick: () => { done(); bar.remove(); if (location.hash === target) render(); else location.hash = target; } }, 'دیدن'), el('button', { cls: 'link small', onclick: () => { done(); bar.remove(); } }, 'بستن')));
  main.prepend(bar);
}
// کاربر از تب Claude یا ChatGPT برگشته است
document.addEventListener('visibilitychange', () => { if (!document.hidden && Date.now() - checked > 2000) news(); });

addEventListener('hashchange', () => { if (app.stale) return location.reload(); if (!state) { if (parse().slug === 'join') gate(); return; } if (state.user.must_change) return; render(); scrollTo(0, 0); });
// نشست وسط کار تمام شده؛ فقط یک بار به صفحهٔ ورود می‌رود
addEventListener('signedout', () => { if (state) gate(); });
begin().catch((error) => main.replaceChildren(el('div', { cls: 'notice bad' }, error.message)));
