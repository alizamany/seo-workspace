import { api, busy, el, field, go, num, toast } from './core.js';
import { settingsForm } from './projects.js';

const PATHS = {
  optimize: { text: 'سایت فعال است و می‌خواهم صفحه‌های مشکل‌دار را بررسی و اصلاح کنم.', needs: 'با سرچ کنسول، صفحه‌های مشکل‌دار و کارهای انجام‌شده شروع می‌شود.' },
  new: { text: 'سایت تازه است یا هنوز کار سئویی روی آن نشده.', needs: 'با اطلاعات کارفرما و تحقیق کلمه شروع می‌شود. سرچ کنسول لازم نیست.' },
};

const cards = (state, current, pick) => el('div', { cls: 'two paths' }, Object.entries(PATHS).map(([mode, p]) => el('button', { cls: 'book', 'aria-pressed': String(mode === current), onclick: () => pick(mode) },
  el('strong', {}, state.modes[mode]), el('div', {}, p.text), el('em', {}, p.needs))));

/** پرسش‌های یک مسیر. ورودی‌ها با تغییر مسیر پاک نمی‌شوند. */
function questionForm(state) {
  const input = {};
  const make = (q) => { input[q.key] ||= q.type === 'area' || q.type === 'long' ? el('textarea', { rows: q.type === 'long' ? 9 : 3 }) : el('input', { type: q.type }); return input[q.key]; };
  let shown = [];
  return {
    fields: (mode, only) => {
      shown = state.questions.filter((q) => q.modes.includes(mode) && (!only || only.includes(q.key)));
      return shown.map((q) => el('label', {}, el('strong', {}, q.title), q.help && el('span', {}, q.help), make(q)));
    },
    read: () => Object.fromEntries(shown.map((q) => [q.key, input[q.key].value])),
  };
}

const report = (result) => { if (result.skipped_pages?.length) toast(`${num(result.skipped_pages.length)} آدرس پذیرفته نشد: ${result.skipped_pages.join('، ')}`); };

export function newProject({ root, state, reload }) {
  const form = settingsForm(state, {}, { create: true }), questions = questionForm(state), rest = el('div');
  let mode = '';
  const draw = () => {
    root.replaceChildren(el('div', { cls: 'narrow' }, el('h1', {}, 'پروژهٔ تازه'), el('p', { style: 'margin:.3rem 0 1rem' }, 'این پروژه در چه وضعیتی است؟ پرسش‌ها و مرحله‌ها بر همین اساس عوض می‌شوند.'),
      cards(state, mode, (picked) => { mode = picked; form.mode(picked); draw(); }), rest));
    if (!mode) return;
    rest.replaceChildren(el('section', { cls: 'panel' }, el('h2', { style: 'margin-bottom:.7rem' }, 'مشخصات'), form.node),
      el('section', { cls: 'panel form' }, el('div', {}, el('h2', {}, mode === 'new' ? 'از کارفرما چه می‌دانید؟' : 'تا امروز چه شده است؟'),
        el('p', { cls: 'muted small' }, 'هر پرسشی را که جوابش را نمی‌دانید خالی بگذارید و بعداً از «شروع پروژه» کامل کنید.')), questions.fields(mode)),
      el('button', { cls: 'btn main', onclick: busy(async () => {
        const project = await api('POST', '/api/projects', { ...form.read(), mode, answers: questions.read() });
        await reload();
        go(project.slug, 'start');
        report(project);
      }) }, 'ساخت پروژه و دیدن مرحله‌ها'));
  };
  draw();
}

/** تکمیل پرسش‌ها برای پروژهٔ موجود؛ پروژه‌های قدیمی اول مسیرشان را انتخاب می‌کنند. */
export async function intake({ root, project, state, reload }) {
  const { slug } = project;
  const { open } = await api('GET', `/api/projects/${slug}/intake`);
  const questions = questionForm(state);
  if (!project.mode) {
    return root.replaceChildren(el('p', { style: 'margin-bottom:1rem' }, 'این پروژه در چه وضعیتی است؟'),
      cards(state, '', async (mode) => { try { await api('PUT', `/api/projects/${slug}`, { mode }); await reload(); await intake({ root, project: { ...project, mode }, state, reload }); } catch (e) { toast(e.message); } }));
  }
  const fields = questions.fields(project.mode, open);
  root.replaceChildren(el('section', { cls: 'panel form narrow' }, el('div', {}, el('h2', {}, `پرسش‌های مسیر «${state.modes[project.mode]}»`),
    el('p', { cls: 'muted small' }, 'فقط پرسش‌های بی‌جواب اینجا هستند. جواب‌های قبلی را در «زمینه و قوانین» ویرایش کنید.')),
  fields.length ? [fields, el('div', {}, el('button', { cls: 'btn main', onclick: busy(async () => {
    const result = await api('POST', `/api/projects/${slug}/intake`, questions.read());
    if (!result.answered) throw new Error('هنوز به پرسشی جواب نداده‌اید.');
    await reload();
    go(slug, 'start');
    toast(`${num(result.answered)} جواب ذخیره شد.`);
    report(result);
  }) }, 'ذخیرهٔ جواب‌ها'))] : el('p', {}, 'همهٔ پرسش‌ها جواب دارند. ', el('button', { cls: 'link', onclick: () => go(slug, 'docs') }, 'ویرایش جواب‌ها'))));
}
