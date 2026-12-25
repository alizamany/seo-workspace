import { api, busy, el, field, go, num, toast } from './core.js';
import { advance } from './flow.js';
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
  const make = (q) => { input[q.key] ||= q.type === 'area' || q.type === 'long' ? el('textarea', { rows: q.key === 'about' ? 6 : q.type === 'long' ? 9 : 3 }) : el('input', { type: q.type }); return input[q.key]; };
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

const BUSINESS = ['about', 'business_model', 'market', 'products', 'goal', 'audience', 'advantages'];

/** ساخت پروژه، یک گام در هر صفحه. چیزی تا گام آخر ذخیره نمی‌شود. */
export function newProject({ root, state, reload }) {
  const form = settingsForm(state, {}, { create: true });
  const about = questionForm(state), status = questionForm(state), ideas = el('div');
  let mode = '', step = 0;
  const pickKeys = (business) => state.questions.map((q) => q.key).filter((k) => BUSINESS.includes(k) === business);
  if (state.signal) {
    api('GET', '/api/tracker').then(({ sites }) => {
      if (sites.length) ideas.replaceChildren(el('p', { cls: 'small muted' }, 'از سایت‌های شما در سئو سیگنال:'), el('div', { cls: 'pills', style: 'margin:.4rem 0 1.2rem' }, sites.map((s) => el('button', { cls: 'pick', onclick: () => form.fill(s) }, el('bdi', {}, s.host), el('span', {}, `${num(s.keywords)} کلمه`)))));
    }).catch(() => {});
  }
  const steps = [
    { title: 'این پروژه در چه وضعیتی است؟', help: 'پرسش‌ها و مرحله‌های بعدی با این جواب عوض می‌شوند.', body: () => cards(state, mode, (picked) => { mode = picked; form.mode(picked); step = 1; draw(); }) },
    { title: 'کدام سایت؟', body: () => [ideas, form.node], next: () => api('POST', '/api/projects/check', { ...form.read(), mode }) },
    { title: 'از کسب‌وکار بگویید', help: 'هرچه را نمی‌دانید خالی بگذارید؛ بعداً در مرحلهٔ «پرسش‌ها» کامل می‌شود.', body: () => el('div', { cls: 'form' }, about.fields(mode, pickKeys(true))) },
    { get title() { return mode === 'new' ? 'کارفرما چه داده است؟' : 'تا امروز چه شده است؟'; }, help: 'این جواب‌ها در بریف‌ها و گزارش‌ها استفاده می‌شوند.', body: () => el('div', { cls: 'form' }, status.fields(mode, pickKeys(false))),
      next: async () => {
        const project = await api('POST', '/api/projects', { ...form.read(), mode, answers: { ...about.read(), ...status.read() } });
        await reload();
        await advance(project.slug, 'context');
        report(project);
        return true;
      } },
  ];
  const draw = () => {
    const now = steps[step], last = step === steps.length - 1;
    root.replaceChildren(el('div', { cls: 'wizard' },
      el('div', { cls: 'dots', role: 'img', 'aria-label': `گام ${num(step + 1)} از ${num(steps.length)}` }, steps.map((_, n) => el('i', { cls: n <= step ? 'on' : null }))),
      el('h1', { tabindex: -1 }, now.title), now.help && el('p', { cls: 'muted' }, now.help),
      el('div', { cls: step ? 'panel' : 'plain' }, now.body()),
      step > 0 && el('div', { cls: 'row spread' }, el('button', { cls: 'btn', onclick: () => { step -= 1; draw(); } }, 'قبلی'),
        el('button', { cls: 'btn main', onclick: busy(async () => { if (await now.next?.() === true) return; step += 1; draw(); }) }, last ? 'ساخت پروژه' : 'بعدی'))));
    scrollTo(0, 0);
    if (step) root.querySelector('h1').focus();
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
    const { steps } = await api('GET', `/api/projects/${slug}/workflow`);
    if (steps[0].done) await advance(slug, 'context'); else await intake({ root, project, state, reload });
    toast(`${num(result.answered)} جواب ذخیره شد.${steps[0].done ? '' : ' پرسش‌های باقی‌مانده همین‌جا هستند.'}`);
    report(result);
  }) }, 'ذخیرهٔ جواب‌ها'))] : el('p', {}, 'همهٔ پرسش‌ها جواب دارند. ', el('button', { cls: 'link', onclick: () => go(slug, 'docs') }, 'ویرایش جواب‌ها'))));
}
