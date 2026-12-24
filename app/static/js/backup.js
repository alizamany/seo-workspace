import { api, approve, el, field, filePicker, num, toast } from './core.js';

const MAX = 14 * 1024 * 1024;
const read = (file) => new Promise((done, fail) => {
  const reader = new FileReader();
  reader.onload = () => done(String(reader.result).split(',')[1] || '');
  reader.onerror = () => fail(new Error('فایل خوانده نشد.'));
  reader.readAsDataURL(file);
});

/** نسخهٔ پشتیبان: دانلود همهٔ پروژه‌ها یا یکی، و برگرداندن بدون بازنویسی. */
export function backup({ root, state, reload }) {
  const mine = state.projects.filter((p) => !p.sample), result = el('div', { 'aria-live': 'polite' });
  const which = el('select', {}, el('option', { value: '' }, `همهٔ پروژه‌ها (${num(mine.length)})`), mine.map((p) => el('option', { value: p.slug }, p.name)));
  const names = (list) => list.map((n) => `«${n}»`).join('، ');

  const restore = async (file) => {
    if (file.size > MAX) throw new Error('این فایل بزرگ‌تر از ۱۴ مگابایت است. از هر پروژه جدا پشتیبان بگیرید و یکی‌یکی برگردانید.');
    if (!await approve('برگرداندن پروژه‌ها', { facts: [['فایل', file.name], ['حجم', `${num(Math.max(1, Math.round(file.size / 1024)))} کیلوبایت`]], note: 'فقط پروژه‌هایی اضافه می‌شوند که الان در ابزار نیستند. پروژه‌های موجود عوض نمی‌شوند.', ok: 'برگرداندن' })) return;
    const r = await api('POST', '/api/backup/restore', { data: await read(file) });
    result.replaceChildren(el('div', { cls: `notice${r.added.length ? '' : ' bad'}` }, el('strong', {}, r.added.length ? `${num(r.added.length)} پروژه برگشت` : 'پروژهٔ تازه‌ای برنگشت'), r.added.length > 0 && el('p', {}, names(r.added)),
      r.kept.length > 0 && el('p', { cls: 'small' }, `این‌ها از قبل در ابزار بودند و عوض نشدند: ${names(r.kept)}`), r.broken.length > 0 && el('p', { cls: 'small down' }, `فایل این پروژه‌ها کامل نبود: ${names(r.broken)}`)));
    if (r.added.length) { toast('پروژه‌ها برگشتند.'); await reload(); }
  };

  root.replaceChildren(el('div', { cls: 'head' }, el('div', {}, el('h1', {}, 'نسخهٔ پشتیبان'), el('p', { cls: 'muted' }, 'پروژه‌ها فقط روی دیسک همین سرور هستند. هر چند هفته یک نسخه بگیرید و جای دیگری نگه دارید.'))),
    el('section', { cls: 'panel form' }, el('h2', {}, 'گرفتن نسخهٔ پشتیبان'), field('کدام پروژه؟', which),
      el('p', { cls: 'muted small' }, 'زمینه و قوانین، دادهٔ سرچ کنسول، کلمات، ساختار، متن‌ها و تصویرها در فایل ZIP هستند. رمزها، کلیدهای API، کاربران و اتصال وردپرس نیستند.'),
      el('div', {}, el('button', { cls: 'btn main', disabled: !mine.length, onclick: () => { location.href = `/api/backup.zip${which.value ? `?project=${which.value}` : ''}`; } }, 'دانلود ZIP'))),
    el('section', { cls: 'panel form' }, el('h2', {}, 'برگرداندن'), el('p', { cls: 'muted small' }, 'همان فایل ZIP را بدهید. پروژه‌ای که حذف شده یا روی سرور دیگری بوده برمی‌گردد و پروژه‌های موجود بازنویسی نمی‌شوند.'),
      filePicker('انتخاب فایل ZIP', { accept: '.zip' }, ([file]) => restore(file)), result));
}
