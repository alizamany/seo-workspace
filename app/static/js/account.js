import { api, approve, busy, copy, el, field, logo, table, toast } from './core.js';

const input = (props) => el('input', { required: true, ...props });
const secret = (label, auto, props = {}) => {
  const box = input({ type: 'password', autocomplete: auto, dir: 'ltr', maxlength: 200, ...props });
  const show = el('button', { type: 'button', cls: 'link small', onclick: () => { box.type = box.type === 'password' ? 'text' : 'password'; show.textContent = box.type === 'password' ? 'نمایش رمز' : 'پنهان کردن رمز'; } }, 'نمایش رمز');
  return { box, node: el('div', {}, field(label, box), show) };
};
const name = (props = {}) => input({ dir: 'ltr', autocomplete: 'username', autocapitalize: 'none', spellcheck: 'false', maxlength: 64, ...props });

/** کارت ورود و دعوت؛ خطا همان‌جا نوشته می‌شود. */
function gate(root, title, intro, fields, action, work) {
  const problem = el('p', { cls: 'down', role: 'alert', hidden: true });
  const send = el('button', { cls: 'btn main', type: 'submit' }, action);
  root.replaceChildren(el('div', { cls: 'gate' }, el('div', { cls: 'brand' }, logo(), 'SEO Workspace'),
    el('form', { cls: 'panel form', onsubmit: async (e) => {
      e.preventDefault();
      send.disabled = true; problem.hidden = true;
      try { await work(); } catch (error) { problem.textContent = error.message; problem.hidden = false; } finally { send.disabled = false; }
    } }, el('h1', {}, title), intro && el('p', { cls: 'muted' }, intro), fields, problem, send)));
  root.querySelector('input')?.focus();
}

export function signIn({ root, done }) {
  const user = name(), pass = secret('رمز', 'current-password');
  gate(root, 'ورود', '', [field('نام کاربری', user), pass.node], 'ورود', async () => { await api('POST', '/api/login', { username: user.value, password: pass.box.value }); await done(); });
}

export async function join({ root, token, done }) {
  let info;
  try { info = await api('POST', '/api/link', { token }); } catch (error) {
    return root.replaceChildren(el('div', { cls: 'gate' }, el('div', { cls: 'brand' }, logo(), 'SEO Workspace'), el('div', { cls: 'panel form' }, el('h1', {}, 'لینک باز نشد'), el('p', {}, error.message), el('a', { href: '#/', cls: 'btn' }, 'رفتن به صفحهٔ ورود'))));
  }
  const fresh = info.kind === 'invite';
  const full = el('input', { autocomplete: 'name', maxlength: 80 }), user = name(fresh ? {} : { value: info.username, readonly: true }), pass = secret('رمز (حداقل ۱۰ نویسه)', 'new-password', { minlength: 10 });
  return gate(root, fresh ? 'ساخت حساب' : 'رمز تازه', fresh ? `با نقش «${info.role}» دعوت شده‌اید.` : '', [fresh && field('نام شما', full), field('نام کاربری (انگلیسی یا ایمیل)', user), pass.node], fresh ? 'ساخت حساب و ورود' : 'ذخیرهٔ رمز و ورود',
    async () => { await api('POST', '/api/link', { token, name: full.value, username: user.value, password: pass.box.value }); await done(); });
}

/** اولین ورود مدیر: رمز ساخته‌شدهٔ سرور جای خود را به حساب خودش می‌دهد. */
export function firstSetup({ root, user, done }) {
  const full = el('input', { autocomplete: 'name', maxlength: 80 }), login = name({ value: user.username }), pass = secret('رمز تازه (حداقل ۱۰ نویسه)', 'new-password', { minlength: 10 });
  gate(root, 'حساب خودتان را بسازید', 'یک بار انجام می‌شود. از این به بعد با همین نام کاربری و رمز وارد می‌شوید و رمز قبلی کار نمی‌کند.', [field('نام شما', full), field('نام کاربری', login), pass.node], 'ذخیره و ورود',
    async () => { await api('POST', '/api/account', { name: full.value, username: login.value, password: pass.box.value }); await done(); });
}

export async function account({ root, state, reload }) {
  const { user } = state;
  if (!user.username) return root.replaceChildren(el('h1', {}, 'حساب من'), el('p', {}, 'در اجرای لوکال ورود لازم نیست.'));
  const full = el('input', { value: user.name, autocomplete: 'name', maxlength: 80 }), login = name({ value: user.username });
  const now = secret('رمز فعلی', 'current-password', { required: false }), fresh = secret('رمز تازه (اگر عوض می‌کنید)', 'new-password', { required: false });
  root.replaceChildren(el('h1', { style: 'margin-bottom:1rem' }, 'حساب من'), el('form', { cls: 'panel form', style: 'max-width:560px', onsubmit: (e) => e.preventDefault() },
    field('نام', full), field('نام کاربری', login), now.node, fresh.node,
    el('p', { cls: 'muted small' }, 'برای عوض کردن نام کاربری یا رمز، رمز فعلی لازم است. با رمز تازه، بقیهٔ دستگاه‌ها خارج می‌شوند.'),
    el('div', {}, el('button', { cls: 'btn main', type: 'submit', onclick: busy(async () => {
      await api('POST', '/api/account', { name: full.value, username: login.value, current: now.box.value, password: fresh.box.value });
      now.box.value = ''; fresh.box.value = '';
      await reload();
      toast('حساب ذخیره شد.');
    }) }, 'ذخیره'))));
  return undefined;
}

const link = (token) => `${location.origin}/#/join?t=${token}`;

export async function users({ root, state }, invited = '') {
  const data = await api('GET', '/api/users');
  const again = () => users({ root, state });
  const act = (action, body) => api('POST', `/api/users/${action}`, body);
  const names = Object.fromEntries(state.projects.map((p) => [p.slug, p.name]));
  const shared = el('div', { 'aria-live': 'polite' });
  const give = (token, text) => {
    const url = link(token), box = el('input', { value: url, readonly: true, dir: 'ltr', 'aria-label': 'لینک', onfocus: (e) => e.target.select() });
    shared.replaceChildren(el('div', { cls: 'notice' }, el('p', { style: 'margin-bottom:.5rem' }, text), el('div', { cls: 'row grow' }, box, el('button', { cls: 'btn main', onclick: busy(async () => { await copy(url); toast('لینک کپی شد.'); }) }, 'کپی لینک'))));
  };
  /** نقش و پروژه‌ها؛ مدیر همیشه همه را می‌بیند. */
  const access = (role = 'editor', projects = ['*']) => {
    const pick = el('select', { onchange: () => draw() }, Object.entries(data.roles).map(([k, v]) => el('option', { value: k, selected: k === role }, v)));
    const all = el('input', { type: 'checkbox', checked: projects.includes('*'), onchange: () => draw() });
    const boxes = state.projects.map((p) => [p.slug, el('input', { type: 'checkbox', checked: projects.includes(p.slug) })]);
    const list = el('div', { cls: 'checks' }, boxes.map(([slug, box]) => el('label', {}, box, names[slug])));
    const some = el('div', {}, el('label', { cls: 'row' }, all, 'همهٔ پروژه‌ها، از جمله پروژه‌های بعدی'), list);
    const draw = () => { some.hidden = pick.value === 'admin'; list.hidden = all.checked; };
    draw();
    return { node: el('div', { cls: 'form' }, field('نقش', pick), some), read: () => ({ role: pick.value, projects: all.checked ? ['*'] : boxes.filter(([, b]) => b.checked).map(([s]) => s) }) };
  };
  const fresh = access(), note = el('input', { placeholder: 'مثلاً نام همکار', maxlength: 80 });
  const where = (u) => (u.projects.includes('*') ? 'همه' : u.projects.map((s) => names[s] || s).join('، '));
  const editor = el('div');
  const edit = (u) => {
    const form = access(u.role, u.projects);
    editor.replaceChildren(el('section', { cls: 'panel form' }, el('h2', {}, `دسترسی ${u.name}`), form.node, el('div', { cls: 'row' },
      el('button', { cls: 'btn main', onclick: busy(async () => { await act('access', { username: u.username, ...form.read() }); toast('دسترسی ذخیره شد.'); await again(); }) }, 'ذخیره'),
      el('button', { cls: 'btn', onclick: () => editor.replaceChildren() }, 'انصراف'))));
    editor.scrollIntoView({ block: 'nearest' });
  };
  const me = state.user.username;
  root.replaceChildren(el('h1', { style: 'margin-bottom:.4rem' }, 'کاربران'),
    el('p', { cls: 'muted', style: 'margin-bottom:1rem' }, 'مدیر همه‌چیز را می‌بیند و اتصال‌ها، پروژه‌ها و کاربران را اداره می‌کند. همکار روی پروژه‌های خودش کار می‌کند. «فقط دیدن» برای کارفرماست: داشبورد، اقدام‌ها، بررسی صفحه‌ها، پیگیری و گزارش.'),
    shared,
    el('section', { cls: 'panel' }, table([{ title: 'نام', cell: (u) => el('div', {}, u.name, el('div', {}, el('bdi', { cls: 'muted small ltr' }, u.username))) }, { title: 'نقش', cell: (u) => data.roles[u.role] }, { title: 'پروژه‌ها', cell: where },
      { title: '', cell: (u) => (u.username === me ? el('a', { href: '#/account' }, 'حساب من') : el('div', { cls: 'row small' }, el('button', { cls: 'link', onclick: () => edit(u) }, 'تغییر دسترسی'),
        el('button', { cls: 'link', onclick: busy(async () => give((await act('reset', { username: u.username })).token, `این لینک را برای ${u.name} بفرستید تا رمز تازه بگذارد. ۲۴ ساعت اعتبار دارد و یک‌بارمصرف است.`)) }, 'لینک رمز تازه'),
        el('button', { cls: 'link', onclick: busy(async () => { if (await approve('حذف حساب', { facts: [['نام', u.name], ['نقش', data.roles[u.role]]], note: 'دسترسی این کاربر همان لحظه قطع می‌شود. پروژه‌ها دست نمی‌خورند.', ok: 'حذف حساب', danger: true })) { await act('remove', { username: u.username }); await again(); } }) }, 'حذف'))) }], data.users)),
    editor,
    el('section', { cls: 'panel form', style: 'max-width:640px' }, el('h2', {}, 'دعوت کاربر تازه'), field('یادداشت برای خودتان', note), fresh.node,
      el('div', {}, el('button', { cls: 'btn main', onclick: busy(async () => { const { token } = await act('invite', { ...fresh.read(), note: note.value }); await users({ root, state }, token); }) }, 'ساخت لینک دعوت')),
      el('p', { cls: 'muted small' }, 'ثبت‌نام فقط با لینک دعوت ممکن است. لینک ۷ روز اعتبار دارد و یک نفر می‌تواند از آن استفاده کند؛ نام کاربری و رمز را خودش می‌گذارد.'),
      data.invites.length > 0 && table([{ title: 'دعوت‌های باز', cell: (i) => i.note || 'بدون یادداشت' }, { title: 'نقش', cell: (i) => data.roles[i.role] }, { title: 'پروژه‌ها', cell: where },
        { title: '', cell: (i) => el('button', { cls: 'link small', onclick: busy(async () => { await act('cancel', { id: i.id }); await again(); }) }, 'لغو') }], data.invites)));
  if (invited) { give(invited, 'لینک دعوت ساخته شد. الان کپی کنید و بفرستید؛ دوباره نمایش داده نمی‌شود.'); scrollTo(0, 0); }
}
