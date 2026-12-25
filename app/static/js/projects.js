import { api, busy, el, field, toast } from './core.js';

export function settingsForm(state, values, { create }) {
  const input = {
    name: el('input', { value: values.name || '' }), slug: el('input', { value: '', dir: 'ltr', placeholder: 'خودکار' }),
    site_url: el('input', { value: values.no_domain ? '' : values.site_url || '', dir: 'ltr', placeholder: 'sc-domain:example.com', list: 'sites' }),
    language: el('select', {}, Object.entries(state.languages).map(([k, v]) => el('option', { value: k, selected: k === (values.language || 'fa') }, v))),
    country: el('input', { value: values.country || '', dir: 'ltr', placeholder: 'irn یا deu,aut,che' }),
    brand_terms: el('input', { value: (values.brand_terms || []).join('، '), placeholder: 'با ویرگول جدا کنید' }),
    min_impressions: el('input', { type: 'number', min: 0, value: values.min_impressions ?? 30 }),
    gsc: el('select', {}, [['yes', 'بله، دسترسی دارم'], ['no', 'نه، فعلاً ندارم']].map(([k, v]) => el('option', { value: k, selected: k === (values.gsc === false ? 'no' : 'yes') }, v))),
  };
  if (!create) {
    input.mode = el('select', {}, el('option', { value: '' }, 'انتخاب نشده'), Object.entries(state.modes).map(([k, v]) => el('option', { value: k, selected: k === values.mode }, v)));
    input.auto_fetch = el('select', {}, [['yes', 'هر روز خودکار گرفته شود'], ['no', 'فقط وقتی خودم می‌خواهم']].map(([k, v]) => el('option', { value: k, selected: k === (values.auto_fetch === false ? 'no' : 'yes') }, v)));
    input.work_started = el('input', { type: 'date', value: values.work_started || '' });
  }
  const sites = el('datalist', { id: 'sites' });
  const siteField = field('', input.site_url);
  // کسی که از صفر شروع می‌کند شاید هنوز دامنه هم نگرفته باشد
  const none = el('input', { type: 'checkbox', checked: Boolean(values.no_domain), onchange: () => access() }), noneField = el('label', { cls: 'row tickbox' }, none, 'هنوز دامنه ندارم');
  const siteList = create && state.mcp && el('div', {}, el('button', { cls: 'link', onclick: busy(async () => {
    const result = await api('GET', '/api/sites');
    sites.replaceChildren(...result.sites.filter((s) => s.permission !== 'siteUnverifiedUser').map((s) => el('option', { value: s.site_url })));
    toast('فهرست سایت‌ها آمد. از کادر Property انتخاب کنید.');
  }) }, 'گرفتن فهرست سایت‌ها از MarketMetrik'));
  const access = () => {
    const has = input.gsc.value === 'yes';
    siteField.firstChild.textContent = has ? 'Property در سرچ کنسول' : 'دامنهٔ سایت';
    noneField.hidden = has || (!create && !values.no_domain);
    siteField.hidden = none.checked && !has;
    input.site_url.placeholder = has ? 'sc-domain:example.com' : 'example.com';
    if (siteList) siteList.hidden = !has;
  };
  // نام پوشه از دامنه پیشنهاد می‌شود تا وقتی کاربر خودش چیزی ننوشته است
  let typed = false;
  const guess = () => { if (create && !typed) input.slug.value = input.site_url.value.toLowerCase().replace(/^(sc-domain:|https?:\/\/)/, '').replace(/^www\./, '').split('/')[0].replace(/\.[^.]*$/, '').replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, ''); };
  input.slug.addEventListener('input', () => { typed = true; });
  input.site_url.addEventListener('input', guess);
  input.gsc.addEventListener('change', access);
  access();
  const node = el('div', { cls: 'form' },
    field('سرچ کنسول این سایت را دارید؟', input.gsc), noneField, siteField, sites, siteList,
    field('نام پروژه', input.name),
    !create && el('div', { cls: 'pair' }, field('مسیر پروژه', input.mode), field('تاریخ شروع کار سئو', input.work_started)), !create && field('دادهٔ سرچ کنسول', input.auto_fetch), field('زبان خروجی محتوا', input.language),
    el('details', { open: !create }, el('summary', {}, 'تنظیمات بیشتر'), el('div', { cls: 'form', style: 'margin-top:.7rem' }, create && field('نام پوشه روی سرور، انگلیسی (اختیاری)', input.slug), field('نام‌های برند برای حذف از فرصت‌ها', input.brand_terms),
      el('div', { cls: 'pair' }, field('فقط این کشورها (اختیاری)', input.country), field('حداقل نمایش', input.min_impressions)))));
  return { node, mode: (mode) => { input.gsc.value = mode === 'new' ? 'no' : 'yes'; access(); }, fill: (site) => { Object.assign(input.site_url, { value: site.site_url }); input.country.value = site.country; input.name.value ||= site.host; guess(); }, read: () => { const said = Object.fromEntries(Object.entries(input).map(([k, i]) => [k, i.value])); return none.checked && said.gsc !== 'yes' ? { ...said, site_url: '', no_domain: true } : { ...said, no_domain: false }; } };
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
    state.user.role === 'admin' && el('section', { cls: 'panel' }, el('h2', { style: 'margin-bottom:.7rem' }, 'تنظیمات'), form.node,
      el('button', { cls: 'btn main', style: 'margin-top:1rem', onclick: busy(async () => { await api('PUT', `/api/projects/${slug}`, form.read()); await reload(); toast('تنظیمات ذخیره شد.'); }) }, 'ذخیرهٔ تنظیمات')) || '');
}
