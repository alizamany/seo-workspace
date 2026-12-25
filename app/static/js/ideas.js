import { ago, busy, el, field, go, num, toast } from './core.js';
import { chooser } from './models.js';

/** کادر توضیح کسب‌وکار. متن در زمینهٔ پروژه می‌ماند و همهٔ بریف‌ها هم از آن استفاده می‌کنند. */
export function describe({ slug, ideas, act, step, open }) {
  const about = el('textarea', { rows: 6, value: ideas.about, placeholder: 'مثلاً: در تهران لوازم کوهنوردی می‌فروشیم، هم حضوری و هم اینترنتی. بیشتر مشتری‌ها تازه‌کارند و دنبال کفش و کوله با قیمت مناسب‌اند. تعمیر کفش کوه هم انجام می‌دهیم.' });
  const products = el('textarea', { rows: 6, value: ideas.products.join('\n'), placeholder: 'کفش کوهنوردی\nکولهٔ کوهنوردی\nتعمیر کفش کوه' });
  const save = async () => {
    if (about.value.trim() !== ideas.about || products.value.trim() !== ideas.products.join('\n')) await act(slug, 'describe', { about: about.value, products: products.value });
    if (!about.value.trim() && !products.value.trim()) throw new Error('اول یک یا دو جمله دربارهٔ کسب‌وکار بنویسید.');
  };
  const body = [
    el('p', { cls: 'muted small' }, 'هر چه دقیق‌تر بنویسید، کلمه‌ها به کارتان نزدیک‌ترند. مدلی که به وب دسترسی دارد، رقبا و پیشنهادهای گوگل را هم می‌بیند.'),
    el('div', { cls: 'pair about' }, field('کسب‌وکار شما چیست و مشتری‌هایتان چه کسانی‌اند؟', about), field('محصول‌ها و خدمت‌ها، هر سطر یکی', products)),
    el('div', { cls: 'row', style: 'margin-top:.2rem' }, el('span', { cls: 'small' }, 'با کدام مدل؟'), chooser('پیشنهاد کلمه', busy(async () => { await save(); go(slug, 'pack', { playbook: 'seed-ideas', step }); })),
      el('button', { cls: 'link small', onclick: busy(async () => { await save(); toast('توضیح کسب‌وکار ذخیره شد.'); }) }, 'فقط ذخیره')),
  ];
  const title = 'پیشنهاد کلمه از توضیح کسب‌وکار';
  return open ? el('section', { cls: 'panel form' }, el('h2', {}, title), body) : el('details', { cls: 'panel foldable' }, el('summary', {}, el('strong', {}, title)), el('div', { cls: 'form', style: 'margin-top:.8rem' }, body));
}

/** کلمه‌هایی که مدل پیشنهاد داده، دسته‌به‌دسته. هیچ‌کدام بدون انتخاب کاربر وارد بانک نمی‌شود. */
export function suggestions({ slug, ideas, act, step, done }) {
  const fresh = ideas.rows.filter((r) => !r.added);
  if (!fresh.length) return '';
  const groups = [...ideas.rows.reduce((m, r) => { const key = r.topic || 'بدون دسته'; return m.set(key, [...(m.get(key) || []), r]); }, new Map())];
  // بار اول همه انتخاب‌اند؛ اگر کاربر یک بار انتخاب کرده، بقیه را عمداً نخواسته است
  const first = fresh.length === ideas.rows.length, chosen = new Set(first ? fresh.map((r) => r.key) : []);
  const add = el('button', { cls: 'btn main', onclick: busy(async () => {
    const r = await act(slug, 'pick', { items: ideas.rows.filter((x) => chosen.has(x.key)) });
    toast(`${num(r.added)} کلمه به بانک اضافه شد.`);
    await done();
  }) });
  const redraw = [];
  const tell = () => { add.textContent = chosen.size ? `افزودن ${num(chosen.size)} کلمه به بانک` : 'کلمه‌ای انتخاب نشده'; add.disabled = !chosen.size; redraw.forEach((draw) => draw()); };
  const block = ([topic, rows]) => {
    const open = rows.filter((r) => !r.added), every = () => open.every((r) => chosen.has(r.key));
    const all = el('button', { type: 'button', cls: 'link small', onclick: () => { const on = !every(); open.forEach((r) => chosen[on ? 'add' : 'delete'](r.key)); tell(); } });
    const words = rows.map((r) => (r.added ? el('span', { cls: 'pick have', title: 'از قبل در بانک کلمات است' }, r.keyword, el('span', {}, 'در بانک'))
      : el('button', { type: 'button', cls: 'pick word', onclick: () => { chosen[chosen.has(r.key) ? 'delete' : 'add'](r.key); tell(); } }, r.keyword, el('span', {}, r.intent))));
    redraw.push(() => { all.textContent = every() ? 'برداشتن همه' : 'انتخاب همه'; rows.forEach((r, i) => { if (!r.added) words[i].setAttribute('aria-pressed', String(chosen.has(r.key))); }); });
    return el('div', { cls: 'topic-block' }, el('div', { cls: 'row' }, el('h3', {}, topic), el('span', { cls: 'muted small' }, `${num(rows.length)} کلمه`), open.length > 0 && all), el('div', { cls: 'pills' }, words));
  };
  const body = [groups.map(block), el('div', { cls: 'row adding' }, add, el('button', { cls: 'link small', onclick: () => go(slug, 'pack', { playbook: 'seed-ideas', step }) }, 'دیدن جواب کامل یا بازخورد به مدل'))];
  tell();
  const title = `${num(fresh.length)} کلمهٔ پیشنهادی${ideas.by ? ` از ${ideas.by}` : ''} در ${num(groups.length)} دسته`, note = `${ago(ideas.at)}. بی‌ربط‌ها را با کلیک بردارید و بقیه را اضافه کنید. مدل حجم جست‌وجو را نمی‌داند؛ آن را در مرحلهٔ بعد می‌گیرید.`;
  return first ? el('section', { cls: 'panel' }, el('header', {}, el('div', {}, el('h2', {}, title), el('p', { cls: 'muted small' }, note))), body)
    : el('details', { cls: 'panel foldable' }, el('summary', {}, el('strong', {}, `${num(fresh.length)} پیشنهاد که هنوز اضافه نکرده‌اید`)), el('div', { style: 'margin-top:.8rem' }, body));
}
