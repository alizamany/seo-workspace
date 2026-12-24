import { api, busy, copy, el, field, go, num, toast } from './core.js';
import { openBrief, openPage } from './flow.js';
import { chooser } from './models.js';

const jalali = (iso) => new Date(`${iso}T12:00:00`).toLocaleDateString('fa-IR', { weekday: 'short', day: 'numeric', month: 'long' });
const TAG = { brief: '', text: 'mid', review: 'mid', ready: 'mid', draft: '', scheduled: '', live: 'done' };
export const stateTag = (r) => el('span', { cls: `tag ${TAG[r.state]}` }, r.state_title);

/** تقویم محتوا و بریف‌ها: صفحه‌های فروش و بلاگ دو مسیر جدا دارند و کنار هم جلو می‌روند. */
export async function briefs({ root, project, state, params }) {
  const { slug } = project;
  const data = await api('GET', `/api/projects/${slug}/calendar`);
  const again = async () => { const y = scrollY; await briefs({ root, project, state, params }); scrollTo(0, y); };
  const does = (work, message) => busy(async () => { const r = await work(); if (message) toast(message); await again(); return r; });
  const all = Object.values(data.tracks).flat(), idle = Object.values(data.waiting).flat();
  if (!all.length && !idle.length) {
    return root.replaceChildren(el('section', { cls: 'panel' }, el('p', {}, 'برنامه از روی خوشه‌های کیورد مپ ساخته می‌شود و هنوز خوشه‌ای نیست.'),
      el('button', { cls: 'btn main', style: 'margin-top:.6rem', onclick: () => go(slug, 'keywords', { step: params.step && 'keywords' }) }, 'افزودن کلمات')));
  }
  const kept = `track:${slug}`, views = { ...data.titles, ...(idle.length ? { waiting: 'فهرست انتظار' } : {}) };
  const track = views[params.track] ? params.track : views[localStorage.getItem(kept)] ? localStorage.getItem(kept) : 'pages';
  const persian = data.language === 'fa', date = (iso) => (persian ? jalali(iso) : iso);
  const path = (url) => url.replace(/^https?:\/\/[^/]+/, '') || '/';
  const ask = (playbook) => () => go(slug, 'pack', { playbook, step: params.step || (project.mode === 'new' && 'brief') });
  const act = (r) => ({ brief: ['ساخت بریف', () => openBrief(slug, r)], text: ['نوشتن متن', () => openPage(slug, r)], review: ['بازبینی متن', () => openPage(slug, r)] })[r.state] || ['دیدن متن', () => openPage(slug, r)];
  const change = (body) => api('POST', `/api/projects/${slug}/calendar`, body);

  // ---------- برنامه در یک نگاه ----------
  const count = (name, states) => data.tracks[name].filter((r) => states.includes(r.state)).length;
  const live = all.filter((r) => r.state === 'live').length, briefed = all.filter((r) => r.state !== 'brief').length;
  const start = el('input', { type: 'date', value: data.start, dir: 'ltr' });
  const pace = (name) => el('input', { type: 'number', min: 0, max: 20, value: data.pace[name] });
  const pages = pace('pages'), blog = pace('blog');
  const weeks = el('select', {}, data.lengths.map((n) => el('option', { value: n, selected: n === data.weeks }, `${num(n)} هفته`)));
  const plan = el('section', { cls: 'panel plan' }, el('header', {}, el('div', {}, el('h2', {}, `برنامهٔ ${num(data.weeks)} هفته‌ای، تا ${date(data.end)}`),
    el('p', { cls: 'muted' }, idle.length ? `از ${num(all.length + idle.length + data.more.pages + data.more.blog)} صفحه‌ای که کار می‌خواهند، ${num(all.length)} مورد مهم‌تر در این بازه جا شده‌اند. بقیه در فهرست انتظارند.` : `${num(all.length)} صفحه و مقاله در این بازه.`)),
  el('div', { cls: 'tally' }, [[briefed, 'بریف آماده'], [all.filter((r) => ['ready', 'draft', 'scheduled', 'live'].includes(r.state)).length, 'متن تأییدشده'], [live, 'منتشرشده']].map(([n, title]) => el('div', {}, el('strong', {}, num(n)), el('span', { cls: 'muted small' }, title))))),
  el('details', {}, el('summary', { cls: 'small' }, `شروع از ${date(data.start)}، هر هفته ${num(data.pace.pages)} صفحه و ${num(data.pace.blog)} مقاله`),
    el('div', { cls: 'filters' }, field('شروع', start), field('طول برنامه', weeks), field('صفحه در هفته', pages), field('مقاله در هفته', blog)),
    el('p', { cls: 'muted small' }, `سرعتی را بنویسید که تیم واقعاً می‌رسد؛ همین تعداد انتخاب می‌شود. تاریخ‌ها در روزهای کاری (${persian ? 'شنبه تا چهارشنبه' : 'دوشنبه تا جمعه'}) پخش می‌شوند و تاریخی را که خودتان گذاشته‌اید عوض نمی‌کند.`),
    el('button', { cls: 'btn main', style: 'margin-top:.6rem', onclick: does(() => change({ start: start.value, pages: pages.value, blog: blog.value, weeks: weeks.value }), 'برنامه از نو چیده شد.') }, 'چیدن برنامه')));

  // ---------- کار بعدی هر مسیر ----------
  const nextCard = (name) => {
    const r = data.tracks[name].find((x) => ['brief', 'text', 'review'].includes(x.state));
    return el('section', { cls: 'panel next' }, el('div', {}, el('p', { cls: 'muted small' }, `کار بعدی ${name === 'blog' ? 'بلاگ' : 'دسته و خدمات'}`), r ? [el('h2', {}, r.title), el('p', { cls: 'small muted' }, [r.section, r.date && date(r.date), ...why(r)].filter(Boolean).join('، '))]
      : el('p', {}, data.tracks[name].length ? 'همه بریف و متن دارند.' : name === 'blog' ? 'هنوز موضوعی برای بلاگ نیست.' : 'هنوز صفحه‌ای نیست.')),
    r && el('button', { cls: 'btn main', onclick: act(r)[1] }, act(r)[0]));
  };
  // چرا این صفحه: همان عددهایی که ترتیب برنامه از آن‌ها درآمده است
  const why = (r) => [r.reach > 0 && `حدود ${num(r.reach)} کلیک ماهانهٔ بیشتر`, r.position !== null && `جایگاه ${num(r.position)}`, r.volume !== null && `حجم ${num(r.volume)}`].filter(Boolean);

  // ---------- خروجی ----------
  const sheet = data.sheets.find((s) => s.id === track) || data.sheets[0];
  // نقل‌قول جلوی شکستن خانه‌ها را می‌گیرد و ' جلوی اجرای فرمول را
  const cell = (v) => { const t = String(v ?? '').replace(/^([=+@]|-(?!\d))/, "'$1"); return /[\t\n"]/.test(t) ? `"${t.replace(/"/g, '""')}"` : t; };
  const outputs = el('div', { cls: 'row' }, el('a', { cls: 'btn', href: `/api/projects/${slug}/calendar.xlsx` }, 'دانلود Excel'),
    el('button', { cls: 'btn', onclick: busy(async () => { await copy([sheet.head, ...sheet.rows].map((r) => r.map(cell).join('\t')).join('\n')); window.open('https://sheets.new', '_blank', 'noopener'); toast('جدول کپی شد. در شیت تازه روی خانهٔ A1 بزنید و Ctrl+V یا Cmd+V کنید.'); }) }, 'کپی و باز کردن گوگل شیت'),
    el('button', { cls: 'link small', onclick: ask('calendar-sheet') }, 'ساخت شیت با مدل'));

  // ---------- جدول ----------
  const sections = ['دسته', 'محصول', 'خدمت', 'لندینگ', 'محلی', 'بلاگ'];
  const kind = (r) => el('select', { 'aria-label': `نوع ${r.title}`, onchange: async (e) => {
    try { await api('POST', `/api/projects/${slug}/keywords/cluster`, { id: r.id, section: e.target.value }); toast(e.target.value === 'بلاگ' || r.section === 'بلاگ' ? 'نوع صفحه عوض شد و به مسیر دیگر رفت.' : 'نوع صفحه عوض شد.'); await again(); } catch (error) { toast(error.message); }
  } }, [...new Set([r.section, ...sections])].map((s) => el('option', { value: s, selected: s === r.section }, s)));
  const when = (r) => (r.state === 'live' ? el('span', { cls: 'small' }, r.date ? date(r.date) : '–') : el('div', {}, el('input', { type: 'date', value: r.date, dir: 'ltr', 'aria-label': `تاریخ ${r.title}`, onchange: async (e) => {
    try { await change({ id: r.id, date: e.target.value }); toast(e.target.value ? 'تاریخ ثبت شد.' : 'به ترتیب خودکار برگشت.'); await again(); } catch (error) { toast(error.message); }
  } }), persian && r.date && el('div', { cls: 'muted small' }, jalali(r.date), r.fixed && '، دستی')));
  /** آوردن به برنامه یا بردن به انتظار؛ ظرفیت ثابت است، پس گاهی صفحهٔ دیگری جابه‌جا می‌شود. */
  const shift = (r, planned) => busy(async () => {
    const { left } = await change({ id: r.id, planned });
    toast(planned ? `«${r.title}» به برنامه آمد.${left?.length ? ` ظرفیت پر بود؛ «${left.slice(0, 2).join('» و «')}» به فهرست انتظار رفت.` : ''}` : `«${r.title}» به فهرست انتظار رفت و جایش به صفحهٔ بعدی رسید.`);
    await again();
  });
  const week = (r) => (r.date ? Math.floor((new Date(r.date) - new Date(data.start)) / 6048e5) : null);
  const text = el('input', { type: 'search', placeholder: 'فیلتر نام یا عبارت', 'aria-label': 'فیلتر تقویم' }), box = el('div');
  const rows = track === 'waiting' ? idle : data.tracks[track];
  let shown = 25;
  const subject = (r) => el('td', { cls: 'subject' }, el('strong', {}, r.title), el('div', {}, el('bdi', { cls: 'url small' }, path(r.url))), r.others.length > 0 && el('div', { cls: 'muted small' }, r.others.slice(0, 3).join('، ')), r.supports && el('div', { cls: 'muted small' }, `پشتیبان «${r.supports.name}»`));
  const reason = (r) => el('td', { cls: 'small' }, why(r).map((t) => el('div', {}, t)), r.client && el('span', { cls: 'tag' }, 'اولویت کارفرما'), !why(r).length && !r.client && el('span', { cls: 'muted' }, 'هنوز عددی ندارد'));
  const line = (r) => el('tr', {}, el('td', { cls: 'when' }, when(r)), subject(r), reason(r), el('td', {}, kind(r), r.reason && el('div', { cls: 'muted small why-kind' }, r.reason)), el('td', {}, stateTag(r)),
    el('td', { cls: 'ends' }, el('button', { cls: 'btn', 'aria-label': `${act(r)[0]}: ${r.title}`, onclick: act(r)[1] }, act(r)[0]), r.state === 'brief' && el('button', { cls: 'link small', 'aria-label': `بردن ${r.title} به فهرست انتظار`, onclick: shift(r, false) }, 'فعلاً نه')));
  const draw = () => {
    const word = text.value.trim(), found = rows.filter((r) => `${r.title} ${r.primary} ${r.others.join(' ')} ${r.url}`.includes(word)), waits = track === 'waiting';
    let last;
    box.replaceChildren(found.length ? el('div', { cls: 'table map' }, el('table', {}, el('thead', {}, el('tr', {}, (waits ? ['صفحه یا موضوع', 'چرا', 'نوع', 'نوع کار', ''] : ['تاریخ انتشار', track === 'blog' ? 'موضوع' : 'صفحه', 'چرا این صفحه', 'نوع', 'وضعیت', '']).map((h) => el('th', { scope: 'col' }, h)))),
      el('tbody', {}, found.slice(0, shown).flatMap((r) => {
        if (waits) return [el('tr', {}, subject(r), reason(r), el('td', {}, r.section), el('td', {}, r.work_type), el('td', { cls: 'ends' }, el('button', { cls: 'btn', 'aria-label': `آوردن ${r.title} به برنامه`, onclick: shift(r, true) }, 'آوردن به برنامه')))];
        const at = week(r), head = at !== last && el('tr', { cls: 'topic' }, el('th', { colspan: 6, scope: 'rowgroup' }, at === null ? 'منتشرشده' : at < 0 ? 'پیش از شروع برنامه' : at >= data.weeks ? 'بعد از پایان برنامه' : `هفتهٔ ${num(at + 1)}`, at !== null && at >= 0 && at < data.weeks && el('span', { cls: 'muted small' }, `از ${date(new Date(new Date(data.start).getTime() + at * 6048e5).toISOString().slice(0, 10))}`)));
        last = at;
        return [head, line(r)].filter(Boolean);
      }))))
      : el('p', { cls: 'muted' }, word ? 'موردی با این فیلتر پیدا نشد.' : track === 'blog' ? 'هنوز موضوعی برای بلاگ نیست. از مدل بخواهید موضوع‌هایی پیشنهاد بدهد که به فروش صفحه‌های دسته کمک کنند.' : 'هنوز صفحه‌ای در این مسیر نیست.'),
    found.length > shown ? el('button', { cls: 'btn', style: 'margin-top:.8rem', onclick: () => { shown = found.length; draw(); } }, `نمایش هر ${num(found.length)} مورد`) : '');
  };
  text.addEventListener('input', draw);
  draw();
  const total = (key) => (key === 'waiting' ? num(idle.length + data.more.pages + data.more.blog) : `${num(data.tracks[key].length - count(key, ['brief']))} از ${num(data.tracks[key].length)} بریف`);
  root.replaceChildren(plan, el('div', { cls: 'two' }, nextCard('pages'), nextCard('blog')),
    el('section', { cls: 'panel' }, el('header', {}, el('div', { cls: 'pills', role: 'group', 'aria-label': 'مسیر' }, Object.entries(views).map(([key, title]) => el('button', { cls: 'pick tab', 'aria-pressed': String(key === track), onclick: () => { localStorage.setItem(kept, key); params = { ...params, track: key }; again(); } }, title, el('span', {}, total(key))))), outputs),
      track === 'waiting' && el('p', { cls: 'small', style: 'margin-bottom:.8rem' }, 'این‌ها هم کار می‌خواهند ولی اثرشان کمتر برآورد شده یا وقت تیم به آن‌ها نمی‌رسد. هرکدام را که لازم می‌دانید به برنامه بیاورید؛ با کامل شدن کارها، بقیه خودشان جلو می‌آیند.'),
      rows.length > 6 && el('div', { cls: 'row inline', style: 'margin-bottom:.7rem' }, text), box,
      track === 'blog' && el('div', { cls: 'follow' }, el('p', {}, 'موضوع بیشتری برای بلاگ می‌خواهید؟ مدل موضوع‌هایی می‌دهد که در کیورد مپ نیستند و هر کدام از یک صفحهٔ پولساز پشتیبانی می‌کند.'), chooser('موضوع تازه', ask('blog-ideas')))),
    el('p', { cls: 'muted small' }, '«کلیک ماهانهٔ بیشتر» برآوردی است از نمایش یا حجم، جایگاه فعلی و CTR معمول جایگاه هدف؛ فقط برای ترتیب کار است، نه وعده به کارفرما.'));
}
