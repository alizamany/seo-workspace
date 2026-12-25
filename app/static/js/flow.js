import { api, digits, el, go, link, num, toast } from './core.js';

const BRIEFS = ['brief', 'category-brief', 'article-brief'];
export const briefBook = (section) => ({ بلاگ: 'article-brief', دسته: 'category-brief' })[section] || 'brief';
/** متن یک صفحه: خواندن، اصلاح، تأیید و انتشار. */
export const openPage = (slug, item, step = 'content') => go(slug, 'content', { id: item.id, step });
export const openBrief = (slug, item, step = 'brief') => go(slug, 'pack', { playbook: briefBook(item.section), cluster: item.id, step });

// مرحله‌ای که صفحهٔ خودش را دارد و بازبینی با مدل در صفحهٔ بسته انجام می‌شود
const REWORK = { map: ['map-review', 'برگشت به کیورد مپ'], structure: ['site-structure', 'برگشت به ساختار سایت'] };
// تسک‌هایی که بخشی از یک مرحله‌اند و بعد از انجام به همان مرحله برمی‌گردند
const PART = { seeds: ['seed-ideas'], site: ['site-slugs', 'site-attributes', 'site-build'], brief: ['blog-ideas', 'calendar-sheet'], content: ['page-content', 'site-build'] };
const isOpen = (s) => !s.done && !s.passed;
/** مرحلهٔ باز بعد از یک مرحله؛ اگر چیزی جلوتر نبود، از مرحله‌هایی که عقب مانده‌اند. */
export const nextStep = (steps, from) => {
  const at = steps.findIndex((s) => s.id === from);
  return steps.slice(at + 1).find(isOpen) || steps.slice(0, Math.max(at, 0)).find(isOpen);
};
const place = (slug, s) => (s ? [slug, s.tab, { step: s.id, playbook: s.playbook }] : [slug, 'start']);
export const enter = (slug, s) => go(...place(slug, s));
/** رفتن به مرحلهٔ باز بعدی، بدون برگشت به فهرست مرحله‌ها. */
export const advance = async (slug, from) => enter(slug, nextStep((await api('GET', `/api/projects/${slug}/workflow`)).steps, from));

const owns = (s, tab, params) => {
  if (tab === 'pack' && PART[s.id]?.includes(params.playbook)) return true;
  if (s.id === 'brief' && tab === 'pack') return BRIEFS.includes(params.playbook) && Boolean(params.cluster);
  if (REWORK[s.id] && tab === 'pack') return params.playbook === REWORK[s.id][0];
  return s.tab === tab && (tab !== 'pack' || s.playbook === params.playbook);
};
const stageOf = (steps, tab, params) => {
  const mine = steps.filter((s) => owns(s, tab, params));
  return mine.find((s) => s.id === params.step) || mine.find((s) => s.id === tab) || mine[0];
};

let redraw = null, wait;
addEventListener('changed', () => { clearTimeout(wait); wait = setTimeout(() => redraw?.(), 150); });
export const leave = () => { redraw = null; };

/**
 * راهنمای مرحله: ردیف مرحله‌ها و عنوان بالای صفحه، و نوار «مرحلهٔ بعد» پایین آن.
 * در مسیر «شروع از صفر» تا پایان کار همیشه هست؛ در مسیرهای دیگر فقط وقتی از فهرست مرحله‌ها آمده باشید.
 */
export async function guide({ project, tab, params }) {
  const { slug } = project;
  if (tab === 'start' || (project.mode !== 'new' && !params.step)) return null;
  // هنگام نوشتن یک بریف، خود خوشه هم خوانده می‌شود تا نام و وضعیتش بالای صفحه بیاید
  const writing = tab === 'pack' && BRIEFS.includes(params.playbook) && params.cluster;
  const text = tab === 'pack' && params.playbook === 'page-content', part = tab === 'pack' && Object.values(PART).flat().includes(params.playbook);
  const load = async () => {
    const [flow, list] = await Promise.all([api('GET', `/api/projects/${slug}/workflow`), writing && api('GET', `/api/projects/${slug}/briefs`)]);
    return { ...flow, brief: list && list.items.find((b) => b.id === params.cluster) };
  };
  let flow = await load();
  const first = stageOf(flow.steps, tab, params);
  if (!first || (!params.step && !flow.steps.some(isOpen))) return null;
  const head = el('div', { cls: 'stage' }), dock = el('div', { cls: 'dock', role: 'region', 'aria-label': 'رفتن به مرحلهٔ بعد' });
  const said = el('p', { 'aria-live': 'polite' }), acts = el('div', { cls: 'row' });
  dock.append(said, acts);

  const draw = () => {
    const { steps } = flow, now = steps.find((s) => s.id === first.id), at = steps.indexOf(now), next = nextStep(steps, now.id);
    const needed = now.needs && ['pack', 'site'].includes(tab) && steps.find((s) => s.id === now.needs);
    head.replaceChildren(
      el('nav', { 'aria-label': 'مرحله‌های پروژه' }, el('ol', { cls: 'rail' }, steps.map((s) => el('li', { cls: [s.done && 'done', s === now && 'now'].filter(Boolean).join(' ') || null },
        el('a', { href: link(...place(slug, s)), title: s.title, 'aria-label': `${s.title}${s.done ? '، انجام شد' : ''}`, 'aria-current': s === now ? 'step' : null }, el('span', {}, s.short)))))),
      el('div', { cls: 'where' }, `${project.name}، مرحلهٔ ${num(at + 1)} از ${num(steps.length)}`), el('h1', {}, flow.brief ? `بریف «${flow.brief.name}»` : now.title), el('p', { cls: 'how' }, flow.brief ? 'مدل را انتخاب کنید، بریف را بسازید و جواب را همین‌جا ذخیره کنید؛ بعد متن همین صفحه را بنویسید یا سراغ بریف بعدی بروید.' : text ? 'مدل را انتخاب کنید و جواب را برگردانید؛ متن در صفحهٔ خودش باز می‌شود تا بخوانید و تأیید کنید.' : now.how),
      needed ? el('div', { cls: 'notice' }, 'این مرحله از بانک کلمات ساخته می‌شود و بانک هنوز خالی است. ', el('button', { cls: 'link', onclick: () => enter(slug, needed) }, `رفتن به ${needed.title}`)) : '');

    const back = next && steps.indexOf(next) < at;
    const move = async () => {
      // گذشتن از مرحلهٔ نیمه‌کاره ثبت می‌شود تا ابزار دوباره آن را پیشنهاد ندهد؛ برگشت به مرحلهٔ ناتمام، گذشتن نیست
      try { if (isOpen(now) && !back) flow = { ...flow, ...await api('POST', `/api/projects/${slug}/workflow`, { step: now.id }) }; } catch (error) { return toast(error.message); }
      return enter(slug, nextStep(flow.steps, now.id));
    };
    const onward = next && next !== now ? (main) => el('button', { cls: `btn${main ? ' main' : ''}`, onclick: move }, `${back ? 'مرحلهٔ ناتمام' : now.done || now.started ? 'مرحلهٔ بعد' : 'فعلاً رد شو و برو به'}: ${next.short}`)
      : () => el('button', { cls: 'btn', onclick: () => go(slug, 'start') }, 'نمای کلی پروژه');
    const brief = now.id === 'brief' && flow.next_briefs.find((b) => b.id !== params.cluster);
    const inner = tab === 'pack' && now.tab !== 'pack';
    said.replaceChildren(el('strong', {}, flow.brief?.ready ? 'این بریف ذخیره شد' : !now.done ? 'وضعیت این مرحله' : ['seeds', 'keywords', 'rivals'].includes(now.id) ? 'برای مرحلهٔ بعد کافی است' : 'این مرحله کامل است'), el('span', {}, digits(now.state)));
    acts.replaceChildren(...[
      at > 0 && !inner && el('button', { cls: 'link small', onclick: () => enter(slug, steps[at - 1]) }, 'مرحلهٔ قبل'),
      inner && el('button', { cls: 'link small', onclick: () => enter(slug, now) }, { brief: 'برگشت به تقویم', content: 'فهرست محتوا', site: 'برگشت به ساخت در سایت', seeds: 'برگشت به توضیح کسب‌وکار' }[now.id] || REWORK[now.id]?.[1] || 'برگشت'),
      tab === 'content' && params.id && el('button', { cls: 'link small', onclick: () => go(slug, 'content', { step: 'content' }) }, 'فهرست محتوا'),
      !((REWORK[now.id] || part || flow.brief) && inner) && onward(now.done),
      brief && writing && el('button', { cls: 'btn', onclick: () => openBrief(slug, brief) }, `بریف بعدی: ${brief.name}`),
      flow.brief?.ready && el('button', { cls: 'btn main', onclick: () => openPage(slug, flow.brief) }, 'نوشتن متن همین صفحه')].filter(Boolean));
    dock.classList.toggle('ready', Boolean(flow.brief?.ready || (now.done && next)));
  };
  draw();
  const refresh = async () => {
    const fresh = await load().catch(() => null);
    if (redraw !== refresh || !fresh) return;
    flow = fresh;
    draw();
  };
  redraw = refresh;
  return { head, dock };
}
