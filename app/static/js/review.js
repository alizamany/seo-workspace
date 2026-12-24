import { ago, api, busy, el, field, go, listing, num, pageLink, range, shortUrl, signed, table, toast } from './core.js';
import { trend } from './charts.js';

const LEVEL = { bad: ['مشکل', 'strong'], warn: ['بررسی شود', 'mid'], info: ['وضعیت', ''], good: ['فرصت یا رشد', ''] };

/** رقم‌ها فارسی می‌شوند، مگر متن آدرس یا تاریخ داشته باشد. */
const digits = (text) => (/\d-\d|[a-z]\//i.test(text) ? text : text.replace(/\d+(\.\d+)?/g, (n) => num(+n, 2)));

export const findings = (report, open) => el('ul', { cls: 'findings' }, report.findings.map((f) => el('li', {}, el('span', { cls: `tag ${LEVEL[f.level][1]}` }, LEVEL[f.level][0]),
  el('div', {}, el('strong', {}, digits(f.title)), f.meaning && el('p', {}, f.meaning), f.action && el('p', {}, el('b', {}, 'کار بعدی: '), f.action), el('p', { cls: 'small muted' }, digits(f.evidence),
    f.tab && open && [' ', el('button', { cls: 'link', onclick: () => open(f.tab) }, 'دیدن فهرست')])))));

export const SCOPES = { exact: 'فقط همین آدرس', under: 'با زیرصفحه‌ها' };
export const scopeTag = (page) => el('span', { cls: 'tag' }, SCOPES[page.under ? 'under' : 'exact']);

const pct = (now, before) => (before ? `${signed(((now - before) / before) * 100)}٪` : '–');
export const figures = (r) => el('div', { cls: 'figures flat' }, [['کلیک', 'clicks', ''], ['نمایش', 'impressions', ''], ['CTR', 'ctr', '٪'], ['جایگاه', 'position', '']].map(([title, key, suffix]) => {
  const now = r.current[key], before = r.previous[key];
  return el('div', {}, el('span', { cls: 'muted small' }, title), el('strong', {}, `${num(now)}${now === null ? '' : suffix}`),
    el('span', { cls: 'small muted' }, `قبل: ${num(before)}${suffix}`, (key === 'clicks' || key === 'impressions') && ` (${pct(now, before)})`));
}));

const was = (now, before) => el('span', {}, num(now), el('span', { cls: 'muted small' }, ` از ${num(before)}`));
const change = (r) => el('span', { cls: r.clicks_delta < 0 ? 'down' : r.clicks_delta > 0 ? 'up' : 'muted' }, signed(r.clicks_delta));
const compared = (first) => [first,
  { title: 'کلیک', n: 1, cell: (r) => was(r.clicks_cur, r.clicks_prev), raw: (r) => r.clicks_cur }, { title: 'تغییر', n: 1, cell: change, raw: (r) => r.clicks_delta },
  { title: 'نمایش', n: 1, cell: (r) => was(r.impr_cur, r.impr_prev), raw: (r) => r.impr_cur }, { title: 'CTR', n: 1, cell: (r) => (r.impr_cur ? `${num(r.ctr_cur)}٪` : '–'), raw: (r) => r.ctr_cur },
  { title: 'جایگاه', n: 1, cell: (r) => was(r.pos_cur, r.pos_prev), raw: (r) => r.pos_cur }, { title: 'سرنخ', cell: (r) => (r.clicks_delta < 0 ? el('span', { cls: 'small' }, r.hint) : ''), raw: (r) => (r.clicks_delta < 0 ? r.hint : '') }];
const WORDS = compared({ title: 'عبارت', cell: (r) => el('bdi', { cls: 'q' }, r.label), raw: (r) => r.label });
const PAGES = compared({ title: 'صفحه', cell: (r) => pageLink(r.url, r.label), raw: (r) => r.url });
const place = (p) => el('span', {}, `جایگاه ${num(p.position)}`, el('span', { cls: 'muted small' }, `، ${num(p.share)}٪ نمایش`));
const RIVALS = [{ title: 'عبارت', cell: (r) => el('bdi', { cls: 'q' }, r.query), raw: (r) => r.query }, { title: 'نمایش', n: 1, cell: (r) => num(r.impressions), raw: (r) => r.impressions },
  { title: 'این صفحه', cell: (r) => place(r.mine), raw: (r) => r.mine.position }, { title: 'صفحهٔ دیگر سایت', cell: (r) => el('span', {}, pageLink(r.other.url, r.other.label), r.others > 1 && el('span', { cls: 'muted small' }, ` و ${num(r.others - 1)} صفحهٔ دیگر`)), raw: (r) => r.other.url },
  { title: 'وضعیت آن', cell: (r) => place(r.other), raw: (r) => r.other.position }];
const TABS = { all: 'همه', losers: 'رو به افت', winners: 'رو به رشد', lost: 'حذف‌شده', new: 'تازه', near: 'جایگاه ۴ تا ۲۰', rivals: 'هم‌خوری' };

/** فهرست تب‌دار با جست‌وجو؛ open(tab) از بیرون هم تب را عوض می‌کند. */
function tabbed(title, sets, columns, name, note) {
  const keys = Object.keys(TABS).filter((k) => sets[k]);
  let current = keys.includes('losers') && sets.losers.length ? 'losers' : 'all';
  const search = el('input', { type: 'search', placeholder: 'جست‌وجو در فهرست', 'aria-label': 'جست‌وجو در فهرست', oninput: () => draw() });
  const pills = el('div', { cls: 'pills tabset' }), box = el('div');
  const draw = () => {
    const text = search.value.trim().toLowerCase();
    pills.replaceChildren(...keys.map((k) => el('button', { cls: 'pick', 'aria-pressed': String(k === current), onclick: () => { current = k; draw(); } }, `${TABS[k]} `, el('span', { cls: 'muted small' }, num(sets[k].length)))));
    box.replaceChildren(listing(current === 'rivals' ? RIVALS : columns, sets[current].filter((r) => !text || (r.label || r.query).toLowerCase().includes(text)), { empty: text ? 'موردی با این جست‌وجو نیست.' : 'موردی نیست.', name: `${name}-${current}`, step: 15 }));
  };
  draw();
  const node = el('section', { cls: 'panel' }, el('header', {}, el('h2', {}, title), search), pills, box, note && el('p', { cls: 'muted small', style: 'margin-top:.8rem' }, note));
  return { node, open: (key) => { current = key; search.value = ''; draw(); node.scrollIntoView({ block: 'start', behavior: 'smooth' }); } };
}

/** همهٔ جزئیات یک گزارش: نمودار، علت تغییر، عبارت‌ها و صفحه‌ها. */
export function detail(r, { name, started }) {
  const words = tabbed('عبارت‌های ورودی از گوگل', { ...r.groups, ...(r.rivals.length ? { rivals: r.rivals } : {}) }, WORDS, `${name}-queries`,
    `${r.count > r.groups.all.length + r.groups.lost.length ? `${num(r.count)} عبارت دیده شد و پرنمایش‌ترین‌ها اینجاست. ` : ''}فقط جست‌وجوی گوگل؛ ورودی مستقیم و شبکه‌های اجتماعی در سرچ کنسول نیست.`);
  const pages = r.pages && tabbed('صفحه‌های داخل این محدوده', r.pages, PAGES, `${name}-pages`);
  const plot = el('div', { cls: 'plot' });
  const metric = el('select', { 'aria-label': 'سنجهٔ نمودار', onchange: () => draw() }, [['clicks', 'کلیک هفتگی'], ['impressions', 'نمایش هفتگی']].map(([k, v]) => el('option', { value: k }, v)));
  const draw = () => plot.replaceChildren(trend(r.weeks, [], metric.value, started && { date: started, label: 'شروع کار سئو' }));
  if (r.weeks.length > 1) draw();
  const mini = (title, rows, cols) => rows.length > 0 && el('div', {}, el('h3', {}, title), table(cols, rows));
  const clicks = { title: 'کلیک', n: 1, cell: (x) => was(x.clicks_cur, x.clicks_prev) }, views = { title: 'نمایش', n: 1, cell: (x) => was(x.impr_cur, x.impr_prev) };
  const group = (title) => ({ title, cell: (x) => x.title });
  const total = r.current.clicks - r.previous.clicks;
  const why = el('section', { cls: 'panel' }, el('h2', {}, `تغییر ${signed(total)} کلیک از کجا آمده؟`),
    r.causes.length > 0 && table([{ title: 'علت محتمل', cell: (x) => x.title }, { title: 'عبارت', n: 1, cell: (x) => num(x.count) }, { title: 'تغییر کلیک', n: 1, cell: (x) => el('span', { cls: x.delta < 0 ? 'down' : 'up' }, signed(x.delta)) },
      { title: 'نمونه', cell: (x) => (x.examples.length ? x.examples.join('، ') : el('span', { cls: 'muted small' }, 'گوگل عبارت‌های کم‌جست‌وجو را برای حفظ حریم خصوصی پنهان می‌کند')) }], r.causes),
    el('div', { cls: 'three' }, r.splits.brand.length ? mini('برند و غیربرند', r.splits.brand, [group('گروه'), clicks, views]) : el('div', {}, el('h3', {}, 'برند و غیربرند'), el('p', { cls: 'muted small' }, 'نام‌های برند را در «زمینه و قوانین»، بخش تنظیمات، بنویسید تا جدا شوند.')),
      mini('دستگاه', r.splits.devices, [group('دستگاه'), clicks, views]),
      mini('جایگاه عبارت‌ها', r.splits.positions, [group('جایگاه'), { title: 'تعداد', n: 1, cell: (x) => was(x.count_cur, x.count_prev) }, { title: 'کلیک', n: 1, cell: (x) => num(x.clicks_cur) }])),
    el('p', { cls: 'muted small' }, 'جمع برند، دستگاه و جایگاه از کلیک کل کمتر است، چون گوگل در این تفکیک‌ها عبارت‌های پنهان را کم می‌کند.'));
  return { nodes: [why, words.node, pages && pages.node, r.weeks.length > 1 && el('section', { cls: 'panel' }, el('header', {}, el('h2', {}, 'روند'), metric), plot)].filter(Boolean), open: words.open };
}

const mark = (yes) => el('span', { cls: yes ? 'up' : 'down' }, yes ? 'هست' : 'نیست');
const COVER = [{ title: 'عبارت', cell: (r) => el('bdi', { cls: 'q' }, r.query), raw: (r) => r.query }, { title: 'نمایش', n: 1, cell: (r) => num(r.impressions), raw: (r) => r.impressions }, { title: 'جایگاه', n: 1, cell: (r) => num(r.position), raw: (r) => r.position },
  ...[['title', 'Title'], ['h1', 'H1'], ['heads', 'تیترهای دیگر'], ['body', 'متن']].map(([key, title]) => ({ title, cell: (r) => mark(r[key]), raw: (r) => (r[key] ? 'هست' : 'نیست') }))];

/** محتوای خود صفحه: یافته‌ها، عبارت‌هایی که در صفحه نیستند، و ساختار تیترها. */
function pageContent(c, name) {
  return el('details', { cls: 'full' }, el('summary', {}, el('strong', {}, 'محتوای صفحه: '), c.findings.length ? `${num(c.findings.length)} یافته` : 'ایراد روشنی دیده نشد', el('span', { cls: 'muted small' }, ` (${c.source === 'live' ? 'از آدرس زنده' : 'از کد چسبانده‌شده'}، ${ago(c.at)})`)),
    el('div', { cls: 'three' }, [['Title', c.title], ['Meta Description', c.meta]].map(([title, text]) => el('div', {}, el('h3', {}, title), el('p', { dir: 'auto' }, text || 'ندارد'), text && el('p', { cls: 'muted small' }, `${num(text.length)} نویسه`))),
      el('div', {}, el('h3', {}, 'در یک نگاه'), el('p', {}, `${num(c.words)} واژه، ${num(c.links)} لینک داخلی، ${num(c.images)} تصویر`), el('p', { cls: 'muted small' }, `اسکیما: ${c.schema.join('، ') || 'ندارد'}`))),
    findings({ findings: c.findings }),
    c.coverage.length > 0 && el('div', {}, el('h3', {}, 'عبارت‌های پرنمایش در صفحه هستند؟'), listing(COVER, c.coverage, { empty: '', name: `${name}-content`, step: 10 }), el('p', { cls: 'muted small' }, 'فقط بودن واژه‌ها سنجیده می‌شود. عبارتی را اضافه کنید که به نیت همین صفحه می‌خورد.')),
    c.heads.length > 0 && el('details', { style: 'margin-top:.8rem' }, el('summary', {}, `ساختار تیترها (${num(c.heads.length)})`), el('ul', { cls: 'heads' }, c.heads.map((h) => el('li', { style: `margin-inline-start:${(h.level - 1) * 1.2}rem` }, el('span', { cls: 'muted small' }, `H${h.level} `), h.text)))));
}

export async function review({ root, project, state, params = {} }) {
  const { slug } = project, edit = state.user.role !== 'viewer';
  const data = await api('GET', `/api/projects/${slug}/review`);
  const again = () => review({ root, project, state, params });
  // از «پیگیری» یا «رتبه‌ها» با یک آدرس مشخص آمده‌اند
  data.pages.sort((a, b) => (b.url === params.url) - (a.url === params.url));
  const act = (action, body) => api('POST', `/api/projects/${slug}/review/${action}`, body);
  const live = edit && state.mcp && project.gsc && !project.sample;
  const baseline = el('select', {}, Object.entries(data.baselines).map(([k, v]) => el('option', { value: k, selected: k === (data.baselines.start ? 'start' : 'previous') }, v)));
  const scope = el('select', {}, Object.entries(SCOPES).map(([k, v]) => el('option', { value: k }, v)));
  const lines = el('textarea', { rows: 3, dir: 'auto', placeholder: '/shop/example/ | افت کلیک از مهر' });
  const progress = el('span', { cls: 'small', 'aria-live': 'polite' });
  const add = async (text) => {
    const result = await act('add', { text });
    toast(result.skipped.length ? `این آدرس‌ها از سایت همین پروژه نیستند: ${result.skipped.join('، ')}` : `${num(result.added)} صفحه اضافه شد.`);
    await again();
  };
  const fetchAll = busy(async () => {
    const failed = [];
    for (const [i, page] of data.pages.entries()) {
      progress.textContent = `${num(i + 1)} از ${num(data.pages.length)}`;
      try { await act('fetch', { url: page.url, baseline: baseline.value }); } catch (error) { failed.push(error.message); }
    }
    await again();
    toast(failed.length ? `${num(failed.length)} صفحه خوانده نشد: ${failed[0]}` : 'بررسی صفحه‌ها کامل شد.');
  });

  const card = (page) => {
    const r = page.report, more = el('div', { cls: 'more' });
    // عبارت‌ها فقط با باز شدن گرفته می‌شوند
    let ready;
    const load = () => { ready ||= api('GET', `/api/projects/${slug}/review/detail?${new URLSearchParams({ url: page.url })}`).then(({ report }) => { const d = detail(report, { name: slug, started: data.work_started }); more.replaceChildren(...d.nodes); return d; }); return ready; };
    const box = r && el('details', { ontoggle: (e) => { if (e.currentTarget.open) load().catch((error) => toast(error.message)); } }, el('summary', {}, el('strong', {}, `همهٔ جزئیات: علت تغییر، ${num(r.count)} عبارت و روند`)), more);
    const show = async (tab) => { box.open = true; (await load()).open(tab); };
    const code = el('textarea', { rows: 4, dir: 'ltr', placeholder: '<!doctype html>…', 'aria-label': 'کد صفحه' });
    const paste = el('details', { cls: 'small', hidden: true }, el('summary', {}, 'چسباندن کد صفحه'), el('p', { style: 'margin:.4rem 0' }, 'صفحه را در مرورگر باز کنید، Ctrl+U (در مک Cmd+Option+U) را بزنید، همه را کپی کنید و اینجا بچسبانید.'), code,
      el('button', { cls: 'btn', style: 'margin-top:.5rem', onclick: busy(async () => { if (!code.value.trim()) return code.focus(); await act('content', { url: page.url, text: code.value }); toast('محتوای صفحه ذخیره شد.'); return again(); }) }, 'ذخیرهٔ محتوا'));
    const problem = el('p', { cls: 'down small', role: 'alert' });
    const read = edit && !page.under && el('div', { cls: 'reading' }, page.content && pageContent(page.content, slug),
      el('div', { cls: 'row small' }, !project.sample && el('button', { cls: page.content ? 'link' : 'btn', onclick: busy(async () => {
        problem.textContent = '';
        try { await act('content', { url: page.url }); } catch (error) { problem.textContent = error.message; paste.hidden = false; paste.open = true; return; }
        toast('محتوای صفحه خوانده شد.');
        await again();
      }) }, page.content ? 'خواندن دوبارهٔ محتوا' : 'خواندن محتوای صفحه'), !page.content && el('span', { cls: 'muted' }, 'Title، تیترها و متن را می‌خواند و با عبارت‌های سرچ کنسول می‌سنجد.'),
      el('button', { cls: 'link', onclick: () => { paste.hidden = false; paste.open = true; code.focus(); } }, 'چسباندن کد صفحه')), problem, paste);
    return el('section', { cls: 'panel' }, el('header', {}, el('h2', {}, pageLink(page.url.replace(/\*$/, ''), page.label), ' ', scopeTag(page)), el('div', { cls: 'row' },
      live && el('button', { cls: `btn${r ? '' : ' main'}`, onclick: busy(async () => { await act('fetch', { url: page.url, baseline: baseline.value }); await again(); }) }, r ? 'بررسی دوباره' : 'بررسی این صفحه'),
      r && edit && el('button', { cls: 'btn pack', onclick: () => go(slug, 'pack', { playbook: 'page-review', url: page.url }) }, page.answered ? 'دیدن برنامهٔ اصلاح' : 'گرفتن برنامهٔ اصلاح'),
      edit && el('button', { cls: 'link small', onclick: busy(async () => { await act('remove', { url: page.url }); await again(); }) }, 'حذف از فهرست'))),
    page.note && el('p', {}, `شرح مشکل: ${page.note}`),
    !r ? [el('p', { cls: 'muted', style: 'margin-bottom:.6rem' }, 'هنوز بررسی نشده است.'), read] : [
      el('p', { cls: 'muted small' }, `${range(r.span.current)}، در مقایسه با ${range(r.span.previous)} (${ago(r.at)})`),
      figures(r),
      findings(r, show),
      box, read,
      r.index.inspection_link && el('p', { cls: 'small', style: 'margin-top:.6rem' }, el('a', { href: r.index.inspection_link, target: '_blank', rel: 'noreferrer' }, 'باز کردن در سرچ کنسول'))]);
  };

  root.replaceChildren(
    !edit ? '' : !live && el('div', { cls: 'notice' }, project.sample ? 'پروژهٔ نمونه به سرچ کنسول وصل نیست.' : !project.gsc ? 'این پروژه سرچ کنسول ندارد. اگر دسترسی گرفته‌اید، در «زمینه و قوانین» آن را روشن کنید.' : ['MarketMetrik وصل نیست. ', el('a', { href: '#/connections' }, 'اتصال MarketMetrik')]) || '',
    !edit ? (data.pages.length ? '' : el('p', { cls: 'muted' }, 'هنوز صفحه‌ای بررسی نشده است.')) : el('section', { cls: 'panel form' }, el('h2', {}, 'صفحه‌های مشکل‌دار'), field('هر سطر یک آدرس؛ شرح مشکل را بعد از | بنویسید', lines),
      data.losing.length > 0 && el('div', { cls: 'ideas' }, el('span', { cls: 'small' }, 'بیشترین افت:'), data.losing.map((p) => el('button', { type: 'button', cls: 'pick', title: `افزودن ${p.label}`, onclick: busy(() => add(p.url)) }, shortUrl(p.label), ' ', el('bdi', { cls: 'down small', dir: 'ltr' }, signed(p.delta))))),
      el('div', { cls: 'row inline' }, el('button', { cls: 'btn', onclick: busy(() => add(scope.value === 'exact' ? lines.value : lines.value.split('\n').map((l) => l.replace(/^\s*([^|\s]+?)\/*\**(\s*(\|.*)?)$/, '$1/*$2')).join('\n'))) }, 'افزودن به فهرست'), el('label', { cls: 'row' }, 'محدوده', scope),
        live && data.pages.length > 0 && [el('label', { cls: 'row' }, 'مقایسه با', baseline), el('button', { cls: 'btn main', onclick: fetchAll }, 'بررسی همهٔ صفحه‌ها'), progress])),
    ...data.pages.map(card));
}
