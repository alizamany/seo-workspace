import { SVG, api, app, el, go } from './core.js';
import { dashboard } from './dashboard.js';
import { data } from './data.js';
import { keywords } from './keywords.js';
import { map } from './map.js';
import { pack, playbooks } from './pack.js';
import { docs } from './projects.js';
import { intake, newProject } from './intake.js';
import { reportage } from './reportage.js';
import { review } from './review.js';
import { connections, start } from './start.js';

// عضو سوم می‌گوید تب برای کدام پروژه نشان داده شود
const gsc = (p) => p.gsc;
const TABS = { start: ['شروع پروژه', start], intake: ['پرسش‌ها', intake, () => false], dashboard: ['داشبورد', dashboard, gsc], review: ['بررسی صفحه‌ها', review, gsc], keywords: ['کلمات کلیدی', keywords], map: ['کیورد مپ', map], reportage: ['رپورتاژ', reportage], playbooks: ['پلی‌بوک‌ها', playbooks], pack: ['بستهٔ زمینه', pack], docs: ['زمینه و قوانین', docs], data: ['داده‌ها', data, gsc] };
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
const home = (p) => (p.gsc && p.mode !== 'new' && p.mode ? 'dashboard' : 'start');
const parse = () => {
  const [path, query] = location.hash.replace(/^#\/?/, '').split('?');
  const [slug, tab] = path.split('/');
  return { slug, tab: TABS[tab] ? tab : 'start', params: Object.fromEntries(new URLSearchParams(query)) };
};

// آیکن‌های خطی ۲۰×۲۰ هر بخش
const ICONS = { start: 'M4 10l4 4 8-9', intake: 'M4 5h12M4 10h12M4 15h7', dashboard: 'M4 16V9m4 7V4m4 12v-5m4 5V7', review: 'M9 4a5 5 0 1 0 0 10A5 5 0 0 0 9 4zm3.6 8.6L17 17', keywords: 'M4 7h12M4 13h12M8 3L6 17M14 3l-2 14', map: 'M3 4h5v4H3zM12 3h5v4h-5zM12 13h5v4h-5zM8 6h4M10 6v9h2', reportage: 'M4 8v4h3l6 4V4L7 8zM16 8v4M7 12v4', playbooks: 'M4 4h5a1 1 0 0 1 1 1v11a2 2 0 0 0-2-1H4zM16 4h-5a1 1 0 0 0-1 1v11a2 2 0 0 1 2-1h4z', pack: 'M10 3l6 3v8l-6 3-6-3V6zM4 6l6 3 6-3M10 9v8', docs: 'M6 3h6l3 3v11H6zM8.500 10h4M8.500 13h4', data: 'M4 6c0-3 12-3 12 0s-12 3-12 0v8c0 3 12 3 12 0V6', new: 'M10 4v12M4 10h12', connections: 'M8 12l4-4M7 9l-2 2a2.800 2.800 0 0 0 4 4l2-2M13 11l2-2a2.800 2.800 0 0 0-4-4L9 7' };
const icon = (name) => SVG('svg', { viewBox: '0 0 20 20', class: 'icon', 'aria-hidden': 'true' }, SVG('path', { d: ICONS[name] }));
const sections = (project, tab, params) => Object.entries(TABS).filter(([key, [, , show]]) => !show || show(project) || key === tab)
  .map(([key, [title]]) => el('a', { href: `#/${project.slug}/${key}${params.view ? `?${new URLSearchParams({ view: params.view })}` : ''}`, 'aria-current': key === tab ? 'page' : null }, icon(key), title));

function drawSide() {
  const { slug, tab, params } = parse();
  const link = (key, title, ...more) => el('a', { cls: 'act', href: `#/${key}`, 'aria-current': slug === key ? 'page' : null }, icon(key), el('span', {}, title, ...more));
  const menu = el('button', { cls: 'btn menu', 'aria-expanded': 'false', onclick: () => menu.setAttribute('aria-expanded', String(side.classList.toggle('open'))) }, 'پروژه‌ها');
  side.classList.remove('open');
  side.replaceChildren(el('div', { cls: 'brand' }, 'SEO Workspace', menu), el('div', { cls: 'drawer' }, link('new', 'پروژهٔ تازه'),
    el('nav', { 'aria-label': 'پروژه‌ها' }, el('h2', {}, 'پروژه‌ها'), state.projects.map((p) => [
      el('a', { cls: 'proj', href: `#/${p.slug}/${home(p)}`, 'aria-current': p.slug === slug ? 'true' : null }, p.name, el('small', {}, p.site_url.replace(/^(sc-domain:|https?:\/\/)/, '').replace(/\/$/, ''))),
      p.slug === slug && el('div', { cls: 'sections' }, sections(p, tab, params))])),
    widthPicker(), link('connections', 'اتصال‌ها', el('small', {}, el('i', { cls: state.mcp ? 'ok' : null }), `سرچ کنسول ${state.mcp ? 'تنظیم شده' : 'وصل نیست'}`), el('small', {}, el('i', { cls: state.signal ? 'ok' : null }), `سئو سیگنال ${state.signal ? 'تنظیم شده' : 'وصل نیست'}`), el('small', {}, el('i', { cls: state.triboon ? 'ok' : null }), `تریبون ${state.triboon ? 'تنظیم شده' : 'وصل نیست'}`))));
}

async function render() {
  const mine = ++serial;
  const { slug, tab, params } = parse();
  if (!['new', 'connections'].includes(slug) && !state.projects.some((p) => p.slug === slug)) {
    location.replace(state.projects.length ? `#/${state.projects[0].slug}/${home(state.projects[0])}` : '#/new');
    return;
  }
  drawSide();
  const root = el('div');
  main.classList.toggle('calm', ['new', 'connections'].includes(slug) || tab === 'start');
  if (slug === 'new' || slug === 'connections') {
    main.replaceChildren(root);
    document.title = 'SEO Workspace';
    return (slug === 'new' ? newProject : connections)({ root, state, reload });
  }
  const project = state.projects.find((p) => p.slug === slug);
  const view = params.view ? { view: params.view } : {};
  document.title = `${project.name} | SEO Workspace`;
  root.append(el('p', { cls: 'muted' }, 'در حال خواندن داده‌ها'));
  main.replaceChildren(
    el('div', { cls: 'head' }, el('div', {}, el('div', { cls: 'site' }, project.name), el('h1', {}, TABS[tab][0])),
      tab !== 'pack' && el('button', { cls: 'btn pack', onclick: () => go(slug, 'pack', view) }, 'Build Context Pack')),
    el('nav', { cls: 'tabs', 'aria-label': 'بخش‌های پروژه' }, sections(project, tab, params)), root);
  try {
    await TABS[tab][1]({ root, project, state, params, reload });
  } catch (error) {
    if (mine === serial) root.replaceChildren(el('div', { cls: 'notice bad' }, error.message));
  }
}

addEventListener('hashchange', () => { if (app.stale) return location.reload(); if (!state) return; render(); scrollTo(0, 0); });
reload().then(render).catch((error) => main.replaceChildren(el('div', { cls: 'notice bad' }, error.message)));
