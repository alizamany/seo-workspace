import { api, approve, busy, el, field, go, num, pageLink, table, toast } from './core.js';

const money = (v) => (v ? num(v, 0) : '–');
const share = (v) => (v === null || v === undefined ? '–' : `${num(v)}٪`);
const number = (value, placeholder) => el('input', { inputmode: 'numeric', value: value ?? '', placeholder });
const SOURCES = { triboon: 'تریبون', seosignal: 'سئو سیگنال', import: 'Claude یا دستی' };
const host = (m) => el('div', {}, el('strong', {}, m.name), el('div', {}, el('a', { href: `https://${m.host}`, target: '_blank', rel: 'noreferrer', cls: 'small' }, el('bdi', { cls: 'url' }, m.host))));
const flags = (m) => m.flags.map((f) => el('div', { cls: 'small down' }, f));
const ranks = (m) => (m.ranks.length ? m.ranks.slice(0, 3).map((r) => el('div', { cls: 'small' }, el('a', { href: r.url, target: '_blank', rel: 'noreferrer' }, el('bdi', {}, r.keyword)), ` رتبهٔ ${num(r.rank)}`)) : el('span', { cls: 'muted small' }, m.categories.join('، ') || '–'));
const FACTS = [{ title: 'رسانه', cell: host }, { title: 'ارتباط با موضوع', cell: (m) => el('div', {}, ranks(m), m.reason && el('div', { cls: 'small muted' }, m.reason)) },
  { title: 'قیمت (تومان)', n: 1, cell: (m) => money(m.price) }, { title: 'ترافیک گوگل', n: 1, cell: (m) => num(m.traffic, 0) }, { title: 'ایندکس', n: 1, cell: (m) => share(m.index_rate) },
  { title: 'سقف کلمه', n: 1, cell: (m) => num(m.max_word, 0) }, { title: 'لینک فالو', n: 1, cell: (m) => num(m.follow, 0) }, { title: 'هشدار', cell: (m) => el('div', {}, flags(m)) }];

export async function reportage({ root, project, state, params }) {
  const { slug } = project;
  const data = await api('GET', `/api/projects/${slug}/reportage`);
  const act = (action, body) => api('POST', `/api/projects/${slug}/reportage/${action}`, body);
  const open = (id) => go(slug, 'reportage', { item: id });
  const item = data.items.find((i) => i.id === params.item);
  return item ? one({ root, project, state, params }, item, act, () => reportage({ root, project, state, params })) : list(root, project, data, act, open, params);
}

function list(root, project, data, act, open, given) {
  const url = el('input', { dir: 'ltr', placeholder: '/product-category/…', value: given.url || '' }), keyword = el('input', { placeholder: 'عبارت اصلی', value: given.keyword || '' });
  const create = async (body) => { const { id } = await act('create', body); open(id); };
  const made = new Set(data.items.map((i) => i.url));
  const asked = given.url && el('section', { cls: 'panel spot' }, el('div', {}, el('h2', {}, 'رپورتاژ برای این صفحه'), el('p', {}, pageLink(given.url, given.url), given.keyword && `، عبارت «${given.keyword}»`), made.has(given.url) && el('p', { cls: 'muted small' }, 'برای این صفحه قبلاً رپورتاژ ساخته‌اید؛ در فهرست زیر هست.')),
    el('button', { cls: 'btn main', onclick: busy(() => create({ url: given.url, keyword: given.keyword })) }, made.has(given.url) ? 'یکی دیگر' : 'شروع رپورتاژ'));
  root.replaceChildren(asked || '',
    data.items.length ? el('section', { cls: 'panel' }, el('h2', {}, 'رپورتاژهای این پروژه'), table([
      { title: 'صفحهٔ هدف', cell: (i) => pageLink(i.url, i.label) }, { title: 'عبارت', cell: (i) => el('bdi', { cls: 'q' }, i.keyword) }, { title: 'رسانه', n: 1, cell: (i) => num(i.media.length) },
      { title: 'جمع قیمت (تومان)', n: 1, cell: (i) => money(i.total) }, { title: 'وضعیت', cell: (i) => el('span', { cls: 'tag' }, i.state.replace(/\d+/g, (n) => num(+n))) }, { title: '', cell: (i) => el('button', { cls: 'btn', onclick: () => open(i.id) }, 'ادامه') }], data.items)) : '',
    el('section', { cls: 'panel' }, el('h2', {}, 'کدام صفحه را با رپورتاژ تقویت کنیم؟'),
      el('p', { cls: 'muted', style: 'margin:.2rem 0 .8rem' }, data.targets.length ? (data.targets[0].position ? 'این صفحه‌ها همین حالا نزدیک صفحهٔ اول‌اند؛ لینک گرفتن برای آن‌ها زودتر دیده می‌شود.' : 'از کیورد مپ همین پروژه، به ترتیب اولویت.')
        : 'هنوز دادهٔ سرچ کنسول یا کیورد مپی نیست. آدرس و عبارت را خودتان بنویسید.'),
      data.targets.length > 0 && table([{ title: 'صفحه', cell: (t) => pageLink(t.url, t.label) }, { title: 'عبارت اصلی', cell: (t) => el('div', {}, el('bdi', { cls: 'q' }, t.keyword), t.related.length > 0 && el('div', { cls: 'muted small' }, t.related.slice(0, 3).join('، '))) },
        data.targets[0].position ? { title: 'جایگاه', n: 1, cell: (t) => num(t.position) } : { title: 'حجم جست‌وجو', n: 1, cell: (t) => num(t.volume) }, data.targets[0].position && { title: 'نمایش', n: 1, cell: (t) => num(t.impressions) },
        { title: '', cell: (t) => el('button', { cls: 'btn', onclick: busy(() => create({ url: t.url, keyword: t.keyword })) }, made.has(t.url) ? 'یکی دیگر' : 'شروع') }].filter(Boolean), data.targets),
      el('div', { cls: 'form', style: 'margin-top:1.2rem' }, el('div', { cls: 'pair' }, field('یا آدرس صفحهٔ دیگر', url), field('عبارت اصلی', keyword))),
      el('button', { cls: 'btn main', style: 'margin-top:.7rem', onclick: busy(() => create({ url: url.value, keyword: keyword.value })) }, 'شروع رپورتاژ')));
}

async function one({ root, project, state, params }, item, act, again) {
  const { slug } = project;
  const pack = (playbook, medium) => go(slug, 'pack', { playbook, reportage: item.id, medium });
  const send = (action, body = {}) => act(action, { id: item.id, ...body });
  const chosen = new Set(item.media.map((m) => m.host));

  // ---------- پیدا کردن رسانه ----------
  const results = el('div'), note = el('div', { 'aria-live': 'polite' });
  const show = (rows, message) => {
    note.replaceChildren(el('p', { cls: 'muted small', style: 'margin:.8rem 0' }, message));
    results.replaceChildren(rows.length ? table([...FACTS, { title: '', cell: (m) => el('button', { cls: 'btn', disabled: chosen.has(m.host), onclick: async (e) => {
      const button = e.currentTarget;
      button.disabled = true;
      try { await send('choose', { medium: m }); chosen.add(m.host); button.textContent = 'اضافه شد'; await refresh(); } catch (error) { button.disabled = false; toast(error.message); }
    } }, chosen.has(m.host) ? 'اضافه شد' : 'افزودن') }], rows) : '');
  };
  const filters = { category: el('select', {}, el('option', { value: '' }, 'همهٔ موضوع‌ها')), max_price: number(item.budget, 'مثلاً ۵۰۰۰۰۰۰'), min_organic_traffic: number(1000), min_index_rate: number(60), text: el('input', { placeholder: 'نام یا دامنه' }) };
  const search = async () => {
    const reply = await send('search', Object.fromEntries(Object.entries(filters).map(([k, i]) => [k, i.value])));
    show(reply.rows, reply.rows.length ? `${num(reply.total)} پلن با این شرط‌ها در تریبون هست؛ ${num(reply.rows.length)} رسانهٔ پربازدیدتر اینجاست.`
      : ['با این شرط‌ها رسانه‌ای نیست. ', reply.loosen.length ? reply.loosen.map((l) => [el('button', { cls: 'link', style: 'margin-inline-end:.9rem', onclick: busy(async () => { filters[l.key].value = ''; await search(); }) }, `بدون «${l.title}»: ${num(l.count)} پلن`)]) : 'چند شرط را با هم کمتر کنید.']);
  };
  const topical = async (force) => {
    const reply = await send('topical', { force });
    show(reply.rows, [`رسانه‌هایی که همین حالا برای «${reply.words.join('»، «')}» یا عبارت‌های نزدیک در گوگل دیده می‌شوند.`, reply.hidden > 0 && ` ${num(reply.hidden)} مورد نامربوط کنار گذاشته شد.`,
      reply.remaining !== null && reply.remaining !== undefined && ` باقی‌ماندهٔ امروز سئو سیگنال: ${num(reply.remaining)}.`, !state.triboon && ' قیمت‌ها از سئو سیگنال است و با تریبون فرق می‌کند.', ' ', el('button', { cls: 'link', onclick: busy(() => topical(true)) }, 'تازه کردن')]);
  };
  const paste = el('textarea', { rows: 4, placeholder: 'کل جواب Claude را بچسبانید؛ ابزار جدول رسانه‌ها را پیدا می‌کند' });
  if (state.triboon) api('GET', '/api/media-categories').then(({ categories }) => filters.category.append(...categories.map((c) => el('option', { value: c.id }, c.title)))).catch((error) => toast(error.message));

  // ---------- رسانه‌های انتخاب‌شده ----------
  const picked = el('section', { cls: 'panel' });
  const budget = number(item.budget, 'تومان');
  const refresh = async () => {
    const { items } = await api('GET', `/api/projects/${slug}/reportage`);
    item = items.find((i) => i.id === item.id);
    draw();
  };
  const draw = () => {
    const over = item.budget && item.total > item.budget;
    picked.replaceChildren(el('header', {}, el('h2', {}, '۲. رسانه‌های انتخاب‌شده'), item.media.length > 0 && el('span', { cls: over ? 'down' : 'muted' }, `جمع: ${money(item.total)} تومان`, item.budget && ` از بودجهٔ ${money(item.budget)}`, item.unpriced > 0 && `؛ ${num(item.unpriced)} رسانه بدون قیمت`)),
      item.media.length ? table([...FACTS.filter((c) => c.title !== 'ارتباط با موضوع'), { title: 'متن', cell: (m) => el('button', { cls: 'btn', onclick: () => pack('reportage-article', m.host) }, m.written ? 'دیدن متن' : 'نوشتن متن') },
        { title: 'لینک متن منتشرشده', cell: (m) => el('input', { dir: 'ltr', value: m.published, placeholder: `https://${m.host}/…`, 'aria-label': `لینک منتشرشده در ${m.name}`, onchange: async (e) => { try { await send('publish', { host: m.host, url: e.target.value }); toast('ذخیره شد.'); } catch (error) { toast(error.message); } } }) },
        { title: '', cell: (m) => el('button', { cls: 'link small', 'aria-label': `حذف ${m.name}`, onclick: busy(async () => { await send('drop', { host: m.host }); chosen.delete(m.host); await refresh(); }) }, 'حذف') }], item.media)
        : el('p', { cls: 'muted' }, 'از فهرست بالا رسانه اضافه کنید.'));
    brief.textContent = item.briefed ? 'دیدن بریف' : 'ساخت بریف';
  };
  const brief = el('button', { cls: 'btn main', onclick: () => pack('reportage-brief') }, 'ساخت بریف');

  const viaClaude = el('button', { cls: 'btn main', onclick: () => pack('reportage-media') }, 'پیدا کردن با Claude و تریبون');
  root.replaceChildren(
    el('p', {}, el('a', { href: `#/${slug}/reportage` }, 'همهٔ رپورتاژها')),
    el('section', { cls: 'panel' }, el('header', {}, el('div', {}, el('h2', {}, item.keyword), el('p', { cls: 'small' }, 'صفحهٔ هدف: ', pageLink(item.url, item.label)), item.related.length > 0 && el('p', { cls: 'muted small' }, `عبارت‌های نزدیک: ${item.related.join('، ')}`)),
      el('div', { cls: 'row' }, el('label', { cls: 'row' }, 'بودجه (تومان)', budget), el('button', { cls: 'btn', onclick: busy(async () => { await send('budget', { budget: budget.value }); await refresh(); toast('بودجه ذخیره شد.'); }) }, 'ذخیره'),
        el('button', { cls: 'link small', onclick: busy(async () => { if (!await approve('حذف رپورتاژ', { facts: [['صفحهٔ هدف', item.keyword], ['رسانه', num(item.media.length)]], note: 'فقط از این ابزار پاک می‌شود و سفارشی در تریبون لغو نمی‌شود.', ok: 'حذف رپورتاژ', danger: true })) return; await send('remove'); go(slug, 'reportage'); }) }, 'حذف')))),
    el('section', { cls: 'panel' }, el('h2', {}, '۱. پیدا کردن رسانه'),
      state.triboon ? [el('div', { cls: 'filters form' }, field('موضوع', filters.category), field('حداکثر قیمت (تومان)', filters.max_price), field('حداقل ترافیک ماهانه', filters.min_organic_traffic), field('حداقل ایندکس (٪)', filters.min_index_rate), field('جست‌وجو', filters.text)),
        el('div', { cls: 'row' }, el('button', { cls: 'btn main', onclick: busy(search) }, 'جست‌وجو در تریبون'), state.signal && el('button', { cls: 'btn', onclick: busy(() => topical()) }, 'رسانه‌های هم‌موضوع'), el('button', { cls: 'link', onclick: () => pack('reportage-media') }, 'پیدا کردن با Claude'))]
        : [el('p', { cls: 'muted', style: 'margin:.2rem 0 .8rem' }, 'Claude با کانکتور تریبون خودتان جست‌وجو می‌کند و جدولش را اینجا برمی‌گردانید. ', el('a', { href: '#/connections' }, 'اتصال مستقیم تریبون'), ' این رفت‌وبرگشت را حذف می‌کند.'),
          el('div', { cls: 'row' }, viaClaude, state.signal && el('button', { cls: 'btn', onclick: busy(() => topical()) }, 'رسانه‌های هم‌موضوع از سئو سیگنال'))],
      note, results,
      el('details', { style: 'margin-top:1rem' }, el('summary', {}, 'وارد کردن جدول رسانه‌ها'), el('div', { cls: 'form', style: 'margin-top:.6rem' }, paste, el('div', {}, el('button', { cls: 'btn', onclick: busy(async () => { const { added } = await send('import', { text: paste.value }); paste.value = ''; toast(`${num(added)} رسانه اضافه شد.`); await refresh(); }) }, 'افزودن رسانه‌ها'))))),
    picked,
    el('section', { cls: 'panel' }, el('header', {}, el('div', {}, el('h2', {}, '۳. بریف و متن'), el('p', { cls: 'muted small' }, 'برای هر رسانه زاویهٔ جدا، انکر و ساختار داخل سقف همان رسانه. بعد، متن هر رسانه را از جدول بالا بسازید.')), brief)),
    el('p', { cls: 'muted small' }, 'این ابزار در تریبون سفارش یا کمپین نمی‌سازد؛ خرید را خودتان در پنل تریبون انجام می‌دهید. منبع رسانه‌ها: ', Object.values(SOURCES).join('، '), '.'));
  draw();
}
