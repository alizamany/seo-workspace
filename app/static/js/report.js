import { api, busy, el, field, go, num, range, toast } from './core.js';

const HELP = { summary: 'هر سطر یک پاراگراف', work: 'هر سطر یک کار؛ از «اقدام‌ها» و انتشار محتوا پر شده است', next: 'هر سطر یک قدم؛ از «اقدام‌ها» و تقویم پر شده است' };

/** گزارش آمادهٔ فرستادن. چیزی که اینجا دیده می‌شود همان فایلی است که چاپ یا دانلود می‌شود. */
export async function report({ root, project, state, params }) {
  const { slug } = project, edit = state.user.role !== 'viewer';
  const query = new URLSearchParams(Object.entries({ view: params.view, lang: params.lang }).filter(([, v]) => v));
  const data = await api('GET', `/api/projects/${slug}/report?${query}`);
  if (data.empty) {
    return root.replaceChildren(el('section', { cls: 'panel' }, el('h2', {}, 'هنوز داده‌ای برای گزارش نیست'), el('p', { style: 'margin:.4rem 0 1rem' }, 'گزارش از مقایسهٔ دو دوره در سرچ کنسول ساخته می‌شود.'),
      edit && el('button', { cls: 'btn main', onclick: () => go(slug, project.gsc ? 'data' : 'launch') }, project.gsc ? 'گرفتن داده' : 'وصل کردن سرچ کنسول')));
  }
  const show = (more) => go(slug, 'report', { view: data.view.id, lang: data.lang, ...more });
  // srcdoc با همان مبدأ باز می‌شود تا قدش اندازه گرفته و چاپ شود؛ اسکریپتی در آن اجرا نمی‌شود
  const frame = el('iframe', { cls: 'sheet-page', title: 'پیش‌نمایش گزارش', sandbox: 'allow-same-origin allow-modals', srcdoc: data.html });
  const fit = () => { const page = frame.contentDocument?.documentElement; if (page) frame.style.height = `${page.querySelector('main').offsetHeight + 4}px`; };
  frame.addEventListener('load', () => { fit(); frame.contentDocument.fonts?.ready.then(fit); new ResizeObserver(fit).observe(frame.contentDocument.body); });

  const boxes = Object.fromEntries(Object.keys(HELP).map((key) => [key, el('textarea', { rows: Math.min(9, Math.max(3, data.texts[key].split('\n').length + 1)), dir: 'auto', value: data.texts[key] })]));
  const by = el('input', { value: data.by, maxlength: 120, placeholder: 'نام شما یا آژانس' });
  const hidden = new Set(data.hide);
  const parts = el('div', { cls: 'checks' }, Object.entries(data.parts).map(([key, title]) => el('label', { cls: 'check' }, el('input', { type: 'checkbox', checked: !hidden.has(key), onchange: (e) => hidden[e.target.checked ? 'delete' : 'add'](key) }), title)));
  const save = busy(async () => {
    await api('POST', `/api/projects/${slug}/report`, { view: data.view.id, lang: data.lang, by: by.value, hide: [...hidden], ...Object.fromEntries(Object.entries(boxes).map(([key, box]) => [key, box.value])) });
    toast('ذخیره شد.');
    await report({ root, project, state, params });
  });
  const reset = (key) => data.texts[key] !== data.ready[key] && el('button', { type: 'button', cls: 'link small', onclick: () => { boxes[key].value = data.ready[key]; toast('متن خودکار برگشت؛ برای ماندنش ذخیره کنید.'); } }, 'برگشت به متن خودکار');
  const editor = edit && el('section', { cls: 'panel report-edit' }, el('h2', {}, 'ویرایش گزارش'), field('تهیه‌کننده', by),
    Object.keys(HELP).map((key) => el('div', {}, field(data.parts[key], boxes[key]), el('p', { cls: 'muted small row spread' }, HELP[key], reset(key)))),
    el('fieldset', {}, el('legend', {}, 'بخش‌های گزارش'), parts), el('div', { cls: 'row' }, el('button', { cls: 'btn main', onclick: save }, 'ذخیره و دیدن'),
      el('button', { cls: 'link small', onclick: () => go(slug, 'pack', { playbook: 'monthly-report', view: data.view.id }) }, 'نوشتن تحلیل با مدل')));
  const pair = ([a, b]) => `از ${num(a)} به ${num(b)}`;
  const doubt = edit && data.doubt && !hidden.has('ranks') && el('div', { cls: 'notice' }, el('p', {}, el('strong', {}, 'پیش از فرستادن: '), `کلمه‌های صفحهٔ اول ${pair(data.doubt.first)} رسیده، ولی کلیکشان همراهش ${data.doubt.way === 'up' ? 'بیشتر' : 'کمتر'} نشده است (${pair(data.doubt.clicks)}). شاید فقط شمارش گوگل عوض شده باشد، نه رتبه. `,
    el('button', { cls: 'link', onclick: () => go(slug, 'ranks') }, 'بررسی در رتبه‌ها')), el('p', { cls: 'small' }, `تا علتش روشن نشده، «${data.parts.ranks}» را از بخش‌های گزارش بردارید و جمله‌اش را از خلاصه پاک کنید. این یادداشت در گزارش چاپ نمی‌شود.`));
  const unsold = edit && data.unsold && !hidden.has('sales') && el('div', { cls: 'notice' }, `فروش و لید این دو دوره گرفته نشده و «${data.parts.sales}» در گزارش نیست. `, el('button', { cls: 'link', onclick: busy(async () => { await api('POST', `/api/projects/${slug}/sales/refresh`, { span: true, view: data.view.id }); await report({ root, project, state, params }); }) }, 'گرفتن همین دو دوره'));
  root.replaceChildren(doubt || '', unsold || '', el('div', { cls: 'row spread', style: 'margin-bottom:1rem' },
    el('div', { cls: 'row inline' }, el('select', { 'aria-label': 'بازهٔ گزارش', onchange: (e) => show({ view: e.target.value }) }, data.views.map((v) => el('option', { value: v.id, selected: v.id === data.view.id }, `${range(v.current)} در برابر ${range(v.previous)}`))),
      el('div', { cls: 'seg', role: 'group', 'aria-label': 'زبان گزارش' }, Object.entries(data.languages).map(([key, title]) => el('button', { type: 'button', 'aria-pressed': String(key === data.lang), onclick: () => show({ lang: key }) }, title)))),
    el('div', { cls: 'row' }, el('a', { cls: 'btn', href: `/api/projects/${slug}/report.html?${new URLSearchParams({ view: data.view.id, lang: data.lang })}` }, 'دانلود فایل HTML'),
      el('button', { cls: 'btn main', onclick: () => { frame.contentWindow.focus(); frame.contentWindow.print(); } }, 'چاپ یا ذخیرهٔ PDF'))),
  el('div', { cls: edit ? 'report' : '' }, editor, frame));
  return undefined;
}
