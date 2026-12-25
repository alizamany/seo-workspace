import { ago, api, approve, busy, csv, el, field, go, listing, num, pageLink, range, signed, table, toast } from './core.js';
import { describe, suggestions } from './ideas.js';

const SOURCES = { gsc: 'سرچ کنسول', seosignal: 'سئو سیگنال', tracker: 'پایش سئو سیگنال', import: 'ورود دستی', ideas: 'پیشنهاد مدل', sample: 'ساختگی' };
export const act = (slug, action, body) => api('POST', `/api/projects/${slug}/keywords/${action}`, body);

/** جدول انتخابی با سقف نمایش؛ انتخاب با کلید هر ردیف نگه داشته می‌شود. */
function picker(columns, rows, keyOf, selected, onchange, step = 100) {
  let shown = step;
  const box = el('div');
  const draw = () => {
    const visible = rows.slice(0, shown);
    const all = el('input', { type: 'checkbox', 'aria-label': 'انتخاب همهٔ ردیف‌ها', checked: rows.length > 0 && rows.every((r) => selected.has(keyOf(r))), onchange: (e) => {
      rows.forEach((r) => (e.target.checked ? selected.add(keyOf(r)) : selected.delete(keyOf(r)))); draw(); onchange();
    } });
    box.replaceChildren(table([{ title: all, cell: (r) => el('input', { type: 'checkbox', 'aria-label': `انتخاب ${r.keyword}`, checked: selected.has(keyOf(r)), onchange: (e) => {
      if (e.target.checked) selected.add(keyOf(r)); else selected.delete(keyOf(r)); onchange();
    } }) }, ...columns], visible),
    rows.length > shown && el('button', { cls: 'link small', onclick: () => { shown += 300; draw(); } }, `نمایش بیشتر (${num(rows.length - shown)} ردیف دیگر)`) || '');
  };
  draw();
  return box;
}

const quotaText = (q) => (q ? `سهمیهٔ سئو سیگنال: ${num(q.daily)} درخواست امروز${q.plan_limit ? `، ${num(q.plan_limit - q.plan_usage)} واحد در پلن` : ''}` : '');

export async function keywords({ root, project, state, params }) {
  const { slug } = project;
  // همین صفحه سه مرحله از مسیر است: پیشنهاد کلمه، تحقیق کلمه و کلمات رقبا
  const seeding = params.step === 'seeds', rivals = params.step === 'rivals', guided = project.mode === 'new' || Boolean(params.step);
  const data = await api('GET', `/api/projects/${slug}/keywords`);
  const again = () => keywords({ root, project, state, params });

  // ---------- تحقیق ----------
  const kind = el('select', {}, Object.entries(data.kinds).filter(([k]) => !guided || (k === 'competitor') === rivals).map(([k, v]) => el('option', { value: k }, v)));
  const seed = el('input', { placeholder: 'مثلاً کفش کوهنوردی', onkeydown: (e) => { if (e.key === 'Enter') runButton.click(); } });
  const example = () => { seed.placeholder = kind.value === 'competitor' ? 'example.com' : 'مثلاً کفش کوهنوردی'; };
  kind.addEventListener('change', example);
  example();
  const looked = new Set(data.history.map((h) => `${h.kind} ${h.seed}`));
  const past = data.history.filter((h) => (h.kind === 'competitor') === rivals || !guided).slice(0, 8);
  // موضوع‌های بانک برای شروع جست‌وجو؛ خود پیشنهاد سهمیه مصرف نمی‌کند
  const topics = [...new Set(data.clusters.filter((c) => c.bucket !== 'brand').map((c) => c.topic))].slice(0, 12);
  const waiting = (type, words) => [...new Set(words)].filter((w) => !looked.has(`${type} ${w}`));
  const ideas = [
    [!guided, 'competitor', 'رقبایی که خودتان نوشته‌اید', data.rivals.filter((r) => r.written && !r.looked).map((r) => r.host)],
    [!rivals, 'similar', 'محصول‌ها و خدمت‌های شما', waiting('similar', data.ideas.products)],
    [!rivals, 'similar', 'از پرسش‌های شروع', waiting('similar', project.seeds.filter((s) => !data.ideas.products.includes(s)))],
    [!rivals, 'similar', 'موضوع‌های بانک کلمات', waiting('similar', topics.filter((t) => !project.seeds.includes(t) && !data.ideas.products.includes(t)))],
  ].filter(([on, , , words]) => on && words.length);
  const results = el('div'), quota = el('span', { cls: 'muted small' }, quotaText(data.quota));
  const look = async (force) => {
    const found = await act(slug, 'research', { seed: seed.value, kind: kind.value, force });
    quota.textContent = quotaText(found.quota);
    const chosen = new Set(), text = el('input', { placeholder: 'فیلتر', 'aria-label': 'فیلتر نتیجه‌ها' }), minimum = el('input', { type: 'number', min: 0, value: 0, 'aria-label': 'حداقل حجم' });
    // رقیب ممکن است محصول‌های بی‌ربط هم داشته باشد؛ مرتبط یعنی واژهٔ مشترک با بانک کلمات
    const near = found.rows.filter((r) => r.related).length, only = el('input', { type: 'checkbox', onchange: () => draw() });
    const list = el('div'), count = el('span', { cls: 'small' });
    const tell = () => { count.textContent = `${num(chosen.size)} انتخاب‌شده`; };
    const draw = () => {
      const rows = found.rows.filter((r) => r.keyword.includes(text.value.trim()) && (r.volume || 0) >= +minimum.value && (!only.checked || r.related));
      list.replaceChildren(picker([{ title: 'عبارت', cell: (r) => [r.keyword, r.added && el('span', { cls: 'tag', style: 'margin-inline-start:.4rem' }, 'در بانک')] },
        { title: 'حجم ماهانه', n: 1, cell: (r) => num(r.volume) }, { title: 'رقابت', cell: (r) => r.competition || '–' }, { title: 'نیت (حدسی)', cell: (r) => r.intent },
        ...(found.kind === 'competitor' ? [{ title: 'رتبهٔ رقیب', n: 1, cell: (r) => num(r.rank) }, { title: 'صفحهٔ رقیب', cell: (r) => el('bdi', { cls: 'url small' }, r.page || '') }] : [])],
      rows, (r) => r.keyword, chosen, tell, 50));
      tell();
    };
    [text, minimum].forEach((i) => i.addEventListener('input', draw));
    draw();
    const trend = found.trend.length > 5 && el('span', {}, `اوج تقاضا: ${[...found.trend].sort((a, b) => b[1] - a[1]).slice(0, 2).map((t) => t[0]).join('، ')}`);
    results.replaceChildren(el('div', {}, el('div', { cls: 'row small', style: 'margin:.8rem 0;gap:1.2rem' }, el('strong', {}, `${num(found.rows.length)} عبارت برای «${found.seed}»`), trend,
      found.from_cache && el('span', { cls: 'muted' }, `از کش (${ago(found.at)}) `, el('button', { cls: 'link', onclick: busy(() => look(true)) }, 'گرفتن دوباره'))),
    found.rivals.length > 0 && el('p', { cls: 'muted small' }, 'سهم کلیک: ', found.rivals.slice(0, 6).map((r) => el('bdi', { style: 'margin-inline-end:.8rem' }, r))),
    found.rows.length ? [el('div', { cls: 'row inline', style: 'margin:.6rem 0' }, text, el('label', { cls: 'row' }, 'حداقل حجم', minimum), found.kind === 'competitor' && near > 0 && near < found.rows.length && el('label', { cls: 'row' }, only, `فقط مرتبط با بانک کلمات (${num(near)})`), count,
      el('button', { cls: 'btn main', onclick: busy(async () => {
        if (!chosen.size) throw new Error('اول عبارت‌ها را انتخاب کنید.');
        const r = await act(slug, 'add', { items: found.rows.filter((x) => chosen.has(x.keyword)) });
        toast(`${num(r.added)} عبارت تازه اضافه شد.`);
        found.rows.forEach((x) => { if (chosen.has(x.keyword)) x.added = true; });
        chosen.clear(); draw(); await bank();
      }) }, 'افزودن به بانک کلمات')), list] : el('p', { cls: 'muted' }, 'نتیجه‌ای پیدا نشد. عبارت کوتاه‌تر یا نوع دیگری را امتحان کنید.')));
  };
  const runButton = el('button', { cls: 'btn main', onclick: busy(() => look(false)) }, 'جست‌وجو');
  // ---------- رقبا: هر ردیف یک سایت، با عبارت‌هایی که در آن‌ها کلیک می‌گیرد ----------
  const examine = (r) => busy(async (e) => {
    const button = e.currentTarget;
    seed.value = r.host; kind.value = 'competitor';
    await look(false);
    button.textContent = 'دیدن دوباره';
    results.scrollIntoView({ block: 'start', behavior: matchMedia('(prefers-reduced-motion:reduce)').matches ? 'auto' : 'smooth' });
  });
  const percent = (v) => `${num(v)}٪`;
  const rivalTable = (rows) => listing([{ title: 'سایت', raw: (r) => r.host, cell: (r) => [el('bdi', { cls: 'url' }, r.host), r.written && el('span', { cls: 'tag', style: 'margin-inline-start:.5rem' }, 'نوشتهٔ شما')] },
    { title: 'سهم از کلیک عبارت‌های شما', raw: (r) => r.searches.map((x) => `${x.seed} ${x.share}%`).join(' | '), cell: (r) => (r.searches.length ? r.searches.slice(0, 4).map((x) => `${x.seed}${x.share ? ` ${percent(x.share)}` : ''}`).join('، ') + (r.searches.length > 4 ? ` و ${num(r.searches.length - 4)} عبارت دیگر` : '') : el('span', { cls: 'muted' }, 'در جست‌وجوهای شما دیده نشد')) },
    { title: '', cell: (r) => el('button', { cls: 'btn tail', 'aria-label': `کلمات ${r.host}`, onclick: examine(r) }, r.looked ? 'دیدن دوباره' : 'دیدن کلمات') }], rows, { empty: '', name: `${slug}-rivals`, step: 8 });
  const real = data.rivals.filter((r) => !r.general), general = data.rivals.filter((r) => r.general);
  const rivalPanel = () => el('section', { cls: 'panel' }, el('header', {}, el('div', {}, el('h2', {}, 'رقبای شما'), el('p', { cls: 'muted small' }, 'این سایت‌ها برای عبارت‌هایی که جست‌وجو کرده‌اید از گوگل کلیک می‌گیرند. کلمات هرکدام را ببینید و موارد مرتبط را بردارید. هر سایت تازه یک درخواست از سهمیه کم می‌کند.')), quota),
    state.signal || data.history.length ? [real.length ? rivalTable(real) : el('p', { cls: 'muted' }, 'هنوز رقیبی نمی‌شناسیم. دامنهٔ یک رقیب را بنویسید، یا در «تحقیق کلمه» چند جست‌وجو کنید تا سایت‌های پرکلیک همان موضوع پیشنهاد شوند.'),
      general.length > 0 && el('details', { style: 'margin-top:.7rem' }, el('summary', { cls: 'small' }, `سایت‌های عمومی که رقیب مستقیم نیستند (${num(general.length)})`), rivalTable(general)),
      el('div', { cls: 'search rival', style: 'margin-top:1.1rem' }, field('رقیب دیگری را می‌شناسید؟ دامنه‌اش را بنویسید', seed), runButton), results]
      : el('div', { cls: 'notice' }, el('p', {}, 'کلمات رقبا از سئو سیگنال می‌آید و هنوز وصل نیست. ', el('a', { href: '#/connections' }, 'اتصال سئو سیگنال')),
        el('p', { cls: 'small' }, 'بدون آن هم می‌شود ادامه داد: نام رقبا را در توضیح کسب‌وکار بنویسید تا ', el('button', { cls: 'link', onclick: () => go(slug, 'keywords', { step: params.step && 'seeds' }) }, 'مدل دسته‌های سایتشان را ببیند'), '، یا این مرحله را رد کنید.')));
  if (rivals) { seed.dir = 'ltr'; seed.placeholder = 'example.com'; runButton.textContent = 'دیدن کلمات این سایت'; }

  const researchPanel = rivals ? rivalPanel() : el('section', { cls: 'panel' }, el('header', {}, el('h2', {}, 'پیدا کردن کلمات'), quota),
    state.signal || data.history.length ? [el('div', { cls: 'search' }, field('نوع', kind), field(guided ? 'کلمه یا موضوع' : 'کلمه یا دامنهٔ رقیب', seed), runButton),
      ideas.map(([, type, title, words]) => el('div', { cls: 'ideas' }, el('span', { cls: 'muted small' }, title), words.slice(0, 12).map((text) => el('button', { cls: 'pick', onclick: busy(async (e) => {
        const button = e.currentTarget;
        seed.value = text; kind.value = type; await look(false);
        button.classList.add('seen');
      }) }, text)))),
      past.length > 0 && el('p', { cls: 'small', style: 'margin-top:.7rem' }, 'جست‌وجوهای قبلی: ', past.map((h) => el('button', { cls: 'link', style: 'margin-inline-end:.9rem', onclick: busy(async () => {
        seed.value = h.seed; kind.value = h.kind; await look(false);
      }) }, `${h.seed} (${data.kinds[h.kind]})`))), results]
      : el('div', { cls: 'notice' }, el('p', {}, 'جست‌وجوی کلمه و حجم ماهانه از سئو سیگنال می‌آید و هنوز وصل نیست. ', el('a', { href: '#/connections' }, 'اتصال سئو سیگنال')),
        el('p', { cls: 'small' }, 'بدون آن هم راه هست: از ', guided && project.mode === 'new' ? el('button', { cls: 'link', onclick: () => go(slug, 'keywords', { step: 'seeds' }) }, 'توضیح کسب‌وکار') : 'توضیح کسب‌وکار', ' کلمه بگیرید، یا فهرست و حجم را از Keyword Planner گوگل بردارید و پایین همین صفحه بچسبانید.')));

  // ---------- پروژه‌های پایش در سئو سیگنال ----------
  const trackerBox = el('section', { cls: 'panel' });
  const tracker = async (force = false) => {
    const head = (extra) => el('header', {}, el('div', {}, el('h2', {}, 'پروژه‌های شما در سئو سیگنال'), el('p', { cls: 'muted small' }, 'کلمه‌هایی که در «پایش حضور در گوگل» دنبال می‌کنید. خواندنشان سهمیه مصرف نمی‌کند.')), extra);
    const refresh = el('button', { cls: 'link small', onclick: busy(() => tracker(true)) }, 'تازه کردن فهرست');
    let found;
    try { found = await api('GET', `/api/projects/${slug}/tracker${force ? '?force=1' : ''}`); } catch (error) {
      return trackerBox.replaceChildren(head(refresh), el('p', { cls: 'down' }, error.message));
    }
    const list = el('div'), host = project.site_url.replace(/^(sc-domain:|https?:\/\/)/, '').replace(/\/$/, '');
    const show = async (p, button) => {
      const { rows } = await api('GET', `/api/projects/${slug}/tracker/${p.id}`);
      const chosen = new Set(rows.filter((r) => !r.added).map((r) => r.keyword)), count = el('span', { cls: 'small' });
      const tell = () => { count.textContent = `${num(chosen.size)} انتخاب‌شده`; };
      trackerBox.querySelectorAll('.pick').forEach((b) => b.setAttribute('aria-pressed', String(b === button)));
      list.replaceChildren(el('div', { cls: 'row', style: 'margin:1rem 0 .5rem' }, el('h3', {}, p.name), count, el('button', { cls: 'btn main', onclick: busy(async () => {
        if (!chosen.size) throw new Error('اول عبارت‌ها را انتخاب کنید.');
        const r = await act(slug, 'add', { source: 'tracker', items: rows.filter((x) => chosen.has(x.keyword)) });
        toast(`${num(r.added)} عبارت تازه اضافه شد.`);
        await bank(); await show(p, button);
      }) }, 'افزودن به بانک کلمات')),
      p.host !== host.replace(/^www\./, '').split('/')[0] && el('p', { cls: 'notice' }, 'این کلمه‌ها برای سایت دیگری پایش می‌شوند؛ جایگاه‌ها هم مربوط به همان سایت است.') || '',
      picker([{ title: 'عبارت', cell: (r) => [r.keyword, r.added && el('span', { cls: 'tag', style: 'margin-inline-start:.4rem' }, 'در بانک')] }, { title: 'جایگاه', n: 1, cell: (r) => num(r.position) }, { title: 'تغییر', n: 1, cell: (r) => el('bdi', { cls: r.change > 0 ? 'up' : r.change < 0 ? 'down' : null }, signed(r.change)) },
        { title: 'نمایش', n: 1, cell: (r) => num(r.impressions) }, { title: 'صفحه', cell: (r) => (r.page ? pageLink(r.page, r.page) : '–') }], rows, (r) => r.keyword, chosen, tell, 50));
      tell();
    };
    const pills = (items, withHost) => el('div', { cls: 'pills' }, items.map((p) => el('button', { cls: 'pick', 'aria-pressed': 'false', onclick: busy((e) => show(p, e.currentTarget)) }, el('strong', {}, p.name), el('span', {}, `${num(p.keywords)} کلمه`), withHost && el('bdi', {}, p.host))));
    trackerBox.replaceChildren(head(el('div', { cls: 'row' }, refresh, found.mine.length > 1 && el('button', { cls: 'btn', onclick: busy(async () => {
      const r = await act(slug, 'tracker', { ids: found.mine.map((p) => p.id) });
      toast(`${num(r.added)} عبارت تازه از ${num(found.mine.length)} پروژه اضافه شد.`);
      list.replaceChildren(); await bank();
    }) }, 'افزودن همهٔ کلمات این سایت'))),
    found.mine.length ? pills(found.mine) : el('p', { cls: 'muted' }, 'برای دامنهٔ این پروژه چیزی در سئو سیگنال پایش نمی‌شود.'),
    found.others.length ? el('details', { style: 'margin-top:.8rem' }, el('summary', {}, `پروژه‌های سایت‌های دیگر (${num(found.others.length)})`), pills(found.others, true)) : '', list);
  };

  // ---------- منابع دیگر ----------
  const paste = el('textarea', { rows: 5, 'aria-label': 'فهرست عبارت‌ها', placeholder: 'هر سطر یک عبارت، یا جدول CSV با ستون‌های keyword و volume' });
  const own = project.gsc || project.sample;
  const sources = el('div', { cls: own ? 'two' : null },
    own && el('section', { cls: 'panel form' }, el('h2', {}, 'کوئری‌های خود سایت'),
      el('p', { cls: 'muted small' }, data.gsc_range ? `آخرین ورود: ${range(data.gsc_range)}` : 'عبارت‌هایی که سایت در ۹۰ روز اخیر با آن‌ها دیده شده است، همراه صفحهٔ هرکدام.'),
      project.sample ? el('p', { cls: 'muted small' }, 'در پروژهٔ نمونه غیرفعال است.') : state.mcp ? el('div', {}, el('button', { cls: 'btn main', onclick: busy(async () => {
        const r = await act(slug, 'gsc');
        toast(r.warning || `${num(r.used)} عبارت از سرچ کنسول وارد شد؛ ${num(r.added)} مورد تازه بود.`);
        await again();
      }) }, 'گرفتن از سرچ کنسول')) : el('a', { href: '#/connections' }, 'اتصال MarketMetrik')),
    el('section', { cls: 'panel form' }, el('h2', {}, 'ورود دستی'),
      el('p', { cls: 'muted small' }, 'برای بازار آلمان و اتریش، خروجی Keyword Planner، Ahrefs یا Semrush را بچسبانید. جدولی که مدل برگردانده هم اینجا وارد می‌شود.'), paste,
      el('div', {}, el('button', { cls: 'btn main', onclick: busy(async () => {
        const r = await act(slug, 'import', { text: paste.value });
        toast(r.placed ? `جای ${num(r.placed)} خوشه در ساختار سایت عوض شد.` : r.pages ? `${num(r.pages)} صفحه اضافه شد.` : `${num(r.added)} عبارت تازه، ${num(r.clustered)} تغییر خوشه.`);
        paste.value = ''; await again();
      }) }, 'وارد کردن'))));

  // ---------- بانک ----------
  const bankBox = el('section', { cls: 'panel' });
  const bank = async () => {
    const fresh = await api('GET', `/api/projects/${slug}/keywords`);
    const rows = [...fresh.clusters.flatMap((c) => c.keywords.map((k) => ({ ...k, cluster: c.name, intent: c.intent }))), ...fresh.junk.map((k) => ({ ...k, cluster: 'حذف شود', intent: '–' }))]
      .sort((a, b) => (b.volume || 0) - (a.volume || 0) || (b.impressions || 0) - (a.impressions || 0));
    const chosen = new Set(), filter = el('input', { placeholder: 'فیلتر عبارت یا خوشه', 'aria-label': 'فیلتر بانک کلمات' }), list = el('div'), count = el('span', { cls: 'small' });
    const names = el('datalist', { id: 'clusters' }, fresh.clusters.map((c) => el('option', { value: c.name })));
    const target = el('input', { list: 'clusters', placeholder: 'نام خوشه', 'aria-label': 'نام خوشهٔ مقصد' });
    const tell = () => { count.textContent = `${num(chosen.size)} انتخاب‌شده`; };
    const need = () => { if (!chosen.size) throw new Error('اول عبارت‌ها را انتخاب کنید.'); };
    const columns = [{ title: 'عبارت', raw: (r) => r.keyword, cell: (r) => el('span', { title: r.variants.length > 1 ? `املاها: ${r.variants.join('، ')}` : null }, r.keyword) },
      { title: 'حجم ماهانه', n: 1, raw: (r) => r.volume, cell: (r) => num(r.volume) }, { title: 'نمایش', n: 1, raw: (r) => r.impressions, cell: (r) => num(r.impressions) },
      { title: 'جایگاه', n: 1, raw: (r) => r.position, cell: (r) => num(r.position) }, { title: 'نیت', raw: (r) => r.intent, cell: (r) => r.intent },
      { title: 'خوشه', raw: (r) => r.cluster, cell: (r) => r.cluster }, { title: 'منبع', raw: (r) => r.sources.join('|'), cell: (r) => r.sources.map((s) => SOURCES[s] || s).join('، ') }];
    const shown = () => rows.filter((r) => `${r.keyword} ${r.cluster}`.includes(filter.value.trim()));
    const draw = () => { list.replaceChildren(picker(columns, shown(), (r) => r.key, chosen, tell)); tell(); };
    filter.addEventListener('input', draw);
    bankBox.replaceChildren(el('header', {}, el('h2', {}, `بانک کلمات (${num(rows.length)})`), rows.length > 0 && el('div', { cls: 'row' },
      el('button', { cls: 'link small', onclick: () => csv(`${slug}-keywords`, columns, shown()) }, 'خروجی CSV'),
      !guided && el('button', { cls: 'btn main', onclick: () => go(slug, 'map') }, 'دیدن کیورد مپ'))));
    if (!rows.length) return bankBox.append(el('p', { cls: 'muted' }, 'هنوز عبارتی ندارید. از جست‌وجو، سرچ کنسول یا ورود دستی شروع کنید.'));
    draw();
    if (state.signal && fresh.needs_volume > 0 && !project.sample) {
      bankBox.append(el('div', { cls: 'row', style: 'margin-bottom:.8rem' }, el('button', { cls: 'btn', onclick: busy(async () => {
        const r = await act(slug, 'volumes');
        toast(`حجم ${num(r.filled)} عبارت از ${num(r.asked)} عبارت پیدا شد.`);
        await bank();
      }) }, `گرفتن حجم ${num(Math.min(fresh.needs_volume, fresh.volume_batch))} عبارت`),
      el('span', { cls: 'muted small' }, `${num(fresh.needs_volume)} عبارت حجم ندارند. هر عبارت یک واحد از سهمیهٔ «تحقیق کلمه» کم می‌کند.`)));
    }
    bankBox.append(el('div', { cls: 'row inline', style: 'margin-bottom:.6rem' }, filter, count, target, names,
      el('button', { cls: 'btn', onclick: busy(async () => { need(); await act(slug, 'move', { keys: [...chosen], cluster: target.value }); toast(target.value.trim() ? 'به خوشه منتقل شد.' : 'به خوشه‌بندی خودکار برگشت.'); await bank(); }) }, 'انتقال به خوشه'),
      el('button', { cls: 'btn', onclick: busy(async () => { need(); if (!await approve('حذف از بانک کلمات', { facts: [['عبارت', num(chosen.size)]], note: 'اگر دوباره از سرچ کنسول یا سئو سیگنال بگیرید، برمی‌گردند.', ok: 'حذف از بانک', danger: true })) return; await act(slug, 'remove', { keys: [...chosen] }); await bank(); }) }, 'حذف')), list);
  };
  await bank();
  const tracked = state.signal && !project.sample && !rivals;
  if (tracked) trackerBox.append(el('p', { cls: 'muted' }, 'در حال خواندن پروژه‌های سئو سیگنال'));
  const empty = !data.count, about = !rivals && describe({ slug, ideas: data.ideas, act, step: params.step && 'seeds', open: seeding || (empty && !guided) });
  const offered = rivals ? '' : suggestions({ slug, ideas: data.ideas, act, step: params.step && 'seeds', done: again });
  if (seeding) return root.replaceChildren(offered, about, empty ? '' : bankBox, sources);
  // سایت تازه چیزی برای پایش ندارد؛ آن بخش پایین‌تر می‌آید
  root.replaceChildren(offered, ...(empty && !guided ? [about, researchPanel] : [researchPanel, about || '']), ...(rivals ? [bankBox] : project.gsc ? [tracked ? trackerBox : '', sources, bankBox] : [bankBox, sources, tracked ? trackerBox : '']));
  if (tracked) tracker();
  return undefined;
}
