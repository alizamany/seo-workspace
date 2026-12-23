import { api, busy, copy, el, field, go, num, toast } from './core.js';

const NAMES = { query: 'عبارت', url: 'آدرس صفحه', cluster: 'یک خوشه از کیورد مپ' };

/** پلی‌بوک‌های مسیر پروژه؛ پروژهٔ بدون مسیر همه را می‌بیند. */
const fitting = (state, project) => state.playbooks.filter((b) => !b.mode || !project.mode || b.mode === project.mode);

export function playbooks({ root, project, state, params }) {
  root.replaceChildren(el('p', { style: 'margin-bottom:1rem' }, 'یک سناریو را انتخاب کنید. دستور اجرا با داده‌های ذخیره‌شدهٔ همین پروژه پر می‌شود.'),
    el('div', { cls: 'books' }, fitting(state, project).map((b) => el('button', { cls: 'book', onclick: () => go(project.slug, 'pack', { ...params, playbook: b.id }) },
      el('strong', {}, b.title), b.description, b.required.length > 0 && el('em', {}, `نیاز به ${b.required.map((r) => NAMES[r]).join(' و ')}`)))));
}

export async function pack({ root, project, state, params }) {
  const { slug } = project;
  const book = state.playbooks.find((b) => b.id === params.playbook);
  const inputs = book ? [...book.required, ...book.optional] : ['query', 'url'];
  const { clusters } = inputs.includes('cluster') ? await api('GET', `/api/projects/${slug}/keywords`) : { clusters: [] };
  const on = new Set(book?.sections || state.default_sections);
  const form = {
    cluster: el('select', {}, el('option', { value: '' }, clusters.length ? 'انتخاب خوشه' : 'کیورد مپ خالی است'), clusters.filter((c) => c.bucket !== 'brand').map((c) => el('option', { value: c.id, selected: c.id === params.cluster }, `${c.name} (${c.section})`))),
    query: el('input', { value: params.query || '', placeholder: 'مثلاً خرید کفش کوهنوردی' }), url: el('input', { value: params.url || '', dir: 'ltr' }),
    task: el('textarea', { rows: 5, value: params.task || '', placeholder: 'از مدل چه می‌خواهید؟' }), notes: el('textarea', { rows: 2, placeholder: 'کارهای انجام‌شده، تاریخ تغییرات، محدودیت‌ها' }),
    pages: el('input', { type: 'number', min: 1, max: 200, value: 25 }), cannibal: el('input', { type: 'number', min: 1, max: 200, value: 20 }),
  };
  const preview = el('section', { cls: 'panel preview', 'aria-label': 'پیش‌نمایش' });
  const status = el('div', { cls: 'small' }), count = el('span', { cls: 'muted small' }), chosen = el('ul', { cls: 'outline' }), extra = el('div', { cls: 'pills' });
  let current = null, raw = false, serial = 0;

  const options = () => ({
    playbook: book?.id, view: params.view, sections: [...on], task: form.task.value, notes: form.notes.value, limit_pages: form.pages.value, limit_cannibal: form.cannibal.value,
    cluster: form.cluster.value, query: inputs.includes('query') ? form.query.value : '', url: inputs.includes('url') ? form.url.value : '',
  });
  const show = () => {
    if (!current) return;
    outline();
    if (raw) return preview.replaceChildren(el('pre', { cls: 'raw' }, current.markdown));
    // HTML را render_html.py می‌سازد و همهٔ متن‌ها را escape می‌کند
    preview.innerHTML = current.html;
    readable(preview);
  };
  const actions = [];
  const refresh = async () => {
    const mine = ++serial;
    try {
      const result = await api('POST', `/api/projects/${slug}/pack`, options());
      if (mine !== serial) return;
      current = result;
      count.textContent = `${num(result.chars)} نویسه`;
      status.replaceChildren(
        result.missing.length ? el('p', { cls: 'down' }, `بدون داده: ${result.missing.join('، ')}`) : '',
        result.unknown.length ? el('p', {}, `در زمینهٔ پروژه خالی است: ${result.unknown.join('، ')} `, el('button', { cls: 'link', onclick: () => go(slug, 'docs') }, 'تکمیل زمینه')) : '');
      show();
    } catch (error) {
      if (mine !== serial) return;
      current = null;
      status.replaceChildren();
      count.textContent = '';
      outline();
      preview.replaceChildren(el('p', { cls: 'muted' }, error.message));
    }
    actions.forEach((b) => { b.disabled = !current; });
  };
  let wait;
  const later = () => { clearTimeout(wait); wait = setTimeout(refresh, 300); };
  Object.values(form).forEach((i) => i.addEventListener('input', later));

  const saved = el('div', { cls: 'small' });
  // busy دکمه را دوباره فعال می‌کند، پس خود کار نبودن بسته را بررسی می‌کند
  const need = () => { if (!current) throw new Error('بسته هنوز آماده نیست.'); };
  actions.push(
    el('button', { cls: 'btn main', disabled: true, onclick: busy(async () => { need(); await copy(current.markdown); toast('متن کپی شد. آن را در Claude یا Gemini بگذارید.'); }) }, 'کپی متن'),
    el('button', { cls: 'btn pack', disabled: true, onclick: busy(async () => {
      need();
      const result = await api('POST', `/api/projects/${slug}/export`, options());
      saved.replaceChildren(el('p', {}, 'ذخیره شد. دانلود: ',
        result.files.map((f, i) => [i ? '، ' : '', el('a', { href: `/${f}` }, f.endsWith('.md') ? 'Markdown' : 'HTML راست‌به‌چپ')])));
      toast('بسته ذخیره شد.');
    }) }, 'Build Context Pack'));

  const fetchKeyword = state.mcp && project.gsc && !project.sample && inputs.includes('query') && el('button', { cls: 'btn', onclick: busy(async () => {
    need();
    if (!current.view) throw new Error('اول دادهٔ کلی پروژه را از بخش داده‌ها بگیرید.');
    const { view } = current;
    for (const job of Object.keys(state.keyword_jobs)) await api('POST', `/api/projects/${slug}/fetch`, { job, view, query: form.query.value });
    toast('دادهٔ عبارت گرفته شد.');
    await refresh();
  }) }, 'گرفتن دادهٔ همین عبارت');

  // فهرست بخش‌ها: کلیک روی نام به همان بخش پیش‌نمایش می‌رود، × آن را از بسته برمی‌دارد
  const usable = Object.entries(state.sections).filter(([key]) => project.gsc || !state.gsc_sections.includes(key));
  const toggle = (key, add) => { if (add) on.add(key); else on.delete(key); outline(); later(); };
  const jump = (title) => {
    const target = [...preview.querySelectorAll('details.part')].find((d) => d.dataset.title.startsWith(title));
    if (!target) return toast('این بخش هنوز داده‌ای ندارد و در بسته نمی‌آید.');
    target.open = true;
    target.scrollIntoView({ block: 'start', behavior: matchMedia('(prefers-reduced-motion:reduce)').matches ? 'auto' : 'smooth' });
  };
  function outline() {
    const empty = new Set(current?.missing || []);
    chosen.replaceChildren(...usable.filter(([key]) => on.has(key)).map(([key, title]) => el('li', { cls: empty.has(title) ? 'empty' : null },
      el('button', { cls: 'go', onclick: () => jump(title) }, title, empty.has(title) && el('small', {}, 'بدون داده')),
      el('button', { cls: 'x', 'aria-label': `برداشتن ${title}`, title: 'برداشتن از بسته', onclick: () => toggle(key, false) }, '×'))));
    extra.replaceChildren(...usable.filter(([key]) => !on.has(key)).map(([key, title]) => el('button', { cls: 'pick', onclick: () => toggle(key, true) }, `+ ${title}`)));
  }

  root.replaceChildren(
    el('div', { cls: 'bar' },
      el('select', { 'aria-label': 'تسک', onchange: (e) => go(slug, 'pack', { ...params, task: form.task.value, playbook: e.target.value, query: form.query.value, url: form.url.value, cluster: form.cluster.value || params.cluster }) },
        el('option', { value: '' }, 'تسک دلخواه'), state.playbooks.filter((b) => b === book || fitting(state, project).includes(b)).map((b) => el('option', { value: b.id, selected: b === book }, b.title))),
      count, saved, el('div', { cls: 'row end' },
        el('button', { cls: 'link small', onclick: (e) => { raw = !raw; e.currentTarget.textContent = raw ? 'نمایش خوانا' : 'متن Markdown'; show(); } }, 'متن Markdown'), actions)),
    el('div', { cls: 'builder' },
      el('div', { cls: 'set form' },
        book && el('p', { cls: 'muted small' }, book.description),
        !book && field('متن تسک', form.task),
        inputs.includes('cluster') && field(book.required.includes('cluster') ? 'خوشه (لازم)' : 'خوشه', form.cluster),
        inputs.includes('query') && field(book?.required.includes('query') ? 'عبارت (لازم)' : 'عبارت', form.query), fetchKeyword,
        inputs.includes('url') && field(book?.required.includes('url') ? 'آدرس صفحه (لازم)' : 'آدرس صفحهٔ هدف', form.url),
        field('توضیح تکمیلی', form.notes), status,
        el('div', {}, el('h3', {}, 'بخش‌های بسته'), chosen, el('details', {}, el('summary', { cls: 'small' }, 'افزودن بخش'), extra)),
        el('details', {}, el('summary', { cls: 'small' }, 'سقف ردیف‌ها'), el('div', { cls: 'pair', style: 'margin-top:.5rem' }, field('صفحه‌ها', form.pages), field('هم‌خوری', form.cannibal)))),
      preview));
  outline();
  await refresh();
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
    const rows = [...grid.tBodies[0]?.rows || []];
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
