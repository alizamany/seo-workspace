import { api, busy, csv, digits, el, field, go, num, table, toast } from './core.js';
import { openBrief } from './flow.js';
import { act } from './keywords.js';

const ISSUES = { cannibalization: 'هم‌خوری', intent_mismatch: 'نوع صفحهٔ نامناسب', homepage_targeting: 'صفحهٔ اصلی رتبه دارد', shared_url: 'صفحهٔ مشترک', no_data: 'بدون داده', same_results: 'نتایج مشترک' };
const PRIORITY = { 3: 'بالا', 2: 'متوسط', 1: 'کم' };
const list = (c) => c.keywords.map((k) => k.keyword);
// نام و ترتیب ستون‌ها با اسکیل kw-url-mapping یکی است تا content-calendar مستقیم بخواند
const MAP_CSV = Object.entries({
  map_id: (c) => c.map_id, primary_keyword: (c) => c.primary, secondary_keywords: (c) => list(c).slice(1).join(' | '), cluster: (c) => c.topic, search_intent: (c) => c.intent, funnel_stage: (c) => c.funnel,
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
          pasted, el('input', { type: 'file', multiple: true, accept: '.xml,.txt,.html,.csv', 'aria-label': 'فایل sitemap', onchange: async (e) => { pasted.value = (await Promise.all([...e.target.files].map((f) => f.text()))).join('\n'); } }),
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
  const seen = clusters.some((c) => c.impressions), works = new Set(clusters.map((c) => c.work_type)).size > 1, joined = clusters.some((c) => c.joined);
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

  const text = el('input', { placeholder: 'فیلتر عبارت، موضوع یا صفحه', 'aria-label': 'فیلتر کیورد مپ' });
  const pick = (label, values) => el('select', { 'aria-label': label }, el('option', { value: '' }, label), values.map((v) => el('option', { value: v }, v)));
  const section = pick('همهٔ نوع‌ها', options.section), work = pick('همهٔ کارها', options.work_type), status = pick('همهٔ وضعیت‌ها', options.status);
  const order = el('select', { 'aria-label': 'ترتیب' }, [['topic', 'به ترتیب موضوع'], ['size', 'به ترتیب اهمیت']].map(([value, title]) => el('option', { value, selected: value === (seen ? 'size' : 'topic') }, title)));
  const box = el('div');
  let step = 60;
  // ---------- انتخاب چند خوشه: یکی کردن یا حذف ----------
  const chosen = new Set(), name = el('input', { 'aria-label': 'نام خوشهٔ یکی‌شده' });
  const picked = () => clusters.filter((c) => chosen.has(c.id));
  const tools = el('div', { cls: 'row picked', hidden: true });
  const told = el('strong'), join = el('button', { cls: 'btn main', onclick: busy(async () => {
    const r = await act(slug, 'merge', { ids: [...chosen], name: name.value });
    toast(`${num(r.merged)} خوشه در «${r.name}» یکی شد.`); await again();
  }) }, 'یکی کردن');
  tools.append(told, el('label', {}, el('span', {}, 'نام خوشه'), name), join, el('button', { cls: 'btn', onclick: busy(async () => {
    const keys = picked().flatMap((c) => c.keywords.map((k) => k.key));
    if (!confirm(`${num(chosen.size)} خوشه با ${num(keys.length)} عبارت از بانک کلمات حذف شود؟`)) return;
    const r = await act(slug, 'remove', { keys }); toast(`${num(r.removed)} عبارت حذف شد.`); await again();
  }) }, 'حذف از بانک'), el('button', { cls: 'link', onclick: () => { chosen.clear(); draw(); } }, 'لغو انتخاب'));
  const tell = () => {
    const rows = picked(), head = [...rows].sort((a, b) => (b.volume || 0) - (a.volume || 0) || b.impressions - a.impressions)[0];
    tools.hidden = !rows.length;
    told.textContent = `${num(rows.length)} خوشه انتخاب شد`;
    join.disabled = rows.length < 2;
    name.value = head ? head.name : '';
  };
  const visible = () => clusters.filter((c) => (!section.value || c.section === section.value) && (!work.value || c.work_type === work.value) && (!status.value || c.status === status.value)
    && `${c.name} ${c.topic} ${c.target_label} ${list(c).join(' ')}`.includes(text.value.trim()));
  // تأیید یکجا فقط همان ردیف‌هایی را می‌گیرد که با فیلتر فعلی مانده‌اند
  const approve = el('button', { cls: 'btn main', onclick: busy(async () => {
    const waiting = visible().filter((c) => c.status === options.status[0]);
    if (!confirm(`${num(waiting.length)} خوشه تأیید شود؟`)) return;
    const r = await act(slug, 'approve', { ids: waiting.map((c) => c.id) });
    toast(`${num(r.approved)} خوشه تأیید شد.`);
    await again();
  }) });
  const count = () => { const n = visible().filter((c) => c.status === options.status[0]).length; approve.hidden = !n; approve.textContent = `تأیید ${n === clusters.length ? 'همهٔ' : ''} ${num(n)} خوشه`; };
  const byTopic = (rows) => {
    const groups = Map.groupBy ? Map.groupBy(rows, (c) => c.topic) : rows.reduce((m, c) => m.set(c.topic, [...(m.get(c.topic) || []), c]), new Map());
    const total = (list_) => list_.reduce((n, c) => n + (c.volume || 0), 0);
    return [...groups].sort((a, b) => total(b[1]) - total(a[1])).flatMap(([topic, list_]) => list_.map((c, i) => ({ c, topic, first: i === 0, size: list_.length, volume: total(list_) })));
  };
  const draw = () => {
    const grouped = order.value === 'topic', rows = grouped ? byTopic(visible()) : visible().map((c) => ({ c }));
    tell();
    count();
    const small = (c, name, entries) => el('select', { 'aria-label': `${name === 'status' ? 'وضعیت' : 'اولویت'} ${c.name}`, onchange: async (e) => {
      try { await save(c, { [name]: e.target.value }); c[name] = e.target.value; count(); toast('ذخیره شد.'); } catch (error) { toast(error.message); }
    } }, entries.map(([value, title]) => el('option', { value, selected: String(c[name]) === String(value) }, title)));
    const head = ['', 'خوشه', 'نیت', 'صفحهٔ هدف', works && 'نوع کار', 'حجم', seen && 'نمایش', seen && 'جایگاه', 'اولویت', 'وضعیت', ''].filter((h) => h !== false);
    box.replaceChildren(rows.length ? el('div', { cls: 'table map' }, el('table', {}, el('thead', {}, el('tr', {}, head.map((h) => el('th', { scope: 'col' }, h)))),
      el('tbody', {}, rows.slice(0, step).flatMap(({ c, topic, first, size, volume }) => {
        const detail = el('tr', { hidden: true }, el('td', { colspan: head.length }));
        const toggle = el('button', { cls: 'link', 'aria-expanded': 'false', onclick: () => {
          if (!detail.firstChild.firstChild) detail.firstChild.append(editor(c));
          detail.hidden = !detail.hidden; toggle.setAttribute('aria-expanded', String(!detail.hidden));
        } }, c.name);
        const tick = el('input', { type: 'checkbox', checked: chosen.has(c.id), disabled: c.bucket === 'brand', 'aria-label': `انتخاب خوشهٔ ${c.name}`, onchange: (e) => { chosen[e.target.checked ? 'add' : 'delete'](c.id); tell(); } });
        const words = c.keywords.length > 1 ? `${list(c).slice(1, 4).join('، ')}${c.keywords.length > 4 ? ` و ${num(c.keywords.length - 4)} عبارت دیگر` : ''}` : 'فقط همین عبارت';
        return [first && size > 1 && el('tr', { cls: 'topic' }, el('th', { colspan: head.length, scope: 'rowgroup' }, topic, el('span', { cls: 'muted small' }, ` ${num(size)} خوشه${volume ? `، حجم ${num(volume)}` : ''}`))),
          el('tr', {}, el('td', {}, tick), el('td', {}, toggle, el('div', { cls: 'muted small' }, words), !grouped && c.topic !== c.name && el('div', { cls: 'muted small' }, `موضوع: ${c.topic}`), c.issues.map((i) => el('span', { cls: 'tag mid', style: 'margin-inline-end:.3rem' }, ISSUES[i]))),
          el('td', {}, c.intent), el('td', { cls: 'goal' }, c.skip ? el('span', { cls: 'muted small' }, 'در ساختار سایت صفحه نمی‌گیرد') : [el('div', { cls: 'small muted' }, `${c.section}، ${c.url_status}`), el('bdi', { cls: 'url small' }, c.target_label.replace(/^https?:\/\/[^/]+/, '') || '/')]),
          works && el('td', {}, c.work_type), el('td', { cls: 'n' }, num(c.volume)), seen && el('td', { cls: 'n' }, num(c.impressions)), seen && el('td', { cls: 'n' }, num(c.position)),
          el('td', {}, small(c, 'priority', Object.entries(PRIORITY).reverse())), el('td', {}, small(c, 'status', options.status.map((s) => [s, s]))),
          el('td', {}, c.bucket !== 'brand' && !c.skip && el('button', { cls: 'btn', onclick: () => brief(c), 'aria-label': `بریف ${c.name}` }, 'بریف'))), detail].filter(Boolean);
      })))) : el('p', { cls: 'muted' }, 'خوشه‌ای با این فیلتر پیدا نشد.'),
    rows.length > step ? el('button', { cls: 'link', onclick: () => { step += 100; draw(); } }, `نمایش بیشتر (${num(rows.length - step)} خوشه)`) : '');
  };
  [text, section, work, status, order].forEach((i) => i.addEventListener('input', draw));
  draw();
  const issueCsv = Object.entries({ issue_id: (i) => i.issue_id, type: (i) => i.type, keywords: (i) => i.keywords, urls: (i) => i.urls.join(' | '), evidence: (i) => i.evidence, recommendation: (i) => i.recommendation, decision_needed: () => 'yes', map_ids: (i) => i.map_id }).map(([title, raw]) => ({ title, raw }));
  issues.forEach((i, n) => { i.issue_id = `I-${String(n + 1).padStart(3, '0')}`; i.map_id = clusters.find((c) => c.id === i.cluster)?.map_id; });
  const fresh = clusters.filter((c) => c.url_status === 'پیشنهادی').length;
  const total = clusters.reduce((n, c) => n + c.keywords.length, 0), single = clusters.filter((c) => c.keywords.length === 1).length, open = clusters.filter((c) => c.status === options.status[0]).length;
  const review = () => go(slug, 'pack', { playbook: 'map-review', step: params.step });
  // تا وقتی خوشه‌ای تأیید نشده، اول راه مرتب کردن خوشه‌ها می‌آید
  const tidyUp = open > 0 && clusters.length > 3 && el('section', { cls: 'panel tidy' }, el('h2', {}, 'پیش از تأیید، خوشه‌ها را مرتب کنید'),
    el('p', { cls: 'muted small' }, `${num(total)} عبارت در ${num(clusters.length)} خوشه است و ${num(single)} خوشه فقط یک عبارت دارد. ابزار ${['واژه‌ها', seen && 'صفحه‌های سرچ کنسول', joined && 'صفحه‌های رقبا'].filter(Boolean).join(' و ')} را مقایسه می‌کند، ولی معنی را نمی‌فهمد.`),
    el('div', { cls: 'two' },
      el('div', {}, el('h3', {}, 'با Claude (پیشنهاد ما)'), el('p', { cls: 'small' }, 'هم‌معنی‌ها را یکی می‌کند و بی‌ربط‌ها را کنار می‌گذارد. جدول جوابش را که برگردانید، همین کیورد مپ اصلاح می‌شود.'), el('button', { cls: 'btn pack', onclick: review }, 'بازبینی با Claude')),
      el('div', {}, el('h3', {}, 'دستی'), el('p', { cls: 'small' }, 'در جدول پایین چند خوشه را تیک بزنید و «یکی کردن» یا «حذف از بانک» را بزنید. برای دیدن یا جدا کردن عبارت‌ها روی نام خوشه بزنید.'))));
  const junk = data.junk.length > 0 && el('section', { cls: 'notice' }, el('p', {}, el('strong', {}, `${num(data.junk.length)} عبارت بی‌ربط کنار گذاشته شد: `), data.junk.slice(0, 12).map((k) => k.keyword).join('، '), data.junk.length > 12 && ` و ${num(data.junk.length - 12)} مورد دیگر`),
    el('div', { cls: 'row', style: 'margin-top:.5rem' }, el('button', { cls: 'btn', onclick: busy(async () => { const r = await act(slug, 'remove', { keys: data.junk.map((k) => k.key) }); toast(`${num(r.removed)} عبارت حذف شد.`); await again(); }) }, 'حذف از بانک'),
      el('button', { cls: 'link', onclick: busy(async () => { await act(slug, 'move', { keys: data.junk.map((k) => k.key), cluster: '' }); await again(); }) }, 'برگرداندن به کیورد مپ')));
  root.replaceChildren(junk || '', tidyUp || '', el('section', { cls: 'panel' },
    el('header', {}, el('div', {}, el('h2', {}, 'کیورد مپ'), el('p', { cls: 'muted small' }, `${num(clusters.length)} خوشه، ${num(fresh)} صفحهٔ تازهٔ پیشنهادی${issues.length ? `، ${num(issues.length)} تصمیم باز` : ''}.`)),
      el('div', { cls: 'row' }, el('button', { cls: 'link small', onclick: () => csv('keyword-map', MAP_CSV, visible()) }, 'خروجی keyword-map.csv'),
        issues.length > 0 && el('button', { cls: 'link small', onclick: () => csv('map-issues', issueCsv, issues) }, 'خروجی map-issues.csv'),
        !tidyUp && el('button', { cls: 'btn pack', onclick: review }, 'بازبینی با Claude'), approve)),
    el('div', { cls: 'row inline', style: 'margin-bottom:.7rem' }, text, section, works && work, status, order), tools, box), pages);
}
