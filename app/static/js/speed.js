import { ago, api, busy, copy, csv, day, digits, el, field, go, num, pageLink, table, toast } from './core.js';
import { vital } from './charts.js';

const GRADE = { good: ['خوب', 'done'], mid: ['متوسط', 'mid'], poor: ['ضعیف', 'strong'] };
const LEVEL = { high: 'strong', mid: 'mid', low: '' };
const CORE = ['lcp', 'inp', 'cls'], MEANS = { lcp: 'از کلیک تا دیدن تصویر یا متن اصلی صفحه', inp: 'از لمس دکمه یا منو تا عکس‌العمل صفحه', cls: 'پرش متن و دکمه‌ها هنگام باز شدن صفحه' };
const PARTS = { server: 'پاسخ سرور', wait: 'انتظار تا شروع دانلود تصویر', load: 'دانلود تصویر', draw: 'انتظار تا نمایش' };
const DEVICES = { phone: 'موبایل', desktop: 'دسکتاپ' };
const SEEN = { size: 'عرض و ارتفاع ندارد', font: 'با آمدن فونت می‌پرد', frame: 'iframe یا محتوایی که بعداً می‌آید' };
const time = (ms) => (ms >= 950 ? `${num(ms / 1000)} ثانیه` : `${num(ms, 0)} میلی‌ثانیه`);
const size = (b) => (b >= 950000 ? `${num(b / 1e6)} مگابایت` : `${num(Math.max(1, b / 1000), 0)} کیلوبایت`);
const say = (key, value) => (value === null || value === undefined ? '–' : key === 'cls' ? num(value, 2) : time(value));
const rtl = (text) => el('span', { dir: 'rtl' }, text);

/** سرعت برای کاربران واقعی، علت‌های مشترک کندی و آزمایش صفحه‌ها. همهٔ نتیجه‌گیری‌ها از سرور می‌آید. */
export async function speed(place) {
  const { root, project, state, params } = place, { slug } = project, staff = state.user.role !== 'viewer', admin = state.user.role === 'admin';
  const device = params.device === 'desktop' ? 'desktop' : 'phone';
  const data = await api('GET', `/api/projects/${slug}/speed?device=${device}`), { site, limits, names } = data;
  const live = staff && !data.sample && data.connected && !data.no_domain;
  const act = (action, body = {}) => api('POST', `/api/projects/${slug}/speed/${action}`, body);
  const again = async () => { if (!root.isConnected) return; const y = scrollY; await speed(place); scrollTo(0, y); };
  const grade = (key, value) => (value <= limits[key][0] ? 'good' : value > limits[key][1] ? 'poor' : 'mid');
  const tag = (key, value) => { const [title, cls] = GRADE[grade(key, value)]; return el('span', { cls: `tag ${cls}` }, title); };
  const work = el('div', { 'aria-live': 'polite' });

  // ---------- آزمایش ----------
  const follow = async (first) => {
    const bar = el('i', { style: 'width:4%' }), text = el('p', {}), stop = el('button', { cls: 'btn', onclick: busy(async () => { await act('stop'); stop.disabled = true; stop.textContent = 'بعد از صفحهٔ فعلی می‌ایستد'; }) }, 'نگه داشتن');
    const box = el('section', { cls: 'panel' }, el('div', { cls: 'row spread' }, el('div', {}, text, el('p', { cls: 'muted small' }, 'هر صفحه معمولاً کمتر از یک دقیقه طول می‌کشد. می‌توانید این صفحه را ببندید؛ کار روی سرور ادامه دارد.')), stop), el('div', { cls: 'progress' }, bar));
    const draw = (r) => { text.textContent = `گوگل صفحه‌ها را آزمایش می‌کند: ${num(r.done)} از ${num(r.goal)}`; bar.style.width = `${Math.max(4, (100 * r.done) / r.goal)}%`; };
    draw(first);
    work.replaceChildren(box);
    for (;;) {
      await new Promise((r) => { setTimeout(r, 2000); });
      if (!box.isConnected) return undefined;
      if (document.hidden) continue;
      const now = await api('GET', `/api/projects/${slug}/speed/progress`).catch(() => null);
      if (!box.isConnected) return undefined;
      if (now?.run) draw(now.run); else if (now) return again();
    }
  };
  const run = (ids) => busy(async () => { await act('test', { ...(ids ? { ids } : {}), devices: [device] }); await again(); work.scrollIntoView({ block: 'center' }); });
  const refresh = busy(async () => { const done = await act('refresh'); toast(done.found ? 'دادهٔ کاربران واقعی به‌روز شد.' : 'گوگل برای این سایت دادهٔ کاربران واقعی ندارد.'); await again(); });

  if (data.no_domain) { root.replaceChildren(el('section', { cls: 'panel' }, el('p', {}, 'این پروژه هنوز دامنه ندارد. بعد از بالا آمدن سایت، سرعتش را اینجا بسنجید.'))); return; }
  if (!data.connected && !site && !data.tested) {
    root.replaceChildren(el('section', { cls: 'panel start-sales' }, el('h2', {}, 'کلید سرعت گوگل وصل نیست'), el('p', {}, 'با یک کلید رایگان گوگل، اینجا می‌بینید سایت برای کاربران واقعی چقدر سریع باز می‌شود، چه چیزی کندش کرده و برنامه‌نویس دقیقاً چه کند.'),
      admin ? el('a', { cls: 'btn main', href: '#/connections?open=pagespeed' }, 'وصل کردن کلید') : el('p', { cls: 'muted' }, staff ? 'کلید را مدیر در «اتصال‌ها» وصل می‌کند.' : 'هنوز عددی برای نمایش نیست.')));
    return;
  }
  if (!data.at && !data.tested && !data.run) {
    const begin = el('button', { cls: 'btn main', onclick: busy(async () => { await act('refresh'); await act('test', { devices: ['phone'] }); await again(); }) }, 'شروع سنجش');
    root.replaceChildren(data.error ? el('div', { cls: 'notice bad' }, data.error) : '', el('section', { cls: 'panel start-sales' }, el('h2', {}, 'اولین سنجش سرعت'), el('p', {}, `اول تجربهٔ ۲۸ روز اخیر کاربران واقعی گرفته می‌شود، بعد گوگل ${num(data.pages.length)} صفحهٔ مهم را در موبایل آزمایش می‌کند تا علت کندی معلوم شود. صفحه‌ها از روی کلیک و فروش انتخاب شده‌اند و بعداً می‌توانید عوضشان کنید.`),
      live ? [begin, el('p', { cls: 'muted small' }, 'رایگان است و چیزی در سایت عوض نمی‌شود. هر صفحه یک بار از سرور گوگل باز می‌شود.')] : el('p', { cls: 'muted' }, 'هنوز عددی گرفته نشده است.')));
    return;
  }

  // ---------- کاربران واقعی ----------
  const seg = (label, items, now, pick) => el('div', { cls: 'seg', role: 'group', 'aria-label': label }, Object.entries(items).map(([key, title]) => el('button', { type: 'button', 'aria-pressed': String(key === now), onclick: () => pick(key) }, title)));
  const bars = (share) => el('div', { cls: 'shares' }, el('div', { cls: 'split', 'aria-hidden': 'true' }, ['good', 'mid', 'poor'].map((k, i) => share[i] > 0 && el('i', { cls: k, style: `flex-grow:${share[i]}` }))), el('p', { cls: 'small muted' }, `${num(share[0])}٪ خوب، ${num(share[1])}٪ متوسط، ${num(share[2])}٪ ضعیف`));
  const metric = (key) => {
    const m = site.now.metrics[key];
    return el('div', {}, el('span', { cls: 'muted' }, names[key], ' ', el('bdi', { cls: 'small' }, key.toUpperCase())), m ? [el('strong', {}, rtl(say(key, m.p75)), tag(key, m.p75)), el('p', { cls: 'small' }, `مرز خوب: ${say(key, limits[key][0])}`), bars(m.share)] : [el('strong', {}, '–'), el('p', { cls: 'small muted' }, 'دادهٔ کافی نیست')], el('p', { cls: 'muted small' }, MEANS[key]));
  };
  const headline = !site ? `گوگل برای ${DEVICES[device]} این سایت دادهٔ کاربران واقعی ندارد` : site.state === 'pass' ? `سرعت سایت برای کاربران ${DEVICES[device]} خوب است` : site.failing.length ? `در ${DEVICES[device]}، ${data.slow[site.failing[0]]}${site.failing.length > 1 ? ` و ${num(site.failing.length - 1)} سنجهٔ دیگر هم خوب نیست` : ''}` : 'دادهٔ گوگل برای نتیجه‌گیری کامل نیست';
  const server = site?.now.metrics.ttfb, parts = site?.now.parts;
  const biggest = parts && Object.entries(parts).sort((a, b) => b[1] - a[1])[0];
  const chart = el('div', { cls: 'plot' }), keys = CORE.filter((k) => site?.weeks.some((w) => w[k] !== null)), pickMetric = el('div');
  const plot = (key) => { pickMetric.replaceChildren(seg('سنجهٔ نمودار', Object.fromEntries(keys.map((k) => [k, names[k]])), key, plot)); chart.replaceChildren(vital(site.weeks, key, names[key], limits[key][0], (v) => say(key, v))); };
  const users = el('section', { cls: 'panel' }, el('header', {}, el('div', {}, el('h2', {}, headline), el('p', { cls: 'muted small' }, site ? ['کاربران واقعی ', el('bdi', {}, 'Chrome'), site.now.span.length ? ` در ۲۸ روز تا ${day(site.now.span[1])}. ` : '. ', 'سه‌چهارم بازدیدها همین عدد یا بهتر از آن را داشته‌اند.'] : 'این برای سایت تازه یا کم‌بازدید عادی است و ایراد نیست. آزمایش صفحه‌ها در پایین همچنان علت کندی را نشان می‌دهد.')),
    el('div', { cls: 'row inline' }, seg('دستگاه', DEVICES, device, (d) => go(slug, 'speed', d === 'phone' ? {} : { device: d })), live && el('button', { cls: 'btn', onclick: refresh }, 'به‌روزرسانی'))),
  site && el('div', { cls: 'figures flat vitals' }, CORE.map(metric)),
  staff && site && el('div', { cls: 'small few' }, server && el('p', {}, 'پاسخ سرور برای همین کاربران: ', rtl(time(server.p75)), ' ', tag('ttfb', server.p75), grade('ttfb', server.p75) !== 'good' && '؛ این زمان به همهٔ مرحله‌های بعد اضافه می‌شود، پس اول کش و هاست را ببینید.'),
    biggest && el('p', {}, 'بیشترین زمان نمایش تصویر اصلی صرف «', PARTS[biggest[0]], `» می‌شود (${time(biggest[1])}). `, Object.entries(parts).filter(([k]) => k !== biggest[0]).map(([k, ms]) => `${PARTS[k]}: ${time(ms)}`).join('، '), '.')));
  const trend = keys.length > 0 && site.weeks.length > 4 && el('section', { cls: 'panel' }, el('header', {}, el('div', {}, el('h2', {}, 'هفته به هفته'), el('p', { cls: 'muted small' }, 'پایین‌تر بهتر است. هر نقطه میانگین لغزان ۲۸ روز تا همان تاریخ است؛ پس اثر یک اصلاح کم‌کم و تا چهار هفته دیده می‌شود.')), pickMetric), chart,
    el('details', { cls: 'small' }, el('summary', {}, 'عددهای هر هفته'), table([{ title: 'تا تاریخ', cell: (w) => day(w.date) }, ...keys.map((k) => ({ title: names[k], n: 1, cell: (w) => rtl(say(k, w[k])) }))], [...site.weeks].reverse())));
  if (trend) plot(keys.find((k) => k === site.failing[0]) || keys[0]);

  // ---------- کارها ----------
  const rowOf = (r) => el('li', {}, r.url ? el('bdi', { cls: 'url' }, r.url.replace(/^https?:\/\//, '')) : el('bdi', { cls: r.spot ? 'url' : '' }, r.name || r.spot), ' ', el('span', { cls: 'muted small' }, [r.waste ? `${size(r.waste)} از ${size(r.bytes)} کم می‌شود` : r.bytes ? size(r.bytes) : '', r.ms ? time(r.ms) : '', SEEN[r.why] || '', r.on.length > 1 ? `در ${num(r.on.length)} صفحه` : ''].filter(Boolean).join('، ')));
  const mark = (w, value, text) => busy(async () => { await act('mark', { id: w.id, state: value, device }); toast(text); await again(); });
  const inside = (w) => el('div', { cls: 'inner' }, el('div', { cls: 'two' }, el('section', {}, el('h3', {}, 'چرا مهم است'), el('p', {}, w.why), w.place && el('p', { cls: 'few' }, digits(w.place))), el('section', {}, el('h3', {}, 'راه‌حل'), el('p', {}, w.fix), w.wordpress && el('p', { style: 'margin-top:.35rem' }, el('strong', {}, 'در وردپرس: '), w.wordpress))),
    el('div', { cls: 'row' }, el('button', { cls: 'btn', onclick: () => copy(w.ticket, 'کپی شد؛ برای کسی که رفعش می‌کند بفرستید.') }, 'کپی دستور کار'), live && el('button', { cls: 'btn', onclick: run(w.pages.map((p) => p.id)) }, `آزمایش دوبارهٔ ${w.pages.length === 1 ? 'همین صفحه' : `${num(w.pages.length)} صفحه`}`),
      live && (w.state ? el('button', { cls: 'link small', onclick: mark(w, '', 'به فهرست کارها برگشت.') }, 'برگرداندن به کارها') : [el('button', { cls: 'link small', onclick: mark(w, 'done', 'ثبت شد. کش سایت را پاک کنید و «آزمایش دوباره» را بزنید تا تأیید شود.') }, 'انجام شد'), el('button', { cls: 'link small', onclick: mark(w, 'waived', 'کنار گذاشته شد؛ پایین فهرست می‌ماند.') }, 'لازم نیست')])),
    el('div', { cls: 'two' }, w.rows.length > 0 && el('section', {}, el('h3', {}, 'از کجا می‌آید'), el('ul', { cls: 'turns' }, w.rows.map(rowOf))), el('section', {}, el('h3', {}, 'صفحه‌ها'), el('ul', { cls: 'turns' }, w.pages.map((p) => el('li', {}, pageLink(p.url, p.label)))))));
  const cause = (w) => {
    const under = el('tr', { hidden: true, id: `cause-${w.id}` }, el('td', { colspan: 4 }));
    const open = (on) => { under.hidden = !on; name.setAttribute('aria-expanded', String(on)); if (on && !under.firstChild.firstChild) under.firstChild.append(inside(w)); place.open = on ? w.id : ''; };
    const name = el('button', { cls: 'link word', 'aria-expanded': 'false', 'aria-controls': under.id, onclick: () => open(under.hidden) }, w.title);
    const nodes = [el('tr', {}, el('td', {}, el('div', { cls: 'named' }, el('span', { cls: `tag ${LEVEL[w.level]}` }, data.levels[w.level]), el('div', {}, name, el('div', { cls: 'small muted' }, digits(w.evidence), w.state === 'done' && el('span', { cls: 'tag done' }, 'انجام شد؛ منتظر آزمایش'), w.back && el('span', { cls: 'tag mid' }, 'بعد از آزمایش هنوز هست'))))),
      el('td', { cls: 'extra' }, w.metric ? names[w.metric] : '–'), el('td', { cls: 'extra' }, w.kinds.map(([kind, n, of]) => (of > 1 ? `${kind} ${num(n)} از ${num(of)}` : kind)).join('، ')), el('td', { cls: 'extra' }, w.who)), under];
    if (place.open === w.id) open(true);
    return nodes;
  };
  const grid = (list) => el('table', { cls: 'words finds causes' }, el('thead', {}, el('tr', {}, ['مشکل', 'روی چه اثر دارد', 'در کدام صفحه‌ها', 'مسئول'].map((t, i) => el('th', { scope: 'col', cls: i ? 'extra' : null }, t)))), el('tbody', {}, list.map(cause)));
  let todo = '';
  if (staff) {
    const open = data.works.filter((w) => w.state !== 'waived' && w.level !== 'low'), rest = data.works.filter((w) => w.state !== 'waived' && w.level === 'low'), away = data.works.filter((w) => w.state === 'waived');
    todo = data.tested > 0 && el('section', { cls: 'panel' }, el('header', {}, el('div', {}, el('h2', {}, open.length ? 'کارها، مهم‌ترین اول' : 'کار مهمی برای سرعت باز نیست'), el('p', { cls: 'muted small' }, `از آزمایش ${num(data.tested)} صفحه در ${DEVICES[device]}. ترتیب از اثر روی سنجه‌ای که برای کاربران واقعی خوب نیست و از کلیک صفحه‌ها می‌آید.`)), !data.run && el('button', { cls: 'btn main', onclick: () => go(slug, 'pack', { playbook: 'speed-fix' }) }, 'برنامهٔ رفع با مدل')),
      open.length > 0 && grid(open), rest.length > 0 && el('details', { cls: 'more', open: rest.some((w) => w.id === place.open) }, el('summary', {}, `${num(rest.length)} مورد اختیاری`), el('p', { cls: 'muted small' }, 'اثرشان کم است یا سنجهٔ مربوط برای کاربران واقعی همین حالا خوب است.'), grid(rest)),
      away.length > 0 && el('details', { cls: 'more' }, el('summary', {}, `${num(away.length)} مورد کنار گذاشته‌شده`), grid(away)),
      data.marks.length > 0 && el('p', { cls: 'small', style: 'margin-top:.8rem' }, el('span', { cls: 'up' }, 'با آزمایش دوباره تأیید شد: '), data.marks.map((m) => `${m.title} (${day(m.at.slice(0, 10))})`).join('، ')));
  }

  // ---------- صفحه‌ها ----------
  const cell = (title, ...body) => el('td', { cls: 'n', 'data-label': title }, body);
  const felt = (p, key) => { const m = p.field?.metrics[key]; return cell(names[key], m ? [rtl(say(key, m.p75)), el('div', {}, tag(key, m.p75))] : el('span', { cls: 'muted' }, '–')); };
  const lab = (p) => {
    if (p.failed) return el('td', { 'data-label': 'آزمایش' }, el('p', { cls: 'small down' }, digits(p.failed.text)));
    if (!p.lab) return el('td', { 'data-label': 'آزمایش' }, el('span', { cls: 'muted small' }, 'آزمایش نشده'));
    const { metrics: m, score } = p.lab;
    return el('td', { 'data-label': 'آزمایش' }, el('strong', {}, time(m.lcp)), el('div', { cls: 'small muted' }, `${size(p.lab.bytes)}، امتیاز ${num(score)}`), p.old && el('div', { cls: 'small' }, p.moved ? el('span', { cls: p.moved > 0 ? 'up' : 'down' }, `${p.moved > 0 ? 'بهتر' : 'کندتر'} از قبل: ${time(p.old.metrics.lcp)}، امتیاز ${num(p.old.score)}`) : el('span', { cls: 'muted' }, `بدون تغییر معنادار (قبل ${num(p.old.score)})`)));
  };
  const drop = (p) => busy(async () => { await act('choose', { remove: p.id }); toast('از فهرست برداشته شد. با نوشتن آدرسش برمی‌گردد.'); await again(); });
  const anyField = data.pages.some((p) => p.field), clicks = data.pages.some((p) => p.clicks);
  const heads = ['صفحه', clicks && ['کلیک', 'n'], ...(anyField ? CORE.map((k) => [names[k], 'n']) : []), staff && 'آزمایش: نمایش محتوای اصلی', staff && 'مهم‌ترین کار'].filter(Boolean);
  const line = (p) => el('tr', {}, el('td', {}, pageLink(p.url, p.label), el('div', { cls: 'muted small' }, p.type)), clicks && cell('کلیک', num(p.clicks)), anyField && CORE.map((k) => felt(p, k)), staff && lab(p),
    staff && el('td', { cls: 'todo' }, p.next || (p.lab ? el('span', { cls: 'muted' }, 'کار مهمی نیست') : ''), live && el('div', { cls: 'small acts-in' }, el('button', { cls: 'link', 'aria-label': `آزمایش ${p.label}`, onclick: run([p.id]) }, p.lab ? 'آزمایش دوباره' : 'آزمایش'), el('button', { cls: 'link quiet', 'aria-label': `برداشتن ${p.label}`, onclick: drop(p) }, 'برداشتن'))));
  const url = el('input', { dir: 'ltr', placeholder: '/product-category/…', maxlength: 600 });
  const adder = live && el('form', { cls: 'row', onsubmit: (e) => { e.preventDefault(); } }, field('اضافه کردن صفحه', url), el('button', { cls: 'btn', onclick: busy(async () => { await act('choose', { add: url.value }); toast('اضافه شد. حالا آزمایشش کنید.'); await again(); }) }, 'اضافه کردن'));
  const COLUMNS = [['page', (p) => p.url], ['type', (p) => p.type], ['clicks', (p) => p.clicks], ...CORE.map((k) => [`real_${k}`, (p) => p.field?.metrics[k]?.p75]), ...(staff ? [['test_score', (p) => p.lab?.score], ...['lcp', 'tbt', 'cls', 'ttfb'].map((k) => [`test_${k}`, (p) => p.lab?.metrics[k]]), ['test_bytes', (p) => p.lab?.bytes], ['next_step', (p) => p.next]] : [])].map(([title, raw]) => ({ title, raw: (p) => raw(p) ?? '' }));
  const pagesBox = data.pages.length > 0 && (staff || anyField) && el('section', { cls: 'panel' }, el('header', {}, el('div', {}, el('h2', {}, 'صفحه‌های مهم'), el('p', { cls: 'muted small' }, anyField ? 'سه ستون اول از کاربران واقعی است؛ «–» یعنی همان صفحه به‌تنهایی بازدید کافی ندارد.' : 'گوگل برای تک‌تک این صفحه‌ها دادهٔ کاربران واقعی ندارد؛ برای صفحهٔ کم‌بازدید عادی است.')),
    el('div', { cls: 'row inline' }, el('button', { cls: 'link small', onclick: () => csv(`speed-${slug}`, COLUMNS, data.pages) }, 'خروجی CSV'), live && !data.run && el('button', { cls: 'btn', onclick: run() }, data.tested ? 'آزمایش دوبارهٔ همه' : `آزمایش ${num(data.pages.length)} صفحه`))),
  el('div', { cls: 'table' }, el('table', { cls: 'words sold speeds' }, el('thead', {}, el('tr', {}, heads.map((h) => el('th', { scope: 'col', cls: Array.isArray(h) ? h[1] : null }, Array.isArray(h) ? h[0] : h)))), el('tbody', {}, data.pages.map(line)))), adder);

  const about = staff && el('details', { cls: 'panel' }, el('summary', {}, el('strong', {}, 'این عددها را چطور بخوانیم')), el('ul', { cls: 'turns', style: 'margin-top:.6rem' }, el('li', {}, el('strong', {}, 'کاربران واقعی'), ' معیار گوگل است و می‌گوید سایت کند هست یا نه. فقط Chrome در دسکتاپ و اندروید را می‌شمارد، نه آیفون.'),
    el('li', {}, el('strong', {}, 'آزمایش'), ' برای پیدا کردن علت است: یک گوشی متوسط با اینترنت کند شبیه‌سازی می‌شود و صفحه از سرور گوگل در خارج از کشور باز می‌شود؛ پس معمولاً کندتر از تجربهٔ بازدیدکنندهٔ شماست.'),
    el('li', {}, `دو آزمایش پشت هم تا ${num(data.noise)} امتیاز فرق دارند. امتیاز ۱۰۰ هدف نیست؛ هدف «خوب» شدن سه سنجهٔ کاربران واقعی است.`), el('li', {}, 'سرعت در رتبهٔ گوگل اثر کمی دارد و جای محتوای بهتر را نمی‌گیرد. دلیل اصلی این کار، خریداری است که پیش از باز شدن صفحه می‌رود.')));
  root.replaceChildren(...[work, data.sample && el('div', { cls: 'notice' }, 'این پروژه نمونه است و عددهایش ساختگی‌اند.'), data.error && el('div', { cls: 'notice bad' }, `آخرین به‌روزرسانی کامل نشد: ${data.error}`), data.message && el('div', { cls: 'notice bad' }, `آزمایش کامل نشد: ${data.message}`),
    !data.connected && admin && el('div', { cls: 'notice' }, 'کلید سرعت گوگل وصل نیست و این عددها به‌روز نمی‌شوند. ', el('a', { href: '#/connections?open=pagespeed' }, 'وصل کردن کلید')), users, todo, pagesBox, trend,
    el('p', { cls: 'muted small' }, data.at && !data.sample ? `دادهٔ کاربران واقعی ${ago(data.at)} گرفته شده و هر هفته خودکار تازه می‌شود. آزمایش صفحه‌ها فقط با کلیک شما اجرا می‌شود.` : ''), about].filter(Boolean));
  if (data.run) follow(data.run);
}
