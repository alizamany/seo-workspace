import { api, approve, busy, copy, el, field, num, toast } from './core.js';

/** مدل‌هایی که بسته را می‌شود با آن‌ها اجرا کرد. open صفحهٔ گفت‌وگوی تازه با اشتراک خود کاربر است. */
export const MODELS = {
  claude: { title: 'Claude', chat: 'Claude', open: 'https://claude.ai/new' },
  openai: { title: 'GPT', chat: 'ChatGPT', open: 'https://chatgpt.com/' },
  gemini: { title: 'Gemini', chat: 'Gemini', open: 'https://gemini.google.com/app' },
  antigravity: { title: 'Antigravity', chat: 'Antigravity' },
};
/** نام همان برنامه در فهرست وصل‌شده‌ها (state.apps). */
export const APPS = { claude: 'Claude', openai: 'ChatGPT', gemini: 'Gemini', antigravity: 'Antigravity' };
export const model = () => { const kept = localStorage.getItem('model'); return MODELS[kept] ? kept : 'claude'; };

/**
 * برنامهٔ دسکتاپ هر مدل. prompt نام پارامتری است که متن را در کادر گفت‌وگو می‌نویسد؛ فرستادن همیشه با خود کاربر است.
 * Claude: support.claude.com/en/articles/14729294، ChatGPT: learn.chatgpt.com/docs/reference/commands#deep-links
 */
const DESKTOP = {
  claude: { url: 'claude://claude.ai/new', prompt: 'q' },
  openai: { url: 'codex://threads/new?mode=chat', prompt: 'prompt' },
  gemini: { url: 'googlegemini://', mac: true },
  antigravity: { url: 'antigravity://', full: 'antigravity://open', prompt: 'prompt' },
};
const MAC = /Mac/.test(navigator.platform), PHONE = /Android|iPhone|iPad|iPod/.test(navigator.userAgent) || (MAC && navigator.maxTouchPoints > 1);
// کروم در ویندوز لینک بلندتر از ۲۰۴۸ نویسه را بی‌صدا باز نمی‌کند
const LINK = 2000;
const PASTE = MAC ? 'Cmd+V' : 'Ctrl+V';
/** لینک برنامهٔ دسکتاپ، یا null اگر این دستگاه چنین برنامه‌ای ندارد. گوشی لینک وب را خودش در برنامه باز می‌کند. */
const desktop = (key) => (PHONE || (DESKTOP[key].mac && !MAC) ? null : DESKTOP[key]);
const inApp = (key) => Boolean(desktop(key)) && (!MODELS[key].open || localStorage.getItem(`open-${key}`) !== 'web');
export const opens = (key) => Boolean(MODELS[key].open || desktop(key));

// مرورگر به سایت نمی‌گوید چه برنامه‌ای نصب است؛ پس اول برنامه باز می‌شود و راه مرورگر کنار همان دکمه می‌ماند
const places = new Set();
let last = null;
const redraw = () => { for (const p of places) if (p.node.isConnected) p.draw(); else places.delete(p); };
const prefer = (key, where) => { localStorage.setItem(`open-${key}`, where); last = null; redraw(); };

/** متن را کپی و گفت‌وگوی تازه را باز می‌کند: اول در برنامهٔ نصب‌شده، و اگر کاربر خواسته باشد در مرورگر. */
export async function launch(key, text) {
  await copy(text);
  const { chat, open } = MODELS[key];
  if (!inApp(key)) {
    if (open) window.open(open, '_blank', 'noopener');
    return toast(!open ? `متن کپی شد. آن را در ${chat} بفرستید.` : PHONE ? `متن کپی شد. در ${chat} بچسبانید و بفرستید.` : `متن کپی شد. در تب تازه ${PASTE} بزنید و بفرستید.`);
  }
  const { url, full, prompt } = desktop(key);
  const ready = prompt && `${full || url}${(full || url).includes('?') ? '&' : '?'}${prompt}=${encodeURIComponent(text)}`;
  const filled = Boolean(ready) && ready.length <= LINK;
  const link = el('a', { href: filled ? ready : url, hidden: true });
  document.body.append(link);
  link.click();
  link.remove();
  last = { key, text, filled };
  redraw();
  return toast(filled ? `متن در کادر ${chat} نوشته می‌شود؛ بخوانید و بفرستید.` : `متن کپی شد. در کادر گفت‌وگو ${PASTE} بزنید و بفرستید.`);
}

/** خطی زیر دکمه که می‌گوید گفت‌وگو کجا باز می‌شود و همان‌جا عوضش می‌کند. */
export function place(key) {
  const node = el('p', { cls: 'muted small place', 'aria-live': 'polite' }), { chat, open } = MODELS[key];
  const act = (title, onclick) => el('button', { type: 'button', cls: 'link', onclick }, title);
  const draw = () => {
    node.hidden = !desktop(key);
    if (node.hidden) return;
    if (last?.key === key) {
      const { text, filled } = last;
      node.replaceChildren(filled ? `اگر کادر ${chat} خالی بود، ${PASTE} بزنید. ` : `متن کپی شده است؛ در کادر گفت‌وگو ${PASTE} بزنید. `, el('strong', {}, 'برنامه باز نشد؟ '),
        open ? act('باز کردن در مرورگر', busy(async () => { prefer(key, 'web'); await launch(key, text); })) : `${chat} را خودتان باز کنید؛ متن کپی شده است.`);
    } else if (inApp(key)) node.replaceChildren(`در برنامهٔ نصب‌شدهٔ ${chat} باز می‌شود؛ بار اول مرورگر اجازه می‌خواهد. `, open ? act('به‌جایش در مرورگر باز شود', () => prefer(key, 'web')) : '');
    else node.replaceChildren('در مرورگر باز می‌شود. ', act(`به‌جایش در برنامهٔ ${chat} باز شود`, () => prefer(key, 'app')));
  };
  last = null;
  places.add({ node, draw });
  draw();
  return node;
}

/** انتخاب مدل؛ در همین مرورگر می‌ماند و همهٔ صفحه‌ها همان را نشان می‌دهند. */
export function picker(changed) {
  return el('div', { cls: 'seg models', role: 'group', 'aria-label': 'مدل' }, Object.entries(MODELS).map(([key, m]) => el('button', { type: 'button', 'aria-pressed': String(key === model()), onclick: (e) => {
    localStorage.setItem('model', key);
    for (const b of e.currentTarget.parentNode.children) b.setAttribute('aria-pressed', String(b === e.currentTarget));
    changed(key);
  } }, m.title)));
}

/** کاربر همین حالا خواسته تسک را بسازد؛ صفحهٔ تسک یک بار می‌خواندش و قدم‌ها را باز نشان می‌دهد، حتی اگر جواب قبلی هست. */
let wanted = false;
export const takeWanted = () => { const was = wanted; wanted = false; return was; };

/** انتخاب مدل و دکمه‌ای که نام همان مدل را دارد، مثل «ساختن با GPT». */
export function chooser(verb, onclick) {
  const name = () => `${verb} با ${MODELS[model()].title}`;
  const button = el('button', { cls: 'btn pack', onclick: (e) => { wanted = true; return onclick(e); } }, name());
  return el('div', { cls: 'chooser' }, picker(() => { button.textContent = name(); }), button);
}

export const API = {
  claude: { about: 'جواب با مدل‌های Claude داخل خود ابزار ساخته می‌شود؛ هزینه از Claude Console', keys: 'https://platform.claude.com/settings/keys', key: 'sk-ant-…', help: 'هزینه از حساب Claude Console شما کم می‌شود و از اشتراک Pro یا Max جداست.', note: 'مدل پیش‌فرض، Opus 5.6، به نگه‌داری ۳۰روزهٔ داده در Anthropic نیاز دارد. اگر درخواستی به‌اشتباه رد شود، خود Anthropic آن را با مدل دیگری تمام می‌کند.' },
  openai: { about: 'جواب با مدل‌های GPT داخل خود ابزار ساخته می‌شود؛ هزینه از حساب API', keys: 'https://platform.openai.com/api-keys', key: 'sk-…', help: 'هزینه از حساب API در OpenAI کم می‌شود و از اشتراک ChatGPT جداست.', note: 'درخواست با گزینهٔ «ذخیره نشود» فرستاده می‌شود.' },
  gemini: { about: 'جواب با Gemini داخل خود ابزار ساخته می‌شود؛ بعضی مدل‌ها سطح رایگان دارند', keys: 'https://aistudio.google.com/apikey', key: 'AIza…', help: 'هزینه از حساب Google AI Studio کم می‌شود. بعضی مدل‌ها سطح رایگان دارند.', note: 'در سطح رایگان، گوگل ممکن است متن را برای بهبود محصولاتش استفاده کند. برای دادهٔ مشتری سطح پولی مناسب‌تر است.' },
};

/** فرم کلید API یک سرویس در «اتصال‌ها»، فقط برای مدیر. */
export function apiCard(id, given, changed) {
  const s = API[id], card = el('div', { cls: 'form' });
  const send = (body, done) => busy(async () => { const info = await api('POST', `/api/models/${id}`, body()); await changed(info); draw(info); toast(done(info)); });
  const draw = (info) => {
    const key = el('input', { type: 'password', dir: 'ltr', autocomplete: 'off', placeholder: s.key });
    const pick = el('select', { onchange: send(() => ({ model: pick.value }), () => 'مدل عوض شد.') }, info.models.map((m) => el('option', { value: m.id, selected: m.id === info.model }, m.name)));
    const enter = [field('کلید API', key), el('p', { cls: 'small' }, el('a', { href: s.keys, target: '_blank', rel: 'noreferrer' }, 'ساخت کلید'))];
    const save = el('button', { cls: `btn${info.connected ? '' : ' main'}`, onclick: send(() => ({ key: key.value }), (r) => `کلید درست بود و ذخیره شد. ${num(r.models.length)} مدل در دسترس است.`) }, 'آزمایش و ذخیره');
    card.replaceChildren(...[el('p', { cls: 'muted' }, 'جواب فقط وقتی ساخته می‌شود که خودتان دکمه را بزنید. همکارها هم با همین کلید اجرا می‌کنند. ', s.help),
      info.connected && el('p', { cls: 'small up' }, 'وصل است.'), info.connected && field('مدل', pick), el('p', { cls: 'muted small' }, s.note),
      ...(info.connected ? [el('details', {}, el('summary', { cls: 'small' }, 'کلید تازه'), el('div', { cls: 'form', style: 'margin-top:.6rem' }, enter, el('div', {}, save)))] : enter),
      el('div', { cls: 'row' }, !info.connected && save,
        info.connected && el('button', { cls: 'link small', onclick: async (e) => { const act = send(() => ({ off: true }), () => 'کلید پاک شد.'); if (await approve(`قطع اتصال ${info.title}`, { note: 'کلید از سرور پاک می‌شود. جواب‌هایی که با آن ساخته شده در پروژه‌ها می‌مانند.', ok: 'پاک کردن کلید', danger: true })) act({ currentTarget: e.target }); } }, 'قطع اتصال'))].filter(Boolean));
  };
  draw(given);
  return card;
}
