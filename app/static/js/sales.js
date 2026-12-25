import { ago, api, approve, busy, csv, day, digits, el, field, filePicker, go, host, money, num, pageLink, range, sheet, signed, table, toast } from './core.js';
import { weekly } from './charts.js';

const LEVEL = { bad: ['مهم', 'strong'], todo: ['کار لازم', 'mid'], wait: ['دادهٔ کم', ''], good: ['خوب', 'done'] };
const TYPES = { shop: 'صفحهٔ فروش و خدمات', blog: 'بلاگ و راهنما', home: 'صفحهٔ اصلی', plain: 'صفحهٔ عمومی' };
const CAUSES = { visits: 'بازدید', rate: 'نرخ تبدیل', size: 'ارزش هر فروش یا لید' };
const CHANNELS = { 'Organic Search': 'جست‌وجوی گوگل', Direct: 'مستقیم', Referral: 'لینک از سایت‌های دیگر', 'Paid Search': 'تبلیغ در جست‌وجو', 'Organic Social': 'شبکه‌های اجتماعی', 'Paid Social': 'تبلیغ در شبکه‌های اجتماعی', Email: 'ایمیل', Unassigned: 'نامشخص', 'Cross-network': 'تبلیغ چندشبکه‌ای', Display: 'تبلیغ نمایشی', 'Organic Shopping': 'Google Shopping', 'AI Assistant': 'دستیارهای هوش مصنوعی' };
const SPANS = [[28, 'previous', '۲۸ روز، با ۲۸ روز قبل'], [28, 'year', '۲۸ روز، با سال قبل'], [90, 'previous', '۹۰ روز، با ۹۰ روز قبل'], [90, 'year', '۹۰ روز، با سال قبل']];
const SHOWN = 20;
const rateOf = (m) => (m.sessions ? (100 * m.wins) / m.sessions : 0);
const was = (value) => el('span', { cls: 'muted small' }, ` از ${value}`);

/** هر صفحه چقدر فروش یا لید آورده و یک کار بعدی. همهٔ نتیجه‌گیری‌ها از سرور می‌آید. */
export async function sales(place) {
  const { root, project, state, params } = place, { slug } = project, staff = state.user.role !== 'viewer', admin = state.user.role === 'admin';
  const data = await api('GET', `/api/projects/${slug}/sales?view=${encodeURIComponent(params.view || '')}`);
  const { settings } = data, live = staff && !data.sample;
  const act = (action, body = {}) => api('POST', `/api/projects/${slug}/sales/${action}`, body);
  const work = el('div', { 'aria-live': 'polite' });
  const again = async () => { if (!root.isConnected) return; const y = scrollY; await sales(place); scrollTo(0, y); };
  const load = async (days = settings.last.days, compare = settings.last.compare) => {
    work.replaceChildren(el('section', { cls: 'panel' }, el('p', {}, 'خواندن فروش و لید از GA4 و کلیک همان روزها از سرچ کنسول. چند ثانیه طول می‌کشد.'), el('div', { cls: 'progress' }, el('i', { style: 'width:45%' }))));
    try {
      const done = await act('refresh', { days, compare });
      for (const e of done.errors) toast(e);
      if ((params.view || '') !== done.id && params.view) go(slug, 'sales', { view: done.id }); else await again();
    } catch (error) { work.replaceChildren(el('div', { cls: 'notice bad' }, error.message)); }
  };

  // ---------- وصل کردن و ورود دستی ----------
  const manual = () => {
    const files = {}, at = {};
    const part = (when, title) => {
      for (const end of ['from', 'to']) at[`${when}_${end}`] = el('input', { type: 'date' });
      return el('fieldset', {}, el('legend', {}, title), filePicker('انتخاب فایل CSV', { accept: '.csv,.tsv,.txt,text/csv' }, async ([file]) => { files[when] = await file.text(); }),
        el('div', { cls: 'row inline' }, field('از', at[`${when}_from`]), field('تا', at[`${when}_to`])));
    };
    const organic = el('input', { type: 'checkbox' });
    const box = sheet('ورود دستی گزارش GA4', el('div', { cls: 'what' }, el('h2', {}, 'ورود دستی گزارش GA4')),
      el('ol', { cls: 'howto' }, el('li', {}, 'در GA4 گزارش ', el('bdi', {}, 'Reports > Engagement > Landing page'), ' را باز کنید.'), el('li', {}, 'با ', el('bdi', {}, 'Add filter'), '، شرط ', el('bdi', {}, 'Session default channel group = Organic Search'), ' را بگذارید تا فقط گوگل بماند.'),
        el('li', {}, 'تاریخ را انتخاب کنید و از ', el('bdi', {}, 'Share this report > Download file'), ' فایل CSV بگیرید.')),
      part('now', 'دورهٔ فعلی'), part('before', 'دورهٔ قبل (اختیاری، برای مقایسه)'), el('p', { cls: 'muted small' }, 'تاریخ فقط وقتی لازم است که داخل فایل نباشد.'), el('label', { cls: 'check' }, organic, 'فیلتر Organic Search را گذاشته‌ام'),
      el('div', { cls: 'row' }, el('button', { cls: 'btn main', onclick: busy(async () => {
        const done = await act('import', { ...files, ...Object.fromEntries(Object.entries(at).map(([k, input]) => [k, input.value])), organic: organic.checked });
        box.close();
        toast(`${num(done.rows)} صفحه وارد شد.`);
        if (params.view === done.id) await again(); else go(slug, 'sales', { view: done.id });
      }) }, 'وارد کردن')));
  };
  const setProperty = async (id) => {
    const done = await act('setup', { property: id });
    if (done.strange && !await approve('این Property برای سایت دیگری است؟', { facts: [['سایت پروژه', el('bdi', {}, host(project))], ['دامنهٔ داخل GA4', el('bdi', {}, done.settings.hosts.join('، '))]], note: 'اگر درست است ادامه دهید؛ وگرنه Property دیگری انتخاب کنید.', ok: 'همین درست است' })) {
      await act('setup', { property: '' });
      return again();
    }
    return load();
  };
  const picker = () => {
    const box = el('div', {}, el('p', { cls: 'muted' }, 'خواندن فهرست Propertyها'));
    api('GET', `/api/projects/${slug}/sales/properties`).then(({ properties, email, site }) => {
      const id = el('input', { dir: 'ltr', inputmode: 'numeric', placeholder: '123456789' }), base = site.split('.')[0].toLowerCase();
      const near = (p) => (p.name.toLowerCase().includes(site) ? 2 : Number(p.name.toLowerCase().includes(base))), list = [...properties].sort((a, b) => near(b) - near(a));
      const share = el('p', {}, 'برای هر سایت، در GA4 از ', el('bdi', {}, 'Admin > Property access management'), ' این ایمیل را با نقش ', el('bdi', {}, 'Viewer'), ' اضافه کنید:', el('br'), el('code', { dir: 'ltr' }, email));
      box.replaceChildren(...[list.length ? el('ul', { cls: 'moves props' }, list.map((p) => el('li', {}, el('span', {}, el('strong', {}, p.name), near(p) ? [' ', el('span', { cls: 'tag done' }, 'احتمالاً همین')] : '', el('br'), el('span', { cls: 'muted small' }, `${p.account}، `, el('bdi', {}, p.id))), el('button', { cls: 'btn', 'aria-label': `انتخاب ${p.name}`, onclick: busy(() => setProperty(p.id)) }, p.id === settings.property ? 'انتخاب‌شده' : 'انتخاب')))) : el('p', {}, el('strong', {}, 'هنوز هیچ Propertyای با سرویس‌اکانت به اشتراک گذاشته نشده است.')),
        list.length ? el('details', { cls: 'small' }, el('summary', {}, 'سایت من در فهرست نیست'), share) : share, el('div', { cls: 'row inline' }, field('یا شناسهٔ عددی Property', id), el('button', { cls: 'btn', onclick: busy(() => setProperty(id.value)) }, 'انتخاب'), !list.length && el('button', { cls: 'link', onclick: () => box.replaceWith(picker()) }, 'اضافه کردم، دوباره ببین'))]);
    }).catch((error) => box.replaceChildren(el('p', { cls: 'down' }, error.message)));
    return box;
  };

  if (data.empty) {
    const why = 'اینجا می‌بینید هر صفحه از بازدید گوگل چند سفارش، تماس یا فرم آورده و برای هر صفحه یک کار بعدی دارید. پس به‌جای کلیک، روی صفحه‌ای وقت می‌گذارید که پول می‌سازد.';
    const [title, ...body] = !staff || data.sample ? ['هنوز داده‌ای نیست', el('p', {}, 'فروش و لید این سایت هنوز وصل نشده است.')]
      : !data.connected ? ['Google Analytics وصل نیست', el('p', {}, why), el('div', { cls: 'row' }, admin ? el('a', { cls: 'btn main', href: '#/connections?open=analytics' }, 'وصل کردن Google Analytics') : el('p', { cls: 'muted' }, 'اتصال را مدیر برقرار می‌کند.'), el('button', { cls: 'btn', onclick: manual }, 'ورود دستی گزارش CSV'))]
        : !settings.property ? ['Property این سایت کدام است؟', el('p', {}, why), admin ? picker() : el('p', { cls: 'muted' }, 'Property را مدیر انتخاب می‌کند.'), el('p', {}, el('button', { cls: 'link', onclick: manual }, 'یا ورود دستی گزارش CSV'))]
          : ['آمادهٔ اولین گزارش', el('p', {}, why), settings.error && el('div', { cls: 'notice bad' }, settings.error), el('div', { cls: 'row' }, el('button', { cls: 'btn main', onclick: () => load() }, 'گرفتن فروش و لید'), admin && el('button', { cls: 'link', onclick: busy(() => setProperty('').catch(again)) }, 'عوض کردن Property'))];
    root.replaceChildren(work, el('section', { cls: 'panel start-sales' }, el('h2', {}, title), ...body.filter(Boolean)));
    return;
  }

  const { unit, main, compared } = data, coin = main === 'value', cash = (v) => money(v, unit), worth = (v) => (coin ? cash(v) : num(v));
  const now = data.totals.now, before = data.totals.before, csvFile = data.source === 'csv', winName = csvFile && !now.orders ? 'رویداد کلیدی' : 'فروش و لید';

  // ---------- تنظیم ----------
  const tune = () => {
    const ticks = data.catalog.map((e) => [e, el('input', { type: 'checkbox', checked: data.events.includes(e.name) })]);
    const units = el('select', {}, Object.entries(data.units).map(([key, title]) => el('option', { value: key, selected: key === settings.unit }, title))), value = el('input', { inputmode: 'decimal', dir: 'ltr', value: settings.lead_value || '', placeholder: '0' });
    const rows = (list) => el('div', { cls: 'checks' }, list.map(([e, tick]) => el('label', { cls: 'check' }, tick, el('bdi', {}, e.name), el('span', { cls: 'muted small' }, `${num(e.count)} بار`))));
    const keyed = ticks.filter(([e]) => e.key && e.name !== 'purchase'), rest = ticks.filter(([e]) => !e.key && e.name !== 'purchase');
    const box = sheet('تنظیم فروش و لید', el('div', { cls: 'what' }, el('h2', {}, 'تنظیم فروش و لید')), !csvFile && el('fieldset', {}, el('legend', {}, 'کدام رویداد لید است؟'), el('p', { cls: 'muted small' }, 'تماس، فرم، واتساپ یا رزرو. خرید (purchase) جدا و خودکار شمرده می‌شود.'),
      keyed.length > 0 && rows(keyed), rest.length > 0 && el('details', { open: !keyed.length }, el('summary', {}, 'رویدادهایی که در GA4 کلیدی نیستند'), rows(rest)), !ticks.length && el('p', {}, 'GA4 در این دوره رویدادی از گوگل ندیده است.')),
    field('مبلغ‌ها در GA4 به چه واحدی فرستاده می‌شوند؟', units), field('هر لید به‌طور میانگین چقدر می‌ارزد؟ (اختیاری، به همان واحدی که اینجا می‌بینید)', value),
    el('p', { cls: 'muted small' }, 'مثلاً اگر از هر ۱۰ تماس یکی مشتری می‌شود و هر مشتری ۵ میلیون می‌خرد، هر لید ۵۰۰ هزار می‌ارزد. بدون این عدد، لیدها فقط شمرده می‌شوند.'),
    el('div', { cls: 'row' }, el('button', { cls: 'btn main', onclick: busy(async () => {
      const events = ticks.filter(([, t]) => t.checked).map(([e]) => e.name), changed = !csvFile && [...events].sort().join() !== [...data.events].sort().join();
      await act('setup', { unit: units.value, lead_value: value.value, ...(changed ? { events } : {}) });
      box.close();
      await (changed && settings.property ? load() : again());
    }) }, 'ذخیره')), admin && data.connected && el('details', {}, el('summary', {}, settings.property ? `Property: ${settings.name || settings.property}` : 'وصل کردن Property'), picker()), el('p', {}, el('button', { cls: 'link small', onclick: () => { box.close(); manual(); } }, 'ورود دستی گزارش CSV')));
  };

  // ---------- نمای کلی ----------
  const change = (a, b) => (b ? Math.round((100 * (a - b)) / b) : null);
  const tile = (title, a, b, show = num) => { const pct = change(a, b); return el('div', {}, el('span', { cls: 'muted' }, title), el('strong', {}, show(a)), compared && [pct !== null && el('bdi', { cls: pct > 0 ? 'up' : pct < 0 ? 'down' : '' }, signed(pct, '٪')), was(show(b))]); };
  const percent = (v) => `${num(v, 2)}٪`;
  const tiles = [(now.revenue || before.revenue) && tile('فروش', now.revenue, before.revenue, cash), (now.orders || before.orders) && tile('سفارش', now.orders, before.orders), (now.leads || before.leads) && tile(csvFile ? 'رویداد کلیدی' : 'لید', now.leads, before.leads), tile(data.organic ? 'بازدید از گوگل' : 'بازدید', now.sessions, before.sessions), tile('نرخ تبدیل', rateOf(now), rateOf(before), percent)].filter(Boolean);
  const explain = (causes, a, b) => causes.length > 0 && el('p', {}, `${a < b ? 'کمتر شدن' : 'بیشتر شدن'} ${coin ? 'ارزش فروش و لید' : 'فروش و لید'}، به تفکیک علت: `, causes.map((c, i) => [i ? '، ' : '', CAUSES[c.kind], ' ', el('bdi', { cls: c.change > 0 ? 'up' : 'down' }, `${c.change > 0 ? '+' : '−'}${worth(Math.abs(c.change))}`), el('span', { cls: 'muted small' }, ` (${signed(c.pct, '٪')})`)]), '.');
  const share = !csvFile && data.all.now[main] > 0 && el('p', {}, 'سهم گوگل: ', el('strong', {}, `${num((100 * now[main]) / data.all.now[main], 0)}٪`), ` از ${worth(data.all.now[main])} ${coin ? '' : 'فروش و لید '}ثبت‌شده در کل سایت.`);
  const calm = compared && !data.causes.length && now.wins + before.wins > 0 && staff && el('p', { cls: 'muted small' }, 'تغییر شمار فروش و لید بین این دو دوره آن‌قدر نیست که از بالا و پایین معمول جدا شود.');
  const pickSpan = el('select', { 'aria-label': 'بازهٔ مقایسه', onchange: (e) => go(slug, 'sales', { view: e.target.value }) }, data.views.map((v) => el('option', { value: v.id, selected: v.id === data.view }, `${range(v.now)}${v.before.length ? ` در برابر ${range(v.before)}` : ''}${v.source === 'csv' ? ' (دستی)' : ''}`)));
  const fresh = live && settings.property && el('select', { 'aria-label': 'گرفتن بازهٔ تازه', onchange: async (e) => { const [days, compare] = e.target.value.split('|'); e.target.value = ''; if (compare) await load(+days, compare); } }, el('option', { value: '' }, 'بازهٔ دیگر'), SPANS.map(([days, compare, title]) => el('option', { value: `${days}|${compare}` }, title)));

  // ---------- نمودار ----------
  const METRICS = [[main === 'value' ? 'value' : 'wins', coin ? 'ارزش' : 'فروش و لید', worth], ...(coin ? [['wins', 'شمار فروش و لید', num]] : []), ['sessions', 'بازدید', num]], plot = el('div', { cls: 'plot' });
  const seg = el('div', { cls: 'seg', role: 'group', 'aria-label': 'سنجهٔ نمودار' }, METRICS.map(([key, title]) => el('button', { type: 'button', 'data-key': key, onclick: () => draw(key) }, title)));
  const draw = (key) => { const [, title, show] = METRICS.find((m) => m[0] === key); for (const b of seg.children) b.setAttribute('aria-pressed', String(b.dataset.key === key)); plot.replaceChildren(weekly(data.weeks, key, title, show, data.marks)); };
  const chart = data.any && data.weeks.length > 3 && el('section', { cls: 'panel' }, el('header', {}, el('h2', {}, 'هفته به هفته'), seg), plot, data.marks.some((m) => m.date >= data.weeks[0].date) && el('p', { cls: 'marked small muted' }, el('i', { 'aria-hidden': 'true' }), 'روزهایی که کاری در «اقدام‌ها» ثبت شده است'),
    el('details', { cls: 'small' }, el('summary', {}, 'عددهای هر هفته'), table([{ title: 'هفته از', cell: (w) => day(w.date) }, { title: 'بازدید', n: 1, cell: (w) => num(w.sessions) }, { title: 'سفارش', n: 1, cell: (w) => num(w.orders) }, { title: 'لید', n: 1, cell: (w) => num(w.leads) }, ...(coin ? [{ title: 'ارزش', n: 1, cell: (w) => el('span', { dir: 'rtl' }, cash(w.value)) }] : [])], [...data.weeks].reverse())));
  if (chart) draw(METRICS[0][0]);

  // ---------- صفحه‌ها ----------
  const pack = (r) => () => go(slug, 'pack', { playbook: 'page-review', url: r.url });
  const TOOLS = {
    review: (r) => [['برنامهٔ اصلاح صفحه', pack(r)]], offer: (r) => [['برنامهٔ اصلاح صفحه', pack(r)]], bridge: () => [['لینک‌های پیشنهادی', () => go(slug, 'links')]], tag: () => [['ممیزی فنی', () => go(slug, 'audit')]],
    grow: (r) => [['برنامهٔ تقویت صفحه', pack(r)], ['لینک داخلی', () => go(slug, 'links', { target: r.url, from: 'sales' })], ['رپورتاژ', () => go(slug, 'reportage', { url: r.url })]],
  };
  const begin = (r) => busy(async () => { await api('POST', `/api/projects/${slug}/actions`, { url: r.url, status: 'doing', note: r.step.title }); toast('به «اقدام‌ها» رفت؛ بعد از ثبت انجام، اثرش سنجیده می‌شود.'); });
  const todo = (r) => el('td', { cls: 'todo' }, el('span', { cls: `tag ${LEVEL[r.step.level][1]}` }, LEVEL[r.step.level][0]), ['bad', 'todo'].includes(r.step.level) ? [el('strong', {}, r.step.title), el('p', { cls: 'small' }, digits(r.step.why)), r.causes.length > 0 && el('p', { cls: 'muted small' }, r.causes.map((c, i) => [i ? '، ' : '', CAUSES[c.kind], ' ', el('bdi', {}, signed(c.pct, '٪'))])),
    el('div', { cls: 'small acts-in' }, (TOOLS[r.step.kind]?.(r) || []).map(([title, to]) => el('button', { cls: 'link', 'aria-label': `${title}: ${r.label}`, onclick: to }, title)), live && el('button', { cls: 'link quiet', 'aria-label': `شروع کار روی ${r.label}`, onclick: begin(r) }, 'شروع کار'))] : el('span', { cls: 'muted small' }, r.step.why));
  const two = (title, a, b, show = num) => el('td', { cls: 'n', 'data-label': title }, el('strong', {}, show(a)), compared && el('div', {}, was(show(b))));
  const steps = staff && data.any;
  const FILTERS = [['all', 'همه', () => true], ...(steps ? [['act', 'کار لازم', (r) => ['bad', 'todo'].includes(r.step.level)]] : []), ['wins', 'با فروش یا لید', (r) => r.now.wins > 0], ['none', 'بازدید بدون فروش', (r) => r.now.sessions >= 30 && !r.now.wins], ['shop', TYPES.shop, (r) => r.type === 'shop'], ['blog', TYPES.blog, (r) => r.type === 'blog']];
  const ORDER = [...(steps ? [['work', 'مهم‌ترین کار']] : []), [main, coin ? 'ارزش' : 'فروش و لید'], ['sessions', 'بازدید'], ['rate', 'نرخ تبدیل']];
  const shown = FILTERS.map(([key, title, fits]) => [key, title, data.rows.filter(fits)]).filter(([key, , rows]) => key === 'all' || (rows.length && rows.length < data.rows.length));
  const pills = el('div', { cls: 'pills tabset', role: 'group', 'aria-label': 'دستهٔ صفحه‌ها' }), box = el('div');
  const find = el('input', { type: 'search', placeholder: 'پیدا کردن صفحه', 'aria-label': 'پیدا کردن صفحه', oninput: () => list() }), sort = el('select', { 'aria-label': 'ترتیب', onchange: () => list() }, ORDER.map(([key, title]) => el('option', { value: key }, `ترتیب: ${title}`)));
  let filter = 'all', whole = false;
  const list = () => {
    pills.replaceChildren(...shown.map(([key, title, rows]) => el('button', { cls: 'pick', 'aria-pressed': String(key === filter), onclick: () => { filter = key; list(); } }, title, el('span', {}, num(rows.length)))));
    const rows = shown.find(([key]) => key === filter)[2].filter((r) => r.label.toLowerCase().includes(find.value.trim().toLowerCase())), by = sort.value;
    if (by === 'rate') rows.sort((a, b) => (b.now.sessions >= 30) - (a.now.sessions >= 30) || rateOf(b.now) - rateOf(a.now)); else if (by !== 'work') rows.sort((a, b) => b.now[by] - a.now[by]);
    const heads = [['صفحه'], coin && ['ارزش', 'n'], [winName, 'n'], ['بازدید', 'n'], ['نرخ تبدیل', 'n'], data.search && ['جایگاه', 'n'], steps && ['کار بعدی']].filter(Boolean);
    box.replaceChildren(rows.length ? el('div', { cls: 'table' }, el('table', { cls: 'words sold' }, el('thead', {}, el('tr', {}, heads.map(([title, cls]) => el('th', { scope: 'col', cls: cls || null }, title)))), el('tbody', {}, (whole ? rows : rows.slice(0, SHOWN)).map((r) => el('tr', {},
      el('td', {}, pageLink(r.url, r.label), el('div', { cls: 'muted small' }, TYPES[r.type])), coin && two('ارزش', r.now.value, r.before.value, cash), two(winName, r.now.wins, r.before.wins), two('بازدید', r.now.sessions, r.before.sessions), el('td', { cls: 'n', 'data-label': 'نرخ تبدیل' }, r.now.sessions ? percent(rateOf(r.now)) : '–'),
      data.search && el('td', { cls: 'n', 'data-label': 'جایگاه' }, r.now.position ? num(r.now.position) : '–'), steps && todo(r)))))) : el('p', { cls: 'muted' }, 'صفحه‌ای با این مشخصات نیست.'),
    rows.length > SHOWN && !whole ? el('button', { cls: 'btn', style: 'margin-top:.8rem', onclick: () => { whole = true; list(); } }, `نمایش هر ${num(rows.length)} صفحه`) : '');
  };
  list();
  const COLUMNS = [['page', (r) => r.url], ['value', (r) => r.now.value], ['value_before', (r) => r.before.value], ['orders', (r) => r.now.orders], ['leads', (r) => r.now.leads], ['orders_and_leads_before', (r) => r.before.wins], ['sessions', (r) => r.now.sessions], ['sessions_before', (r) => r.before.sessions], ['conversion_rate', (r) => rateOf(r.now).toFixed(2)],
    ['clicks', (r) => r.now.clicks], ['position', (r) => r.now.position], ...(steps ? [['next_step', (r) => r.step.title], ['why', (r) => r.step.why]] : [])].map(([title, raw]) => ({ title, raw }));
  const channels = data.channels.length > 1 && el('section', { cls: 'panel' }, el('h2', {}, 'گوگل در کنار بقیهٔ کانال‌ها'), table([{ title: 'کانال', cell: (c) => el('span', { title: c.name }, CHANNELS[c.name] || c.name) }, ...(coin ? [{ title: 'ارزش', n: 1, cell: (c) => el('span', { dir: 'rtl' }, cash(c.now.value)) }] : []), { title: 'سفارش', n: 1, cell: (c) => num(c.now.orders) }, { title: 'لید', n: 1, cell: (c) => num(c.now.leads) }, { title: 'بازدید', n: 1, cell: (c) => num(c.now.sessions) }, { title: 'نرخ تبدیل', n: 1, cell: (c) => percent(rateOf(c.now)) }], data.channels));
  const leads = data.events.length ? ['لید یعنی: ', data.events.map((e, i) => [i ? '، ' : '', el('bdi', {}, e)]), '. '] : csvFile || !staff ? '' : 'هیچ رویدادی به‌عنوان لید انتخاب نشده است. ';

  root.replaceChildren(...[work, data.sample && el('div', { cls: 'notice' }, 'این پروژه نمونه است و عددهایش ساختگی‌اند.'), settings.error && staff && el('div', { cls: 'notice bad' }, `آخرین به‌روزرسانی کامل نشد: ${settings.error}`),
    ...data.notices.map((n) => el('div', { cls: `notice${n.level === 'bad' ? ' bad' : ''}` }, digits(n.text), n.kind === 'settings' && live && [' ', el('button', { cls: 'link', onclick: tune }, 'تنظیم')])),
    el('section', { cls: 'panel' }, el('header', {}, el('div', { cls: 'row inline' }, data.views.length > 1 ? pickSpan : el('strong', {}, `${range(data.spans.now)}${compared ? ` در برابر ${range(data.spans.before)}` : ''}`), fresh), live && el('div', { cls: 'row inline' }, settings.property && el('button', { cls: 'btn', onclick: busy(() => load()) }, 'به‌روزرسانی'), el('button', { cls: 'btn', onclick: tune }, 'تنظیم'))),
      el('div', { cls: 'figures flat sold', style: `--n:${tiles.length}` }, tiles), share, explain(data.causes, now[main], before[main]), calm,
      el('p', { cls: 'muted small' }, leads, 'هر فروش و لید به صفحه‌ای داده شده که بازدید از آن شروع شده است. ', !data.sample && `آخرین به‌روزرسانی ${ago(data.at)}${csvFile ? '، از فایل دستی' : '؛ هر روز خودکار تازه می‌شود'}.`)),
    el('section', { cls: 'panel' }, el('header', {}, el('div', {}, el('h2', {}, 'صفحه‌ها'), steps && el('p', { cls: 'muted small' }, 'کار مهم‌تر بالاتر است؛ برای هر صفحه فقط یک کار پیشنهاد می‌شود.')), el('div', { cls: 'row inline' }, find, sort, el('button', { cls: 'link small', onclick: () => csv(`sales-${slug}`, COLUMNS, data.rows) }, 'خروجی CSV'), steps && live && el('button', { cls: 'btn', onclick: () => go(slug, 'pack', { playbook: 'sales-growth' }) }, 'برنامهٔ چهارهفته‌ای با مدل'))), shown.length > 1 && pills, box),
    chart, channels].filter(Boolean));
}

/** نوار داشبورد؛ فقط وقتی GA4 وصل است. */
export function salesPanel(project, data, view) {
  if (!data) return '';
  const open = (title) => el('button', { cls: 'link small', onclick: () => go(project.slug, 'sales', { view }) }, title);
  if (!data.ready) return el('section', { cls: 'panel' }, el('header', {}, el('h2', {}, 'فروش و لید'), el('button', { cls: 'link small', onclick: () => go(project.slug, 'sales') }, 'باز کردن فروش و لید')), el('p', { cls: 'muted' }, 'برای این دو دوره هنوز فروش و لید گرفته نشده است.'));
  if (!data.any) return '';
  const { now, before } = data.totals, show = data.main === 'value' ? (v) => money(v, data.unit) : num, a = now[data.main], b = before[data.main], pct = b ? Math.round((100 * (a - b)) / b) : null;
  return el('section', { cls: 'panel' }, el('header', {}, el('h2', {}, 'فروش و لید از گوگل'), open('دیدن هر صفحه')), el('p', {}, el('strong', {}, show(a)), pct !== null && [' (', el('bdi', { cls: pct > 0 ? 'up' : pct < 0 ? 'down' : '' }, signed(pct, '٪')), ')'], ` از ${num(now.orders)} سفارش و ${num(now.leads)} لید؛ نرخ تبدیل ${num(rateOf(now), 2)}٪ (دورهٔ قبل ${num(rateOf(before), 2)}٪).`));
}
