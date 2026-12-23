import { SVG, api, app, el, go, link as address, logo } from './core.js';
import { account, firstSetup, join, signIn, users } from './account.js';
import { actions } from './actions.js';
import { consent } from './connect.js';
import { dashboard } from './dashboard.js';
import { data } from './data.js';
import { keywords } from './keywords.js';
import { map } from './map.js';
import { THEN, pack, playbooks } from './pack.js';
import { guide, leave } from './flow.js';
import { home as overview } from './home.js';
import { docs } from './projects.js';
import { intake, newProject } from './intake.js';
import { reportage } from './reportage.js';
import { review } from './review.js';
import { briefs } from './calendar.js';
import { content } from './content.js';
import { site } from './site.js';
import { launch } from './stages.js';
import { structure } from './structure.js';
import { connections, start } from './start.js';

// عضو سوم می‌گوید تب برای کدام پروژه نشان داده شود
const gsc = (p) => p.gsc;
const TABS = { start: ['شروع پروژه', start], intake: ['پرسش‌ها', intake, () => false], dashboard: ['داشبورد', dashboard, gsc], actions: ['اقدام‌ها', actions, gsc], review: ['بررسی صفحه‌ها', review, gsc], keywords: ['کلمات کلیدی', keywords], map: ['کیورد مپ', map], structure: ['ساختار سایت', structure, (p) => p.mode === 'new'], site: ['ساخت در سایت', site, (p) => p.mode === 'new'], briefs: ['تقویم و بریف‌ها', briefs], content: ['محتوا و انتشار', content], launch: ['راه‌اندازی', launch, () => false], reportage: ['رپورتاژ', reportage], playbooks: ['پلی‌بوک‌ها', playbooks], pack: ['بستهٔ زمینه', pack], docs: ['زمینه و قوانین', docs], data: ['داده‌ها', data, gsc] };
// نقش «فقط دیدن» همین سه بخش را دارد؛ سرور هم جداگانه همین را اجرا می‌کند
const VIEWER = ['dashboard', 'actions', 'review'];
const PAGES = { home: [overview, 'viewer'], new: [newProject, 'admin'], connections: [connections, 'editor'], connect: [consent, 'viewer'], users: [users, 'admin'], account: [account, 'viewer'] };
const RANK = { viewer: 0, editor: 1, admin: 2 };
const allowed = (role) => RANK[state.user.role] >= RANK[role];
const main = document.getElementById('main'), side = document.getElementById('side');
let state, serial = 0;
const WIDTHS = { narrow: 'باریک', medium: 'متوسط', wide: 'پهن' };
const setWidth = (value) => { main.dataset.width = WIDTHS[value] ? value : 'medium'; };
setWidth(localStorage.getItem('width'));
const widthPicker = () => el('div', { cls: 'width', role: 'group', 'aria-label': 'پهنای صفحه' }, el('span', {}, 'پهنای صفحه'), el('div', {}, Object.entries(WIDTHS).map(([key, title]) =>
  el('button', { 'aria-pressed': String(main.dataset.width === key), onclick: (e) => {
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

// آیکن‌های خطی ۲۰×۲۰ هر بخش
const ICONS = { site: 'M3 5h14v10H3zM3 8h14M7 18h6M10 15v3', content: 'M4 16l1-4 8-8 3 3-8 8zM11 6l3 3', structure: 'M10 3v4M4 13v-3h12v3M10 7v6M2.500 13h3v3h-3zM8.500 13h3v3h-3zM14.500 13h3v3h-3zM8 3h4', home: 'M3 9.500l7-6 7 6V17H3zM8 17v-5h4v5', users: 'M7.500 9a2.500 2.500 0 1 0 0-5 2.500 2.500 0 0 0 0 5zM3 16c0-3 2-4.500 4.500-4.500S12 13 12 16M13 9a2 2 0 1 0 0-4M14 11.700c2 .3 3 1.800 3 4.300', account: 'M10 9.500a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM4 17c0-3.500 2.500-5 6-5s6 1.500 6 5', actions: 'M4 5l1.500 1.500L8 4M4 11l1.500 1.500L8 10M11 5.500h5M11 11.500h5M4 16h12', start: 'M4 10l4 4 8-9', intake: 'M4 5h12M4 10h12M4 15h7', dashboard: 'M4 16V9m4 7V4m4 12v-5m4 5V7', review: 'M9 4a5 5 0 1 0 0 10A5 5 0 0 0 9 4zm3.6 8.6L17 17', keywords: 'M4 7h12M4 13h12M8 3L6 17M14 3l-2 14', briefs: 'M5 3h10v14H5zM8 7h4M8 10h4M8 13h2', launch: 'M10 3v10M6 7l4-4 4 4M4 16h12', map: 'M3 4h5v4H3zM12 3h5v4h-5zM12 13h5v4h-5zM8 6h4M10 6v9h2', reportage: 'M4 8v4h3l6 4V4L7 8zM16 8v4M7 12v4', playbooks: 'M4 4h5a1 1 0 0 1 1 1v11a2 2 0 0 0-2-1H4zM16 4h-5a1 1 0 0 0-1 1v11a2 2 0 0 1 2-1h4z', pack: 'M10 3l6 3v8l-6 3-6-3V6zM4 6l6 3 6-3M10 9v8', docs: 'M6 3h6l3 3v11H6zM8.500 10h4M8.500 13h4', data: 'M4 6c0-3 12-3 12 0s-12 3-12 0v8c0 3 12 3 12 0V6', new: 'M10 4v12M4 10h12', connections: 'M8 12l4-4M7 9l-2 2a2.800 2.800 0 0 0 4 4l2-2M13 11l2-2a2.800 2.800 0 0 0-4-4L9 7' };
const icon = (name) => SVG('svg', { viewBox: '0 0 20 20', class: 'icon', 'aria-hidden': 'true' }, SVG('path', { d: ICONS[name] }));
const sections = (project, tab, params) => Object.entries(TABS).filter(([key, [, , show]]) => (allowed('editor') || VIEWER.includes(key)) && (!show || show(project) || key === tab))
  .map(([key, [title]]) => el('a', { href: `#/${project.slug}/${key}${params.view ? `?${new URLSearchParams({ view: params.view })}` : ''}`, 'aria-current': key === tab ? 'page' : null }, icon(key), title));

const links = () => {
  const [on, off] = [true, false].map((yes) => [['سرچ کنسول', state.mcp], ['سئو سیگنال', state.signal], ['تریبون', state.triboon], ...[...state.apps.map((name) => [name, true]), ['API مدل‌ها', Object.keys(state.models).length > 0]].filter(([, ok]) => ok)].filter(([, ok]) => Boolean(ok) === yes).map(([title]) => title).join('، '));
  return [on && el('small', {}, el('i', { cls: 'ok' }), `وصل: ${on}`), off && el('small', {}, el('i'), `وصل نیست: ${off}`)];
};

function drawSide() {
  const { slug, tab: open, params } = parse();
  // نوشتن بریف و بازبینی نقشه در صفحهٔ بسته انجام می‌شود ولی جزو همان بخش‌هاست
  const tab = (open === 'pack' && { brief: 'briefs', map: 'map', structure: 'structure', site: 'site', content: 'content' }[params.step]) || open;
  const link = (key, title, ...more) => el('a', { cls: 'act', href: `#/${key}`, 'aria-current': slug === key ? 'page' : null }, icon(key), el('span', {}, title, ...more));
  const menu = el('button', { cls: 'btn menu', 'aria-expanded': 'false', onclick: () => menu.setAttribute('aria-expanded', String(side.classList.toggle('open'))) }, 'پروژه‌ها');
  side.classList.remove('open');
  side.replaceChildren(el('div', { cls: 'brand' }, el('a', { href: '#/home', 'aria-label': 'SEO Workspace، همهٔ پروژه‌ها' }, logo(), 'SEO Workspace'), menu), el('div', { cls: 'drawer' }, link('home', 'همهٔ پروژه‌ها'), allowed('admin') && link('new', 'پروژهٔ تازه'),
    el('nav', { 'aria-label': 'پروژه‌ها' }, el('h2', {}, 'پروژه‌ها'), state.projects.map((p) => [
      el('a', { cls: 'proj', href: `#/${p.slug}/${home(p)}`, 'aria-current': p.slug === slug ? 'true' : null }, p.name, el('small', {}, p.site_url.replace(/^(sc-domain:|https?:\/\/)/, '').replace(/\/$/, ''))),
      p.slug === slug && el('div', { cls: 'sections' }, sections(p, tab, params))])),
    widthPicker(), allowed('editor') && link('connections', 'اتصال‌ها', ...links()),
    state.user.username && [allowed('admin') && link('users', 'کاربران'), el('div', { cls: 'me' }, link('account', state.user.name),
      el('button', { cls: 'link small', onclick: async () => { await api('POST', '/api/logout').catch(() => {}); gate(); } }, 'خروج'))]));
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
  const view = params.view ? { view: params.view } : {};
  document.title = `${project.name} | SEO Workspace`;
  root.append(el('p', { cls: 'muted' }, 'در حال خواندن داده‌ها'));
  const stage = allowed('editor') ? await guide({ project, tab, params }).catch(() => null) : null;
  if (mine !== serial) return;
  main.replaceChildren(
    stage ? stage.head : el('div', { cls: 'head' }, el('div', {}, el('div', { cls: 'site' }, project.name), el('h1', {}, TABS[tab][0])),
      tab !== 'pack' && allowed('editor') && el('button', { cls: 'btn pack', onclick: () => go(slug, 'pack', view) }, 'Build Context Pack')),
    el('nav', { cls: 'tabs', 'aria-label': 'بخش‌های پروژه' }, sections(project, tab, params)), root, ...(stage ? [stage.dock] : []));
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
    : address(slug, 'pack', { playbook: last.playbook, cluster: last.cluster, ...(/^https?:/.test(last.subject) ? { url: last.subject } : {}) });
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
