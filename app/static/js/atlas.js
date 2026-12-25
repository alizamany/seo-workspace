import { SVG, busy, el, field, num, toast } from './core.js';

const FIRST = 14, PAGES = 24;
const size = (g) => [`${num(g.clusters.length)} صفحه`, g.volume ? `حجم ${num(g.volume)}` : g.impressions ? `${num(g.impressions)} نمایش` : ''].filter(Boolean).join('، ');

/** نمای گرافی کیورد مپ: پروژه، دسته‌ها و صفحه‌های دستهٔ انتخاب‌شده، با رنگ مرحلهٔ کار. */
export function atlas({ slug, project, data, act, again, brief, table, sort, params }) {
  const { groups, stages, states } = data, by = new Map(data.clusters.map((c) => [c.id, c]));
  const title = (c) => c.plan.title || c.name, most = Math.max(...groups.map((g) => g.clusters.length));
  let now = groups.find((g) => g.name === params.cat) || groups.find((g) => g.state === 'working') || groups[0], all = groups.indexOf(now) >= FIRST, open = '', pages = PAGES;

  const total = Object.fromEntries(Object.keys(stages).map((s) => [s, groups.reduce((n, g) => n + g.stages[s], 0)]));
  const count = (state) => groups.filter((g) => g.state === state).length;
  const said = [`${num(groups.length)} دسته و ${num(data.clusters.length)} صفحه.`, count('working') ? `الان روی ${num(count('working'))} دسته کار می‌شود` : 'هنوز کار روی هیچ دسته‌ای شروع نشده', count('idle') && count('working') ? `و ${num(count('idle'))} دسته شروع نشده است` : '', count('done') ? `؛ ${num(count('done'))} دسته تمام شده` : ''].filter(Boolean).join(' ').replace(' ؛', '؛') + '.';
  const legend = el('ul', { cls: 'stages' }, Object.entries(stages).filter(([s]) => total[s]).map(([s, name]) => el('li', {}, el('i', { cls: `spot-dot ${s}` }), name, el('span', { cls: 'muted' }, num(total[s])))));

  const wires = SVG('svg', { class: 'wires', 'aria-hidden': 'true' });
  const root = el('div', { cls: 'node home' }, el('strong', {}, project.name), el('span', { cls: 'muted small' }, `${num(data.clusters.reduce((n, c) => n + c.keywords.length, 0))} عبارت`));
  const left = el('div', { cls: 'branch', role: 'group', 'aria-label': 'دسته‌ها' }), right = el('div', { cls: 'branch leaves', 'aria-live': 'polite' });
  const tree = el('div', { cls: 'atlas-tree' }, wires, root, left, right);
  const names = el('datalist', { id: 'categories' }, groups.map((g) => el('option', { value: g.name })));

  /** نام تازه برای دسته یا بردن یک صفحه به دستهٔ دیگر؛ هر دو یک کار است: نوشتن نام دسته روی صفحه‌ها. */
  const rename = (label, ids, value, ok) => {
    const input = el('input', { value, list: 'categories' });
    return el('details', { cls: 'small' }, el('summary', {}, label), el('div', { cls: 'row', style: 'margin-top:.4rem' }, field('نام دسته', input), el('button', { cls: 'btn', onclick: busy(async () => {
      if (!input.value.trim()) throw new Error('نام دسته را بنویسید.');
      const { moved } = await act(slug, 'group', { ids, name: input.value });
      toast(`${num(moved)} صفحه در دستهٔ «${input.value.trim()}» است.`);
      await again({ cat: input.value.trim() });
    }) }, ok)));
  };
  const category = (g) => el('button', { type: 'button', cls: `node cat ${g.state}`, 'aria-pressed': String(g === now), onclick: () => { now = g; open = ''; pages = PAGES; draw(); if (matchMedia('(max-width:900px)').matches) right.scrollIntoView({ block: 'start' }); } },
    el('span', { cls: 'top' }, el('strong', {}, g.name), el('span', { cls: 'muted small' }, size(g)), el('span', { cls: 'state' }, states[g.state])),
    el('span', { cls: 'gauge', style: `width:${Math.max(4, (100 * g.clusters.length) / most)}%`, title: Object.entries(stages).filter(([s]) => g.stages[s]).map(([s, name]) => `${name}: ${num(g.stages[s])}`).join('، ') }, Object.keys(stages).filter((s) => g.stages[s]).map((s) => el('i', { cls: s, style: `flex:${g.stages[s]}` }))));
  const page = (c) => {
    const shown = c.id === open, words = c.keywords.slice(0, 20);
    return el('div', { cls: `node page${shown ? ' open' : ''}` }, el('button', { type: 'button', cls: 'face', 'aria-expanded': String(shown), onclick: () => { open = shown ? '' : c.id; draw(); } },
      el('i', { cls: `spot-dot ${c.stage}` }), el('strong', {}, title(c)), el('span', { cls: 'muted small' }, [stages[c.stage], c.section, c.volume ? `حجم ${num(c.volume)}` : '', `${num(c.keywords.length)} عبارت`].filter(Boolean).join('، '))),
    shown && el('div', { cls: 'inside-page' }, el('p', { cls: 'chips' }, words.map((k) => el('span', { cls: 'tag' }, k.keyword)), c.keywords.length > words.length && el('span', { cls: 'muted small' }, `و ${num(c.keywords.length - words.length)} عبارت دیگر`)),
      !c.skip && el('p', { cls: 'small' }, `صفحهٔ هدف (${c.url_status}): `, el('bdi', { cls: 'url' }, c.target_label.replace(/^https?:\/\/[^/]+/, '') || '/')),
      c.bucket !== 'brand' && el('div', { cls: 'row' }, !c.skip && el('button', { cls: 'btn', onclick: () => brief(c) }, c.stage === 'brief' ? 'دیدن بریف' : 'بریف این صفحه'), rename('بردن به دستهٔ دیگر', [c.id], c.group, 'انتقال'))));
  };

  /** خط‌های اتصال بعد از چیده شدن کارت‌ها کشیده می‌شوند؛ در صفحهٔ باریک ستون‌ها زیر هم‌اند و خط لازم نیست. */
  const wire = () => {
    const box = tree.getBoundingClientRect(), at = (n) => n.getBoundingClientRect();
    wires.setAttribute('width', box.width); wires.setAttribute('height', box.height);
    if (!box.width || at(left).right > at(root).left) return wires.replaceChildren();
    const join = (from, to, cls) => {
      const a = at(from), b = at(to), x1 = a.left - box.left, y1 = a.top - box.top + Math.min(a.height / 2, 34), x2 = b.right - box.left, y2 = b.top - box.top + Math.min(b.height / 2, 34), mid = (x1 + x2) / 2;
      return SVG('path', { d: `M${x1} ${y1}C${mid} ${y1} ${mid} ${y2} ${x2} ${y2}`, class: cls });
    };
    const cats = [...left.querySelectorAll('.cat')], mine = left.querySelector('[aria-pressed=true]');
    return wires.replaceChildren(...cats.filter((n) => n !== mine).map((n) => join(root, n, n.classList.contains('working') ? 'busy' : '')), ...(mine ? [join(root, mine, 'on'), ...[...right.querySelectorAll('.page')].map((n) => join(mine, n, 'on'))] : []));
  };
  function draw() {
    left.replaceChildren(...(all ? groups : groups.slice(0, FIRST)).map(category), groups.length > FIRST ? el('button', { type: 'button', cls: 'link small', onclick: () => { all = !all; draw(); } }, all ? 'نمایش کمتر' : `${num(groups.length - FIRST)} دستهٔ دیگر`) : '');
    const mine = now.clusters.map((id) => by.get(id)).sort((a, b) => (b.volume || 0) - (a.volume || 0) || b.impressions - a.impressions);
    right.replaceChildren(el('div', { cls: 'about-cat' }, el('h3', {}, now.name), el('p', { cls: 'muted small' }, `${size(now)}، ${num(now.keywords)} عبارت`),
      el('div', { cls: 'row' }, el('button', { type: 'button', cls: 'link small', onclick: () => table(now.name) }, 'دیدن در جدول'), mine.some((c) => c.bucket !== 'brand') && rename('تغییر نام دسته', now.clusters, now.name, 'ذخیره'))),
    ...mine.slice(0, pages).map(page), mine.length > pages ? el('button', { type: 'button', cls: 'link small', onclick: () => { pages += 60; draw(); } }, `${num(mine.length - pages)} صفحهٔ دیگر`) : '');
    requestAnimationFrame(wire);
  }
  new ResizeObserver(wire).observe(tree);
  // ستون صفحه‌ها هنگام پیمایش ثابت می‌ماند، پس خط‌ها هم باید جابه‌جا شوند
  let queued = false, shown = false;
  const follow = () => {
    if (tree.isConnected) shown = true; else if (shown) return removeEventListener('scroll', follow);
    if (!queued) { queued = true; requestAnimationFrame(() => { queued = false; wire(); }); }
    return undefined;
  };
  addEventListener('scroll', follow, { passive: true });
  draw();
  // دسته‌های خودکار فقط واژهٔ مشترک را می‌بینند؛ وقتی خیلی خرد شده‌اند، مدل بهتر دسته‌بندی می‌کند
  const scattered = groups.length > 8 && groups.filter((g) => g.clusters.length === 1).length * 2 > groups.length;
  return el('section', { cls: 'panel atlas' }, el('header', {}, el('div', {}, el('h2', {}, 'روی چه دسته‌هایی کار می‌شود؟'), el('p', {}, said)), legend),
    scattered && el('div', { cls: 'notice row spread' }, el('span', { cls: 'small' }, 'این دسته‌ها فقط از واژه‌های مشترک ساخته شده‌اند و پراکنده‌اند. مدل می‌تواند خوشه‌ها را در چند دستهٔ اصلی جا بدهد.'), sort),
    el('p', { cls: 'muted small' }, 'درازای نوار، تعداد صفحه‌های دسته است و رنگ آن مرحلهٔ کار. روی هر دسته بزنید تا صفحه‌هایش باز شود.'), names, tree);
}
