import { ago, api, approve, busy, copy, el, field, go, num, range, toast } from './core.js';
import { dropFeedback, feedbackBox, quoted } from './feedback.js';
import { openBrief } from './flow.js';
import { APPS, MODELS, launch, model, opens, picker, place, takeWanted } from './models.js';
import { SCOPES, detail, figures, findings, scopeTag } from './review.js';

/** جواب این پلی‌بوک‌ها با جدولی تمام می‌شود که خود ابزار می‌خواند؛ نتیجه در این بخش و مرحله دیده می‌شود. */
export const THEN = { 'seed-ideas': ['keywords', 'seeds'], 'map-review': ['map', 'map'], 'site-structure': ['structure', 'structure'], 'site-slugs': ['site', 'site'], 'site-attributes': ['site', 'site'], 'blog-ideas': ['briefs', 'brief'] };
/** نتیجهٔ واردکردن جدول‌هایی که مسیر خودشان را دارند. */
const TOLD = { 'site-slugs': (r) => `آدرس ${num(r.moved)} صفحه عوض شد.${r.kept ? ` ${num(r.kept)} صفحه چون در سایت هست دست نخورد.` : ''}`, 'site-attributes': (r) => `فهرست ویژگی‌ها حالا ${num(r.count)} مورد دارد.`, 'blog-ideas': (r) => `${num(r.topics)} موضوع تازه به تقویم بلاگ اضافه شد.` };
const NAMES = { query: 'عبارت', url: 'آدرس صفحه', cluster: 'یک خوشه از کیورد مپ', reportage: 'یک رپورتاژ' };

/** پلی‌بوک‌های مسیر پروژه؛ پروژهٔ بدون مسیر همه را می‌بیند. */
const fitting = (state, project) => state.playbooks.filter((b) => !b.mode || !project.mode || b.mode === project.mode);

// ترتیب قفسه‌ها همان ترتیب نمایش است؛ گروه هر پلی‌بوک در سربرگ فایل خودش نوشته می‌شود
const SHELVES = { pages: 'بهینه‌سازی صفحه‌های موجود', words: 'کلمات و ساختار', content: 'بریف و محتوا', reportage: 'رپورتاژ', plan: 'برنامه، گزارش و اجرا' };

export function playbooks({ root, project, state, params }) {
  const list = fitting(state, project), keys = Object.keys(SHELVES);
  root.replaceChildren(...[...keys, ''].map((key) => {
    const books = list.filter((b) => (keys.includes(b.group) ? b.group : '') === key);
    return books.length ? el('section', { cls: 'panel shelf' }, el('h2', {}, SHELVES[key] || 'پلی‌بوک‌های دیگر'),
      el('ul', { cls: 'shelf-list' }, books.map((b) => el('li', {}, el('button', { type: 'button', onclick: () => go(project.slug, 'pack', { ...params, playbook: b.id }) },
        el('strong', {}, b.title), el('span', {}, b.description), b.required.length > 0 && el('em', {}, `نیاز به ${b.required.map((r) => NAMES[r]).join(' و ')}`)))))) : '';
  }).filter(Boolean));
}

export async function pack({ root, project, state, params }) {
  const { slug } = project;
  const book = state.playbooks.find((b) => b.id === params.playbook);
  const inputs = book ? [...book.required, ...book.optional] : ['query', 'url'];
  const { clusters } = inputs.includes('cluster') ? await api('GET', `/api/projects/${slug}/keywords`) : { clusters: [] };
  const { items: reports } = inputs.includes('reportage') ? await api('GET', `/api/projects/${slug}/reportage`) : { items: [] };
  const on = new Set(book?.sections || state.default_sections);
  const form = {
    cluster: el('select', {}, el('option', { value: '' }, clusters.length ? 'انتخاب خوشه' : 'کیورد مپ خالی است'), clusters.filter((c) => c.bucket !== 'brand').map((c) => el('option', { value: c.id, selected: c.id === params.cluster }, `${c.name} (${c.section})`))),
    reportage: el('select', {}, el('option', { value: '' }, reports.length ? 'انتخاب رپورتاژ' : 'هنوز رپورتاژی نیست'), reports.map((r) => el('option', { value: r.id, selected: r.id === params.reportage }, r.subject))),
    medium: el('select', {}),
    query: el('input', { value: params.query || '', placeholder: 'مثلاً خرید کفش کوهنوردی' }), url: el('input', { value: (params.url || '').replace(/\*$/, ''), dir: 'ltr' }),
    task: el('textarea', { rows: 5, value: params.task || '', placeholder: 'از مدل چه می‌خواهید؟' }), notes: el('textarea', { rows: 2, placeholder: 'کارهای انجام‌شده، تاریخ تغییرات، محدودیت‌ها' }),
    pages: el('input', { type: 'number', min: 1, max: 200, value: 25 }), cannibal: el('input', { type: 'number', min: 1, max: 200, value: 20 }),
  };
  // بریف و متن رپورتاژ برای یک رسانه نوشته می‌شود
  const single = ['reportage-brief', 'reportage-article'].includes(book?.id);
  const drawMedia = () => { const found = reports.find((r) => r.id === form.reportage.value)?.media || []; form.medium.replaceChildren(...(found.length === 1 ? [] : [el('option', { value: '' }, found.length ? 'انتخاب رسانه' : 'رسانه‌ای انتخاب نشده')]), ...found.map((m) => el('option', { value: m.host, selected: m.host === params.medium }, m.name))); };
  drawMedia();
  form.reportage.addEventListener('input', drawMedia);
  const preview = el('section', { cls: 'panel preview', 'aria-label': 'پیش‌نمایش' });
  const status = el('div', { cls: 'small' }), count = el('span', { cls: 'muted small' }), chosen = el('ul', { cls: 'outline' }), extra = el('div', { cls: 'pills' });
  let current = null, raw = false, serial = 0;
  // در مسیر مرحله‌ای فقط همان سه قدم دیده می‌شود و ابزارهای دیگر کنار می‌روند
  const guided = Boolean(book && params.step);

  // محدوده فقط در بازبینی صفحه معنا دارد؛ «با زیرصفحه‌ها» به شکل ‎/*‎ در پایان آدرس فرستاده می‌شود
  const scoped = book?.id === 'page-review';
  let under = scoped && /\*$/.test(params.url || '');
  const target = () => { const url = form.url.value.trim().replace(/\*+$/, ''); return url && under ? `${url.split('?')[0].replace(/\/+$/, '')}/*` : url; };
  const hint = el('p', { cls: 'muted small', 'aria-live': 'polite' });
  const explain = () => {
    const path = target().replace(/\/?\*$/, '').replace(/^https?:\/\/[^/]+/, ''), home = path === '' || path === '/';
    hint.textContent = under ? (home ? 'کل سایت: صفحهٔ اصلی و همهٔ صفحه‌های دیگر با هم.' : 'این آدرس و هر آدرسی که زیر آن است، با هم جمع می‌شوند.')
      : home ? 'فقط ورودی‌های خود صفحهٔ اصلی؛ صفحه‌های دیگر سایت حساب نمی‌شوند.' : 'فقط ورودی‌های همین آدرس؛ زیرصفحه‌ها حساب نمی‌شوند.';
  };
  const scope = el('div', { cls: 'seg', role: 'group', 'aria-label': 'محدودهٔ آدرس' }, Object.entries(SCOPES).map(([key, title]) => el('button', { type: 'button', 'aria-pressed': String((key === 'under') === under), onclick: (e) => {
    under = key === 'under';
    for (const b of e.currentTarget.parentNode.children) b.setAttribute('aria-pressed', String(b === e.currentTarget));
    explain();
    outline();
    later();
  } }, title)));
  form.url.addEventListener('input', explain);
  explain();

  const options = () => ({
    playbook: book?.id, view: params.view, sections: [...on], task: form.task.value, notes: form.notes.value, limit_pages: form.pages.value, limit_cannibal: form.cannibal.value,
    cluster: form.cluster.value, reportage: form.reportage.value, medium: single ? form.medium.value : '', query: inputs.includes('query') ? form.query.value : '', url: inputs.includes('url') ? target() : '',
  });
  const show = () => {
    if (!current) return;
    outline();
    if (raw) return preview.replaceChildren(el('pre', { cls: 'raw' }, current.markdown));
    // HTML را render_html.py می‌سازد و همهٔ متن‌ها را escape می‌کند
    preview.innerHTML = current.html;
    readable(preview);
  };
  const actions = new Set();
  const refresh = async () => {
    const mine = ++serial;
    try {
      const result = await api('POST', `/api/projects/${slug}/pack`, options());
      if (mine !== serial) return;
      current = result;
      count.textContent = `${num(result.chars)} نویسه`;
      status.replaceChildren(
        result.missing.length ? el('p', { cls: 'down' }, `بدون داده: ${result.missing.join('، ')}`) : '',
        result.unknown.length ? el('p', { title: result.unknown.join('، ') }, `${num(result.unknown.length)} مورد از زمینهٔ پروژه خالی است؛ پر کردنشان جواب را دقیق‌تر می‌کند. `, el('button', { cls: 'link', onclick: () => (guided && project.mode === 'new' ? go(slug, 'intake', { step: 'context' }) : go(slug, 'docs')) }, 'تکمیل زمینه')) : '');
      show();
      problem.hidden = true;
    } catch (error) {
      if (mine !== serial) return;
      current = null;
      status.replaceChildren();
      count.textContent = '';
      outline();
      preview.replaceChildren();
      problem.textContent = error.message;
      problem.hidden = false;
    }
    actions.forEach((b) => { b.disabled = !current; });
    if (book) showOrder();
    drawRevise();
    arrange();
    await brief();
    await watch();
  };
  let wait;
  const later = () => { clearTimeout(wait); wait = setTimeout(refresh, 300); };
  Object.values(form).forEach((i) => i.addEventListener('input', later));
  // عنوان صفحه نام خوشه را دارد، پس خوشهٔ دیگر یعنی صفحهٔ بریف دیگر
  if (params.step === 'brief') form.cluster.addEventListener('change', () => { const c = clusters.find((x) => x.id === form.cluster.value); if (c) openBrief(slug, c); });

  const saved = el('div', { cls: 'small' });
  // busy دکمه را دوباره فعال می‌کند، پس خود کار نبودن بسته را بررسی می‌کند
  const need = () => { if (!current) throw new Error('بسته هنوز آماده نیست.'); };
  // این پلی‌بوک با کانکتور تریبون در Claude کار می‌کند؛ مدل دیگری آن را ندارد
  const media = book?.id === 'reportage-media', titling = book?.id === 'reportage-topics', back = media ? 'media' : titling ? 'titles' : 'text';
  const toReport = () => go(slug, 'reportage', { item: form.reportage.value, stage: form.reportage.value && back });
  const using = () => (media ? 'claude' : model());
  const send = (title, key, main) => {
    const button = el('button', { cls: `btn${main ? ' main' : ''}`, disabled: !current, onclick: busy(async () => {
      need();
      if (key) return launch(key, current.markdown);
      await copy(current.markdown);
      return toast('متن کپی شد.');
    }) }, title);
    actions.add(button);
    return button;
  };
  const sendTo = (key, main) => (opens(key) ? send(`کپی و باز کردن ${MODELS[key].chat}`, key, main) : send('کپی متن', '', main));
  const quick = el('span', { cls: 'row' });
  const store = el('button', { cls: guided ? 'btn' : 'btn pack', disabled: true, title: 'ذخیرهٔ متن به‌صورت فایل برای آپلود', onclick: busy(async () => {
      need();
      const result = await api('POST', `/api/projects/${slug}/export`, options());
      saved.replaceChildren(el('p', {}, 'ذخیره شد. دانلود: ',
        result.files.map((f, i) => [i ? '، ' : '', el('a', { href: `/${f}` }, f.endsWith('.md') ? 'Markdown' : 'HTML راست‌به‌چپ')])));
      toast('بسته ذخیره شد.');
    }) }, guided ? 'ذخیرهٔ فایل' : 'Build Context Pack');
  actions.add(store);

  const fetchKeyword = state.mcp && project.gsc && !project.sample && inputs.includes('query') && el('button', { cls: 'btn', onclick: busy(async () => {
    need();
    if (!current.view) throw new Error('اول دادهٔ کلی پروژه را از بخش داده‌ها بگیرید.');
    const { view } = current;
    for (const job of Object.keys(state.keyword_jobs)) await api('POST', `/api/projects/${slug}/fetch`, { job, view, query: form.query.value });
    toast('دادهٔ عبارت گرفته شد.');
    await refresh();
  }) }, 'گرفتن دادهٔ همین عبارت');

  // ---------- روند: کپی، چسباندن در مدل، برگرداندن جواب ----------
  const problem = el('div', { cls: 'notice', hidden: true });
  // همان عنوانی که reportage.subject می‌سازد تا بخش رپورتاژ بداند بریف و متن آماده است
  const report = () => reports.find((r) => r.id === form.reportage.value);
  const subject = () => (report() ? [report().subject, single && form.medium.value].filter(Boolean).join(' | ') : '') || target() || form.query.value.trim() || clusters.find((c) => c.id === form.cluster.value)?.name || '';
  const reply = el('textarea', { rows: 4, 'aria-label': 'جواب مدل', placeholder: 'کل جواب مدل را اینجا بچسبانید' });
  const answers = el('div');
  let newest, asked = takeWanted();
  const drawAnswers = async () => {
    const { answers: kept } = await api('GET', `/api/projects/${slug}/answers?playbook=${encodeURIComponent(book?.id || '')}`);
    if (newest !== undefined && newest !== (kept[0]?.id || '')) asked = false;
    newest = kept[0]?.id || '';
    const cards = kept.map((a) => {
      const mine = a.cluster ? a.cluster === form.cluster.value : a.subject === subject();
      return { latest: a.latest, mine, lost: a.place === 'unread', node: answerCard(a, a.latest && mine) };
    });
    answered = cards.some((c) => c.latest && c.mine && !c.lost);
    const old = cards.filter((c) => !c.latest).map((c) => c.node);
    arrange();
    const others = answered ? cards.filter((c) => c.latest && !c.mine).map((c) => c.node) : [];
    answers.replaceChildren(...cards.filter((c) => c.latest && (c.mine || !answered)).map((c) => c.node), others.length ? el('details', { cls: 'older' }, el('summary', {}, `جواب‌های دیگر همین تسک (${num(others.length)})`), others) : '', old.length ? el('details', { cls: 'older' }, el('summary', {}, `نسخه‌های قبلی (${num(old.length)})`), old) : '');
  };
  const PLACE = { review: ['', 'متن در جای خودش نشسته و منتظر تأیید شماست.'], approved: ['up', 'این متن را تأیید کرده‌اید.'], held: ['down', 'این متن جای متن قبلی را نگرفت، چون آن را تأیید کرده بودید.'], unread: ['down', 'متن صفحه از این جواب خوانده نشد؛ قالبش کامل نیست.'] };
  /** یک جواب: دکمه‌ها بالا می‌مانند و متن زیرشان خوانده می‌شود. */
  function answerCard(a, mine) {
    const body = el('div', { cls: 'answer preview' }), room = el('div'), [tone, said] = PLACE[a.place] || [];
    body.innerHTML = a.html; // render_html.py همهٔ متن را escape می‌کند
    const again = async () => { await refresh(); await drawAnswers(); };
    const use = busy(async () => { await api('POST', `/api/projects/${slug}/answers/use`, { id: a.id }); toast('این متن در صفحه نشست و منتظر تأیید شماست.'); openText(a.cluster); });
    const open = () => {
      if (room.firstChild) return room.replaceChildren();
      const box = feedbackBox({ slug, target: { id: a.id }, text: a.waiting ? a.feedback.text : '', writing: page || /brief|article/.test(book.id), send: route(again),
        note: `${a.place === 'approved' ? 'با این کار تأیید متن برداشته می‌شود. ' : ''}همین جواب با بازخورد شما به مدل می‌رود تا اصلاحش کند؛ نسخهٔ فعلی هم در پروژه می‌ماند.` });
      room.replaceChildren(box);
      return box.focusInput();
    };
    const acts = el('div', { cls: 'acts row' },
      page && a.cluster && a.latest && ['review', 'approved'].includes(a.place) && el('button', { cls: 'btn main', onclick: () => openText(a.cluster) }, a.place === 'review' ? 'خواندن و تأیید متن' : 'دیدن متن صفحه'),
      page && a.cluster && (!a.latest || a.place === 'held') && el('button', { cls: 'btn', onclick: use }, a.latest ? 'گذاشتن این متن در صفحه' : 'برگرداندن این نسخه'),
      importable && !media && (!picking || a.latest) && el('button', { cls: 'btn', onclick: busy(async () => { await importTable(a.text); onward(); }) }, picking ? 'دیدن و انتخاب کلمه‌ها' : 'وارد کردن جدول این جواب'),
      mine && book && !media && el('button', { cls: 'btn', onclick: open }, a.waiting ? 'ویرایش بازخورد' : 'بازخورد و اصلاح'),
      el('button', { cls: 'btn', onclick: busy(async () => { await copy(a.text); toast('جواب کپی شد.'); }) }, 'کپی جواب'),
      el('button', { cls: 'link small end', onclick: busy(async () => { if (!await approve('حذف جواب', { facts: [['جواب', `${a.by || 'ذخیره‌شده'}، ${ago(a.at)}`]], note: page ? 'متنی که در صفحه نشسته است می‌ماند.' : 'این جواب از پروژه پاک می‌شود و برنمی‌گردد.', ok: 'حذف جواب', danger: true })) return; await api('POST', `/api/projects/${slug}/answers/remove`, { id: a.id }); await again(); }) }, 'حذف'));
    return el('details', { cls: 'panel reply', open: mine }, el('summary', {}, el('strong', {}, a.by ? (a.by === 'ویرایش شما' ? a.by : `جواب ${a.by}`) : 'جواب ذخیره‌شده'), a.subject && [' برای ', el('bdi', {}, a.subject)], el('span', { cls: 'muted small' }, ` (${ago(a.at)})`)), acts,
      said && el('p', { cls: `small ${tone}` }, said),
      a.feedback && el('div', { cls: 'given' }, el('strong', {}, a.waiting ? 'بازخورد شما، منتظر نسخهٔ تازه' : 'بازخورد شما روی این نسخه'), quoted(a.feedback.text)), room, body);
  }
  // بعد از ذخیرهٔ بازخورد، همان راهی که کاربر برای تسک انتخاب کرده ادامه پیدا می‌کند
  const route = (again) => {
    const key = using(), name = MODELS[key].chat;
    return [state.models[key] && [`ساختن نسخهٔ تازه با ${MODELS[key].title}`, async () => { await again(); await start(); flow.scrollIntoView({ block: 'start' }); }],
      [opens(key) ? `فرستادن به ${name}` : 'ذخیره و کپی پیام', async () => { await again(); await deliver(); flow.scrollIntoView({ block: 'start' }); }]].filter(Boolean);
  };
  // برنامهٔ وصل‌شده تسک را خودش می‌گیرد؛ بقیه متن کامل را لازم دارند
  const agentFor = (key) => Boolean(book) && !media && (key === 'antigravity' || state.apps.includes(APPS[key]));
  const deliver = async () => { need(); const key = using(); await launch(key, agentFor(key) ? order().join('') : current.markdown); };
  const start = async () => {
    need();
    await api('POST', `/api/projects/${slug}/runs/start`, { ...options(), provider: using(), subject: subject() });
    seen = '';
    await watch();
  };
  // کلمه‌های پیشنهادی مستقیم وارد نمی‌شوند؛ کاربر در صفحهٔ کلمات از میانشان انتخاب می‌کند
  const picking = book?.id === 'seed-ideas';
  const importable = media || titling || Boolean(THEN[book?.id]);
  const importTable = async (text) => {
    if (media) {
      const { added } = await api('POST', `/api/projects/${slug}/reportage/import`, { id: form.reportage.value, text });
      return toast(`${num(added)} رسانه به رپورتاژ اضافه شد.`);
    }
    if (titling) {
      const { added } = await api('POST', `/api/projects/${slug}/reportage/ideas`, { id: form.reportage.value, text });
      return toast(`${num(added)} عنوان آمادهٔ انتخاب است.`);
    }
    if (TOLD[book.id]) return toast(TOLD[book.id](await api('POST', `/api/projects/${slug}/tables/${book.id}`, { text })));
    if (book.id === 'site-structure') {
      const r = await api('POST', `/api/projects/${slug}/structure/import`, { text });
      return toast(`جای ${num(r.placed)} خوشه${r.extra ? ` و ${num(r.extra)} صفحهٔ بدون عبارت` : ''} وارد درخت سایت شد.${r.skipped ? ` ${num(r.skipped)} خوشه صفحه نمی‌گیرد.` : ''}${r.rejected ? ` آدرس ${num(r.rejected)} ردیف معتبر نبود.` : ''}`);
    }
    // جدول شاید از متن Markdown کپی شده باشد یا از خود صفحهٔ مدل، که ستون‌هایش با Tab جدا می‌شوند
    if (!text.split('\n').some((l) => (picking ? /(^|[|\t])[\s*`]*keyword[\s*`]*([|\t]|$)/i : /(^|[|\t])[\s*`]*(keyword|cluster)[\s*`]*([|\t]|$)/i).test(l) && /[|\t]/.test(l))) throw new Error('جدولی با ستون keyword در جواب پیدا نشد. کل جواب مدل را بچسبانید.');
    if (picking) return undefined;
    const result = await api('POST', `/api/projects/${slug}/keywords/import`, { text });
    return toast(`${num(result.added)} عبارت تازه${result.clustered ? `، ${num(result.clustered)} تغییر خوشه` : ''}${result.sorted ? `، دستهٔ ${num(result.sorted)} خوشه` : ''} وارد شد.`);
  };
  // بعد از وارد کردن جدول، کاربر همان‌جایی می‌رود که نتیجه‌اش دیده می‌شود
  const onward = () => { if (media || titling) return toReport(); const [tab, step] = THEN[book.id]; return go(slug, tab, guided || project.mode === 'new' ? { step } : {}); };
  // متن صفحه بعد از ذخیره در صفحهٔ خودش باز می‌شود
  const page = book?.id === 'page-content', openText = (id) => go(slug, 'content', { id: typeof id === 'string' ? id : form.cluster.value, step: params.step || (project.mode === 'new' && 'content') });
  const keep = async () => { const made = await api('POST', `/api/projects/${slug}/answers/add`, { playbook: book?.id || '', subject: subject(), text: reply.value, cluster: form.cluster.value }); if (made.content === 'unread') { await drawAnswers(); throw new Error(`جواب ذخیره شد، ولی متن صفحه از آن خوانده نشد: ${made.problem}`); } reply.value = ''; await refresh(); await drawAnswers(); };
  const gives = media ? 'جدول رسانه‌ها مستقیم وارد همین رپورتاژ می‌شود.' : titling ? 'عنوان‌ها کنار هر رسانه می‌آیند و خودتان انتخاب می‌کنید.' : book?.id === 'site-structure' ? 'درخت سایت از جدول آخرش ساخته می‌شود و بقیهٔ متن هم کنارش می‌ماند.' : { 'site-slugs': 'آدرس صفحه‌ها از جدولش عوض می‌شود.', 'site-attributes': 'ویژگی‌ها از جدولش به فهرست اضافه می‌شوند.', 'blog-ideas': 'موضوع‌ها از جدولش به تقویم بلاگ اضافه می‌شوند.', 'page-content': 'متن، Title، Meta و تصویرها هرکدام در جای خودشان می‌نشینند.', 'seed-ideas': 'کلمه‌ها دسته‌به‌دسته نشان داده می‌شوند و خودتان انتخاب می‌کنید.' }[book?.id] || (importable ? 'جدول کلماتش مستقیم وارد بانک کلمات می‌شود.' : '');
  const step = (title, text, ...more) => el('li', {}, el('div', {}, el('strong', {}, title), text && el('p', { cls: 'muted' }, text), more));
  /** سه قدم با اشتراک خود کاربر: کپی، چسباندن در گفت‌وگو، برگرداندن جواب. */
  const byHand = () => el('ol', { cls: 'panel flow' },
    step('متن آماده را کپی کنید', 'داده‌های سایت و دستور تحلیل داخل آن است. لازم نیست خودتان بخوانیدش.',
      el('div', { cls: 'row' }, sendTo(using(), true), send('فقط کپی'), guided && store), place(using()), guided && saved),
    step('در گفت‌وگوی تازه بچسبانید و بفرستید', book ? `چیزی که می‌گیرید: ${book.description}.` : 'مدل تسک شما را با داده‌های پروژه انجام می‌دهد.'),
    step('جواب را برگردانید', `کل جواب را بچسبانید؛ ${gives || 'در همین پروژه می‌ماند تا هنگام اجرا به آن برگردید.'}`, reply,
      el('div', { cls: 'row', style: 'margin-top:.5rem' }, importable && el('button', { cls: 'btn main', onclick: busy(async () => { await importTable(reply.value); await keep(); onward(); }) }, picking ? 'دیدن و انتخاب کلمه‌ها' : 'وارد کردن جدول و ذخیره'),
        el('button', { cls: `btn${importable ? '' : ' main'}`, onclick: busy(async () => { await keep(); if (page) return openText(); toast('جواب در پروژه ذخیره شد.'); }) }, page ? 'ذخیره و دیدن متن' : 'ذخیرهٔ جواب'))));
  /** برنامه تسک را خودش با کانکتور می‌گیرد، پس فقط یک پیام کوتاه لازم دارد. */
  const order = () => {
    const wanted = { project: slug, task: book?.id, ...Object.fromEntries(Object.entries({ cluster: form.cluster.value, url: inputs.includes('url') ? target() : '', query: inputs.includes('query') ? form.query.value.trim() : '', reportage: form.reportage.value, medium: single ? form.medium.value : '' }).filter(([, v]) => v)) };
    const spec = Object.entries(wanted).map(([k, v]) => `${k}=${JSON.stringify(v)}`).join(', ');
    return [`${using() === 'antigravity' ? 'با سرور MCP به نام seo-workspace' : 'با کانکتور SEO Workspace'} این تسک را انجام بده: اول get_task را با `, spec, ` صدا بزن، کار را کامل انجام بده و کل جواب را با save_answer و همین مشخصات ذخیره کن.${current?.earlier ? ' بازخورد من و جواب قبلی داخل همین تسک است؛ همان جواب را اصلاح کن و از نو ننویس.' : ''}${form.notes.value.trim() ? ` توضیح: ${form.notes.value.trim()}` : ''}`];
  };
  // مشخصات لاتین جدا می‌شود تا وسط جملهٔ فارسی به هم نریزد
  const showOrder = () => { const [before, spec, after] = order(); message.replaceChildren(before, el('bdi', { dir: 'ltr' }, spec), after); };
  const message = el('p', { cls: 'order' });
  const byAgent = (linked) => {
    const key = using(), { title, chat: name } = MODELS[key];
    if (!book) return el('section', { cls: 'panel' }, el('p', { cls: 'muted' }, `${name} تسک‌های آمادهٔ پروژه را می‌گیرد. برای تسک دلخواه، متن را کپی کنید و به آن بدهید.`), el('div', { cls: 'row', style: 'margin-top:.7rem' }, sendTo(key, true)), place(key));
    return el('ol', { cls: 'panel flow' },
      !linked && step(`${title} را وصل کنید`, 'یک بار انجام می‌شود: کلید بسازید و تنظیم آماده را در آن بگذارید.', el('a', { cls: 'btn main', href: '#/connections' }, 'رفتن به اتصال‌ها')),
      step(`پیام را به ${name} بدهید`, `داده و دستور را خودش از ابزار می‌گیرد. اگر گفت به ابزار دسترسی ندارد، ${using() === 'antigravity' ? 'فهرست سرورهای MCP را تازه کنید' : 'کانکتور را در همان گفت‌وگو روشن کنید'}${using() === 'openai' ? '؛ اگر در برنامه پیدایش نکردید، در مرورگر باز کنید' : ''}.`, message, el('button', { cls: `btn${linked ? ' main' : ''}`, onclick: busy(async () => { need(); await launch(key, order().join('')); }) }, opens(key) ? `کپی پیام و باز کردن ${name}` : 'کپی پیام'), place(key)),
      step('به همین صفحه برگردید', `${name} شاید پیش از ذخیره از شما اجازه بخواهد. وقتی برگردید خبر رسیدن جواب را بالای صفحه می‌بینید${gives ? `؛ ${gives.replace(/\.$/, '')}` : ''}.${using() === 'openai' ? ' اگر ChatGPT نتوانست ذخیره کند، جواب را پایین در «کپی و چسباندن» بگذارید.' : ''}`,
        el('button', { cls: 'btn', onclick: busy(async () => { const before = newest; await drawAnswers(); if (newest === before) return toast('هنوز جواب تازه‌ای نرسیده است.'); dispatchEvent(new Event('changed')); await refresh(); toast('جواب تازه رسید.'); return answers.scrollIntoView({ block: 'start' }); }) }, 'بررسی رسیدن جواب')));
  };

  // ---------- ساختن همین‌جا با API ----------
  const running = el('div', { 'aria-live': 'polite' });
  let poll, seen = '';
  const change = (action, id) => api('POST', `/api/projects/${slug}/runs/${action}`, { id });
  async function watch() {
    clearTimeout(poll);
    if (!Object.keys(state.models).length || !book) return;
    const { runs } = await api('GET', `/api/projects/${slug}/runs?${new URLSearchParams({ playbook: book.id })}`);
    if (!root.isConnected) return;
    const run = runs.find((r) => r.subject === subject().trim().slice(0, 500) && !r.imported);
    if (run?.status === 'running') { drawRun(run); poll = setTimeout(() => watch().catch(() => { poll = setTimeout(watch, 5000); }), 1500); return; }
    if (`${run?.id}${run?.status}` === seen) return;
    seen = `${run?.id}${run?.status}`;
    if (run?.status === 'done') { current = await api('POST', `/api/projects/${slug}/pack`, options()); show(); drawRevise(); await drawAnswers(); dispatchEvent(new Event('changed')); }
    drawRun(run);
  }
  function drawRun(run) {
    // هنگام ساختن و تا وقتی جواب تازه بررسی نشده، دکمهٔ ساختن کنار می‌رود
    ways.classList.toggle('busy', ['running', 'done'].includes(run?.status));
    if (!run) return running.replaceChildren();
    const name = `${run.title} (${run.model})`, spent = run.usage && el('span', { cls: 'muted small' }, ` ${num(run.usage[0])} توکن ورودی و ${num(run.usage[1])} توکن خروجی مصرف شد.`);
    const close = el('button', { cls: 'link small', onclick: busy(async () => { await change('drop', run.id); seen = ''; await watch(); }) }, 'بستن');
    if (run.status === 'running') {
      return running.replaceChildren(el('section', { cls: 'panel making' }, el('div', {}, el('strong', {}, `${name} در حال ساختن جواب است`), el('p', { cls: 'muted small' }, `${num(run.seconds, 0)} ثانیه، ${run.chars ? `${num(run.chars)} نویسه نوشته شد.` : 'هنوز در حال فکر کردن.'} می‌توانید از صفحه بیرون بروید؛ جواب در پروژه ذخیره می‌شود.`)),
        el('button', { cls: 'btn', onclick: busy(async () => { await change('stop', run.id); toast('متوقف می‌شود.'); }) }, 'توقف')));
    }
    if (run.status === 'done') {
      return running.replaceChildren(el('section', { cls: 'panel making' }, el('div', {}, el('strong', {}, `جواب ${run.title} آماده و ذخیره شد.`), spent, run.message && el('p', { cls: 'down small' }, run.message), importable && el('p', { cls: 'muted small' }, `متن جواب پایین همین صفحه است. ${picking ? 'کلمه‌هایی را که می‌خواهید انتخاب کنید.' : 'اگر درست بود، جدولش را وارد کنید.'}`)),
        el('div', { cls: 'row' }, page && !run.message && el('button', { cls: 'btn main', onclick: openText }, 'خواندن و تأیید متن'), importable && el('button', { cls: 'btn main', onclick: busy(async () => { const { answers: kept } = await api('GET', `/api/projects/${slug}/answers?${new URLSearchParams({ playbook: book.id })}`); const mine = kept.find((a) => a.id === run.answer); if (!mine) throw new Error('این جواب از پروژه حذف شده است.'); await importTable(mine.text); await change('imported', run.id); onward(); }) }, picking ? 'دیدن و انتخاب کلمه‌ها' : 'وارد کردن جدول'), el('button', { cls: 'link small', onclick: busy(async () => { await change('drop', run.id); seen = ''; await watch(); }) }, 'ساختن دوباره'))));
    }
    if (run.text && !reply.value) reply.value = run.text;
    return running.replaceChildren(el('div', { cls: 'notice bad' }, el('strong', {}, run.status === 'stopped' ? 'ساخت جواب متوقف شد.' : `${name}: ${run.message}`), spent, run.text && el('p', {}, 'متن ناقص در کادر جواب، پایین در «کپی و چسباندن» گذاشته شد؛ خودتان تصمیم بگیرید که به کار می‌آید یا نه.'), el('div', {}, close)));
  }
  const byApi = (on) => el('section', { cls: 'panel here' }, el('div', {}, el('strong', {}, 'همین‌جا بسازید'), el('p', { cls: 'muted small' }, `با ${on.name} اجرا می‌شود و هزینه‌اش از حساب API شما کم می‌شود. جواب در همین پروژه می‌ماند.`)), (() => {
    const button = el('button', { cls: 'btn main', disabled: !current, onclick: busy(start) }, `ساختن با ${MODELS[using()].title}`);
    actions.add(button);
    return button;
  })());

  // با عوض شدن مدل فقط همین بخش از نو چیده می‌شود
  const ways = el('div');
  const drawWays = () => {
    actions.clear();
    actions.add(store);
    const key = using(), on = !media && state.models[key], linked = !media && state.apps.includes(APPS[key]), agent = key === 'antigravity' || (linked && Boolean(book));
    if (book) showOrder();
    quick.replaceChildren(sendTo(key));
    ways.replaceChildren(...[on && book && byApi(on), agent && byAgent(linked), key !== 'antigravity' && ((on || linked) && book ? el('details', { cls: 'hand' }, el('summary', {}, linked ? 'بدون کانکتور (کپی و چسباندن)' : 'اجرا با اشتراک خودم (کپی و چسباندن)'), byHand()) : byHand()),
      !agent && !media && book && el('p', { cls: 'muted small remark' }, `اگر ${MODELS[key].chat} را با کانکتور وصل کنید، این کپی و چسباندن لازم نیست. `, el('a', { href: '#/connections' }, `وصل کردن ${MODELS[key].chat}`))].filter(Boolean));
  };
  // بازخورد ثبت‌شده بالای قدم‌ها می‌آید تا معلوم باشد این بار اصلاح است، نه نوشتن از نو
  const revise = el('div', { 'aria-live': 'polite' });
  function drawRevise() {
    const kept = current?.earlier;
    if (!kept) return revise.replaceChildren();
    return revise.replaceChildren(el('section', { cls: 'panel verdict' }, el('h2', {}, 'این بار مدل جواب قبلی را اصلاح می‌کند'), quoted(kept.feedback),
      el('p', { cls: 'muted small' }, 'بازخورد شما و جواب قبلی داخل تسک است. قدم‌های زیر را انجام دهید تا نسخهٔ اصلاح‌شده برسد.'),
      el('div', { cls: 'row' }, el('button', { cls: 'link small', onclick: dropFeedback(slug, { id: kept.id }, async () => { await refresh(); await drawAnswers(); }) }, 'برداشتن بازخورد و نوشتن از نو'))));
  }
  const flow = el('div', {}, revise, media ? el('p', { cls: 'muted small remark' }, 'این تسک کانکتور تریبون را لازم دارد که در Claude شما وصل است.') : el('div', { cls: 'with' }, el('span', {}, 'با کدام مدل؟'), picker(drawWays)), ways);
  drawWays();
  // جواب آماده بالا می‌آید و قدم‌های ساختن جمع می‌شوند، مگر بازخوردی منتظر نسخهٔ تازه باشد
  const making = el('details', { cls: 'making-of', open: true }, el('summary', {}, el('strong', {}, 'ساختن نسخهٔ تازه')), flow);
  let answered = false, ready = false;
  function arrange() {
    const now = Boolean(book && answered && !current?.earlier && !asked);
    if (now === ready) return;
    ready = now;
    making.classList.toggle('again', ready);
    making.open = !ready;
    if (ready) making.before(answers); else making.after(answers);
  }

  // ---------- خلاصه برای خود کاربر، فقط در بازبینی صفحه ----------
  const summary = el('div');
  const same = (url) => { try { const u = new URL(url); return decodeURI(u.host.replace(/^www\./, '') + u.pathname.replace(/\/$/, '') + u.search).toLowerCase(); } catch { return url; } };
  let briefed = null, renewed = false;
  async function brief(force) {
    const url = target();
    if (!scoped || (!force && briefed === url)) return;
    briefed = url;
    flow.hidden = full.hidden = quick.hidden = false;
    const data = await api('GET', `/api/projects/${slug}/review`);
    if (briefed !== url) return;
    const page = data.pages.find((p) => same(p.url) === same(url));
    const choose = [...data.pages, ...data.losing].filter((p) => same(p.url) !== same(url)).slice(0, 8);
    const others = choose.length > 0 && el('div', { cls: 'pills', style: 'margin-top:.7rem' }, choose.map((p) => el('button', { cls: 'pick', onclick: () => go(slug, 'pack', { playbook: 'page-review', url: p.url }) }, el('bdi', { cls: 'url' }, p.label.replace(/^https?:\/\/[^/]+/, '') || 'صفحهٔ اصلی'), p.under && ` (${SCOPES.under})`)));
    if (!url) return summary.replaceChildren(el('section', { cls: 'panel' }, el('h2', {}, 'کدام صفحه را بازبینی کنیم؟'), el('p', { cls: 'muted' }, choose.length ? 'یکی را انتخاب کنید یا آدرس را در ستون کنار بنویسید.' : 'آدرس صفحه را در ستون کنار بنویسید.'), others));
    const live = state.mcp && project.gsc && !project.sample;
    const check = async (baseline) => {
      const added = await api('POST', `/api/projects/${slug}/review/add`, { text: url });
      if (added.skipped.length) throw new Error('این آدرس از سایت همین پروژه نیست.');
      const { pages } = await api('GET', `/api/projects/${slug}/review`);
      await api('POST', `/api/projects/${slug}/review/fetch`, { url: pages.find((p) => same(p.url) === same(url)).url, baseline: (typeof baseline === 'string' && baseline) || page?.report?.baseline || (data.baselines.start ? 'start' : 'previous') });
      await brief(true);
      await refresh();
    };
    if (!page?.report) {
      flow.hidden = full.hidden = quick.hidden = Boolean(live);
      return summary.replaceChildren(el('section', { cls: 'panel' }, el('h2', {}, under ? 'این محدوده هنوز بررسی نشده است' : 'این صفحه هنوز بررسی نشده است'),
        el('p', { style: 'margin:.3rem 0 .8rem' }, 'بدون بررسی، متن آماده عددی از خود این صفحه ندارد و جواب مدل کلی می‌شود. اول داده‌اش را از سرچ کنسول بگیرید.'),
        live ? el('div', { cls: 'row' }, el('button', { cls: 'btn main', onclick: busy(() => check()) }, under ? 'بررسی این محدوده' : 'بررسی همین صفحه'),
          el('button', { cls: 'link small', onclick: (e) => { flow.hidden = full.hidden = quick.hidden = false; e.currentTarget.remove(); } }, 'ادامه بدون بررسی')) : el('p', { cls: 'muted' }, project.sample ? 'پروژهٔ نمونه به سرچ کنسول وصل نیست.' : 'برای بررسی، سرچ کنسول باید وصل باشد.')));
    }
    if (live && !page.report.fresh && !renewed) {
      // این بررسی با نسخهٔ قبلی ابزار ذخیره شده و فهرست کامل عبارت‌ها را ندارد
      renewed = true;
      summary.replaceChildren(el('section', { cls: 'panel' }, el('p', { cls: 'muted' }, 'در حال گرفتن فهرست کامل عبارت‌ها از سرچ کنسول')));
      try { return await check(); } catch (error) { toast(error.message); }
    }
    const { report } = await api('GET', `/api/projects/${slug}/review/detail?${new URLSearchParams({ url: page.url })}`);
    if (briefed !== url) return;
    const more = detail(report, { name: slug, started: data.work_started });
    const baseline = el('select', { 'aria-label': 'مقایسه با', onchange: busy(async (e) => { await check(e.target.value); }) }, Object.entries(data.baselines).map(([k, v]) => el('option', { value: k, selected: k === report.baseline }, `مقایسه با ${v}`)));
    summary.replaceChildren(el('section', { cls: 'panel' }, el('header', {}, el('div', {}, el('h2', {}, 'خلاصه برای شما ', scopeTag(page)), el('p', { cls: 'muted small' }, `${range(report.span.current)}، در مقایسه با ${range(report.span.previous)}`)),
      live && el('div', { cls: 'row' }, baseline, el('button', { cls: 'link small', onclick: busy(() => check()) }, 'بررسی دوباره'))), figures(report), findings(report, more.open)), ...more.nodes);
  }

  // فهرست بخش‌ها: کلیک روی نام به همان بخش پیش‌نمایش می‌رود، × آن را از بسته برمی‌دارد
  // در بازبینی صفحه، بخش‌های کل سایت پیشنهاد نمی‌شوند
  const usable = () => (scoped ? state.scoped_sections[under ? 'under' : 'exact'].map((key) => [key, state.sections[key]]) : Object.entries(state.sections)).filter(([key]) => project.gsc || !state.gsc_sections.includes(key));
  const toggle = (key, add) => { if (add) on.add(key); else on.delete(key); outline(); later(); };
  const jump = (title) => {
    const target = [...preview.querySelectorAll('details.part')].find((d) => d.dataset.title.startsWith(title));
    if (!target) return toast('این بخش هنوز داده‌ای ندارد و در بسته نمی‌آید.');
    full.open = true;
    target.open = true;
    target.scrollIntoView({ block: 'start', behavior: matchMedia('(prefers-reduced-motion:reduce)').matches ? 'auto' : 'smooth' });
  };
  function outline() {
    const empty = new Set(current?.missing || []);
    chosen.replaceChildren(...usable().filter(([key]) => on.has(key)).map(([key, title]) => el('li', { cls: empty.has(title) ? 'empty' : null },
      el('button', { cls: 'go', onclick: () => jump(title) }, title, empty.has(title) && el('small', {}, 'بدون داده')),
      el('button', { cls: 'x', 'aria-label': `برداشتن ${title}`, title: 'برداشتن از بسته', onclick: () => toggle(key, false) }, '×'))));
    extra.replaceChildren(...usable().filter(([key]) => !on.has(key)).map(([key, title]) => el('button', { cls: 'pick', onclick: () => toggle(key, true) }, `+ ${title}`)));
  }

  const plain = el('button', { cls: 'link small', onclick: (e) => { raw = !raw; full.open = true; e.currentTarget.textContent = raw ? 'نمایش خوانا' : 'متن Markdown'; show(); } }, 'متن Markdown');
  const full = el('details', { cls: 'full' }, el('summary', {}, el('strong', {}, 'متنی که برای مدل فرستاده می‌شود'), el('span', { cls: 'muted small' }, ' برای کنترل محتوا')), guided && el('p', { style: 'margin:.2rem 0 .6rem' }, plain), preview);
  const parts = [chosen, el('details', {}, el('summary', { cls: 'small' }, 'افزودن بخش'), extra)];
  const limits = el('details', {}, el('summary', { cls: 'small' }, 'سقف ردیف‌ها'), el('div', { cls: 'pair', style: 'margin-top:.5rem' }, field('صفحه‌ها', form.pages), field('هم‌خوری', form.cannibal)));
  root.replaceChildren(
    guided ? '' : el('div', { cls: 'bar' },
      el('select', { 'aria-label': 'تسک', onchange: (e) => go(slug, 'pack', { ...params, task: form.task.value, playbook: e.target.value, query: form.query.value, url: target(), cluster: form.cluster.value || params.cluster }) },
        el('option', { value: '' }, 'تسک دلخواه'), state.playbooks.filter((b) => b === book || fitting(state, project).includes(b)).map((b) => el('option', { value: b.id, selected: b === book }, b.title))),
      count, saved, el('div', { cls: 'row end' },
        plain, quick, store)),
    el('div', { cls: 'builder' },
      el('div', { cls: 'set form' },
        book && el('p', { cls: 'muted small' }, book.description),
        !book && field('متن تسک', form.task),
        inputs.includes('cluster') && field(book.required.includes('cluster') ? 'خوشه (لازم)' : 'خوشه', form.cluster),
        inputs.includes('reportage') && [field('رپورتاژ (لازم)', form.reportage), single && field('رسانه (لازم)', form.medium), el('button', { cls: 'link small', onclick: toReport }, reports.length ? 'برگشت به رپورتاژ' : 'ساخت رپورتاژ')],
        inputs.includes('query') && field(book?.required.includes('query') ? 'عبارت (لازم)' : 'عبارت', form.query), fetchKeyword,
        inputs.includes('url') && field(book?.required.includes('url') ? 'آدرس صفحه (لازم)' : 'آدرس صفحهٔ هدف', form.url), scoped && el('div', { cls: 'scope' }, scope, hint),
        field('توضیح تکمیلی', form.notes), status,
        guided ? el('details', {}, el('summary', { cls: 'small' }, 'تنظیم محتوای متن'), parts, limits) : [el('div', {}, el('h3', {}, 'بخش‌های بسته'), parts), limits]),
      el('div', {}, problem, summary, running, making, answers, full)));
  outline();
  await Promise.all([refresh(), drawAnswers()]);
}

const ROWS = 8, LONG = 70;
/** پیش‌نمایش را برای خواندن می‌چیند؛ متن کپی‌شده و فایل ذخیره‌شده همیشه کامل است. */
function readable(preview) {
  for (const head of [...preview.querySelectorAll('h2')]) {
    const part = el('details', { cls: 'part', open: true, 'data-title': head.textContent });
    head.before(part);
    part.append(el('summary', {}, head));
    while (part.nextSibling && part.nextSibling.nodeName !== 'H2') part.append(part.nextSibling);
  }
  for (const grid of preview.querySelectorAll('table')) {
    const rows = [...grid.tBodies[0]?.rows || []], heads = grid.tHead.rows[0].cells;
    // «کلیک قبل | کلیک فعلی» یک ستون می‌شود: ۳۳۸ از ۵۵۸
    for (let i = heads.length - 2; i >= 0; i -= 1) {
      const name = heads[i].textContent.match(/^(.+) قبل$/)?.[1];
      if (!name || heads[i + 1].textContent !== `${name} فعلی`) continue;
      heads[i + 1].textContent = name;
      heads[i].remove();
      for (const row of rows) { row.cells[i + 1].append(el('span', { cls: 'muted small' }, ` از ${row.cells[i].textContent}`)); row.cells[i].remove(); }
    }
    // آدرس تکراری فقط یک بار نوشته می‌شود
    let last = '';
    for (const row of rows) {
      const code = row.cells[0]?.querySelector('code');
      if (!code) continue;
      const path = code.textContent;
      if (path === last) row.cells[0].replaceChildren(); else if (path === '/') code.textContent = 'صفحهٔ اصلی';
      if (path === last) row.classList.add('again');
      last = path;
    }
    for (const cell of rows.flatMap((r) => [...r.cells])) {
      if (cell.textContent.length <= LONG) { cell.classList.add(cell.textContent.length < 20 ? 'tight' : 'mid'); continue; }
      const text = el('div', { cls: 'clamp', title: 'برای دیدن کامل کلیک کنید', onclick: () => text.classList.toggle('clamp') });
      text.append(...cell.childNodes);
      cell.classList.add('wide');
      cell.append(text);
    }
    if (rows.length <= ROWS + 2) continue;
    rows.slice(ROWS).forEach((row) => { row.hidden = true; });
    const more = el('button', { cls: 'link small more', onclick: () => { rows.forEach((row) => { row.hidden = false; }); more.remove(); } }, `نمایش ${num(rows.length - ROWS)} ردیف دیگر`);
    (grid.closest('.table') || grid).after(more);
  }
}
