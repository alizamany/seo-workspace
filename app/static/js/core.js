// ابزارهای مشترک: درخواست به سرور، ساخت DOM، قالب اعداد
// نسخهٔ سرور عوض شده؛ صفحه در جابه‌جایی بعدی تازه می‌شود
export const app = { version: '', stale: false };

export async function api(method, path, body) {
  let response;
  try {
    response = await fetch(path, method === 'GET' ? {} : {
      method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}),
    });
  } catch {
    throw new Error('سرور پاسخ نمی‌دهد. اتصال اینترنت و روشن بودن برنامه را بررسی کنید.');
  }
  const version = response.headers.get('X-App-Version') || '';
  app.stale ||= Boolean(app.version && version && version !== app.version);
  app.version ||= version;
  const data = await response.json();
  if (!response.ok) {
    const error = Object.assign(new Error(data.error || 'خطای ناشناخته'), { status: response.status });
    if (response.status === 401) dispatchEvent(new Event('signedout'));
    throw error;
  }
  // راهنمای مرحله بعد از هر تغییر پروژه به‌روز می‌شود؛ پیش‌نمایش بسته تغییری نیست
  if (method !== 'GET' && !/\/(pack|workflow)$/.test(path)) dispatchEvent(new Event('changed'));
  return data;
}

/** ساخت عنصر. متن همیشه به شکل textNode وارد می‌شود، پس دادهٔ سرچ کنسول HTML اجرا نمی‌کند. */
export function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (value === null || value === undefined || value === false) continue;
    if (key.startsWith('on')) node.addEventListener(key.slice(2), value);
    else if (['value', 'checked', 'disabled', 'hidden'].includes(key)) node[key] = value;
    else node.setAttribute(key === 'cls' ? 'class' : key, value === true ? '' : value);
  }
  node.append(...children.flat(3).filter((c) => c !== null && c !== undefined && c !== false));
  return node;
}

export const SVG = (tag, props = {}, ...children) => {
  const node = document.createElementNS('http://www.w3.org/2000/svg', tag);
  for (const [key, value] of Object.entries(props)) {
    if (key.startsWith('on')) node.addEventListener(key.slice(2), value);
    else node.setAttribute(key, value);
  }
  node.append(...children);
  return node;
};

const fa = (digits) => new Intl.NumberFormat('fa-IR', { maximumFractionDigits: digits });
export const num = (v, digits = 1) => (v === null || v === undefined ? '–' : fa(digits).format(v));
export const signed = (v, suffix = '') => (v === null || v === undefined ? '–' : `${v > 0 ? '+' : v < 0 ? '−' : ''}${num(Math.abs(v))}${suffix}`);
const COINS = { TOMAN: 'تومان', IRR: 'ریال', EUR: 'یورو', USD: 'دلار', CHF: 'فرانک', GBP: 'پوند' };
/** مبلغ بزرگ گرد و با واژه می‌آید: ۱۲٫۵ میلیون تومان. */
export const money = (v, unit) => { const size = Math.abs(v), [by, word] = size >= 1e9 ? [1e9, ' میلیارد'] : size >= 1e6 ? [1e6, ' میلیون'] : [1, '']; return `${num(v / by, word ? 1 : 0)}${word}${unit ? ` ${COINS[unit] || unit}` : ''}`; };
/** نشان برنامه یا کانکتور؛ نامش کنارش نوشته می‌شود، پس برای صفحه‌خوان تزئینی است. */
export const logo = (name = 'app', size = 28) => el('img', { cls: 'logo', src: `/icons/${name}.svg`, width: size, height: size, alt: '' });
/** حرف اول نام در یک کاشی کوچک؛ پروژه‌ها و کاربران با همین از هم جدا می‌شوند. */
export const badge = (name, cls = '') => el('i', { cls: `badge ${cls}`, 'aria-hidden': 'true' }, name.trim().slice(0, 1).toUpperCase());
/** دامنهٔ پروژه بدون پیشوند سرچ کنسول. */
export const host = (project) => (project.no_domain ? 'بدون دامنه' : project.site_url.replace(/^(sc-domain:|https?:\/\/)/, '').replace(/\/$/, ''));
/** رقم‌های وسط متن فارسی می‌شوند، نه رقم‌های داخل آدرس و تاریخ. */
export const digits = (text) => text.replace(/(?<![\w/.-])\d+(\.\d+)?(?![\w/-])/g, (n) => num(+n, 2));
export const day = (iso) => new Date(`${iso}T12:00:00`).toLocaleDateString('fa-IR-u-ca-gregory', { day: 'numeric', month: 'long' });
export const range = (pair) => `${day(pair[0])} تا ${day(pair[1])} ${num(+pair[1].slice(0, 4)).replace(/٬/g, '')}`;
export const ago = (iso) => {
  const minutes = Math.max(0, (Date.now() - new Date(iso)) / 60000);
  if (minutes < 1) return 'همین حالا';
  if (minutes < 60) return `${num(minutes, 0)} دقیقه پیش`;
  if (minutes < 1440) return `${num(minutes / 60, 0)} ساعت پیش`;
  return `${num(minutes / 1440, 0)} روز پیش`;
};

/** مسیر بدون دامنه؛ برای ریشهٔ سایت «صفحهٔ اصلی». */
export const shortUrl = (url) => { const path = String(url).replace(/^https?:\/\/[^/]+/, '') || '/'; return path === '/' ? 'صفحهٔ اصلی' : el('bdi', { cls: 'url' }, path); };

/** مسیر کوتاه برای نمایش؛ آدرس کامل در title می‌ماند. */
export const pageLink = (url, label) => {
  return el('a', { href: /^https?:/.test(url) ? url : null, title: label, target: '_blank', rel: 'noreferrer' }, shortUrl(label));
};

export function table(columns, rows) {
  const n = (c) => (c.n ? 'n' : null);
  return el('div', { cls: 'table' }, el('table', {},
    el('thead', {}, el('tr', {}, columns.map((c) => el('th', { cls: n(c), scope: 'col' }, c.title)))),
    el('tbody', {}, rows.map((row) => el('tr', {}, columns.map((c) => {
      const value = c.cell(row);
      return el('td', { cls: n(c) }, c.n && !(value instanceof Node) ? el('bdi', {}, value) : value);
    }))))));
}

/** جدول با «نمایش همه» و خروجی CSV از همهٔ ردیف‌های فیلترشده. */
export function listing(columns, rows, { empty, name, step = 8 }) {
  const box = el('div');
  let all = false;
  const draw = () => {
    if (!rows.length) return box.replaceChildren(el('p', { cls: 'muted' }, empty));
    box.replaceChildren(table(columns, all ? rows : rows.slice(0, step)), el('div', { cls: 'row small', style: 'margin-top:.6rem;gap:1.2rem' },
      rows.length > step && el('button', { cls: 'link', onclick: () => { all = !all; draw(); } }, all ? 'نمایش کمتر' : `نمایش هر ${num(rows.length)} ردیف`),
      el('button', { cls: 'link', onclick: () => csv(name, columns, rows) }, 'خروجی CSV')));
  };
  draw();
  return box;
}

export function csv(name, columns, rows) {
  // پیشوند ' جلوی اجرای فرمول در Excel را می‌گیرد
  const safe = (v) => `"${String(v ?? '').replace(/^([=+@]|-(?![\d.]))/, "'$1").replace(/"/g, '""')}"`;
  const used = columns.filter((c) => c.raw);
  const text = [used.map((c) => safe(c.title)), ...rows.map((r) => used.map((c) => safe(c.raw(r))))].map((l) => l.join(',')).join('\r\n');
  const link = el('a', { href: URL.createObjectURL(new Blob(['\ufeff', text], { type: 'text/csv' })), download: `${name}.csv` });
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}

let timer;
export function toast(message) {
  const box = document.getElementById('toast');
  box.textContent = message;
  box.className = 'on';
  clearTimeout(timer);
  timer = setTimeout(() => { box.className = ''; }, 4500);
}

export async function copy(text, message = '') {
  try {
    await navigator.clipboard.writeText(text);
  } catch {
    const area = el('textarea', { value: text });
    document.body.append(area);
    area.select();
    document.execCommand('copy');
    area.remove();
  }
  if (message) toast(message);
}

/** دکمه را هنگام کار قفل می‌کند و خطا را نشان می‌دهد. */
export const busy = (work) => async (event) => {
  const button = event.currentTarget;
  button.disabled = true;
  try { await work(event); } catch (error) { toast(error.message); } finally { button.disabled = false; }
};

/** منوی شناور کنار یک دکمه؛ با Esc، کلیک بیرون و انتخاب یک لینک بسته می‌شود. */
export function popup(button, ...items) {
  const box = el('div', { cls: 'popup', popover: 'auto', onclick: (e) => { if (e.target.closest('a')) box.hidePopover(); } }, ...items);
  box.addEventListener('beforetoggle', (e) => {
    const open = e.newState === 'open', at = button.getBoundingClientRect(), up = at.top > innerHeight / 2;
    button.setAttribute('aria-expanded', String(open));
    if (open) Object.assign(box.style, { right: `${document.documentElement.clientWidth - at.right}px`, minWidth: `${at.width}px`, top: up ? 'auto' : `${at.bottom + 6}px`, bottom: up ? `${innerHeight - at.top + 6}px` : 'auto' });
  });
  button.setAttribute('aria-expanded', 'false');
  button.popoverTargetElement = box;
  return [button, box];
}

/** پنجرهٔ روی صفحه. با Esc، کلیک بیرون و رفتن به صفحهٔ دیگر بسته می‌شود. */
export function sheet(title, ...body) {
  const close = el('button', { type: 'button', cls: 'x', 'aria-label': 'بستن', onclick: () => box.close() }, '×');
  const box = el('dialog', { cls: 'sheet', 'aria-label': title }, el('div', { cls: 'inside' }, close, ...body));
  box.addEventListener('mousedown', (e) => { if (e.target === box) box.close(); });
  box.addEventListener('close', () => box.remove());
  document.body.append(box);
  box.showModal();
  return box;
}

/**
 * کارت تأیید: چه کاری، روی چه چیزی، و بعدش چه می‌شود. جواب true یا false است.
 * facts جفت‌های [نام، مقدار] است و items فهرست چیزهایی که اتفاق می‌افتد.
 */
export const approve = (title, { facts = [], items = [], note = '', ok = 'انجام بده', danger = false, mark = null } = {}) => new Promise((resolve) => {
  let answer = false;
  const yes = el('button', { type: 'button', cls: `btn main yes${danger ? ' danger' : ''}`, onclick: () => { answer = true; box.close(); } }, ok);
  const no = el('button', { type: 'button', cls: 'btn', onclick: () => box.close() }, 'انصراف');
  const box = el('dialog', { cls: 'sheet ask', 'aria-label': title }, el('div', { cls: 'inside' }, el('div', { cls: 'what' }, mark, el('h2', {}, title)),
    facts.length > 0 && el('dl', {}, facts.map(([name, value]) => el('div', {}, el('dt', {}, name), el('dd', {}, value)))),
    items.length > 0 && el('ul', { cls: 'plain' }, items.map((i) => el('li', {}, i))), note && el('p', { cls: 'muted' }, note),
    el('div', { cls: 'row spread' }, no, yes)));
  box.addEventListener('mousedown', (e) => { if (e.target === box) box.close(); });
  box.addEventListener('close', () => { box.remove(); resolve(answer); });
  document.body.append(box);
  box.showModal();
  (danger ? no : yes).focus();
});
addEventListener('hashchange', () => document.querySelectorAll('dialog[open]').forEach((d) => d.close()));
export const field = (title, input) => el('label', {}, el('span', {}, title), input);
export const link = (slug, tab = 'dashboard', params = {}) => {
  const query = new URLSearchParams(Object.entries(params).filter(([, v]) => v)).toString();
  return `#/${slug}/${tab}${query ? `?${query}` : ''}`;
};
export const go = (...place) => { location.hash = link(...place); };

/** انتخاب فایل با همان دکمه‌های ابزار؛ ورودی خام مرورگر انگلیسی و بدقواره است. */
export function filePicker(title, { accept, multiple = false }, take) {
  const name = el('span', { cls: 'muted small' }), input = el('input', { type: 'file', hidden: true, accept, multiple, onchange: async () => {
    if (!input.files.length) return;
    name.textContent = input.files.length > 1 ? `${num(input.files.length)} فایل` : input.files[0].name;
    // همان فایل بعد از خطا یا اصلاح دوباره انتخاب شدنی بماند
    try { await take([...input.files]); } catch (error) { toast(error.message); } finally { input.value = ''; }
  } });
  return el('div', { cls: 'row' }, el('button', { type: 'button', cls: 'btn', onclick: () => input.click() }, title), name, input);
}
