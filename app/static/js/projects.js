import { api, busy, el, field, go, toast } from './core.js';

function settingsForm(state, values, { create }) {
  const input = {
    name: el('input', { value: values.name || '' }), slug: el('input', { value: '', dir: 'ltr', placeholder: 'my-client' }),
    site_url: el('input', { value: values.site_url || '', dir: 'ltr', placeholder: 'sc-domain:example.com', list: 'sites' }),
    language: el('select', {}, Object.entries(state.languages).map(([k, v]) => el('option', { value: k, selected: k === (values.language || 'fa') }, v))),
    country: el('input', { value: values.country || '', dir: 'ltr', placeholder: 'irn یا deu,aut,che' }),
    brand_terms: el('input', { value: (values.brand_terms || []).join('، '), placeholder: 'با ویرگول جدا کنید' }),
    min_impressions: el('input', { type: 'number', min: 0, value: values.min_impressions ?? 30 }),
  };
  const sites = el('datalist', { id: 'sites' });
  const node = el('div', { cls: 'form' },
    el('div', { cls: 'pair' }, field('نام پروژه', input.name), create && field('نام پوشه (انگلیسی)', input.slug)),
    field('Property در سرچ کنسول', input.site_url), sites,
    create && state.mcp && el('div', {}, el('button', { cls: 'link', onclick: busy(async () => {
      const result = await api('GET', '/api/sites');
      sites.replaceChildren(...result.sites.filter((s) => s.permission !== 'siteUnverifiedUser').map((s) => el('option', { value: s.site_url })));
      toast('فهرست سایت‌ها آمد. از کادر Property انتخاب کنید.');
    }) }, 'گرفتن فهرست سایت‌ها از MarketMetrik')),
    el('div', { cls: 'pair' }, field('زبان خروجی محتوا', input.language), field('فقط این کشورها (اختیاری)', input.country)),
    el('div', { cls: 'pair' }, field('نام‌های برند برای حذف از فرصت‌ها', input.brand_terms), field('حداقل نمایش', input.min_impressions)));
  return { node, read: () => Object.fromEntries(Object.entries(input).map(([k, i]) => [k, i.value])) };
}

export function newProject({ root, state, reload }) {
  const form = settingsForm(state, {}, { create: true });
  root.replaceChildren(el('h1', { style: 'margin-bottom:1rem' }, 'پروژهٔ تازه'), el('section', { cls: 'panel', style: 'max-width:760px' }, form.node,
    el('button', { cls: 'btn main', style: 'margin-top:1rem', onclick: busy(async () => {
      const project = await api('POST', '/api/projects', form.read());
      await reload();
      go(project.slug, 'start');
    }) }, 'ساخت پروژه')));
}

export async function docs({ root, project, state, reload }) {
  const { slug } = project;
  const files = await api('GET', `/api/projects/${slug}/docs`);
  const editor = (name, title, help) => {
    const area = el('textarea', { rows: 20, value: files[name], 'aria-label': title });
    return el('section', { cls: 'panel form' }, el('div', {}, el('h2', {}, title), el('p', { cls: 'muted small' }, help)), area,
      el('div', {}, el('button', { cls: 'btn main', onclick: busy(async () => { await api('PUT', `/api/projects/${slug}/docs/${name}`, { text: area.value }); toast(`${title} ذخیره شد.`); }) }, 'ذخیره')));
  };
  const form = settingsForm(state, project, { create: false });
  root.replaceChildren(
    el('div', { cls: 'two' }, editor('context.md', 'زمینهٔ پروژه', 'خط‌هایی که [خالی] دارند در بسته نمی‌آیند و به مدل گفته می‌شود دربارهٔ آن‌ها حدس نزند.'),
      editor('rules.md', 'قوانین پروژه', 'خط قرمزها و قواعد نگارش همین سایت؛ در هر بسته می‌آید.')),
    el('section', { cls: 'panel' }, el('h2', { style: 'margin-bottom:.7rem' }, 'تنظیمات'), form.node,
      el('button', { cls: 'btn main', style: 'margin-top:1rem', onclick: busy(async () => { await api('PUT', `/api/projects/${slug}`, form.read()); await reload(); toast('تنظیمات ذخیره شد.'); }) }, 'ذخیرهٔ تنظیمات')));
}
