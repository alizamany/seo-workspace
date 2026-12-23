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
  const all = Object.values(data.tracks).flat();
  if (!all.length) {
    return root.replaceChildren(el('section', { cls: 'panel' }, el('p', {}, 'تقویم و بریف‌ها از روی خوشه‌های کیورد مپ ساخته می‌شوند و هنوز خوشه‌ای نیست.'),
      el('button', { cls: 'btn main', style: 'margin-top:.6rem', onclick: () => go(slug, 'keywords', { step: params.step && 'keywords' }) }, 'افزودن کلمات')));
  }
  const kept = `track:${slug}`, track = data.tracks[params.track] ? params.track : localStorage.getItem(kept) === 'blog' ? 'blog' : 'pages';
  const rows = data.tracks[track], persian = data.language === 'fa';
  const path = (url) => url.replace(/^https?:\/\/[^/]+/, '') || '/';
  const ask = (playbook) => () => go(slug, 'pack', { playbook, step: params.step || (project.mode === 'new' && 'brief') });
  const act = (r) => ({ brief: ['ساخت بریف', () => openBrief(slug, r)], text: ['نوشتن متن', () => openPage(slug, r)], review: ['بازبینی متن', () => openPage(slug, r)] })[r.state] || ['دیدن متن', () => openPage(slug, r)];

  // ---------- کار بعدی هر مسیر ----------
  const next = (name) => data.tracks[name].find((r) => ['brief', 'text', 'review'].includes(r.state));
  const nextCard = (name) => {
    const r = next(name);
    return el('section', { cls: 'panel' }, el('p', { cls: 'muted small' }, `${data.titles[name]}، کار بعدی`), r ? [el('h2', {}, r.title), el('p', { cls: 'small' }, `${r.section}${r.date ? `، ${persian ? jalali(r.date) : r.date}` : ''}${r.volume === null ? '' : `، حجم ماهانه ${num(r.volume)}`}`),
      el('button', { cls: 'btn main', style: 'margin-top:.6rem', onclick: act(r)[1] }, act(r)[0])]
      : el('p', {}, data.tracks[name].length ? 'همه بریف و متن دارند.' : name === 'blog' ? 'هنوز موضوعی برای بلاگ نیست.' : 'هنوز صفحه‌ای نیست.'));
  };

  // ---------- سرعت و شروع ----------
  const start = el('input', { type: 'date', value: data.start, dir: 'ltr' });
  const pace = (name) => el('input', { type: 'number', min: 0, max: 20, value: data.pace[name] });
  const pages = pace('pages'), blog = pace('blog');
  const speed = el('details', { cls: 'panel' }, el('summary', {}, `شروع از ${persian ? jalali(data.start) : data.start}، هر هفته ${num(data.pace.pages)} صفحه و ${num(data.pace.blog)} مقاله`),
    el('div', { cls: 'filters' }, field('شروع تقویم', start), field('صفحه در هفته', pages), field('مقاله در هفته', blog)),
    el('p', { cls: 'muted small' }, `تاریخ‌ها به ترتیب موج ساخت و اولویت در روزهای کاری (${persian ? 'شنبه تا چهارشنبه' : 'دوشنبه تا جمعه'}) پخش می‌شوند. تاریخی را که خودتان گذاشته‌اید عوض نمی‌کند.`),
    el('button', { cls: 'btn main', style: 'margin-top:.6rem', onclick: does(() => api('POST', `/api/projects/${slug}/calendar`, { start: start.value, pages: pages.value, blog: blog.value }), 'تقویم از نو چیده شد.') }, 'چیدن تقویم'));

  // ---------- خروجی ----------
  const sheet = data.sheets.find((s) => s.id === track);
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
  const when = (r) => (r.state === 'live' ? el('span', { cls: 'small' }, r.date ? (persian ? jalali(r.date) : r.date) : '–') : el('div', {}, el('input', { type: 'date', value: r.date, dir: 'ltr', 'aria-label': `تاریخ ${r.title}`, onchange: async (e) => {
    try { await api('POST', `/api/projects/${slug}/calendar`, { id: r.id, date: e.target.value }); toast(e.target.value ? 'تاریخ ثبت شد.' : 'به ترتیب خودکار برگشت.'); await again(); } catch (error) { toast(error.message); }
  } }), persian && r.date && el('div', { cls: 'muted small' }, jalali(r.date), r.fixed && '، دستی')));
  const text = el('input', { type: 'search', placeholder: 'فیلتر نام یا عبارت', 'aria-label': 'فیلتر تقویم' }), box = el('div');
  let shown = 25;
  const draw = () => {
    const word = text.value.trim(), found = rows.filter((r) => `${r.title} ${r.primary} ${r.others.join(' ')} ${r.url}`.includes(word));
    box.replaceChildren(found.length ? el('div', { cls: 'table map' }, el('table', {}, el('thead', {}, el('tr', {}, ['تاریخ انتشار', track === 'blog' ? 'موضوع' : 'صفحه', 'نوع', 'حجم', 'وضعیت', ''].map((h) => el('th', { scope: 'col' }, h)))),
      el('tbody', {}, found.slice(0, shown).map((r) => el('tr', {}, el('td', { cls: 'when' }, when(r)),
        el('td', { cls: 'subject' }, el('strong', {}, r.title), el('div', {}, el('bdi', { cls: 'url small' }, path(r.url))), r.others.length > 0 && el('div', { cls: 'muted small' }, r.others.slice(0, 3).join('، ')), r.supports && el('div', { cls: 'muted small' }, `پشتیبان «${r.supports.name}»`)),
        el('td', {}, kind(r), r.reason && el('div', { cls: 'muted small why-kind' }, r.reason)), el('td', { cls: 'n' }, num(r.volume)), el('td', {}, stateTag(r), r.wave > 0 && track === 'pages' && el('div', { cls: 'muted small' }, `موج ${num(r.wave)}`)),
        el('td', {}, el('button', { cls: 'btn tail', 'aria-label': `${act(r)[0]}: ${r.title}`, onclick: act(r)[1] }, act(r)[0])))))))
      : el('p', { cls: 'muted' }, word ? 'موردی با این فیلتر پیدا نشد.' : track === 'blog' ? 'هنوز موضوعی برای بلاگ نیست. از مدل بخواهید موضوع‌هایی پیشنهاد بدهد که به فروش صفحه‌های دسته کمک کنند.' : 'هنوز صفحه‌ای در این مسیر نیست.'),
    found.length > shown ? el('button', { cls: 'link small', style: 'margin-top:.6rem', onclick: () => { shown = found.length; draw(); } }, `نمایش هر ${num(found.length)} مورد`) : '');
  };
  text.addEventListener('input', draw);
  draw();
  const ready = (name) => data.tracks[name].filter((r) => r.state !== 'brief').length;
  root.replaceChildren(el('div', { cls: 'two' }, nextCard('pages'), nextCard('blog')), speed,
    el('section', { cls: 'panel' }, el('header', {}, el('div', { cls: 'pills', role: 'group', 'aria-label': 'مسیر' }, Object.entries(data.titles).map(([key, title]) => el('button', { cls: 'pick', 'aria-pressed': String(key === track), onclick: () => { localStorage.setItem(kept, key); params = { ...params, track: key }; again(); } }, title, el('span', { cls: 'muted' }, `${num(ready(key))} از ${num(data.tracks[key].length)} بریف`)))), outputs),
      el('div', { cls: 'row inline', style: 'margin-bottom:.7rem' }, text), box,
      track === 'blog' && el('div', { cls: 'follow' }, el('p', {}, 'موضوع بیشتری برای بلاگ می‌خواهید؟ مدل موضوع‌هایی می‌دهد که در کیورد مپ نیستند و هر کدام از یک صفحهٔ پولساز پشتیبانی می‌کند.'), chooser('موضوع تازه', ask('blog-ideas')))));
}
