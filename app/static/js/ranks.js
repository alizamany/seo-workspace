import { ago, api, approve, busy, csv, day, digits, el, field, go, num, pageLink, range, shortUrl, signed, table, toast } from './core.js';
import { BANDS, climb, ranked, stacks } from './charts.js';
import { openBrief } from './flow.js';
import { act as bank } from './keywords.js';

const LEVEL = { bad: ['افت', 'strong'], todo: ['کار لازم', 'mid'], wait: ['زیر نظر', ''], good: ['خوب', 'done'] };
// هر دسته یک جواب کوتاه به یک پرسش است؛ دستهٔ خالی نشان داده نمی‌شود
const FILTERS = [['all', 'همه', () => true], ['act', 'کار لازم', (r) => ['bad', 'todo'].includes(r.step.level)], ['down', 'بدتر شده', (r) => ['down', 'lost'].includes(r.move)], ['up', 'بهتر شده', (r) => ['up', 'new'].includes(r.move)],
  ['less', 'نمایش کمتر', (r) => r.move === 'less'], ['near', 'نزدیک صفحهٔ اول', (r) => r.band === 2], ['first', 'صفحهٔ اول', (r) => r.band < 2]];
const DONE = { links: 'لینک داخلی اضافه شد', review: 'صفحه بررسی و اصلاح شد', title: 'Title و Meta عوض شد', drop: 'افت بررسی و متن اصلاح شد', cannibal: 'صفحهٔ اصلی این کلمه مشخص شد' };
const ORDER = [['work', 'مهم‌ترین کار'], ['now', 'جایگاه'], ['change', 'بیشترین تغییر'], ['seen', 'نمایش'], ['name', 'نام']];
const SHOWN = 25;

const spot = (m) => (m.impressions ? num(m.position) : '–');
const was = (value) => el('span', { cls: 'muted small' }, ` از ${value}`);
/** تغییر با کلمه گفته می‌شود، نه فقط با رنگ؛ در جایگاه، عدد کوچک‌تر بهتر است و علامت منفی گمراه می‌کند. */
const changed = (r) => ({
  up: () => el('span', { cls: 'up' }, `${num(r.delta)} بهتر`), down: () => el('span', { cls: 'down' }, `${num(-r.delta)} بدتر`), new: () => el('span', { cls: 'up' }, 'تازه دیده شد'), lost: () => el('span', { cls: 'down' }, 'از نتیجه‌ها رفت'),
  less: () => 'نمایش کمتر', more: () => 'نمایش بیشتر', same: () => 'ثابت', few: () => 'دادهٔ کم',
})[r.move]();
/** شمار صفحهٔ اول با کلیک نمی‌خواند. turn تغییری است که بین دو دوره افتاده و مقایسه‌شان را بی‌معنا می‌کند. */
const doubt = (way, turn = null) => (turn ? `این دو دوره را با شمار صفحهٔ اول مقایسه نکنید: تغییر ${day(turn.day || turn.date)} بینشان است و ${turn.reading === 'google' ? 'احتمالاً از شمارش گوگل است' : 'شاید از شمارش گوگل باشد'}، نه از رتبهٔ سایت. کلیک معیار مطمئن‌تری است.`
  : `کلمه‌های صفحهٔ اول خیلی ${way === 'up' ? 'بیشتر' : 'کمتر'} شده‌اند، ولی کلیکشان به این اندازه ${way === 'up' ? 'بیشتر' : 'کمتر'} نشده است. شاید فقط شمارش گوگل عوض شده باشد، نه رتبه؛ کلیک معیار مطمئن‌تری است.`);
const fewer = ({ words, clicks: [before, now], demand }, year = false) => `نمایش ${num(words)} کلمه بیش از ۴۰٪ کم شده، ولی جایگاهشان نیفتاده است. ${demand === false ? `کلیکشان هم به این اندازه کم نشده (${num(before)} به ${num(now)})؛ پس شاید گوگل نمایش‌های پایین نتیجه‌ها را کمتر شمرده باشد، نه اینکه جست‌وجوی این کلمه‌ها کم شده باشد.`
  : `${demand ? `کلیکشان هم از ${num(before)} به ${num(now)} رسیده؛ ` : ''}علت معمولاً ${year ? 'تقاضای کمتر' : 'فصل یا تقاضا'}ست، نه رتبه.`}`;
const told = (text) => digits(text).replace(/\{(\d{4}-\d\d-\d\d)\}/g, (_, date) => day(date));

export async function ranks(place, problems = []) {
  const { root, project, state, params } = place, { slug } = project, memory = `ranks-${slug}`;
  const chosen = params.with || localStorage.getItem(memory) || '';
  const data = await api('GET', `/api/projects/${slug}/ranks?with=${encodeURIComponent(chosen)}`);
  const edit = state.user.role !== 'viewer', live = edit && !data.sample && data.gsc;
  const act = (action, body = {}) => api('POST', `/api/projects/${slug}/ranks/${action}`, body);
  const again = async (errors) => { if (!root.isConnected) return; const y = scrollY; await ranks(place, errors); scrollTo(0, y); };

  // ---------- گرفتن رتبه‌ها ----------
  const work = el('div', { 'aria-live': 'polite' });
  const refresh = async (said = 'خواندن کلمه‌ها و رتبه‌ها از سرچ کنسول') => {
    work.replaceChildren(el('section', { cls: 'panel' }, el('p', {}, `${said}. کلمهٔ تازه تاریخچهٔ ۱۶ ماهه هم می‌گیرد و چند ثانیه طول می‌کشد.`), el('div', { cls: 'progress' }, el('i', { style: 'width:45%' }))));
    work.scrollIntoView({ block: 'nearest' });
    let errors = [];
    try { errors = (await act('refresh')).errors; } catch (error) { errors = [error.message]; }
    await again(errors);
    return !errors.length;
  };

  // ---------- فهرست کلمه‌ها ----------
  const put = async (body) => {
    const { added } = await act('add', body);
    if (!added) return void toast('این کلمه‌ها همین حالا در فهرست‌اند.');
    toast(`${num(added)} کلمه اضافه شد.`);
    return live ? refresh('گرفتن رتبهٔ کلمه‌های تازه') : again();
  };
  const words = el('textarea', { rows: 3, placeholder: 'خرید کفش کوهنوردی | /product-category/hiking-shoes/' });
  const byHand = el('div', { cls: 'form' }, field('هر خط یک کلمه. اگر می‌دانید کدام صفحه باید برایش رتبه بگیرد، بعد از | بنویسید', words),
    el('div', {}, el('button', { cls: 'btn', onclick: busy(async () => { if (!words.value.trim()) { words.focus(); throw new Error('دست‌کم یک کلمه بنویسید.'); } await put({ text: words.value }); }) }, 'افزودن کلمه‌ها')));
  const offers = live && data.suggest.length > 0 && el('div', {}, el('h3', {}, 'از کیورد مپ'), el('p', { cls: 'muted small', style: 'margin:.1rem 0 .5rem' }, 'کلمهٔ اصلی صفحه‌هایی که هنوز رتبه‌شان را زیر نظر ندارید.'),
    el('div', { cls: 'pills' }, data.suggest.map((s) => el('button', { cls: 'pick', 'aria-label': `افزودن ${s.keyword}`, onclick: busy(() => put({ items: [s] })) }, `+ ${s.keyword}`, el('span', {}, s.impressions ? `${num(s.impressions)} نمایش` : `حجم ${num(s.volume)}`)))),
    data.suggest.length > 1 && el('p', { style: 'margin-top:.6rem' }, el('button', { cls: 'btn', onclick: busy(() => put({ items: data.suggest })) }, `افزودن هر ${num(data.suggest.length)} کلمه`)));
  const trackers = data.trackers.length > 0 && el('div', {}, el('h3', {}, 'از «پایش حضور در گوگل» سئو سیگنال'), el('p', { cls: 'muted small', style: 'margin:.1rem 0 .5rem' }, 'فهرست هر روز با سئو سیگنال یکی می‌شود و سهمیه مصرف نمی‌کند. برداشتن تیک چیزی را آنجا عوض نمی‌کند.'),
    el('div', { cls: 'checks' }, data.trackers.map((t) => el('label', {}, el('input', { type: 'checkbox', checked: t.on, disabled: !live, onchange: async (e) => {
      const { checked } = e.target;
      try { await act('follow', { id: t.id, on: checked }); await (checked ? refresh('گرفتن رتبهٔ کلمه‌های این پایش') : again()); } catch (error) { e.target.checked = !checked; toast(error.message); }
    } }), el('span', {}, t.name, el('span', { cls: 'muted small' }, `، ${num(t.keywords)} کلمه`))))));
  const signal = !data.trackers.length && (data.signal ? 'برای این سایت در سئو سیگنال پایشی نیست. اگر بسازید، کلمه‌هایش خودش به این فهرست می‌آید.' : [el('a', { href: '#/connections' }, 'سئو سیگنال را وصل کنید'), ' تا کلمه‌هایی که آنجا پایش می‌کنید خودش بیاید.']);
  const manage = [trackers, signal && el('p', { cls: 'muted' }, signal), offers, live && el('div', {}, el('h3', {}, 'دستی'), byHand),
    data.off > 0 && live && el('p', { cls: 'muted small' }, `${num(data.off)} کلمهٔ سئو سیگنال را از این فهرست برداشته‌اید. `, el('button', { cls: 'link', onclick: busy(async () => { await act('restore'); await refresh('برگرداندن کلمه‌ها'); }) }, 'برگرداندن'))].filter(Boolean);

  const notices = [data.sample && el('div', { cls: 'notice' }, `این پروژه نمونه است؛ کلمه‌ها و عددهایش ساختگی‌اند و «امروز» آن ${day(data.today)} حساب می‌شود.`),
    problems.length > 0 ? el('div', { cls: 'notice bad' }, problems.map((p) => el('p', {}, p))) : data.error && el('div', { cls: 'notice bad' }, el('p', {}, `آخرین به‌روزرسانی کامل نشد: ${data.error}`)),
    data.quiet === 'now' && el('div', { cls: 'notice bad' }, 'در ۲۸ روز اخیر نمایش همهٔ کلمه‌ها با هم تقریباً صفر شده است. این افت رتبهٔ تک‌تک کلمه‌ها نیست؛ اول باز شدن سایت، ایندکس و خود سرچ کنسول را بررسی کنید.'),
    data.quiet === 'before' && el('div', { cls: 'notice' }, 'در دورهٔ مقایسه تقریباً نمایشی ثبت نشده است (قطعی اینترنت، سایت یا داده)، پس تغییرها حساب نمی‌شوند. دورهٔ دیگری را انتخاب کنید.')];

  if (!data.rows.length) {
    const first = live && !data.at && !problems.length && (data.signal || data.waiting > 0);
    root.replaceChildren(...[...notices, work, el('section', { cls: 'panel' }, el('h2', {}, !data.gsc ? 'سرچ کنسول وصل نیست' : data.waiting ? `${num(data.waiting)} کلمه منتظر اولین عدد` : first ? 'اولین بار است' : 'هنوز کلمهٔ هدفی نیست'),
      el('p', { style: 'margin:.3rem 0 1rem;max-width:85ch' }, !data.gsc ? 'جایگاه کلمه‌ها از سرچ کنسول خوانده می‌شود. بعد از وصل کردن آن، کلمه‌ها با ۱۶ ماه تاریخچه اینجا می‌آیند.' : 'چند کلمه‌ای را که برای کسب‌وکار مهم‌اند اینجا زیر نظر بگیرید: هر روز معلوم می‌شود کجا هستند، چه عوض شده و کار بعدی چیست.'),
      live && data.waiting > 0 && !first && el('button', { cls: 'btn main', onclick: busy(() => refresh()) }, 'گرفتن رتبه‌ها'), edit && el('div', { cls: 'sorts' }, manage))].filter(Boolean));
    if (first) await refresh('خواندن کلمه‌های سئو سیگنال و رتبه‌ها از سرچ کنسول');
    return undefined;
  }

  // ---------- کار بعدی هر کلمه ----------
  const pack = (playbook, more) => () => go(slug, 'pack', { playbook, ...more });
  const tools = (r) => {
    const read = r.home && ['بررسی صفحه', busy(async () => { await api('POST', `/api/projects/${slug}/review/add`, { text: r.home }); go(slug, 'review', { url: r.home }); })];
    const all = { review: read, title: r.home && ['بهبود Title و Meta', pack('page-review', { url: r.home })], drop: ['بررسی علت افت با مدل', pack('query-drop', { query: r.keyword })], cannibal: ['انتخاب صفحهٔ اصلی با مدل', pack('cannibalization', { query: r.keyword })], links: r.home && ['لینک‌های پیشنهادی', () => go(slug, 'links', { target: r.home, from: 'ranks' })],
      reportage: r.home && ['رپورتاژ', () => go(slug, 'reportage', { url: r.home, keyword: r.keyword })], brief: r.cluster && ['ساخت بریف', () => openBrief(slug, r.cluster)], follow: ['دیدن در پیگیری', () => go(slug, 'follow', { page: r.step.page })],
      map: live && ['افزودن به کیورد مپ', busy(async () => { await bank(slug, 'add', { source: 'tracker', items: [{ keyword: r.keyword }] }); toast('به بانک کلمات اضافه شد و در کیورد مپ خوشه گرفت.'); await again(); })],
      accept: live && ['همین صفحه هدف باشد', busy(async () => { await act('change', { id: r.key, page: r.page.url }); toast('صفحهٔ هدف عوض شد.'); await again(); })], unlist: live && ['برداشتن از رتبه‌ها', busy(() => unlist(r))], open_map: ['باز کردن کیورد مپ', () => go(slug, 'map')], year: data.baselines.year && data.baseline !== 'year' && ['مقایسه با سال قبل', () => compare('year')] };
    return r.step.do.map((code) => all[code]).filter(Boolean);
  };
  const buttons = (r, box) => {
    if (!edit) return [];
    const done = r.home && ['bad', 'todo'].includes(r.step.level) && r.step.do.find((code) => DONE[code]);
    return [...tools(r).map(([title, to], i) => el('button', { cls: i ? 'link small' : 'btn', 'aria-label': `${title}: ${r.keyword}`, onclick: to }, title)), done && el('button', { cls: 'link small', onclick: () => finish(r, box, DONE[done]) }, 'انجام دادم')];
  };
  const unlist = async (r) => {
    if (!await approve('برداشتن از رتبه‌ها', { facts: [['کلمه', r.keyword]], note: 'فقط از این فهرست برداشته می‌شود؛ در سئو سیگنال و بانک کلمات می‌ماند.', ok: 'برداشتن' })) return;
    await act('remove', { ids: [r.key] });
    toast('از رتبه‌ها برداشته شد.');
    await again();
  };
  const finish = (r, box, text) => {
    const at = el('input', { type: 'date', value: data.today, max: data.today }), note = el('input', { value: text, maxlength: 1000 });
    box.replaceChildren(el('div', { cls: 'finish' }, field('تاریخ', at), field('چه کاری انجام شد؟', note),
      el('button', { cls: 'btn main', onclick: busy(async () => { await api('POST', `/api/projects/${slug}/actions`, { url: r.home, status: 'done', done_at: at.value, note: note.value }); toast('ثبت شد. اثرش بعد از دو هفته دیده می‌شود.'); await again(); }) }, 'ثبت'), el('button', { cls: 'btn', onclick: () => box.replaceChildren() }, 'انصراف')));
    note.focus();
  };

  // ---------- جزئیات یک کلمه ----------
  const detail = (r, d) => {
    const marks = [...d.marks, ...d.turns.map((t) => ({ date: t.day, text: `کلمه‌های زیادی یک‌باره با هم ${t.change < 0 ? 'پایین' : 'بالا'} رفتند` }))].sort((a, b) => a.date.localeCompare(b.date));
    const extra = el('div'), plot = el('div', { cls: 'plot' }), METRICS = [['position', 'جایگاه'], ['impressions', 'نمایش'], ['clicks', 'کلیک']];
    const pick = el('div', { cls: 'seg', role: 'group', 'aria-label': 'سنجهٔ نمودار' }, METRICS.map(([key, title]) => el('button', { type: 'button', 'data-key': key, onclick: () => draw(key) }, title)));
    const draw = (key) => { for (const b of pick.children) b.setAttribute('aria-pressed', String(b.dataset.key === key)); plot.replaceChildren(climb(d.weeks, key, marks)); };
    if (d.weeks.length > 1) draw('position');
    const pct = (p) => (p?.impressions ? `${num(p.share)}٪` : '–'), two = (now, before) => el('span', {}, el('strong', {}, now), was(before));
    const pages = d.found.length > 0 && el('section', {}, el('h3', {}, 'صفحه‌هایی که برای این کلمه دیده می‌شوند'), el('p', { cls: 'muted small' }, '۲۸ روز اخیر، از ۲۸ روز پیش از آن.'), table([{ title: 'صفحه', cell: (p) => el('span', {}, pageLink(p.url, p.label), d.target && p.url === d.target && [' ', el('span', { cls: 'tag' }, 'هدف')]) }, { title: 'سهم نمایش', n: 1, cell: (p) => two(pct(p), pct(p.before)) }, { title: 'جایگاه', n: 1, cell: (p) => two(spot(p), p.before ? spot(p.before) : '–') }, { title: 'کلیک', n: 1, cell: (p) => two(num(p.clicks), num(p.before?.clicks || 0)) }], d.found));
    const facts = [['حجم ماهانه', r.volume ? num(r.volume) : 'نامشخص'], d.best && ['بهترین هفته', `جایگاه ${num(d.best.position)}، هفتهٔ ${day(d.best.date)}`], r.cluster && ['در کیورد مپ', `${r.cluster.name} (${r.cluster.section})`], ['صفحهٔ هدف', d.target ? shortUrl(d.found.find((p) => p.url === d.target)?.label || d.target) : 'مشخص نشده'],
      ['از کجا آمد', [r.from.length && 'سئو سیگنال', r.hand && 'افزودهٔ خودتان'].filter(Boolean).join(' و ')]].filter(Boolean);
    const page = el('input', { dir: 'ltr', value: d.own, placeholder: '/product-category/example/' });
    return [el('div', { cls: 'todo-next' }, el('p', {}, told(r.step.why), r.step.until && el('span', { cls: 'muted' }, ` بررسی بعدی ${day(r.step.until)}.`)), el('div', { cls: 'row' }, buttons(r, extra)), extra),
      d.weeks.length > 1 && el('section', {}, el('header', { cls: 'row spread' }, el('h3', {}, 'مسیر هفته‌به‌هفته'), pick), plot, marks.length > 0 && el('p', { cls: 'marked small muted' }, el('i', { 'aria-hidden': 'true' }), marks.map((m) => `${day(m.date)}: ${m.text}`).join('، ')),
        el('details', { cls: 'small' }, el('summary', {}, 'عددهای هر هفته'), table([{ title: 'هفته از', cell: (w) => day(w.date) }, { title: 'جایگاه', n: 1, cell: spot }, { title: 'نمایش', n: 1, cell: (w) => num(w.impressions) }, { title: 'کلیک', n: 1, cell: (w) => num(w.clicks) }, { title: 'CTR', n: 1, cell: (w) => (w.impressions ? `${num(w.ctr)}٪` : '–') }], [...d.weeks].reverse()))),
      el('div', { cls: 'two' }, pages || el('p', { cls: 'muted' }, 'در دو ماه اخیر صفحه‌ای برای این کلمه دیده نشده است.'), el('section', {}, el('h3', {}, 'دربارهٔ این کلمه'), el('dl', { cls: 'facts' }, facts.map(([name, value]) => el('div', {}, el('dt', {}, name), el('dd', {}, value)))))),
      live && el('div', { cls: 'tune' }, el('div', { cls: 'row inline' }, field('صفحه‌ای که باید رتبه بگیرد', page), el('button', { cls: 'btn', onclick: busy(async () => { await act('change', { id: r.key, page: page.value }); toast('ذخیره شد.'); await again(); }) }, 'ذخیره')),
        el('div', {}, el('button', { cls: 'link small', onclick: busy(() => unlist(r)) }, 'برداشتن از رتبه‌ها')))].filter(Boolean);
  };

  const row = (r) => {
    const inside = el('div', { cls: 'inner' }), under = el('tr', { hidden: true, id: `word-${r.key}` }, el('td', { colspan: 7 }, inside)), first = edit && tools(r)[0];
    const open = async (on) => {
      under.hidden = !on;
      place.open = on ? r.key : '';
      name.setAttribute('aria-expanded', String(on));
      if (!on || inside.firstChild) return;
      inside.replaceChildren(el('p', { cls: 'muted' }, 'در حال خواندن'));
      try { inside.replaceChildren(...detail(r, await api('GET', `/api/projects/${slug}/ranks/word?id=${encodeURIComponent(r.key)}&with=${data.baseline}`))); } catch (error) { inside.replaceChildren(el('p', { cls: 'down' }, error.message)); }
    };
    const name = el('button', { cls: 'link word', 'aria-expanded': 'false', 'aria-controls': under.id, onclick: () => open(under.hidden) }, el('bdi', {}, r.keyword));
    const pair = (now, before) => [el('strong', {}, now), known && was(before)];
    const main = el('tr', {}, el('td', {}, name, r.page && el('div', { cls: 'small' }, pageLink(r.page.url, r.page.label))), el('td', { cls: 'n' }, el('div', {}, pair(spot(r.now), spot(r.before))), known && el('div', { cls: 'small' }, changed(r))), el('td', { cls: 'trail' }, ranked(r.trend)),
      el('td', { cls: 'n extra' }, pair(num(r.now.impressions), num(r.before.impressions))), el('td', { cls: 'n extra' }, pair(num(r.now.clicks), num(r.before.clicks))),
      el('td', { cls: 'n reach' }, r.gain > 0 && r.step.level !== 'good' ? num(r.gain) : '–'),
      el('td', { cls: 'todo' }, el('span', { cls: `tag ${LEVEL[r.step.level][1]}` }, LEVEL[r.step.level][0]), told(r.step.title), el('div', { cls: 'small acts-in' }, first && el('button', { cls: 'link', 'aria-label': `${first[0]}: ${r.keyword}`, onclick: first[1] }, first[0]), el('button', { cls: 'link quiet', 'aria-label': `چرا و جزئیات ${r.keyword}`, onclick: () => open(under.hidden) }, 'چرا؟'))));
    return { key: r.key, nodes: [main, under], open: () => open(true) };
  };

  // ---------- نمای کلی ----------
  const compare = (key) => { localStorage.setItem(memory, key); go(slug, 'ranks', { with: key }); };
  const all = data.rows.length, first = (counts) => counts[0] + counts[1], known = Boolean(data.before), ago28 = data.baselines[data.baseline];
  const select = el('select', { 'aria-label': 'مقایسه با', onchange: (e) => compare(e.target.value) }, Object.entries(data.baselines).map(([key, title]) => el('option', { value: key, selected: key === data.baseline }, `مقایسه با ${title}`)));
  const ladder = el('ol', { cls: 'ladder', 'aria-label': 'پراکندگی کلمه‌ها در نتیجه‌های گوگل' }, data.bands.map((title, i) => el('li', {}, el('strong', {}, num(data.now[i])), el('i', { style: `--n:${data.now[i] / all}` }), el('span', {}, title), known && el('small', { cls: 'muted' }, `قبلاً ${num(data.before[i])}`))));
  const legend = data.bands.slice(0, 3).map((title, i) => el('span', { cls: 'key tint' }, el('i', { style: `background:${BANDS[i]}` }), title));
  // تغییر یک‌باره‌ای که همان روز در سایت‌های دیگر هم رخ داده، یا کلیک را عوض نکرده، معمولاً از گوگل است نه از سایت
  const READING = { google: (t) => ` همان روز در ${t.same.join(' و ')} هم همین تغییر هست؛ پس احتمالاً از شمارش یا نتیجه‌های گوگل است، نه از کار روی این سایت.`,
    count: () => ' کلیک به این اندازه عوض نشده است؛ پس شاید فقط شمارش گوگل عوض شده باشد، نه رتبه.',
    check: () => [' ببینید آن روزها در سایت چه عوض شده و ', el('a', { href: 'https://status.search.google.com/', target: '_blank', rel: 'noreferrer' }, 'گوگل چه به‌روزرسانی‌ای داشته است'), '.'] };
  const { turns } = data, unsure = turns.filter((t) => t.reading !== 'check'), between = unsure.filter((t) => (t.day || t.date) > data.spans.before[0] && (t.day || t.date) <= data.spans.now[1]);
  const lasting = turns.length > 0 && el('div', { cls: 'small few' }, el('strong', {}, turns.length > 1 ? 'تغییرهای ماندگار (خط‌چین‌ها)' : 'بزرگ‌ترین تغییر ماندگار (خط‌چین)'), el('ul', { cls: 'turns' }, turns.map((t) => el('li', {},
    `${t.day ? `${day(t.day)}، یک‌باره` : `از هفتهٔ ${day(t.date)}، کم‌کم`}: کلمه‌های صفحهٔ اول از حدود ${num(t.before)} به حدود ${num(t.after)}؛ کلیک هفتگی از ${num(t.clicks[0])} به ${num(t.clicks[1])}.`, READING[t.reading](t)))),
    edit && unsure.length > 0 && el('p', {}, `تغییر ${unsure.map((t) => day(t.day || t.date)).join(' و ')} را در گزارش کارفرما افت یا رشد ننویسید.`));
  const chart = data.weeks.length > 3 && el('div', { style: 'margin-top:1.4rem' }, el('header', { cls: 'row spread' }, el('h3', {}, 'هفته به هفته، چند کلمه بالا بوده'), el('div', { cls: 'legend small' }, legend)), el('div', { cls: 'plot' }, stacks(data.weeks, data.bands, turns)), lasting,
    el('details', { cls: 'small', style: 'margin-top:.6rem' }, el('summary', {}, 'عددهای هر هفته'), table([{ title: 'هفته از', cell: (w) => day(w.date) }, ...data.bands.slice(0, 4).map((title, i) => ({ title, n: 1, cell: (w) => (w.blank ? 'بدون داده' : num(w.counts[i])) })), { title: 'کلیک', n: 1, cell: (w) => num(w.clicks) }], [...data.weeks].reverse())));
  const less = known && data.fewer && el('p', { cls: 'small few' }, fewer(data.fewer, data.baseline === 'year'), data.fewer.demand !== false && data.baselines.year && data.baseline !== 'year' && [' ', el('button', { cls: 'link', onclick: () => compare('year') }, 'مقایسه با سال قبل')]);
  // دو تغییر در جهت عکس هم، بین دو دوره، همدیگر را خنثی می‌کنند
  const crossed = known && between.length === 1 ? between[0] : null, unclear = Boolean(crossed || data.flat);
  const flat = unclear && el('p', { cls: 'few', style: 'margin:0 0 1rem' }, doubt(data.flat, crossed));

  // ---------- جدول ----------
  const shown = FILTERS.map(([key, title, fits]) => [key, title, data.rows.filter(fits)]).filter(([key, , rows]) => key === 'all' || rows.length && rows.length < all), asked = !place.landed && data.rows.find((r) => [r.key, r.keyword].includes(params.word));
  if (asked) { place.top = asked.key; place.open = asked.key; }
  const pills = el('div', { cls: 'pills tabset', role: 'group', 'aria-label': 'دستهٔ کلمه‌ها' }), box = el('div');
  const find = el('input', { type: 'search', placeholder: 'پیدا کردن کلمه یا صفحه', 'aria-label': 'پیدا کردن کلمه یا صفحه', value: place.find || '', oninput: () => { place.find = find.value; place.top = ''; draw(); } });
  const sort = el('select', { 'aria-label': 'ترتیب', onchange: () => { place.sort = sort.value; place.top = ''; draw(); } }, ORDER.map(([key, title]) => el('option', { value: key, selected: key === place.sort }, `ترتیب: ${title}`)));
  const by = { now: (r) => r.now.position ?? 999, change: (r) => (r.move === 'lost' || r.move === 'new' ? -50 : -Math.abs(r.delta || 0)), seen: (r) => -r.now.impressions };
  let whole = false;
  const draw = () => {
    if (!shown.some(([key]) => key === place.filter)) place.filter = 'all';
    pills.replaceChildren(...shown.map(([key, title, rows]) => el('button', { cls: 'pick', 'aria-pressed': String(key === place.filter), onclick: () => { place.filter = key; place.top = ''; draw(); } }, title, el('span', {}, num(rows.length)))));
    const text = find.value.trim().toLowerCase(), kind = sort.value;
    const rows = shown.find(([key]) => key === place.filter)[2].filter((r) => `${r.keyword} ${r.page?.label || ''}`.toLowerCase().includes(text));
    if (by[kind]) rows.sort((a, b) => by[kind](a) - by[kind](b)); else if (kind === 'name') rows.sort((a, b) => a.keyword.localeCompare(b.keyword, 'fa'));
    if (place.top) rows.sort((a, b) => (b.key === place.top) - (a.key === place.top));
    const made = (whole ? rows : rows.slice(0, SHOWN)).map(row);
    box.replaceChildren(rows.length ? el('div', { cls: 'table' }, el('table', { cls: 'words' }, el('thead', {}, el('tr', {}, ['کلمه و صفحه‌اش', 'جایگاه', '۱۲ هفتهٔ اخیر', 'نمایش', 'کلیک', 'در دسترس', 'وضعیت و کار بعدی'].map((title, i) => el('th', { scope: 'col', cls: [null, 'n', 'trail', 'n extra', 'n extra', 'n reach', null][i] }, title)))), el('tbody', {}, made.flatMap((m) => m.nodes)))) : el('p', { cls: 'muted' }, 'کلمه‌ای با این مشخصات نیست.'),
      rows.length > SHOWN && !whole ? el('button', { cls: 'btn', style: 'margin-top:.8rem', onclick: () => { whole = true; draw(); } }, `نمایش هر ${num(rows.length)} کلمه`) : '');
    made.find((m) => m.key === place.open)?.open();
  };
  draw();

  const manager = live && manage.length > 0 && el('details', { cls: 'panel' }, el('summary', {}, el('strong', {}, 'کم و زیاد کردن کلمه‌ها')), el('div', { cls: 'sorts' }, manage));
  const COLUMNS = [['keyword', (r) => r.keyword], ['page', (r) => r.page?.url], ['position', (r) => r.now.position], ['position_before', (r) => r.before.position], ['impressions', (r) => r.now.impressions], ['impressions_before', (r) => r.before.impressions], ['clicks', (r) => r.now.clicks], ['clicks_before', (r) => r.before.clicks],
    ['volume', (r) => r.volume], ['next_step', (r) => r.step.title], ['why', (r) => r.step.why.replace(/[{}\u2066\u2069]/g, '')], ['clicks_within_reach', (r) => r.gain]].map(([title, raw]) => ({ title, raw }));
  const source = `جایگاه، میانگین بالاترین نتیجهٔ سایت در سرچ کنسول است${data.land ? `، فقط جست‌وجوهای ${data.land}` : ''}، همهٔ دستگاه‌ها، نه جست‌وجوی زنده.${data.only ? ' داشبورد همهٔ کشورها را می‌شمارد، برای همین عدد یک عبارت آنجا کمی فرق دارد.' : ''}${data.trackers.length ? ' سئو سیگنال همهٔ صفحه‌های سایت را با هم میانگین می‌گیرد، برای همین عددش کمی بدتر است.' : ''}`;
  root.replaceChildren(...[...notices, work, data.waiting > 0 && live && el('div', { cls: 'notice' }, `${num(data.waiting)} کلمه هنوز عدد ندارد. `, el('button', { cls: 'link', onclick: busy(() => refresh()) }, 'گرفتن رتبه‌ها')),
    el('section', { cls: 'panel' }, el('header', {}, el('div', {}, el('h2', {}, `${num(first(data.now))} از ${num(all)} کلمهٔ هدف در صفحهٔ اول است`), el('p', {}, known ? (first(data.now) === first(data.before) ? `${ago28} هم همین تعداد بود.` : [`${ago28} `, el('strong', { cls: unclear ? null : first(data.now) < first(data.before) ? 'down' : 'up' }, num(first(data.before))), ' کلمه بود.']) : 'برای این بازه دورهٔ مقایسه نیست.', ` همهٔ کلمه‌ها با هم ${num(data.clicks.now)} کلیک گرفته‌اند`, known ? `؛ قبلاً ${num(data.clicks.before)}.` : '.'), el('p', { cls: 'muted small' }, `${range(data.spans.now)}${known ? ` در برابر ${range(data.spans.before)}` : ''}`)),
      el('div', { cls: 'row inline' }, select, live && el('button', { cls: 'btn', onclick: busy(async () => { if (await refresh()) toast('رتبه‌ها تازه شد.'); }) }, 'به‌روزرسانی'), el('button', { cls: 'link small', onclick: () => csv(`ranks-${slug}`, COLUMNS, data.rows) }, 'خروجی CSV'))),
    flat, ladder, chart, less, el('p', { cls: 'muted small', style: 'margin-top:.9rem;max-width:110ch' }, source, !data.sample && data.at && ` آخرین به‌روزرسانی ${ago(data.at)}${data.auto ? '؛ هر روز خودکار تازه می‌شود' : ''}.`)),
    el('section', { cls: 'panel' }, el('header', {}, el('div', {}, el('h2', {}, 'کلمه‌ها'), el('p', { cls: 'muted small' }, '«در دسترس» برآورد کلیک بیشتری است که در ۲۸ روز می‌شود گرفت، اگر کلمه به جایگاه بهتر بعدی برسد.')), el('div', { cls: 'row inline' }, find, sort, manager && el('button', { cls: 'btn', onclick: () => { manager.open = true; manager.scrollIntoView({ block: 'start', behavior: 'smooth' }); } }, 'افزودن کلمه'))), pills, box),
    manager].filter(Boolean));
  if (asked) { place.landed = true; document.getElementById(`word-${asked.key}`)?.previousSibling.scrollIntoView({ block: 'center' }); }
  return undefined;
}

/** پنل داشبورد: همان کلمه‌ها در دو دوره‌ای که بالای داشبورد انتخاب شده است. */
export function ranksPanel(project, data) {
  if (!data?.words) return '';
  const { slug } = project, all = () => go(slug, 'ranks'), open = el('button', { cls: 'link small', onclick: all }, data.ready ? `همهٔ ${num(data.ready)} کلمه` : 'باز کردن رتبه‌ها');
  if (!data.ready) return el('section', { cls: 'panel' }, el('header', {}, el('h2', {}, 'رتبهٔ کلمه‌های هدف'), open), el('p', { cls: 'muted' }, 'برای این دوره هنوز رتبه‌ای گرفته نشده است.'));
  const first = (counts) => counts[0] + counts[1], known = Boolean(data.before);
  const list = (title, rows, empty) => el('div', {}, el('h3', {}, title), rows.length ? el('ul', { cls: 'moves' }, rows.map((r) => el('li', {}, el('button', { cls: 'link q', onclick: () => go(slug, 'ranks', { word: r.key }) }, el('bdi', {}, r.keyword)), el('span', {}, el('strong', {}, spot(r.now)), was(spot(r.before)))))) : el('p', { cls: 'muted small' }, empty));
  return el('section', { cls: 'panel' }, el('header', {}, el('div', {}, el('h2', {}, 'رتبهٔ کلمه‌های هدف'), el('p', {}, `${num(first(data.now))} از ${num(data.ready)} کلمه در صفحهٔ اول است`, known && ` (دورهٔ قبل ${num(first(data.before))})`, ` و همهٔ کلمه‌ها با هم ${num(data.clicks.now)} کلیک گرفته‌اند`, known && ` (دورهٔ قبل ${num(data.clicks.before)})`, '.', data.only && el('small', { cls: 'muted' }, ` فقط جست‌وجوهای ${data.only}؛ بقیهٔ داشبورد همهٔ کشورهاست.`))), open),
    el('ol', { cls: 'ladder' }, data.bands.map((title, i) => el('li', {}, el('strong', {}, num(data.now[i])), el('i', { style: `--n:${data.now[i] / data.ready}` }), el('span', {}, title), known && el('small', { cls: 'muted' }, `قبلاً ${num(data.before[i])}`)))),
    known && el('div', { cls: 'two', style: 'margin-top:1.2rem' }, list('بهتر شده', data.up, 'در این دوره کلمه‌ای به‌روشنی بهتر نشده است.'), list('بدتر شده', data.down, 'در این دوره کلمه‌ای به‌روشنی بدتر نشده است.')),
    data.flat && el('p', { cls: 'small few' }, doubt(data.flat), ' ', el('button', { cls: 'link', onclick: all }, 'دیدن در رتبه‌ها')), known && data.fewer && el('p', { cls: 'small few' }, fewer(data.fewer)));
}
