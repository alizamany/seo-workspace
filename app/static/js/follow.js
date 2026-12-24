import { ago, api, approve, busy, csv, day, digits, el, field, go, listing, num, pageLink, shortUrl, table, toast } from './core.js';
import { climb } from './charts.js';

const LEVEL = { bad: ['مشکل', 'strong'], todo: ['کار لازم', 'mid'], wait: ['در انتظار', ''], good: ['رو به راه', 'done'] };
const FILTERS = [['act', 'نیاز به کار', ['bad', 'todo']], ['wait', 'در انتظار گوگل', ['wait']], ['good', 'رو به راه', ['good']], ['all', 'همه', ['bad', 'todo', 'wait', 'good']]];
// هر پله یعنی چه و ابزار در آن چه می‌کند؛ برای کسی که هنوز صفحه‌ای زیر نظر ندارد
const MEANING = ['صفحه را مثل یک بازدیدکننده باز می‌کند و ۴۰۴، noindex، canonical و robots.txt را می‌بیند.', 'از سرچ کنسول می‌پرسد گوگل صفحه را خوانده و ایندکس کرده است یا نه.', 'نشان می‌دهد صفحه برای کدام عبارت‌ها و در چه جایگاهی دیده می‌شود.',
  'برای نزدیک شدن به بالا، لینک داخلی، عبارت جاافتاده یا رپورتاژ پیشنهاد می‌دهد.', 'اگر جایگاه خوب است ولی کلیک کم، Title و Meta را بررسی می‌کند.'];
const DONE = { links: 'لینک داخلی اضافه شد', revise: 'متن صفحه اصلاح شد', review: 'صفحه بررسی و اصلاح شد', cannibal: 'صفحهٔ اصلی این عبارت مشخص شد' };
const PER_CALL = 20, PER_LOOK = 3, SHOWN = 12;

/** تاریخ‌های داخل متن کار بعدی به شکل {2026-01-31} می‌رسند. */
const told = (text) => digits(text).replace(/\{(\d{4}-\d\d-\d\d)\}/g, (_, date) => day(date));
const since = (r) => (r.about === 'unknown' ? `تاریخ انتشار نامشخص، ${r.age ? `${num(r.age)} روز` : 'از امروز'} زیر نظر` : `${r.age ? `${r.about === 'old' ? 'بیش از ' : ''}${num(r.age)} روز از انتشار` : 'امروز منتشر شد'}${r.about === 'seen' ? ' (تقریبی)' : ''}`);
/** آدرس وسط جملهٔ فارسی، چپ‌به‌راست. */
const mixed = (text) => text.split(/(https?:\/\/\S+)/).map((part, i) => (i % 2 ? el('bdi', { cls: 'url' }, part) : part));
const outer = (href, text, cls = 'link') => el('a', { cls, href, target: '_blank', rel: 'noreferrer' }, text);
const parts = (list, size) => Array.from({ length: Math.ceil(list.length / size) }, (_, i) => list.slice(i * size, (i + 1) * size));

export async function follow(place, problems = []) {
  const { root, project, state, params } = place, { slug } = project;
  const data = await api('GET', `/api/projects/${slug}/follow`);
  const edit = state.user.role !== 'viewer', live = edit && !data.sample;
  const act = (action, body = {}) => api('POST', `/api/projects/${slug}/follow/${action}`, body);
  const again = async (errors) => { if (!root.isConnected) return; const y = scrollY; await follow(place, errors); scrollTo(0, y); };

  // ---------- گرفتن وضعیت تازه، چندتا چندتا ----------
  const work = el('div', { 'aria-live': 'polite' });
  const check = async (ids, look, before = []) => {
    const bar = el('i', { style: 'width:0' }), said = el('p', {}), errors = [...before];
    const steps = [...(data.gsc ? parts(ids, PER_CALL) : []).map((part) => ['numbers', part, 'گرفتن نمایش و جایگاه از سرچ کنسول']), ...parts(look, PER_LOOK).map((part, i) => ['inspect', part, `بررسی ایندکس و سلامت صفحه‌ها: ${num(Math.min(look.length, (i + 1) * PER_LOOK))} از ${num(look.length)}`])];
    work.replaceChildren(el('section', { cls: 'panel' }, said, el('div', { cls: 'progress' }, bar)));
    work.scrollIntoView({ block: 'nearest' });
    for (const [i, [action, part, text]] of steps.entries()) {
      if (!root.isConnected) return;
      said.textContent = text;
      bar.style.width = `${((i + 0.5) / steps.length) * 100}%`;
      try { errors.push(...(await act(action, { ids: part })).errors || []); } catch (error) { errors.push(error.message); }
    }
    await again([...new Set(errors)]);
    return !errors.length;
  };
  // صفحه‌ای که تازه بررسی شده دوباره باز نمی‌شود؛ برای یک صفحهٔ مشخص، «بررسی همین صفحه» در جزئیات هست
  const refresh = busy(async () => {
    const due = data.rows.filter((r) => r.due).map((r) => r.key);
    if (!due.length && !data.gsc) return toast('همهٔ صفحه‌ها تازه بررسی شده‌اند. برای بررسی دوبارهٔ یک صفحه، «جزئیات» آن را باز کنید.');
    const fine = await check(data.rows.map((r) => r.key), due);
    return fine && toast(due.length ? 'بررسی تمام شد.' : 'عددها تازه شد. ایندکس صفحه‌ها تازه بررسی شده بود؛ برای بررسی دوبارهٔ یک صفحه، «جزئیات» آن را باز کنید.');
  });

  // ---------- افزودن صفحه ----------
  const add = async (body) => {
    const { added, skipped } = await act('add', body);
    if (!added.length && !skipped.length) return void toast('این صفحه‌ها همین حالا زیر نظرند.');
    if (added.length) toast(`${num(added.length)} صفحه اضافه شد.`);
    return live && added.length ? check(added, added, skipped) : again(skipped);
  };
  const urls = el('textarea', { rows: 3, dir: 'ltr', placeholder: '/product-category/example/ | عبارت اصلی' }), when = el('input', { type: 'date', max: data.today });
  const form = el('div', { cls: 'form' }, field('آدرس صفحه‌ها، هر خط یکی. عبارت اصلی را می‌توانید بعد از | بنویسید', urls), el('div', { cls: 'pair' }, el('label', {}, el('span', {}, 'تاریخ انتشار'), when, el('small', { cls: 'muted' }, 'اگر خالی بماند، از اولین نمایش در گوگل حدس زده می‌شود.'))),
    el('div', {}, el('button', { cls: 'btn main', onclick: busy(async () => { if (!urls.value.trim()) { urls.focus(); throw new Error('آدرس دست‌کم یک صفحه را بنویسید.'); } await add({ text: urls.value, since: when.value }); }) }, 'زیر نظر گرفتن')));
  const offer = (items, title, about, folded) => el(folded ? 'details' : 'section', { cls: 'panel' }, folded && el('summary', {}, el('strong', {}, title), el('span', { cls: 'muted small' }, ` (${num(items.length)} صفحه)`)),
    el('header', { style: folded && 'margin-top:.6rem' }, el('div', {}, !folded && el('h2', {}, title), el('p', { cls: 'muted small' }, about)), items.length > 1 && el('button', { cls: 'btn', onclick: busy(() => add({ items, from: items[0].from })) }, `افزودن هر ${num(items.length)} صفحه`)),
    el('ul', { cls: 'decide' }, items.map((i) => el('li', {}, el('div', {}, i.name && el('strong', {}, i.name), el('div', {}, pageLink(i.url, i.label)), el('p', { cls: 'muted small' }, i.since ? `انتشار ${day(i.since)}` : i.impressions ? `${num(i.impressions)} نمایش در دورهٔ اخیر` : 'در «بررسی سایت» آماده دیده شد')),
      el('button', { cls: 'btn', 'aria-label': `زیر نظر گرفتن ${i.name || i.label}`, onclick: busy(() => add({ items: [i], from: i.from })) }, 'زیر نظر بگیر')))));
  const fetched = el('div');
  const recent = data.wordpress && live && el('button', { cls: 'link small', onclick: busy(async () => {
    const { items } = await act('recent');
    fetched.replaceChildren(items.length ? offer(items, 'تازه‌ترین صفحه‌های وردپرس', 'با تاریخ دقیق انتشار؛ چیزی در سایت عوض نمی‌شود.') : el('p', { cls: 'muted' }, 'صفحهٔ تازه‌ای که زیر نظر نباشد پیدا نشد.'));
    fetched.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
  }) }, 'گرفتن تازه‌ترین صفحه‌ها از وردپرس');
  const adder = edit && el('details', { cls: 'panel', open: !data.rows.length && !data.suggest.length }, el('summary', {}, el('strong', {}, 'افزودن صفحه‌ای که قبلاً منتشر شده')), el('div', { style: 'margin-top:.8rem' }, form, recent && el('p', { style: 'margin-top:.7rem' }, recent)));
  const suggested = edit && data.suggest.length > 0 && offer(data.suggest, 'این صفحه‌ها تازه‌اند؛ زیر نظر بگیریم؟', data.gsc ? 'در دورهٔ اخیر برای اولین بار در گوگل دیده شده‌اند یا در سایت آماده‌اند.' : 'در «بررسی سایت» آماده دیده شده‌اند.', data.rows.length > 0);

  const notices = [data.sample && el('div', { cls: 'notice' }, `داده‌های این پروژه نمونه است و «امروز» آن ${day(data.today)} حساب می‌شود.`),
    !data.gsc && el('div', { cls: 'notice' }, 'سرچ کنسول به این پروژه وصل نیست، پس فقط سالم بودن صفحه‌ها بررسی می‌شود، نه ایندکس و جایگاه. ', edit && el('button', { cls: 'link', onclick: () => go(slug, 'launch', { step: project.mode === 'new' && 'gsc' }) }, 'وصل کردن سرچ کنسول')),
    data.blocked && el('div', { cls: 'notice' }, el('p', {}, 'سایت به ابزار اجازهٔ باز کردن صفحه‌ها را نداده است.', data.gsc && ' ایندکس و جایگاه از سرچ کنسول می‌آید و درست است؛ فقط noindex، canonical و ۴۰۴ دیده نمی‌شود.'), data.ip && el('p', { cls: 'small' }, 'از مدیر هاست بخواهید این IP را در فایروال مجاز کند: ', el('bdi', { cls: 'url' }, data.ip))),
    problems.length > 0 && el('div', { cls: 'notice bad' }, problems.map((p) => el('p', {}, mixed(p))))];

  if (!data.rows.length) {
    return root.replaceChildren(...[...notices, work, el('section', { cls: 'panel' }, el('h2', {}, 'هنوز صفحه‌ای زیر نظر نیست'), el('p', { style: 'margin:.3rem 0 1rem;max-width:85ch' }, 'هر صفحه‌ای که از ابزار منتشر کنید یا «خودم منتشر کردم» بزنید خودش اینجا می‌آید و این پنج پله را طی می‌کند. صفحه‌هایی را که قبلاً منتشر شده‌اند خودتان اضافه کنید.'),
      el('ol', { cls: 'steps-in' }, data.rungs.map((title, i) => el('li', {}, el('strong', {}, title), el('span', { cls: 'muted' }, `: ${MEANING[i]}`))))), suggested, adder, fetched].filter(Boolean));
  }

  // ---------- یک صفحه ----------
  const read = (r) => busy(async () => { await api('POST', `/api/projects/${slug}/review/add`, { text: r.url }); go(slug, 'review', { url: r.url }); });
  const pack = (playbook, more) => () => go(slug, 'pack', { playbook, ...more });
  const fix = (r) => () => go(slug, 'content', { id: r.cluster, page: r.key, step: params.step });
  /** کارهای پیشنهادی همان وضعیت؛ اولی دکمهٔ اصلی است. */
  const tools = (r, open) => {
    const review = ['برنامهٔ اصلاح صفحه', pack('page-review', { url: r.url })];
    const all = { open: ['باز کردن صفحه', r.url], date: ['نوشتن تاریخ انتشار', () => open(true, true)], edit: r.edit && ['ویرایش در وردپرس', r.edit], check: live && ['بررسی دوباره', busy(() => check([r.key], [r.key]))], gsc: r.gsc_link && ['باز کردن در سرچ کنسول', r.gsc_link], links: data.gsc && ['لینک‌های پیشنهادی', () => go(slug, 'links', { target: r.url })],
      revise: r.text ? ['اصلاح متن با مدل', fix(r)] : review, review, reportage: ['رپورتاژ', () => go(slug, 'reportage', { url: r.url, keyword: r.primary })], cannibal: ['انتخاب صفحهٔ اصلی', pack('cannibalization', { query: r.primary })], content: r.text && ['برگرداندن متن قبلی', () => go(slug, 'content', { id: r.cluster })], launch: ['وصل کردن سرچ کنسول', () => go(slug, 'launch', { step: project.mode === 'new' && 'gsc' })] };
    const names = new Set();
    return r.step.do.map((code) => all[code]).filter((t) => t && !names.has(t[0]) && names.add(t[0]));
  };
  const buttons = (r, extra, open) => {
    if (!edit) return [];
    const change = (body, said) => busy(async () => { await act('change', { id: r.key, ...body }); toast(said); await again(); });
    const work = r.step.do.find((code) => DONE[code]), need = ['bad', 'todo'].includes(r.step.level) && !r.step.do.includes('check') && data.gsc;
    return [...tools(r, open).map(([title, to], i) => (typeof to === 'string' ? outer(to, title, i ? 'link small' : 'btn') : el('button', { cls: i ? 'link small' : 'btn', 'aria-label': `${title}: ${r.name}`, onclick: to }, title))),
      r.step.do.includes('gsc') && live && el('button', { cls: 'link small', onclick: change({ asked: true }, 'ثبت شد. تا یک هفته منتظر گوگل می‌مانیم.') }, 'درخواست ایندکس دادم'),
      need && work && el('button', { cls: 'link small', onclick: () => finish(r, extra, DONE[work]) }, 'انجام دادم')];
  };
  const finish = (r, box, text) => {
    const at = el('input', { type: 'date', value: data.today, max: data.today }), note = el('input', { value: text, maxlength: 1000 });
    box.replaceChildren(el('div', { cls: 'finish' }, field('تاریخ', at), field('چه کاری انجام شد؟', note),
      el('button', { cls: 'btn main', onclick: busy(async () => { await api('POST', `/api/projects/${slug}/actions`, { url: r.url, status: 'done', done_at: at.value, note: note.value }); toast('ثبت شد. اثرش بعد از دو هفته دیده می‌شود.'); await again(); }) }, 'ثبت'), el('button', { cls: 'btn', onclick: () => box.replaceChildren() }, 'انصراف')));
    note.focus();
  };

  const row = (r) => {
    const extra = el('div'), inside = el('div', { cls: 'inner', hidden: true, id: `page-${r.key}` });
    const more = el('button', { cls: 'link small', 'aria-expanded': 'false', 'aria-controls': inside.id, 'aria-label': `جزئیات ${r.name}`, onclick: () => open(inside.hidden) }, 'جزئیات');
    const open = async (on, date) => {
      inside.hidden = !on;
      more.setAttribute('aria-expanded', String(on));
      more.textContent = on ? 'بستن جزئیات' : 'جزئیات';
      if (on && !inside.firstChild) {
        inside.replaceChildren(el('p', { cls: 'muted' }, 'در حال خواندن'));
        try { inside.replaceChildren(...detail(r, await api('GET', `/api/projects/${slug}/follow/${r.key}`))); } catch (error) { inside.replaceChildren(el('p', { cls: 'down' }, error.message)); }
      }
      if (date) inside.querySelector('.tune input')?.focus();
    };
    const seen = r.numbers?.impressions > 0, spot = r.position !== null ? `جایگاه ${num(r.position)}` : r.main && `بیشتر برای «${r.main.keyword}»`;
    const node = el('li', {}, el('div', { cls: 'who' }, el('strong', {}, r.name), el('div', {}, pageLink(r.url, r.label)), el('p', { cls: 'muted small' }, since(r), r.primary && r.primary !== r.name && `، عبارت اصلی «${r.primary}»`)),
      el('div', { cls: 'at' }, el('div', { cls: 'rungs', 'aria-hidden': 'true' }, data.rungs.map((_, i) => el('i', { cls: r.there && i <= r.rung ? 'on' : null }))), el('strong', {}, r.there ? data.rungs[r.rung] : 'در سایت باز نشد'), seen && [spot && el('p', { cls: 'small' }, spot), el('p', { cls: 'muted small' }, `${num(r.numbers.impressions)} نمایش، ${num(r.numbers.clicks)} کلیک`)], el('p', {}, more)),
      el('div', { cls: 'todo-next' }, el('p', {}, el('span', { cls: `tag ${LEVEL[r.step.level][1]}` }, LEVEL[r.step.level][0]), ' ', el('strong', {}, told(r.step.title))), el('p', { cls: 'small' }, told(r.step.why), r.step.until && el('span', { cls: 'muted' }, ` بررسی بعدی ${day(r.step.until)}.`)),
        el('div', { cls: 'row' }, buttons(r, extra, open)), extra), inside);
    return { node, open: () => open(true) };
  };

  /** هر چه برای تصمیم دربارهٔ یک صفحه لازم است: مسیر، عبارت‌ها، نظر گوگل و تاریخچه. */
  const detail = (r, d) => {
    const weeks = d.weeks.filter((w) => w.impressions), marks = d.log.filter((l) => l.work);
    const plot = el('div', { cls: 'plot' }), METRICS = [['position', 'جایگاه'], ['impressions', 'نمایش'], ['clicks', 'کلیک']];
    const pick = el('div', { cls: 'seg', role: 'group', 'aria-label': 'سنجهٔ نمودار' }, METRICS.map(([key, title]) => el('button', { type: 'button', 'data-key': key, onclick: () => draw(key) }, title)));
    const draw = (key) => { for (const b of pick.children) b.setAttribute('aria-pressed', String(b.dataset.key === key)); plot.replaceChildren(climb(d.weeks, key, marks)); };
    if (weeks.length > 1) draw('position');
    const chart = weeks.length > 1 && el('section', {}, el('header', { cls: 'row spread' }, el('h3', {}, 'مسیر هفته‌به‌هفته'), pick), plot, marks.length > 0 && el('p', { cls: 'marked small muted' }, el('i', { 'aria-hidden': 'true' }), marks.map((m) => `${day(m.date)}: ${m.text}`).join('، ')),
      el('details', { cls: 'small' }, el('summary', {}, 'عددهای هر هفته'), table([{ title: 'هفته از', cell: (w) => day(w.date) }, { title: 'جایگاه', n: 1, cell: (w) => num(w.position) }, { title: 'نمایش', n: 1, cell: (w) => num(w.impressions) }, { title: 'کلیک', n: 1, cell: (w) => num(w.clicks) }, { title: 'CTR', n: 1, cell: (w) => (w.impressions ? `${num(w.ctr)}٪` : '–') }], [...d.weeks].reverse())));
    const columns = [{ title: 'عبارت', cell: (w) => el('span', {}, el('bdi', { cls: 'q' }, w.keyword), w.main && [' ', el('span', { cls: 'tag' }, 'اصلی')]), raw: (w) => w.keyword }, { title: 'نمایش', n: 1, cell: (w) => num(w.impressions), raw: (w) => w.impressions }, { title: 'کلیک', n: 1, cell: (w) => num(w.clicks), raw: (w) => w.clicks },
      { title: 'CTR', n: 1, cell: (w) => `${num(w.ctr)}٪`, raw: (w) => w.ctr }, { title: 'جایگاه', n: 1, cell: (w) => num(w.position), raw: (w) => w.position }, d.has_text && { title: 'در متن', cell: (w) => el('span', { cls: w.here ? 'up' : 'down' }, w.here ? 'هست' : 'نیست'), raw: (w) => (w.here ? 'هست' : 'نیست') }].filter(Boolean);
    const words = d.words.length > 0 && el('section', {}, el('h3', {}, 'گوگل صفحه را برای این عبارت‌ها نشان می‌دهد'), listing(columns, d.words, { empty: '', name: `follow-${slug}-queries`, step: 8 }),
      d.missing.length > 0 && el('p', { cls: 'small few' }, 'نمایش می‌گیرند ولی جوابشان در متن نیست: ', d.missing.map((w) => `«${w}»`).join('، '), '. ', edit && r.text && el('button', { cls: 'link', onclick: fix(r) }, 'اضافه کردن به متن')),
      !d.has_text && edit && el('p', { cls: 'muted small', style: 'margin-top:.5rem' }, 'متن این صفحه در ابزار نیست، پس معلوم نیست کدام عبارت در آن آمده است. ', el('button', { cls: 'link', onclick: read(r) }, 'خواندن متن صفحه')));
    const { index, live: out } = d, blank = (value) => value || 'هنوز بررسی نشده';
    const facts = [data.gsc && ['ایندکس', blank(index.title), index.coverage && index.state !== 'indexed' && el('bdi', { dir: 'ltr', cls: 'muted small' }, index.coverage)], data.gsc && ['آخرین بازدید گوگل', index.crawled ? day(index.crawled.slice(0, 10)) : index.state ? 'هنوز نیامده' : blank('')],
      index.canonical && ['صفحه‌ای که گوگل اصلی می‌داند', shortUrl(index.canonical)], index.listed !== null && index.listed !== undefined && ['در نقشهٔ سایت', index.listed ? 'هست' : 'نیست'], ['از بیرون', out ? (out.state === 'ok' && !out.fault ? 'درست باز می‌شود' : out.code ? `کد ${out.code}` : 'مشکل دارد') : blank('')], ['آخرین بررسی', r.checked_at ? (data.sample ? day(r.checked_at.slice(0, 10)) : ago(r.checked_at)) : 'هنوز نه'], ['چطور آمد', d.source]].filter(Boolean);
    const known = el('section', {}, el('h3', {}, 'وضعیت صفحه'), el('dl', { cls: 'facts' }, facts.map(([name, ...value]) => el('div', {}, el('dt', {}, name), el('dd', {}, value.filter(Boolean).map((v) => el('div', {}, v)))))), index.error && el('p', { cls: 'small down' }, index.error));
    const history = el('section', {}, el('h3', {}, 'تاریخچه'), el('ul', { cls: 'log' }, d.log.map((l) => el('li', {}, el('span', { cls: 'muted' }, day(l.date)), el('span', {}, l.text)))), d.effect && el('p', { cls: 'small' }, 'اثر به‌روزرسانی: ', el('strong', {}, d.effect.text)));
    return [chart || (data.gsc && el('p', { cls: 'muted' }, 'نمودار وقتی می‌آید که صفحه دست‌کم دو هفته در گوگل دیده شده باشد.')), words, el('div', { cls: 'two' }, known, history), edit && settings(r, d)].filter(Boolean);
  };
  const settings = (r, d) => {
    const at = el('input', { type: 'date', value: r.since, max: data.today }), word = el('input', { value: r.primary, placeholder: 'عبارتی که صفحه برایش نوشته شده' });
    const save = busy(async () => {
      const body = { ...(at.value !== r.since && { since: at.value }), ...(word.value.trim() !== r.primary && { keyword: word.value }) };
      if (!Object.keys(body).length) return toast('چیزی عوض نشده بود.');
      await act('change', { id: r.key, ...body });
      toast('ذخیره شد.');
      return live && data.gsc ? check([r.key], []) : again();
    });
    return el('div', { cls: 'tune' }, el('div', { cls: 'row inline' }, field('تاریخ انتشار', at), field('عبارت اصلی', word), el('button', { cls: 'btn', onclick: save }, 'ذخیره')),
      el('div', { cls: 'row' }, live && el('button', { cls: 'link small', onclick: busy(() => check([r.key], [r.key])) }, 'بررسی همین صفحه'), data.gsc && el('button', { cls: 'link small', onclick: read(r) }, 'بررسی کامل صفحه'), d.asked && el('button', { cls: 'link small', onclick: busy(async () => { await act('change', { id: r.key, asked: false }); await again(); }) }, 'درخواست ایندکس نداده‌ام'),
        el('button', { cls: 'link small', onclick: busy(async () => {
          if (!await approve('برداشتن از پیگیری', { facts: [['صفحه', r.name]], note: 'فقط از این فهرست برداشته می‌شود و در سایت چیزی عوض نمی‌شود. اگر دوباره منتشرش کنید خودش برمی‌گردد.', ok: 'برداشتن' })) return;
          await act('remove', { id: r.key });
          toast('از پیگیری برداشته شد.');
          await again();
        }) }, 'برداشتن از پیگیری')));
  };

  // ---------- فهرست ----------
  const count = (levels) => data.rows.filter((r) => levels.includes(r.step.level)).length;
  const shown = FILTERS.filter(([key, , levels]) => key === 'all' || count(levels)), asked = data.rows.find((r) => r.key === params.page);
  let filter = place.filter && shown.some(([key]) => key === place.filter) ? place.filter : asked ? 'all' : shown[0][0], limit = SHOWN;
  const pills = el('div', { cls: 'pills tabset', role: 'group', 'aria-label': 'وضعیت صفحه‌ها' }), box = el('div');
  const draw = () => {
    place.filter = filter;
    const levels = FILTERS.find(([key]) => key === filter)[2], rows = data.rows.filter((r) => levels.includes(r.step.level));
    if (asked && filter === 'all') rows.sort((a, b) => (b === asked) - (a === asked));
    pills.replaceChildren(...shown.map(([key, title, own]) => el('button', { cls: 'pick', 'aria-pressed': String(key === filter), onclick: () => { filter = key; limit = SHOWN; draw(); } }, title, el('span', {}, num(count(own))))));
    const made = rows.slice(0, limit).map(row);
    box.replaceChildren(el('ul', { cls: 'watch' }, made.map((m) => m.node)), rows.length > limit ? el('button', { cls: 'btn', style: 'margin-top:.8rem', onclick: () => { limit += 20; draw(); } }, `نمایش بیشتر (${num(rows.length - limit)} صفحه)`) : '');
    if (asked && filter === 'all' && rows[0] === asked) made[0].open();
  };
  draw();
  const COLUMNS = [['page', (r) => r.name], ['url', (r) => r.url], ['published', (r) => r.since], ['days', (r) => r.age], ['stage', (r) => (r.there ? data.rungs[r.rung] : 'در سایت باز نشد')], ['keyword', (r) => r.primary], ['position', (r) => r.position], ['impressions_28d', (r) => r.numbers?.impressions], ['clicks_28d', (r) => r.numbers?.clicks], ['next_step', (r) => r.step.title], ['why', (r) => r.step.why.replace(/[{}\u2066\u2069]/g, '')]].map(([title, raw]) => ({ title, raw }));
  const newest = data.rows.reduce((last, r) => (r.checked_at > last ? r.checked_at : last), '');
  root.replaceChildren(...[...notices, work, el('section', { cls: 'panel' },
    el('header', {}, el('div', {}, el('h2', {}, `${num(data.rows.length)} صفحه زیر نظر`), el('p', { cls: 'muted small' }, !data.sample && (newest ? `آخرین بررسی ${ago(newest)}. ` : 'هنوز بررسی نشده است. '), data.gsc && !data.sample && (data.auto ? 'هر روز خودکار به‌روز می‌شود.' : 'به‌روزرسانی خودکار این پروژه خاموش است.'))),
      el('div', { cls: 'row' }, live && el('button', { cls: 'btn', onclick: refresh }, 'بررسی الان'), el('button', { cls: 'link small', onclick: () => csv(`follow-up-${slug}`, COLUMNS, data.rows) }, 'خروجی CSV'))),
    el('ol', { cls: 'ladder', 'aria-label': 'چند صفحه به هر پله رسیده‌اند' }, data.rungs.map((title, i) => { const n = data.rows.filter((r) => r.there && r.rung >= i).length; return el('li', {}, el('strong', {}, num(n)), el('i', { style: `--n:${n / data.rows.length}` }), el('span', {}, title)); }))),
  suggested, el('section', { cls: 'panel' }, pills, box), adder, fetched].filter(Boolean));
  if (asked && !place.landed) { place.landed = true; document.getElementById(`page-${asked.key}`)?.parentNode.scrollIntoView({ block: 'center' }); }
  return undefined;
}
