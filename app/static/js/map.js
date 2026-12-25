import { api, approve as confirmed, busy, csv, digits, el, field, filePicker, go, num, table, toast } from './core.js';
import { atlas } from './atlas.js';
import { openBrief } from './flow.js';
import { act } from './keywords.js';
import { chooser } from './models.js';

const ISSUES = { cannibalization: 'هم‌خوری', intent_mismatch: 'نوع صفحهٔ نامناسب', homepage_targeting: 'صفحهٔ اصلی رتبه دارد', shared_url: 'صفحهٔ مشترک', no_data: 'بدون داده', same_results: 'نتایج مشترک', off_topic: 'شاید بی‌ربط' };
const GROUPS = { decide: 'تصمیم لازم', safe: 'آمادهٔ تأیید', under: 'زیر صفحه‌های موجود', done: 'تأییدشده', all: 'همه' };
const short = (url) => url.replace(/^https?:\/\/[^/]+/, '') || '/';
const PRIORITY = { 3: 'بالا', 2: 'متوسط', 1: 'کم' };
const list = (c) => c.keywords.map((k) => k.keyword);
// نام و ترتیب ستون‌ها با اسکیل kw-url-mapping یکی است تا content-calendar مستقیم بخواند
const MAP_CSV = Object.entries({
  map_id: (c) => c.map_id, primary_keyword: (c) => c.primary, secondary_keywords: (c) => list(c).slice(1).join(' | '), cluster: (c) => c.group, search_intent: (c) => c.intent, funnel_stage: (c) => c.funnel,
  section: (c) => c.section, target_url: (c) => c.target_label, url_status: (c) => c.url_status, work_type: (c) => c.work_type, current_ranking_url: (c) => c.current_ranking_url, search_volume: (c) => c.volume,
  gsc_clicks: (c) => c.clicks, gsc_impressions: (c) => c.impressions, gsc_position: (c) => c.position, variants: (c) => c.keywords[0].variants.join(' | '), business_relevance: (c) => c.priority, confidence: (c) => c.confidence,
  serp_checked: () => 'no', kw_ids: () => '', data_source: (c) => c.source, notes: (c) => c.notes,
}).map(([title, raw]) => ({ title, raw }));

export async function map({ root, project, state, params }) {
  const { slug } = project;
  const data = await api('GET', `/api/projects/${slug}/keywords`);
  const again = async () => { const y = scrollY; await map({ root, project, state, params }); scrollTo(0, y); };
  const { clusters, issues, options } = data;
  const range = data.gsc_range ? `GSC ${data.gsc_range.join('..')}` : '';
  clusters.forEach((c) => { c.source = [c.impressions ? range : '', c.keywords.some((k) => k.sources.includes('seosignal')) ? 'SeoSignal' : ''].filter(Boolean).join(' | ') || 'فرض'; });

  const address = el('input', { dir: 'ltr', placeholder: 'خالی = پیدا کردن خودکار sitemap.xml', 'aria-label': 'آدرس نقشهٔ سایت' });
  const pasted = el('textarea', { rows: 5, dir: 'ltr', 'aria-label': 'محتوای sitemap' });
  const read = (action, body) => busy(async () => {
    const r = await act(slug, action, body());
    toast(r.warning || `${num(r.found)} صفحه خوانده شد؛ ${num(r.added)} مورد تازه بود.${r.failed ? ` ${num(r.failed)} نقشه خوانده نشد.` : ''}`);
    await again();
  });
  const pagesBody = [el('header', {}, el('h2', {}, 'صفحه‌های سایت'), el('span', { cls: 'muted small' }, data.pages_known ? `${num(data.pages_known)} صفحه شناخته شده` : 'هنوز خوانده نشده')),
    el('p', { cls: 'muted small', style: 'margin-bottom:.5rem' }, 'با خواندن نقشهٔ سایت، برای صفحه‌هایی که وجود دارند ولی در گوگل دیده نمی‌شوند صفحهٔ تکراری پیشنهاد نمی‌شود.'),
    project.sample ? null : [
      el('div', { cls: 'row grow' }, address, el('button', { cls: 'btn', onclick: read('sitemap', () => ({ url: address.value })) }, 'خواندن نقشهٔ سایت'),
        state.mcp && project.gsc && el('button', { cls: 'btn', onclick: read('pagesgsc', () => ({})) }, 'گرفتن از سرچ کنسول')),
      el('details', { style: 'margin-top:.8rem' }, el('summary', {}, 'سایت اجازهٔ خواندن نمی‌دهد؟ محتوای sitemap را بچسبانید'),
        el('div', { cls: 'form', style: 'margin-top:.6rem' }, el('p', { cls: 'muted small' }, 'sitemap را در مرورگر خودتان باز کنید، همه را انتخاب و کپی کنید و اینجا بچسبانید؛ یا فایل ذخیره‌شده‌اش را بدهید. چند sitemap را پشت سر هم هم می‌شود گذاشت.'),
          pasted, filePicker('انتخاب فایل sitemap', { multiple: true, accept: '.xml,.txt,.html,.csv' }, async (files) => { pasted.value = (await Promise.all(files.map((f) => f.text()))).join('\n'); }),
          el('div', {}, el('button', { cls: 'btn main', onclick: read('pagestext', () => ({ text: pasted.value })) }, 'افزودن صفحه‌ها'))))]];
  // سایتی که هنوز بالا نیامده صفحه‌ای برای خواندن ندارد
  const pages = project.gsc || data.pages_known ? el('section', { cls: 'panel' }, pagesBody) : el('details', { cls: 'panel' }, el('summary', {}, 'سایت از قبل صفحه‌هایی دارد؟ فهرستشان را بدهید'), el('div', { style: 'margin-top:.8rem' }, pagesBody.slice(1)));
  if (!clusters.length) {
    return root.replaceChildren(el('section', { cls: 'panel' }, el('p', {}, 'کیورد مپ از بانک کلمات ساخته می‌شود و بانک کلمات این پروژه خالی است.'),
      el('button', { cls: 'btn main', style: 'margin-top:.6rem', onclick: () => go(slug, 'keywords', { step: params.step && 'keywords' }) }, 'افزودن کلمات')), pages);
  }

  const guided = project.mode === 'new' || params.step;
  const brief = (c) => openBrief(slug, c, guided && 'brief');
  // سایتی که هنوز در گوگل نیست نمایش و جایگاه ندارد و همهٔ کارهایش «جدید» است
  const seen = clusters.some((c) => c.impressions), works = new Set(clusters.map((c) => c.work_type)).size > 1;
  const save = (c, changes) => act(slug, 'cluster', { id: c.id, ...changes });
  const choose = (c, name, values) => el('select', {}, el('option', { value: '' }, `خودکار (${c[name]})`), values.map((v) => el('option', { value: v }, v)));
  const editor = (c) => {
    const input = { section: choose(c, 'section', options.section), work_type: choose(c, 'work_type', options.work_type),
      target_url: el('input', { dir: 'ltr', value: c.target_label }) };
    return el('div', { cls: 'edit form' },
      c.notes && el('p', { cls: 'small' }, c.notes),
      issues.filter((i) => i.cluster === c.id).map((i) => el('p', { cls: 'small' }, el('span', { cls: 'tag mid' }, ISSUES[i.type]), ` ${i.evidence.replace(/\d+(\.\d+)?/g, (n) => num(+n))}. ${i.recommendation}`)),
      table([{ title: 'عبارت', cell: (k) => k.keyword }, { title: 'حجم', n: 1, cell: (k) => num(k.volume) }, { title: 'رقابت', cell: (k) => k.competition || '–' },
        ...(seen ? [{ title: 'نمایش', n: 1, cell: (k) => num(k.impressions) }, { title: 'کلیک', n: 1, cell: (k) => num(k.clicks) }, { title: 'جایگاه', n: 1, cell: (k) => num(k.position) }] : []),
        ...(c.joined ? [{ title: 'چرا در این خوشه', cell: (k) => el('span', { cls: 'small' }, k.joined ? digits(k.joined) : 'واژه‌های مشترک') }] : []),
        ...(c.keywords.length > 1 ? [{ title: '', cell: (k) => el('button', { cls: 'link small tail', 'aria-label': `جدا کردن ${k.keyword}`, onclick: busy(async () => { await act(slug, 'move', { keys: [k.key], cluster: k.keyword }); toast(`«${k.keyword}» خوشهٔ جدا شد.`); await again(); }) }, 'جدا کردن') }] : [])], c.keywords),
      field('صفحهٔ هدف (آدرس کامل صفحهٔ موجود، یا مسیر پیشنهادی با / در ابتدا)', input.target_url),
      el('div', { cls: 'pair' }, field('نوع صفحه', input.section), field('نوع کار', input.work_type)),
      el('div', { cls: 'row' }, el('button', { cls: 'btn main', onclick: busy(async () => {
        const changes = {};
        for (const name of ['section', 'work_type']) if (input[name].value) changes[name] = input[name].value;
        if (input.target_url.value.trim() !== c.target_label) changes.target_url = input.target_url.value;
        await save(c, changes); toast('خوشه ذخیره شد.'); await again();
      }) }, 'ذخیرهٔ خوشه'), el('button', { cls: 'btn', onclick: busy(async () => { await save(c, { section: '', work_type: '', target_url: '' }); await again(); }) }, 'برگشت به پیشنهاد خودکار')));
  };

  // ---------- چهار گروه: چیزی که تصمیم می‌خواهد، چیزی که فقط تأیید می‌خواهد، چیزی که کاری ندارد، چیزی که تمام شده ----------
  const waits = (c) => c.status === options.status[0], problems = (c) => issues.filter((i) => i.cluster === c.id);
  // در سایتی که هنوز صفحه‌ای ندارد، تازه بودن صفحه خودش پرسش نیست
  const grown = clusters.some((c) => c.url_status === 'موجود'), fresh = (c) => grown && c.url_status === 'پیشنهادی' && !c.skip;
  const groupOf = (c) => (!waits(c) ? 'done' : c.under ? 'under' : c.issues.length || fresh(c) ? 'decide' : 'safe');
  const inGroup = (key) => (key === 'all' ? clusters : clusters.filter((c) => groupOf(c) === key));
  const shownGroups = Object.keys(GROUPS).filter((key) => inGroup(key).length), only = shownGroups.includes(params.group) ? params.group : shownGroups[0];
  const tabs = el('div', { cls: 'pills tabset', role: 'group', 'aria-label': 'گروه خوشه‌ها' });
  const drawTabs = () => tabs.replaceChildren(...shownGroups.map((key) => el('button', { type: 'button', cls: 'pick tab', 'aria-pressed': String(key === only), onclick: () => map({ root, project, state, params: { ...params, group: key } }) }, GROUPS[key], el('span', {}, num(inGroup(key).length)))));

  // ---------- تصمیم‌ها ----------
  const names = el('datalist', { id: 'cluster-names' }, clusters.filter((c) => c.bucket !== 'brand').map((c) => el('option', { value: c.name })));
  const QUESTION = { cannibalization: 'چند صفحه برای این خوشه دیده می‌شوند. کدام هدف اصلی باشد؟', homepage_targeting: 'گوگل صفحهٔ اصلی را نشان می‌دهد. همان بماند یا صفحهٔ جدا بسازیم؟', intent_mismatch: 'جست‌وجوگر می‌خواهد بخرد، ولی گوگل مقاله نشان می‌دهد. کدام صفحه هدف باشد؟', shared_url: 'این صفحه هدف خوشهٔ دیگری هم هست. کدام صفحه هدف باشد؟', off_topic: 'این عبارت به کسب‌وکار ربط دارد؟', same_results: 'گوگل برای این و یک خوشهٔ دیگر نتیجه‌های مشترک دارد. یکی شوند؟', no_data: 'نه حجم جست‌وجو دارد و نه نمایش. بماند؟' };
  const choice = (c) => {
    const card = el('li', { cls: 'choice' }), found = problems(c), kind = found[0]?.type || 'new';
    const finish = (said) => card.replaceChildren(el('p', { cls: 'settled' }, el('span', { cls: 'up' }, '✓ '), el('strong', {}, c.name), `: ${said}`));
    const settle = (changes, said) => busy(async () => {
      const before = c.status;
      await save(c, { ...changes, status: options.status[1] });
      c.status = options.status[1];
      drawTabs();
      finish(said);
      card.append(el('button', { type: 'button', cls: 'link small', onclick: busy(async () => { await save(c, { status: '', ...(changes.target_url ? { target_url: '' } : {}) }); c.status = before; drawTabs(); draw(); }) }, 'برگرداندن'));
    });
    const pages = kind === 'off_topic' ? [] : c.pages.filter((p, i) => i < 4 && (p.share >= 10 || i < 2));
    const other = el('input', { list: 'cluster-names', placeholder: 'نام خوشهٔ دیگر', 'aria-label': `یکی کردن ${c.name} با خوشهٔ دیگر` });
    const join = busy(async () => {
      const target = clusters.find((x) => x.name === other.value.trim() && x.id !== c.id);
      if (!target) throw new Error('نام یکی از خوشه‌ها را از فهرست انتخاب کنید.');
      await act(slug, 'merge', { ids: [c.id, target.id], name: target.name });
      finish(`با «${target.name}» یکی شد.`);
    });
    const drop = busy(async () => { await act(slug, 'remove', { keys: c.keywords.map((k) => k.key) }); finish('از بانک حذف شد.'); });
    card.replaceChildren(...[el('div', { cls: 'about' }, el('h3', {}, c.name), c.keywords.length > 1 && el('p', { cls: 'muted small' }, `${list(c).slice(1, 5).join('، ')}${c.keywords.length > 5 ? ` و ${num(c.keywords.length - 5)} عبارت دیگر` : ''}`),
      el('p', { cls: 'muted small' }, [c.volume === null ? '' : `حجم ${num(c.volume)}`, c.impressions ? `${num(c.impressions)} نمایش در ۹۰ روز` : '', c.intent].filter(Boolean).join('، '))),
    el('div', {}, el('p', { cls: 'ask-line' }, QUESTION[kind] || 'برای این خوشه صفحه‌ای پیدا نشد. ساخته شود؟'), ['off_topic', 'same_results', 'shared_url', 'no_data'].includes(kind) && el('p', { cls: 'muted small' }, digits(found[0].evidence)),
      pages.length > 0 && el('div', { cls: 'routes' }, pages.map((p) => el('button', { type: 'button', cls: 'route', onclick: settle({ target_url: p.label }, `هدف ${short(p.label) === '/' ? 'صفحهٔ اصلی' : short(p.label)} شد.`) }, el('bdi', { cls: 'url' }, short(p.label) === '/' ? 'صفحهٔ اصلی' : short(p.label)), el('span', {}, `${num(p.share)}٪ نمایش، جایگاه ${num(p.position)}`), p.label === c.target_label && el('span', { cls: 'tag' }, 'پیشنهاد ابزار')))),
      el('div', { cls: 'row' }, kind === 'off_topic' ? [el('button', { type: 'button', cls: 'btn', onclick: drop }, 'بی‌ربط است؛ حذف از بانک'), el('button', { type: 'button', cls: 'btn', onclick: settle({}, 'ماند.') }, 'مربوط است؛ بماند')]
        : [c.section !== 'صفحه اصلی' || kind === 'homepage_targeting' ? el('button', { type: 'button', cls: 'btn', title: c.fresh, onclick: settle({ target_url: c.fresh }, `صفحهٔ تازهٔ ${c.fresh} در برنامه آمد.`) }, 'صفحهٔ تازه بسازیم') : '',
          ['no_data', 'same_results', 'shared_url'].includes(kind) && el('button', { type: 'button', cls: 'btn', onclick: settle({}, 'همین‌طور ماند.') }, 'همین‌طور بماند'),
          el('button', { type: 'button', cls: 'link small', onclick: (e) => { e.target.replaceWith(el('span', { cls: 'with-other' }, other, el('button', { type: 'button', cls: 'btn', onclick: join }, 'یکی کردن'))); other.focus(); } }, 'یکی کردن با خوشهٔ دیگر'), el('button', { type: 'button', cls: 'link small', onclick: drop }, 'حذف از بانک')]))].filter(Boolean));
    return card;
  };

  // ---------- جدول ----------
  const text = el('input', { type: 'search', placeholder: 'فیلتر عبارت، دسته یا صفحه', value: params.find || '', 'aria-label': 'فیلتر کیورد مپ' });
  const pick = (label, values) => el('select', { 'aria-label': label }, el('option', { value: '' }, label), values.map((v) => el('option', { value: v }, v)));
  const mine = inGroup(only), present = (name, all) => all.filter((v) => mine.some((c) => c[name] === v));
  const section = pick('همهٔ نوع‌ها', present('section', options.section)), work = pick('همهٔ کارها', present('work_type', options.work_type)), status = pick('همهٔ وضعیت‌ها', present('status', options.status));
  const order = el('select', { 'aria-label': 'ترتیب' }, [['topic', only === 'under' ? 'به ترتیب صفحه' : 'به ترتیب دسته'], ['size', 'به ترتیب اهمیت']].map(([value, title]) => el('option', { value, selected: value === (seen && only !== 'under' ? 'size' : 'topic') }, title)));
  const box = el('div');
  let step = only === 'decide' ? 10 : 60;
  // انتخاب چند خوشه: یکی کردن یا حذف
  const chosen = new Set(), name = el('input', { 'aria-label': 'نام خوشهٔ یکی‌شده' });
  const picked = () => clusters.filter((c) => chosen.has(c.id));
  const tools = el('div', { cls: 'row picked', hidden: true });
  const told = el('strong'), join = el('button', { cls: 'btn main', onclick: busy(async () => {
    const r = await act(slug, 'merge', { ids: [...chosen], name: name.value });
    toast(`${num(r.merged)} خوشه در «${r.name}» یکی شد.`); await again();
  }) }, 'یکی کردن');
  tools.append(told, el('label', {}, el('span', {}, 'نام خوشه'), name), join, el('button', { cls: 'btn', onclick: busy(async () => {
    const keys = picked().flatMap((c) => c.keywords.map((k) => k.key));
    if (!await confirmed('حذف از بانک کلمات', { facts: [['خوشه', num(chosen.size)], ['عبارت', num(keys.length)]], note: 'عبارت‌ها از بانک این پروژه پاک می‌شوند. اگر دوباره از سرچ کنسول یا سئو سیگنال بگیرید، برمی‌گردند.', ok: 'حذف از بانک', danger: true })) return;
    const r = await act(slug, 'remove', { keys }); toast(`${num(r.removed)} عبارت حذف شد.`); await again();
  }) }, 'حذف از بانک'), el('button', { cls: 'link', onclick: () => { chosen.clear(); draw(); } }, 'لغو انتخاب'));
  const tell = () => {
    const rows = picked(), head = [...rows].sort((a, b) => (b.volume || 0) - (a.volume || 0) || b.impressions - a.impressions)[0];
    tools.hidden = !rows.length;
    told.textContent = `${num(rows.length)} خوشه انتخاب شد`;
    join.disabled = rows.length < 2;
    name.value = head ? head.name : '';
  };
  const visible = () => mine.filter((c) => (!section.value || c.section === section.value) && (!work.value || c.work_type === work.value) && (!status.value || c.status === status.value)
    && `${c.name} ${c.group} ${c.target_label} ${list(c).join(' ')}`.includes(text.value.trim()));
  // تأیید یکجا فقط همان ردیف‌هایی را می‌گیرد که با گروه و فیلتر فعلی مانده‌اند
  const approve = el('button', { cls: 'btn main', onclick: busy(async () => {
    const waiting = visible().filter(waits), left = waiting.filter((c) => c.issues.length).length;
    if (!await confirmed('تأیید خوشه‌ها', { facts: [['خوشه', num(waiting.length)], ['عبارت', num(waiting.reduce((n, c) => n + c.keywords.length, 0))]], note: `خوشهٔ تأییدشده وارد برنامهٔ محتوا می‌شود و دیگر خودکار عوض نمی‌شود.${left ? ` ${num(left)} خوشه تصمیم باز دارد و با صفحهٔ پیشنهادی ابزار تأیید می‌شود.` : ''}`, ok: `تأیید ${num(waiting.length)} خوشه` })) return;
    const r = await act(slug, 'approve', { ids: waiting.map((c) => c.id) });
    toast(`${num(r.approved)} خوشه تأیید شد.`);
    params = { ...params, group: '' };
    await again();
  }) });
  const count = () => { const n = visible().filter(waits).length; approve.hidden = !n || only === 'under' || only === 'decide'; approve.textContent = `تأیید هر ${num(n)} خوشه`; };
  const byTopic = (rows) => {
    const groups = rows.reduce((m, c) => { const key = only === 'under' ? c.under.name : c.group; return m.set(key, [...(m.get(key) || []), c]); }, new Map());
    const total = (list_) => list_.reduce((n, c) => n + (c.volume || 0), 0), weight = (list_) => list_.reduce((n, c) => n + (c.volume || 0) + c.impressions, 0);
    return [...groups].sort((a, b) => weight(b[1]) - weight(a[1])).flatMap(([topic, list_]) => list_.map((c, i) => ({ c, topic, first: i === 0, size: list_.length, volume: total(list_) })));
  };
  const more = (rows, by) => (rows.length > step ? el('button', { cls: 'btn', style: 'margin-top:.8rem', onclick: () => { step += by; draw(); } }, `نمایش بیشتر (${num(rows.length - step)} خوشه)`) : '');
  const draw = () => {
    count();
    if (only === 'decide') {
      const rows = visible();
      return box.replaceChildren(rows.length ? el('ul', { cls: 'choices' }, rows.slice(0, step).map((c) => (waits(c) ? choice(c) : ''))) : el('p', { cls: 'muted' }, 'خوشه‌ای با این فیلتر پیدا نشد.'), more(rows, 20));
    }
    const grouped = order.value === 'topic', rows = grouped ? byTopic(visible()) : visible().map((c) => ({ c })), sized = clusters.some((c) => c.volume !== null);
    tell();
    const small = (c, name, entries) => el('select', { 'aria-label': `${name === 'status' ? 'وضعیت' : 'اولویت'} ${c.name}`, onchange: async (e) => {
      try { await save(c, { [name]: e.target.value }); c[name] = e.target.value; count(); drawTabs(); toast('ذخیره شد.'); } catch (error) { toast(error.message); }
    } }, entries.map(([value, title]) => el('option', { value, selected: String(c[name]) === String(value) }, title)));
    const states = only !== 'safe' && only !== 'under';
    const head = ['', 'خوشه', 'نیت', only !== 'under' && 'صفحهٔ هدف', works && only !== 'under' && 'نوع کار', sized && 'حجم', seen && 'نمایش', seen && only !== 'under' && 'جایگاه', only !== 'under' && 'اولویت', states && 'وضعیت', ''].filter((h) => h !== false);
    box.replaceChildren(rows.length ? el('div', { cls: 'table map' }, el('table', {}, el('thead', {}, el('tr', {}, head.map((h) => el('th', { scope: 'col' }, h)))),
      el('tbody', {}, rows.slice(0, step).flatMap(({ c, topic, first, size, volume }) => {
        const detail = el('tr', { hidden: true }, el('td', { colspan: head.length }));
        const toggle = el('button', { cls: 'link', 'aria-expanded': 'false', onclick: () => {
          if (!detail.firstChild.firstChild) detail.firstChild.append(editor(c));
          detail.hidden = !detail.hidden; toggle.setAttribute('aria-expanded', String(!detail.hidden));
        } }, c.name);
        const tick = el('input', { type: 'checkbox', checked: chosen.has(c.id), disabled: c.bucket === 'brand', 'aria-label': `انتخاب خوشهٔ ${c.name}`, onchange: (e) => { chosen[e.target.checked ? 'add' : 'delete'](c.id); tell(); } });
        const words = c.keywords.length > 1 ? `${list(c).slice(1, 4).join('، ')}${c.keywords.length > 4 ? ` و ${num(c.keywords.length - 4)} عبارت دیگر` : ''}` : 'فقط همین عبارت';
        const last = only === 'under' ? el('button', { cls: 'btn tail', 'aria-label': `صفحهٔ جدا برای ${c.name}`, onclick: busy(async () => { await save(c, { target_url: c.fresh, status: options.status[1] }); toast(`«${c.name}» صفحهٔ جدا گرفت: ${c.fresh}`); await again(); }) }, 'صفحهٔ جدا')
          : c.bucket !== 'brand' && !c.skip && el('button', { cls: 'btn tail', onclick: () => brief(c), 'aria-label': `بریف ${c.name}` }, 'بریف');
        return [first && (size > 1 || only === 'under') && el('tr', { cls: 'topic' }, el('th', { colspan: head.length, scope: 'rowgroup' }, topic, el('span', { cls: 'muted small' }, ` ${num(size)} خوشه${volume ? `، حجم ${num(volume)}` : ''}`))),
          el('tr', {}, el('td', {}, tick), el('td', {}, toggle, el('div', { cls: 'muted small' }, words), !grouped && c.group !== c.name && el('div', { cls: 'muted small' }, `دسته: ${c.group}`), c.issues.map((i) => el('span', { cls: 'tag mid', style: 'margin-inline-end:.3rem' }, ISSUES[i]))),
          el('td', {}, c.intent), only !== 'under' && el('td', { cls: 'goal' }, c.skip ? el('span', { cls: 'muted small' }, 'در ساختار سایت صفحه نمی‌گیرد') : [el('div', { cls: 'small muted' }, c.under ? `زیر «${c.under.name}»` : `${c.section}، ${c.url_status}`), el('bdi', { cls: 'url small' }, short(c.target_label))]),
          works && only !== 'under' && el('td', {}, c.work_type), sized && el('td', { cls: 'n' }, num(c.volume)), seen && el('td', { cls: 'n' }, num(c.impressions)), seen && only !== 'under' && el('td', { cls: 'n' }, num(c.position)),
          only !== 'under' && el('td', {}, small(c, 'priority', Object.entries(PRIORITY).reverse())), states && el('td', {}, small(c, 'status', options.status.map((s) => [s, s]))),
          el('td', {}, last)), detail].filter(Boolean);
      })))) : el('p', { cls: 'muted' }, 'خوشه‌ای با این فیلتر پیدا نشد.'), more(rows, 100));
    return undefined;
  };
  if (params.find) order.value = 'topic';
  [text, section, work, status, order].forEach((i) => i.addEventListener('input', draw));
  drawTabs();
  draw();
  const issueCsv = Object.entries({ issue_id: (i) => i.issue_id, type: (i) => i.type, keywords: (i) => i.keywords, urls: (i) => i.urls.join(' | '), evidence: (i) => i.evidence, recommendation: (i) => i.recommendation, decision_needed: () => 'yes', map_ids: (i) => i.map_id }).map(([title, raw]) => ({ title, raw }));
  issues.forEach((i, n) => { i.issue_id = `I-${String(n + 1).padStart(3, '0')}`; i.map_id = clusters.find((c) => c.id === i.cluster)?.map_id; });
  const review = () => go(slug, 'pack', { playbook: 'map-review', step: params.step });
  const total = clusters.reduce((n, c) => n + c.keywords.length, 0), open = clusters.filter(waits).length;
  const HELP = {
    decide: 'هر مورد یک پرسش است. با انتخاب شما خوشه تأیید می‌شود و صفحهٔ هدفش دیگر خودکار عوض نمی‌شود.',
    safe: 'صفحه و نیت این خوشه‌ها با دادهٔ شما می‌خواند. نگاهی بیندازید و همه را یکجا تأیید کنید.',
    under: 'گوگل همین حالا یک صفحهٔ موجود را برای این خوشه‌ها نشان می‌دهد، پس صفحهٔ تازه نمی‌خواهند. در بریف همان صفحه می‌آیند.',
    done: 'این خوشه‌ها تأیید شده‌اند و در برنامهٔ محتوا هستند. صفحهٔ هدفشان با دادهٔ تازه عوض نمی‌شود.', all: 'همهٔ خوشه‌ها با فیلتر و ویرایش دستی.',
  };
  const junk = data.junk.length > 0 && el('section', { cls: 'notice' }, el('p', {}, el('strong', {}, `${num(data.junk.length)} عبارت بی‌ربط کنار گذاشته شد: `), data.junk.slice(0, 12).map((k) => k.keyword).join('، '), data.junk.length > 12 && ` و ${num(data.junk.length - 12)} مورد دیگر`),
    el('div', { cls: 'row', style: 'margin-top:.5rem' }, el('button', { cls: 'btn', onclick: busy(async () => { const r = await act(slug, 'remove', { keys: data.junk.map((k) => k.key) }); toast(`${num(r.removed)} عبارت حذف شد.`); await again(); }) }, 'حذف از بانک'),
      el('button', { cls: 'link', onclick: busy(async () => { await act(slug, 'move', { keys: data.junk.map((k) => k.key), cluster: '' }); await again(); }) }, 'برگرداندن به کیورد مپ')));
  const blind = clusters.filter((c) => waits(c) && c.volume === null && !c.impressions).length;
  // ---------- جدول کار یا نمای گرافی ----------
  const graph = !params.group && !params.find && (params.view || localStorage.getItem('map-view')) === 'graph';
  const look = (view, more = {}) => { localStorage.setItem('map-view', view); return map({ root, project, state, params: { step: params.step, view, ...more } }); };
  const bar = el('div', { cls: 'row spread map-bar' }, el('div', { cls: 'seg', role: 'group', 'aria-label': 'نمایش کیورد مپ' }, [['table', 'جدول کار'], ['graph', 'نمای گرافی']].map(([key, title]) => el('button', { type: 'button', 'aria-pressed': String((key === 'graph') === graph), onclick: () => look(key) }, title))),
    el('a', { cls: 'btn', href: `/api/projects/${slug}/map.xlsx`, download: '' }, 'دانلود Excel'));
  if (graph) {
    const view = atlas({ slug, project, data, act, brief, params, again: (more) => look('graph', more), table: (find) => look('table', { group: 'all', find }), sort: chooser('دسته‌بندی', review) });
    const decide = inGroup('decide').length, safe = inGroup('safe').length;
    return root.replaceChildren(junk || '', bar, decide + safe > 0 ? el('p', { cls: 'small', style: 'margin-bottom:.8rem' }, `${num(decide + safe)} خوشه هنوز تأیید نشده است. `, el('button', { cls: 'link', onclick: () => look('table') }, 'رفتن به جدول و تأیید')) : '', view);
  }
  root.replaceChildren(junk || '', bar, el('section', { cls: 'panel' },
    el('header', {}, el('div', {}, el('h2', {}, `${num(total)} عبارت در ${num(clusters.length)} خوشه`), el('p', { cls: 'muted small' }, open ? 'ابزار واژه‌ها و صفحه‌ها را مقایسه می‌کند، ولی معنی را نمی‌فهمد؛ هم‌معنی‌ها و بی‌ربط‌ها را مدل زبانی بهتر پیدا می‌کند.' : 'همهٔ خوشه‌ها تأیید شده‌اند.')), chooser('بازبینی', review)),
    blind * 2 > clusters.length && el('p', { cls: 'small' }, `حجم جست‌وجوی ${num(blind)} خوشه معلوم نیست، پس اولویت‌ها حدسی‌اند. اول `, el('button', { cls: 'link', onclick: () => go(slug, 'keywords', { step: params.step && 'keywords' }) }, 'حجم را بگیرید'), '.'),
    tabs, el('div', { cls: 'row spread help' }, el('p', { cls: 'small' }, HELP[only]), approve),
    (mine.length > 6 || only === 'all') && el('div', { cls: 'row inline', style: 'margin-bottom:.7rem' }, text, section, works && only !== 'under' && work, ['done', 'all'].includes(only) && status, only !== 'decide' && order,
      el('span', { cls: 'row small', style: 'margin-inline-start:auto' }, el('button', { cls: 'link', onclick: () => csv('keyword-map', MAP_CSV, visible()) }, 'keyword-map.csv'), issues.length > 0 && el('button', { cls: 'link', onclick: () => csv('map-issues', issueCsv, issues) }, 'map-issues.csv'))), names, tools, box), pages);
  return undefined;
}
