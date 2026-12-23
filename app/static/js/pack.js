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
    task: el('textarea', { rows: 5, placeholder: 'از مدل چه می‌خواهید؟' }), notes: el('textarea', { rows: 2, placeholder: 'کارهای انجام‌شده، تاریخ تغییرات، محدودیت‌ها' }),
    pages: el('input', { type: 'number', min: 1, max: 200, value: 25 }), cannibal: el('input', { type: 'number', min: 1, max: 200, value: 20 }),
  };
  const preview = el('section', { cls: 'panel preview', 'aria-label': 'پیش‌نمایش' });
  const status = el('div', { cls: 'small' });
  let current = null, raw = false, serial = 0;

  const options = () => ({
    playbook: book?.id, view: params.view, sections: [...on], task: form.task.value, notes: form.notes.value, limit_pages: form.pages.value, limit_cannibal: form.cannibal.value,
    cluster: form.cluster.value, query: inputs.includes('query') ? form.query.value : '', url: inputs.includes('url') ? form.url.value : '',
  });
  const show = () => {
    if (!current) return;
    if (raw) return preview.replaceChildren(el('pre', { cls: 'raw' }, current.markdown));
    // HTML را render_html.py می‌سازد و همهٔ متن‌ها را escape می‌کند
    preview.innerHTML = current.html;
  };
  const actions = [];
  const refresh = async () => {
    const mine = ++serial;
    try {
      const result = await api('POST', `/api/projects/${slug}/pack`, options());
      if (mine !== serial) return;
      current = result;
      status.replaceChildren(el('p', { cls: 'muted' }, `${num(result.chars)} نویسه`),
        result.missing.length ? el('p', { cls: 'down' }, `بدون داده: ${result.missing.join('، ')}`) : '',
        result.unknown.length ? el('p', {}, `در زمینهٔ پروژه خالی است: ${result.unknown.join('، ')} `, el('button', { cls: 'link', onclick: () => go(slug, 'docs') }, 'تکمیل زمینه')) : '');
      show();
    } catch (error) {
      if (mine !== serial) return;
      current = null;
      status.replaceChildren();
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
      saved.replaceChildren(el('p', { style: 'margin-top:.6rem' }, 'در پوشهٔ exports ذخیره شد. دانلود: ',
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

  root.replaceChildren(el('div', { cls: 'builder' },
    el('section', { cls: 'panel set form' },
      field('تسک', el('select', { onchange: (e) => go(slug, 'pack', { ...params, playbook: e.target.value, query: form.query.value, url: form.url.value, cluster: form.cluster.value || params.cluster }) },
        el('option', { value: '' }, 'تسک دلخواه'), state.playbooks.filter((b) => b === book || fitting(state, project).includes(b)).map((b) => el('option', { value: b.id, selected: b === book }, b.title)))),
      !book && field('متن تسک', form.task),
      inputs.includes('cluster') && field(book.required.includes('cluster') ? 'خوشه (لازم)' : 'خوشه', form.cluster),
      inputs.includes('query') && field(book?.required.includes('query') ? 'عبارت (لازم)' : 'عبارت', form.query), fetchKeyword,
      inputs.includes('url') && field('آدرس صفحهٔ هدف', form.url),
      field('توضیح تکمیلی', form.notes),
      el('div', { cls: 'pair' }, field('سقف ردیف صفحه‌ها', form.pages), field('سقف هم‌خوری', form.cannibal)),
      el('div', {}, el('h3', {}, 'بخش‌های بسته'), el('div', { cls: 'checks' }, Object.entries(state.sections).filter(([key]) => project.gsc || !state.gsc_sections.includes(key)).map(([key, title]) => el('label', {},
        el('input', { type: 'checkbox', checked: on.has(key), onchange: (e) => { if (e.target.checked) on.add(key); else on.delete(key); later(); } }), title)))),
      el('div', {}, status, el('div', { cls: 'row' }, actions), saved)),
    el('div', {}, el('div', { cls: 'row', style: 'justify-content:flex-end;margin-bottom:.5rem' },
      el('button', { cls: 'link', onclick: (e) => { raw = !raw; e.currentTarget.textContent = raw ? 'نمایش خوانا' : 'نمایش متن Markdown'; show(); } }, 'نمایش متن Markdown')), preview)));
  await refresh();
}
