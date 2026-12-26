import { api, approve, busy, digits, el, field, go, num, pageLink, sheet, table, toast } from './core.js';

const money = (v) => (v ? num(v, 0) : '–');
const share = (v) => (v === null || v === undefined ? '–' : `${num(v)}٪`);
const number = (value, placeholder) => el('input', { inputmode: 'numeric', value: value ?? '', placeholder });
const SOURCES = { triboon: 'تریبون', seosignal: 'سئو سیگنال', import: 'Claude یا دستی' };
const host = (m) => el('div', {}, el('strong', {}, m.name), el('div', {}, el('a', { href: `https://${m.host}`, target: '_blank', rel: 'noreferrer', cls: 'small' }, el('bdi', { cls: 'url' }, m.host))));
const flags = (m) => m.flags.map((f) => el('div', { cls: 'small down' }, digits(f)));
const about = (m) => (m.topics.length ? m.topics.slice(0, 4) : m.categories).join('، ');
const ranks = (m) => [m.ranks.slice(0, 3).map((r) => el('div', { cls: 'small' }, el('a', { href: r.url, target: '_blank', rel: 'noreferrer' }, el('bdi', {}, r.keyword)), ` رتبهٔ ${num(r.rank)}`)), el('div', { cls: 'muted small' }, about(m) || (m.ranks.length ? '' : '–'))];
const FACTS = [{ title: 'رسانه', cell: host }, { title: 'ارتباط با موضوع', cell: (m) => el('div', {}, ranks(m), m.reason && el('div', { cls: 'small muted' }, m.reason)) },
  { title: 'قیمت (تومان)', n: 1, cell: (m) => money(m.price) }, { title: 'ترافیک گوگل', n: 1, cell: (m) => num(m.traffic, 0) }, { title: 'ایندکس', n: 1, cell: (m) => share(m.index_rate) },
  { title: 'سقف کلمه', n: 1, cell: (m) => num(m.max_word, 0) }, { title: 'لینک فالو', n: 1, cell: (m) => num(m.follow, 0) }, { title: 'هشدار', cell: (m) => el('div', {}, flags(m)) }];
const wordsOf = (item) => item.targets.flatMap((t) => t.words);
const STAGES = { goal: 'کلمه‌ها و صفحه‌ها', media: 'رسانه', anchors: 'انکرتکست', titles: 'عنوان', text: 'بریف و متن' };
// مرحلهٔ مانده در هر رسانه، در کدام بخش انجام می‌شود
const PLACE = { anchors: 'anchors', title: 'titles', brief: 'text', approve: 'text', text: 'text', publish: 'text', done: 'text' };
const other = '…';

export async function reportage({ root, project, state, params }) {
  const { slug } = project;
  const data = await api('GET', `/api/projects/${slug}/reportage`);
  const act = (action, body) => api('POST', `/api/projects/${slug}/reportage/${action}`, body);
  const item = data.items.find((i) => i.id === params.item);
  return item ? one({ root, project, state, params }, data, item, act) : list(root, project, data, act, params);
}

/** کلمه‌ها، صفحهٔ هر کلمه، نوع لینک‌ها و نام برند. هم برای ساختن و هم برای ویرایش به کار می‌رود. */
function planner({ data, act, rows, types, brand, note, label, submit }) {
  const text = el('textarea', { rows: 3, placeholder: 'پروفیل - پروفیل آهن - لوله داربست' }), grid = el('div');
  const name = el('input', { value: brand || '', placeholder: 'مثلاً صبا پروفیل' }), wish = el('textarea', { rows: 2, value: note || '', placeholder: 'مثلاً فقط رسانهٔ خبری، یا لحن آموزشی' });
  const on = new Set(types || Object.keys(data.types));
  const draw = () => grid.replaceChildren(rows.length ? table([
    { title: 'کلمه', cell: (r) => el('bdi', { cls: 'q' }, r.word) },
    { title: 'صفحهٔ هدف', cell: (r) => {
      const own = el('input', { dir: 'ltr', placeholder: '/price/…', value: r.url, hidden: !r.custom, 'aria-label': `آدرس صفحه برای ${r.word}`, oninput: () => { r.url = own.value; } });
      const pick = el('select', { 'aria-label': `صفحهٔ هدف ${r.word}`, onchange: () => { r.custom = pick.value === other; own.hidden = !r.custom; r.url = r.custom ? own.value : pick.value; } },
        r.pages.map((p) => el('option', { value: p.url, selected: !r.custom && p.url === r.url }, `${p.label.replace(/^https?:\/\/[^/]+/, '') || '/'}${p.position ? ` (جایگاه ${num(p.position)})` : ''}`)),
        el('option', { value: other, selected: r.custom }, 'آدرس دیگر'), el('option', { value: '', selected: !r.custom && !r.url }, 'بدون صفحه؛ فقط برای پیدا کردن رسانه'));
      return el('div', { cls: 'to' }, pick, own);
    } },
    { title: '', cell: (r) => el('button', { cls: 'link small', 'aria-label': `حذف ${r.word}`, onclick: () => { rows.splice(rows.indexOf(r), 1); draw(); } }, 'حذف') }], rows) : '');
  const add = (list) => { for (const r of list) if (!rows.some((x) => x.word === r.word)) rows.push(r); draw(); };
  const find = async () => {
    const { words } = await act('match', { text: text.value });
    add(words.map((w) => ({ word: w.word, pages: w.pages, url: w.pages[0]?.url || '', custom: false })));
    text.value = '';
    const lost = words.filter((w) => !w.pages.length).length;
    if (lost) toast(`برای ${num(lost)} کلمه صفحه‌ای در سایت پیدا نشد؛ آدرسش را خودتان بنویسید یا بدون صفحه بگذارید.`);
  };
  draw();
  const node = el('div', { cls: 'form' }, field('کلمه‌ها؛ هر کلمه در یک خط یا با خط تیره و ویرگول جدا شده', text), el('div', {}, el('button', { cls: 'btn', onclick: busy(find) }, 'پیدا کردن صفحهٔ هر کلمه')), grid,
    el('fieldset', { cls: 'kinds' }, el('legend', {}, 'نوع لینک و منشن'), Object.entries(data.types).map(([key, t]) => el('label', {}, el('input', { type: 'checkbox', checked: on.has(key), onchange: (e) => (e.target.checked ? on.add(key) : on.delete(key)) }), el('span', {}, el('strong', {}, t.title), el('span', { cls: 'muted small' }, t.about))))),
    el('div', { cls: 'pair' }, field('نام برند در متن', name), field('خواستهٔ شما برای این رپورتاژ (اختیاری)', wish)),
    el('div', {}, el('button', { cls: 'btn main', onclick: busy(async () => {
      if (text.value.trim()) await find();
      if (!rows.length) throw new Error('اول کلمه‌ها را بنویسید.');
      await submit({ targets: rows.map((r) => ({ url: r.url, words: [r.word] })), types: [...on], brand: name.value, note: wish.value });
    }) }, label)));
  return { node, add };
}

function list(root, project, data, act, given) {
  const { slug } = project, open = (id) => go(slug, 'reportage', { item: id });
  const known = data.targets.find((t) => t.url === given.url);
  const word = given.keyword || known?.keyword || '';
  const page = (url, label, position) => ({ url, label, position });
  const plan = planner({ data, act, brand: data.brand, rows: given.url && word ? [{ word, url: given.url, pages: [page(given.url, given.url)], custom: false }] : [], label: 'ساخت رپورتاژ و انتخاب رسانه', submit: async (body) => open((await act('create', body)).id) });
  const policy = el('textarea', { rows: 6, value: data.policy });
  const fresh = el('section', { cls: 'panel' }, el('h2', {}, 'رپورتاژ تازه'), el('p', { cls: 'muted', style: 'margin:.2rem 0 .8rem' }, given.url && !word ? ['برای ', pageLink(given.url, given.url), ' کلمه‌های هدف را بنویسید.'] : 'کلمه‌ها را بنویسید؛ ابزار صفحهٔ هرکدام را از دادهٔ سایت پیدا می‌کند. یک رپورتاژ می‌تواند به دو یا چند صفحه لینک بدهد.'), plan.node);
  root.replaceChildren(
    data.items.length ? el('section', { cls: 'panel' }, el('h2', {}, 'رپورتاژهای این پروژه'), table([
      { title: 'کلمه‌ها', cell: (i) => el('bdi', { cls: 'q' }, wordsOf(i).slice(0, 4).join('، ')) }, { title: 'صفحه‌های هدف', cell: (i) => el('div', {}, i.targets.map((t) => el('div', {}, pageLink(t.url, t.label)))) }, { title: 'رسانه', n: 1, cell: (i) => num(i.media.length) },
      { title: 'جمع قیمت (تومان)', n: 1, cell: (i) => money(i.total) }, { title: 'وضعیت', cell: (i) => el('span', { cls: 'tag' }, digits(i.state)) }, { title: '', cell: (i) => el('button', { cls: 'btn', onclick: () => open(i.id) }, 'ادامه') }], data.items)) : '',
    fresh,
    data.targets.length ? el('section', { cls: 'panel' }, el('h2', {}, 'پیشنهاد صفحه از دادهٔ سایت'), el('p', { cls: 'muted', style: 'margin:.2rem 0 .8rem' }, data.targets[0].position ? 'این صفحه‌ها همین حالا نزدیک صفحهٔ اول‌اند. یکی یا چند صفحهٔ مرتبط را به رپورتاژ تازه اضافه کنید.' : 'از کیورد مپ همین پروژه، به ترتیب اولویت.'),
      table([{ title: 'صفحه', cell: (t) => pageLink(t.url, t.label) }, { title: 'عبارت اصلی', cell: (t) => el('div', {}, el('bdi', { cls: 'q' }, t.keyword), t.related.length > 0 && el('div', { cls: 'muted small' }, t.related.slice(0, 3).join('، '))) },
        data.targets[0].position ? { title: 'جایگاه', n: 1, cell: (t) => num(t.position) } : { title: 'حجم جست‌وجو', n: 1, cell: (t) => num(t.volume) }, data.targets[0].position && { title: 'نمایش', n: 1, cell: (t) => num(t.impressions) },
        { title: '', cell: (t) => el('button', { cls: 'btn', onclick: () => { plan.add([{ word: t.keyword, url: t.url, pages: [page(t.url, t.label, t.position)], custom: false }]); toast('به رپورتاژ تازه اضافه شد.'); fresh.scrollIntoView({ block: 'start' }); } }, 'افزودن') }].filter(Boolean), data.targets)) : '',
    el('details', { cls: 'panel' }, el('summary', {}, el('strong', {}, 'قواعد لینک‌سازی این پروژه')), el('p', { cls: 'muted small', style: 'margin:.6rem 0' }, 'این متن در انتخاب رسانه با Claude، عنوان، بریف و متن همهٔ رپورتاژهای این پروژه رعایت می‌شود.'), el('div', { cls: 'form' }, policy, el('div', {}, el('button', { cls: 'btn', onclick: busy(async () => { await act('policy', { text: policy.value }); toast('قواعد ذخیره شد.'); }) }, 'ذخیرهٔ قواعد')))));
}

function one({ root, project, state, params }, data, item, act) {
  const { slug } = project;
  const waiting = item.media.map((m) => Object.keys(data.steps).indexOf(m.step));
  const next = item.media.length ? PLACE[Object.keys(data.steps)[Math.min(...waiting)]] : 'media';
  const stage = STAGES[params.stage] ? params.stage : next;
  const ctx = { slug, state, data, item, project, body: el('div'), send: (action, body = {}) => act(action, { id: item.id, ...body }), act,
    pack: (playbook, medium) => go(slug, 'pack', { playbook, reportage: item.id, medium }), to: (key) => go(slug, 'reportage', { item: item.id, stage: key }),
    refresh: async () => { const got = await api('GET', `/api/projects/${slug}/reportage`); Object.assign(data, got); Object.assign(item, got.items.find((i) => i.id === item.id)); } };
  const order = Object.keys(STAGES), left = (key) => item.media.filter((m) => PLACE[m.step] === key && m.step !== 'done').length;
  const finished = (key) => (key === 'goal' ? true : item.media.length > 0 && order.indexOf(key) < order.indexOf(next)) || (key === 'text' && item.media.length > 0 && item.media.every((m) => m.step === 'done'));
  root.replaceChildren(
    el('p', {}, el('a', { href: `#/${slug}/reportage` }, 'همهٔ رپورتاژها')),
    el('section', { cls: 'panel' }, el('header', {}, el('div', {}, el('h2', {}, wordsOf(item).join('، ')), el('p', { cls: 'small' }, 'صفحه‌های هدف: ', item.targets.map((t, i) => [i ? '، ' : '', pageLink(t.url, t.label)]))),
      el('button', { cls: 'link small', onclick: busy(async () => { if (!await approve('حذف رپورتاژ', { facts: [['کلمه‌ها', wordsOf(item).join('، ')], ['رسانه', num(item.media.length)]], note: 'فقط از این ابزار پاک می‌شود و سفارشی در تریبون لغو نمی‌شود.', ok: 'حذف رپورتاژ', danger: true })) return; await ctx.send('remove'); go(slug, 'reportage'); }) }, 'حذف')),
    el('nav', { cls: 'track', 'aria-label': 'مرحله‌های رپورتاژ' }, order.map((key) => el('button', { type: 'button', cls: finished(key) ? 'done' : null, 'aria-current': key === stage ? 'step' : null, onclick: () => ctx.to(key) }, el('span', {}, STAGES[key]), left(key) > 0 && el('small', {}, `${num(left(key))} رسانه مانده`))))),
    ctx.body, el('p', { cls: 'muted small' }, 'این ابزار در تریبون سفارش یا کمپین نمی‌سازد؛ خرید را خودتان در پنل تریبون انجام می‌دهید. منبع رسانه‌ها: ', Object.values(SOURCES).join('، '), '.'));
  if (!item.media.length && !['goal', 'media'].includes(stage)) return ctx.body.replaceChildren(el('section', { cls: 'panel' }, el('p', { cls: 'muted' }, 'اول در مرحلهٔ «رسانه» دست‌کم یک رسانه انتخاب کنید. '), el('button', { cls: 'btn main', onclick: () => ctx.to('media') }, 'انتخاب رسانه')));
  return { goal, media, anchors, titles, text }[stage](ctx);
}

function goal({ body, data, item, act, send, to }) {
  const rows = [...item.targets.flatMap((t) => t.words.map((word) => ({ word, url: t.url, pages: [t], custom: false }))), ...item.related.map((word) => ({ word, url: '', pages: item.targets, custom: false }))];
  const plan = planner({ data, act, rows, types: item.types, brand: item.brand, note: item.note, label: 'ذخیره و رفتن به رسانه', submit: async (made) => { await send('setup', made); to('media'); } });
  body.replaceChildren(el('section', { cls: 'panel' }, el('h2', {}, 'کلمه‌ها، صفحه‌ها و نوع لینک'), item.media.length > 0 && el('p', { cls: 'muted small', style: 'margin:.2rem 0 .8rem' }, 'انکرهایی که قبلاً انتخاب کرده‌اید عوض نمی‌شوند؛ بعد از ذخیره در مرحلهٔ «انکرتکست» بازبینی‌شان کنید.'), plan.node));
}

// ---------- رسانه ----------
function media({ body, slug, state, item, send, pack, refresh, to }) {
  const chosen = new Set(item.media.map((m) => m.host)), linking = item.types.some((t) => t !== 'brand');
  const results = el('div'), note = el('div', { 'aria-live': 'polite' });
  const show = (rows, message) => {
    note.replaceChildren(el('p', { cls: 'muted small', style: 'margin:.8rem 0' }, message));
    results.replaceChildren(rows.length ? table([...FACTS, { title: '', cell: (m) => el('button', { cls: 'btn', disabled: chosen.has(m.host), onclick: async (e) => {
      const button = e.currentTarget;
      button.disabled = true;
      try { await send('choose', { medium: m }); chosen.add(m.host); button.textContent = 'اضافه شد'; await refresh(); draw(); } catch (error) { button.disabled = false; toast(error.message); }
    } }, chosen.has(m.host) ? 'اضافه شد' : 'افزودن') }], rows) : '');
  };
  // موضوع‌ها از مفهوم کلمه‌ها پیشنهاد می‌شوند و کاربر کم و زیادشان می‌کند
  let topics = item.topics || [];
  const pills = el('div', { cls: 'pills' }), more = el('select', { 'aria-label': 'افزودن موضوع', onchange: () => { const o = more.selectedOptions[0]; if (o.value && topics.length < 4) topics = [...topics, { id: +o.value, title: o.textContent }]; else if (o.value) toast('حداکثر چهار موضوع انتخاب کنید.'); more.value = ''; drawTopics(); } }, el('option', { value: '' }, 'افزودن موضوع'));
  const drawTopics = () => pills.replaceChildren(...topics.map((t) => el('button', { type: 'button', cls: 'pick', 'aria-label': `برداشتن ${t.title}`, onclick: () => { topics = topics.filter((x) => x.id !== t.id); drawTopics(); } }, `${t.title} ×`)), more);
  const filters = { category: el('select', {}, el('option', { value: '' }, 'همهٔ دسته‌ها')), max_price: number(item.budget, 'مثلاً ۵۰۰۰۰۰۰'), min_organic_traffic: number(1000), min_index_rate: number(60), min_follow: number(linking ? item.targets.length : ''), text: el('input', { placeholder: 'نام یا دامنه' }) };
  const search = async () => {
    const reply = await send('search', { ...Object.fromEntries(Object.entries(filters).map(([k, i]) => [k, i.value])), topics });
    const without = (key) => { if (key === 'topics') { topics = []; drawTopics(); } else filters[key].value = ''; };
    show(reply.rows, reply.rows.length ? [topics.length ? `رسانه‌هایی که در «${topics.map((t) => t.title).join('»، «')}» سابقهٔ انتشار دارند؛ آن‌ها که به موضوع‌های بیشتری می‌خورند بالاترند.` : 'بدون موضوع، فقط بر اساس ترافیک مرتب شده است.', ` ${num(reply.rows.length)} رسانه از ${num(reply.total)} نتیجه.`]
      : ['با این شرط‌ها رسانه‌ای نیست. ', reply.loosen.length ? reply.loosen.map((l) => [el('button', { cls: 'link', style: 'margin-inline-end:.9rem', onclick: busy(async () => { without(l.key); await search(); }) }, `بدون «${l.title}»: ${num(l.count)} پلن`)]) : 'چند شرط را با هم کمتر کنید.']);
  };
  const topical = async (force) => {
    const reply = await send('topical', { force });
    show(reply.rows, [`رسانه‌هایی که همین حالا برای «${reply.words.join('»، «')}» یا عبارت‌های نزدیک در گوگل دیده می‌شوند.`, reply.hidden > 0 && ` ${num(reply.hidden)} مورد نامربوط کنار گذاشته شد.`,
      reply.remaining !== null && reply.remaining !== undefined && ` باقی‌ماندهٔ امروز سئو سیگنال: ${num(reply.remaining)}.`, !state.triboon && ' قیمت‌ها از سئو سیگنال است و با تریبون فرق می‌کند.', ' ', el('button', { cls: 'link', onclick: busy(() => topical(true)) }, 'تازه کردن')]);
  };
  const paste = el('textarea', { rows: 4, placeholder: 'کل جواب Claude را بچسبانید؛ ابزار جدول رسانه‌ها را پیدا می‌کند' });
  if (state.triboon) {
    api('GET', '/api/media-categories').then(({ categories }) => filters.category.append(...categories.map((c) => el('option', { value: c.id }, c.title)))).catch((error) => toast(error.message));
    send('themes').then((got) => { topics = got.picked; more.append(...got.topics.map((t) => el('option', { value: t.id }, t.title))); drawTopics(); }).catch((error) => toast(error.message));
  }
  drawTopics();

  const picked = el('section', { cls: 'panel' }), budget = number(item.budget, 'تومان');
  function draw() {
    const over = item.budget && item.total > item.budget;
    picked.replaceChildren(el('header', {}, el('h2', {}, 'رسانه‌های انتخاب‌شده'), el('div', { cls: 'row' }, item.media.length > 0 && el('span', { cls: over ? 'down' : 'muted' }, `جمع: ${money(item.total)} تومان`, item.budget && ` از بودجهٔ ${money(item.budget)}`, item.unpriced > 0 && `؛ ${num(item.unpriced)} رسانه بدون قیمت`),
      el('label', { cls: 'row' }, 'بودجه', budget), el('button', { cls: 'btn', onclick: busy(async () => { await send('budget', { budget: budget.value }); await refresh(); draw(); toast('بودجه ذخیره شد.'); }) }, 'ذخیره'))),
    ...(item.media.length ? [table([...FACTS, { title: '', cell: (m) => el('button', { cls: 'link small', 'aria-label': `حذف ${m.name}`, onclick: busy(async () => {
      if ((m.title || m.brief) && !await approve('حذف رسانه', { facts: [['رسانه', m.name]], note: 'انکرها و عنوان این رسانه پاک می‌شود. بریف و متن ذخیره‌شده در پروژه می‌ماند.', ok: 'حذف رسانه', danger: true })) return;
      await send('drop', { host: m.host }); chosen.delete(m.host); await refresh(); draw(); }) }, 'حذف') }], item.media),
    el('div', { style: 'margin-top:.9rem' }, el('button', { cls: 'btn main', onclick: () => to('anchors') }, 'مرحلهٔ بعد: انکرتکست'))] : [el('p', { cls: 'muted' }, 'از فهرست بالا رسانه اضافه کنید.')]));
  }
  draw();
  body.replaceChildren(el('section', { cls: 'panel' }, el('h2', {}, 'پیدا کردن رسانه'),
    state.triboon ? [el('div', { cls: 'themes' }, el('p', { cls: 'muted small' }, 'موضوع رسانه، پیشنهادشده از مفهوم کلمه‌های شما:'), pills),
      el('div', { cls: 'filters form' }, field('حداکثر قیمت (تومان)', filters.max_price), field('حداقل ترافیک ماهانه', filters.min_organic_traffic), field('حداقل ایندکس (٪)', filters.min_index_rate), field('حداقل لینک فالو', filters.min_follow), field('دستهٔ رسانه', filters.category), field('جست‌وجو', filters.text)),
      el('div', { cls: 'row' }, el('button', { cls: 'btn main', onclick: busy(search) }, 'پیشنهاد رسانه از تریبون'), state.signal && el('button', { cls: 'btn', onclick: busy(() => topical()) }, 'رسانه‌های هم‌موضوع از سئو سیگنال'), el('button', { cls: 'btn', onclick: () => pack('reportage-media') }, 'انتخاب با Claude بر اساس قواعد متنی'))]
      : [el('p', { cls: 'muted', style: 'margin:.2rem 0 .8rem' }, 'Claude با کانکتور تریبون خودتان جست‌وجو می‌کند و جدولش را اینجا برمی‌گردانید. ', el('a', { href: '#/connections' }, 'اتصال مستقیم تریبون'), ' این رفت‌وبرگشت را حذف می‌کند.'),
        el('div', { cls: 'row' }, el('button', { cls: 'btn main', onclick: () => pack('reportage-media') }, 'پیدا کردن با Claude و تریبون'), state.signal && el('button', { cls: 'btn', onclick: busy(() => topical()) }, 'رسانه‌های هم‌موضوع از سئو سیگنال'))],
    note, results,
    el('details', { style: 'margin-top:1rem' }, el('summary', {}, 'وارد کردن جدول رسانه‌ها'), el('div', { cls: 'form', style: 'margin-top:.6rem' }, paste, el('div', {}, el('button', { cls: 'btn', onclick: busy(async () => { const { added } = await send('import', { text: paste.value }); paste.value = ''; toast(`${num(added)} رسانه اضافه شد.`); await refresh(); draw(); }) }, 'افزودن رسانه‌ها'))))), picked);
}

const card = (m, extra, ...inside) => el('section', { cls: 'panel' }, el('header', {}, host(m), extra), ...inside);
const problems = (rows) => rows.map((w) => el('p', { cls: 'small down' }, digits(w)));
const capacity = (m) => [m.max_word && `سقف ${num(m.max_word)} کلمه`, m.follow !== null && `${num(m.follow)} لینک فالو`, m.nofollow ? `${num(m.nofollow)} لینک نوفالو` : ''].filter(Boolean).join('، ') || 'سقف لینک و کلمه معلوم نیست';

// ---------- انکرتکست ----------
function anchors({ body, data, item, project, send, refresh, to }) {
  const home = `${new URL(item.targets[0].url).origin}/`, said = {};
  const warn = () => item.media.forEach((m) => said[m.host]?.replaceChildren(...problems(m.warnings)));
  const editor = (m) => {
    const rows = m.anchors.map((a) => ({ ...a })), grid = el('div', { cls: 'anchors' }), hints = el('datalist', { id: `hints-${m.host}` }, [...new Set(item.targets.flatMap((t) => [...t.words, ...t.longtail]).concat(item.brand || []))].map((v) => el('option', { value: v })));
    // ردیف نیمه‌کاره ذخیره نمی‌شود تا کامل شود
    const save = async () => { try { await send('anchors', { host: m.host, anchors: rows.filter((r) => r.text.trim() && (r.type === 'brand' || r.url)) }); await refresh(); warn(); } catch (error) { toast(error.message); } };
    const draw = () => grid.replaceChildren(...rows.map((r) => {
      const places = [...item.targets.map((t) => t.url), home];
      if (r.url && !places.includes(r.url)) places.push(r.url);
      return el('div', { cls: 'anchor' },
        el('select', { 'aria-label': 'نوع انکر', onchange: (e) => { r.type = e.target.value; if (r.type === 'brand') r.url = ''; else r.url ||= r.type === 'mention' ? home : item.targets[0].url; if (['brand', 'mention'].includes(r.type) && item.brand) r.text = item.brand; draw(); save(); } }, Object.entries(data.types).map(([k, t]) => el('option', { value: k, selected: k === r.type }, t.title))),
        el('input', { value: r.text, list: hints.id, placeholder: 'متن انکر', 'aria-label': 'متن انکر', onchange: (e) => { r.text = e.target.value; save(); } }),
        r.type === 'brand' ? el('span', { cls: 'muted small' }, 'بدون لینک') : el('select', { 'aria-label': 'مقصد', onchange: (e) => { r.url = e.target.value; save(); } }, [...new Set(places)].map((u) => el('option', { value: u, selected: u === r.url }, u === home ? 'صفحهٔ اصلی' : (item.targets.find((t) => t.url === u)?.label || u).replace(/^https?:\/\/[^/]+/, '')))),
        el('button', { cls: 'link small', 'aria-label': `حذف انکر ${r.text}`, onclick: () => { rows.splice(rows.indexOf(r), 1); draw(); save(); } }, 'حذف'));
    }), hints, el('div', { cls: 'row' }, el('button', { cls: 'link', onclick: () => { rows.push({ type: item.types.find((t) => t !== 'brand') || 'exact', text: '', url: item.targets[0].url }); draw(); } }, 'افزودن انکر'), el('button', { cls: 'link', onclick: busy(async () => { await send('suggest', { host: m.host }); await refresh(); anchors(ctx); }) }, 'پیشنهاد دوباره')));
    said[m.host] = el('div', { 'aria-live': 'polite' });
    draw();
    return card(m, el('span', { cls: 'muted small' }, capacity(m)), grid, said[m.host]);
  };
  const ctx = { body, data, item, project, send, refresh, to }, empty = item.media.some((m) => !m.anchors.length);
  body.replaceChildren(el('section', { cls: 'panel' }, el('header', {}, el('div', {}, el('h2', {}, 'انکرتکست هر رسانه'), el('p', { cls: 'muted small' }, 'از نوع‌هایی که انتخاب کرده‌اید چیده می‌شود: اگزکت هر کلمه یک بار، لانگ‌تیل از سرچ کنسول همان صفحه، و بیشتر از سقف لینک رسانه نه. هر تغییر خودش ذخیره می‌شود و تأیید بریف همان رسانه را برمی‌دارد.'),
    !item.brand && el('p', { cls: 'small down' }, 'نام برند ثبت نشده است، پس برند منشن و لینک منشن پیشنهاد نمی‌شود. آن را در مرحلهٔ اول بنویسید.')),
  empty && el('button', { cls: 'btn main', onclick: busy(async () => { const { filled } = await send('suggest'); await refresh(); toast(filled ? `انکر ${num(filled)} رسانه پیشنهاد شد.` : 'با نوع‌ها و سقف لینک فعلی انکری پیدا نشد؛ دستی اضافه کنید.'); anchors(ctx); }) }, 'پیشنهاد انکرها'))),
  ...item.media.map(editor), el('p', {}, el('button', { cls: `btn${empty ? '' : ' main'}`, onclick: () => to('titles') }, 'مرحلهٔ بعد: عنوان')));
  warn();
}

// ---------- عنوان ----------
function titles({ body, item, send, pack, refresh, to }) {
  const bare = item.media.filter((m) => !m.anchors.length);
  const one = (m) => {
    const own = el('input', { value: m.title, placeholder: 'عنوان را انتخاب کنید یا خودتان بنویسید', 'aria-label': `عنوان ${m.name}` });
    const save = async (title) => { try { await send('title', { host: m.host, title }); await refresh(); toast('عنوان ذخیره شد.'); } catch (error) { toast(error.message); } };
    own.addEventListener('change', () => save(own.value));
    return card(m, el('span', { cls: 'muted small' }, m.anchors.map((a) => a.text).join('، ')), m.ideas.length > 0 && el('div', { cls: 'kinds one' }, m.ideas.map((i) => el('label', {}, el('input', { type: 'radio', name: `title-${m.host}`, checked: i.title === m.title, onchange: () => { own.value = i.title; save(i.title); } }), el('span', {}, el('strong', {}, i.title), i.angle && el('span', { cls: 'muted small' }, i.angle))))), el('div', { cls: 'form' }, field('عنوان نهایی', own)));
  };
  const asked = item.media.some((m) => m.ideas.length);
  body.replaceChildren(el('section', { cls: 'panel' }, el('header', {}, el('div', {}, el('h2', {}, 'عنوان و موضوع هر رسانه'), el('p', { cls: 'muted small' }, 'مدل برای هر رسانه سه عنوان می‌دهد که هم به انکرها بخورد و هم به مخاطب همان رسانه؛ شما یکی را انتخاب می‌کنید.'), bare.length > 0 && el('p', { cls: 'small down' }, `اول انکرتکست این رسانه‌ها را مشخص کنید: ${bare.map((m) => m.name).join('، ')}`)),
    bare.length ? el('button', { cls: 'btn main', onclick: () => to('anchors') }, 'رفتن به انکرتکست') : el('button', { cls: `btn${asked ? '' : ' main'}`, onclick: () => pack('reportage-topics') }, asked ? 'پیشنهاد دوباره' : 'پیشنهاد عنوان با مدل'))),
  ...item.media.map(one), el('p', {}, el('button', { cls: `btn${asked ? ' main' : ''}`, onclick: () => to('text') }, 'مرحلهٔ بعد: بریف و متن')));
}

// ---------- بریف، تأیید، متن و انتشار ----------
function text(ctx) {
  const { body, data, item, send, act, pack, refresh, to } = ctx;
  const read = async (m) => {
    const { id, html } = await send('brief', { host: m.host }), page = el('div', { cls: 'answer preview' });
    page.innerHTML = html; // render_html.py همهٔ متن را escape می‌کند
    const box = sheet(`بریف ${m.name}`, el('h2', {}, `بریف ${m.name}`), page, el('div', { cls: 'row', style: 'margin-top:1rem' }, m.approved ? el('span', { cls: 'tag done' }, 'تأیید شده') : el('button', { cls: 'btn main', onclick: busy(async () => { await send('approve', { host: m.host, answer: id }); box.close(); await refresh(); text(ctx); toast('بریف تأیید شد؛ حالا متن را بسازید.'); }) }, 'تأیید بریف'),
      el('button', { cls: 'btn', onclick: () => { box.close(); pack('reportage-brief', m.host); } }, 'بازخورد و اصلاح')));
    box.classList.add('wide');
  };
  const NEXT = { anchors: ['انتخاب انکرتکست', () => to('anchors')], title: ['انتخاب عنوان', () => to('titles')], brief: ['ساخت بریف', (m) => pack('reportage-brief', m.host)], approve: ['خواندن و تأیید بریف', read], text: ['نوشتن متن', (m) => pack('reportage-article', m.host)], publish: ['دیدن متن', (m) => pack('reportage-article', m.host)], done: null };
  const one = (m) => {
    const own = el('textarea', { rows: 3, value: m.own_rules, placeholder: 'مثلاً: نام رقیب نیاید، لینک در پاراگراف اول ممنوع است' }), live = el('input', { dir: 'ltr', value: m.published, placeholder: `https://${m.host}/…`, onchange: async () => { try { await send('publish', { host: m.host, url: live.value }); await refresh(); text(ctx); toast('ذخیره شد.'); } catch (error) { toast(error.message); } } });
    const given = Object.entries({ text: 'متن', link: 'لینک' }).filter(([k]) => m.rules?.[k]), act1 = NEXT[m.step];
    return card(m, el('div', { cls: 'row' }, el('span', { cls: `tag${m.step === 'done' ? ' done' : ''}` }, m.step === 'done' ? 'منتشر شد' : `نوبت ${data.steps[m.step]}`), act1 && el('button', { cls: 'btn main', onclick: busy(() => act1[1](m)) }, act1[0])),
      m.title && el('p', {}, el('strong', {}, m.title)), el('p', { cls: 'muted small' }, capacity(m)),
      m.brief && m.step !== 'approve' && el('p', {}, el('button', { cls: 'link small', onclick: busy(() => read(m)) }, m.approved ? 'دیدن بریف تأییدشده' : 'دیدن بریف')),
      m.written && m.anchors.length > 0 && (m.problems.length ? el('div', { cls: 'notice' }, el('strong', {}, 'کنترل متن: این موارد را اصلاح کنید'), problems(m.problems)) : el('p', { cls: 'small up' }, 'کنترل متن: طول، لینک‌ها و انکرها با برنامه و سقف رسانه جور است. قوانین نوشتاری را خودتان بخوانید.')),
      el('details', { open: !given.length && !m.own_rules && ['brief', 'title', 'anchors'].includes(m.step) }, el('summary', { cls: 'small' }, `قوانین رسانه${given.length || m.own_rules ? '' : ' (ثبت نشده)'}`), given.map(([k, title]) => el('div', { cls: 'given' }, el('strong', {}, `قوانین ${title} در تریبون`), el('p', { cls: 'small lines' }, m.rules[k]))),
        el('div', { cls: 'form', style: 'margin-top:.5rem' }, field(`قانون‌هایی که خودتان از ${m.name} می‌دانید؛ برای همهٔ رپورتاژهای این پروژه`, own), el('div', {}, el('button', { cls: 'btn', onclick: busy(async () => { await act('rules', { host: m.host, text: own.value }); await refresh(); toast('قوانین ذخیره شد.'); }) }, 'ذخیرهٔ قوانین')))),
      (m.written || m.published) && el('div', { cls: 'form', style: 'margin-top:.7rem' }, field('لینک متن منتشرشده', live)));
  };
  body.replaceChildren(el('section', { cls: 'panel' }, el('header', {}, el('div', {}, el('h2', {}, 'بریف، تأیید و متن'), el('p', { cls: 'muted small' }, 'برای هر رسانه اول بریف ساخته می‌شود، شما تأییدش می‌کنید و بعد متن از روی همان نوشته می‌شود. سقف‌ها و قوانین رسانه در هر دو هست.')),
    ctx.state.triboon && el('button', { cls: 'btn', onclick: busy(async () => { const { found } = await send('refresh'); await refresh(); text(ctx); toast(found ? `اطلاعات ${num(found)} رسانه از تریبون تازه شد.` : 'تریبون برای این رسانه‌ها چیزی برنگرداند.'); }) }, 'گرفتن قوانین از تریبون'))), ...item.media.map(one));
}
