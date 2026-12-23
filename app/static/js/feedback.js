import { api, busy, el, toast } from './core.js';

/** نکته‌هایی که در بازخورد روی متن صفحه و بریف بیشتر تکرار می‌شوند؛ با کلیک به کادر اضافه می‌شوند. */
const QUICK = ['کوتاه‌تر شود', 'لحن ساده‌تر و کمتر تبلیغاتی شود', 'مقدمه زودتر به جواب برسد', 'ادعای بدون منبع حذف شود', 'تکرار عبارت کلیدی کمتر شود', 'سؤال‌های متداول واقعی‌تر شود'];

/**
 * کادر بازخورد روی یک جواب. target شناسهٔ جواب یا خوشه است و before کاری که پیش از ذخیره لازم است.
 * send نوشته‌های دکمه و کاری است که بعد از ذخیره انجام می‌شود.
 */
export function feedbackBox({ slug, target, text = '', writing, before, send, note }) {
  const input = el('textarea', { rows: 3, value: text, 'aria-label': 'بازخورد شما', placeholder: 'مثلاً: بخش قیمت حذف شود، دربارهٔ شرایط ارسال یک بند اضافه شود' });
  const rule = el('input', { type: 'checkbox' });
  const add = (line) => { input.value = [input.value.trim(), line].filter(Boolean).join('\n'); input.focus(); };
  const node = el('div', { cls: 'feedback form', oninput: (e) => e.stopPropagation() }, el('label', {}, el('span', {}, 'چه چیزی عوض شود؟'), input),
    writing && el('div', { cls: 'pills' }, QUICK.map((line) => el('button', { type: 'button', cls: 'pick', onclick: () => add(line) }, `+ ${line}`))),
    el('label', { cls: 'check' }, rule, el('span', {}, 'برای کارهای بعدی این پروژه هم رعایت شود', el('small', { cls: 'muted' }, ' (به «قوانین» پروژه اضافه می‌شود)'))),
    note && el('p', { cls: 'muted small' }, note),
    el('div', { cls: 'row' }, send.map(([title, work], i) => el('button', { cls: `btn${i ? '' : ' main'}`, onclick: busy(async () => {
      if (!input.value.trim()) throw new Error('اول بنویسید چه چیزی عوض شود.');
      await before?.();
      await api('POST', `/api/projects/${slug}/answers/feedback`, { ...target, text: input.value, keep: rule.checked });
      await work();
    }) }, title))));
  node.focusInput = () => input.focus();
  return node;
}

/** برداشتن بازخوردی که هنوز نسخهٔ تازه‌ای برایش نرسیده است. */
export const dropFeedback = (slug, target, after) => busy(async () => {
  await api('POST', `/api/projects/${slug}/answers/feedback`, { ...target, text: '' });
  toast('بازخورد برداشته شد.');
  await after();
});
export const quoted = (text) => el('blockquote', { cls: 'said' }, text);
