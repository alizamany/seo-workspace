import { api, el, go } from './core.js';
import { dashboard } from './dashboard.js';
import { data } from './data.js';
import { pack, playbooks } from './pack.js';
import { docs, newProject } from './projects.js';

const TABS = { dashboard: ['داشبورد', dashboard], playbooks: ['پلی‌بوک‌ها', playbooks], pack: ['بستهٔ زمینه', pack], docs: ['زمینه و قوانین', docs], data: ['داده‌ها', data] };
const main = document.getElementById('main'), side = document.getElementById('side');
let state, serial = 0;
const reload = async () => { state = await api('GET', '/api/state'); drawSide(); };
const parse = () => {
  const [path, query] = location.hash.replace(/^#\/?/, '').split('?');
  const [slug, tab] = path.split('/');
  return { slug, tab: TABS[tab] ? tab : 'dashboard', params: Object.fromEntries(new URLSearchParams(query)) };
};

function drawSide() {
  const { slug } = parse();
  side.replaceChildren(el('div', { cls: 'brand' }, 'SEO Workspace'),
    el('nav', {}, state.projects.map((p) => el('a', { href: `#/${p.slug}/dashboard`, 'aria-current': p.slug === slug ? 'page' : null }, p.name, el('small', {}, p.site_url.replace('sc-domain:', ''))))),
    el('button', { cls: 'new', onclick: () => { location.hash = '#/new'; } }, 'پروژهٔ تازه'),
    el('div', { cls: 'conn' }, state.mcp ? 'آدرس MarketMetrik تنظیم شده' : 'MarketMetrik: ورود دستی'));
}

async function render() {
  const mine = ++serial;
  const { slug, tab, params } = parse();
  if (slug !== 'new' && !state.projects.some((p) => p.slug === slug)) {
    location.replace(state.projects.length ? `#/${state.projects[0].slug}/dashboard` : '#/new');
    return;
  }
  drawSide();
  const root = el('div');
  if (slug === 'new') {
    main.replaceChildren(root);
    return newProject({ root, state, reload });
  }
  const project = state.projects.find((p) => p.slug === slug);
  const view = params.view ? { view: params.view } : {};
  const link = (key) => `#/${slug}/${key}${view.view ? `?${new URLSearchParams(view)}` : ''}`;
  document.title = `${project.name} | SEO Workspace`;
  root.append(el('p', { cls: 'muted' }, 'در حال خواندن داده‌ها'));
  main.replaceChildren(
    el('div', { cls: 'head' }, el('div', {}, el('h1', {}, project.name), el('div', { cls: 'site' }, project.site_url)),
      tab !== 'pack' && el('button', { cls: 'btn pack', onclick: () => go(slug, 'pack', view) }, 'Build Context Pack')),
    el('nav', { cls: 'tabs', 'aria-label': 'بخش‌های پروژه' }, Object.entries(TABS).map(([key, [title]]) => el('a', { href: link(key), 'aria-current': key === tab ? 'page' : null }, title))), root);
  try {
    await TABS[tab][1]({ root, project, state, params, reload });
  } catch (error) {
    if (mine === serial) root.replaceChildren(el('div', { cls: 'notice bad' }, error.message));
  }
}

addEventListener('hashchange', () => { render(); scrollTo(0, 0); });
reload().then(render).catch((error) => main.replaceChildren(el('div', { cls: 'notice bad' }, error.message)));
