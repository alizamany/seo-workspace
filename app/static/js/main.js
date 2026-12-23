import { api, el, go } from './core.js';
import { dashboard } from './dashboard.js';
import { data } from './data.js';
import { keywords } from './keywords.js';
import { map } from './map.js';
import { pack, playbooks } from './pack.js';
import { docs } from './projects.js';
import { intake, newProject } from './intake.js';
import { review } from './review.js';
import { connections, start } from './start.js';

// عضو سوم می‌گوید تب برای کدام پروژه نشان داده شود
const gsc = (p) => p.gsc;
const TABS = { start: ['شروع پروژه', start], intake: ['پرسش‌ها', intake, () => false], dashboard: ['داشبورد', dashboard, gsc], review: ['بررسی صفحه‌ها', review, gsc], keywords: ['کلمات کلیدی', keywords], map: ['کیورد مپ', map], playbooks: ['پلی‌بوک‌ها', playbooks], pack: ['بستهٔ زمینه', pack], docs: ['زمینه و قوانین', docs], data: ['داده‌ها', data, gsc] };
const main = document.getElementById('main'), side = document.getElementById('side');
let state, serial = 0;
const reload = async () => { state = await api('GET', '/api/state'); drawSide(); };
const home = (p) => (p.gsc && p.mode !== 'new' && p.mode ? 'dashboard' : 'start');
const parse = () => {
  const [path, query] = location.hash.replace(/^#\/?/, '').split('?');
  const [slug, tab] = path.split('/');
  return { slug, tab: TABS[tab] ? tab : 'start', params: Object.fromEntries(new URLSearchParams(query)) };
};

function drawSide() {
  const { slug } = parse();
  side.replaceChildren(el('div', { cls: 'brand' }, 'SEO Workspace'),
    el('nav', {}, state.projects.map((p) => el('a', { href: `#/${p.slug}/${home(p)}`, 'aria-current': p.slug === slug ? 'page' : null }, p.name, el('small', {}, p.site_url.replace('sc-domain:', ''))))),
    el('button', { cls: 'new', onclick: () => { location.hash = '#/new'; } }, 'پروژهٔ تازه'),
    el('a', { cls: 'conn', href: '#/connections', 'aria-current': slug === 'connections' ? 'page' : null }, 'اتصال‌ها', el('small', {}, `سرچ کنسول: ${state.mcp ? 'تنظیم شده' : 'وصل نیست'}`), el('small', {}, `سئو سیگنال: ${state.signal ? 'تنظیم شده' : 'وصل نیست'}`)));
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
  if (slug === 'new' || slug === 'connections') {
    main.replaceChildren(root);
    document.title = 'SEO Workspace';
    return (slug === 'new' ? newProject : connections)({ root, state, reload });
  }
  const project = state.projects.find((p) => p.slug === slug);
  const view = params.view ? { view: params.view } : {};
  const link = (key) => `#/${slug}/${key}${view.view ? `?${new URLSearchParams(view)}` : ''}`;
  document.title = `${project.name} | SEO Workspace`;
  root.append(el('p', { cls: 'muted' }, 'در حال خواندن داده‌ها'));
  main.replaceChildren(
    el('div', { cls: 'head' }, el('div', {}, el('h1', {}, project.name), el('div', { cls: 'site' }, project.site_url)),
      tab !== 'pack' && el('button', { cls: 'btn pack', onclick: () => go(slug, 'pack', view) }, 'Build Context Pack')),
    el('nav', { cls: 'tabs', 'aria-label': 'بخش‌های پروژه' }, Object.entries(TABS).filter(([key, [, , show]]) => !show || show(project) || key === tab).map(([key, [title]]) => el('a', { href: link(key), 'aria-current': key === tab ? 'page' : null }, title))), root);
  try {
    await TABS[tab][1]({ root, project, state, params, reload });
  } catch (error) {
    if (mine === serial) root.replaceChildren(el('div', { cls: 'notice bad' }, error.message));
  }
}

addEventListener('hashchange', () => { if (!state) return; render(); scrollTo(0, 0); });
reload().then(render).catch((error) => main.replaceChildren(el('div', { cls: 'notice bad' }, error.message)));
