import { api, busy, el, field, num, toast } from './core.js';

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

/** انتخاب مدل؛ در همین مرورگر می‌ماند و همهٔ صفحه‌ها همان را نشان می‌دهند. */
export function picker(changed) {
  return el('div', { cls: 'seg models', role: 'group', 'aria-label': 'مدل' }, Object.entries(MODELS).map(([key, m]) => el('button', { type: 'button', 'aria-pressed': String(key === model()), onclick: (e) => {
    localStorage.setItem('model', key);
    for (const b of e.currentTarget.parentNode.children) b.setAttribute('aria-pressed', String(b === e.currentTarget));
    changed(key);
  } }, m.title)));
}

/** انتخاب مدل و دکمه‌ای که نام همان مدل را دارد، مثل «ساختن با GPT». */
export function chooser(verb, onclick) {
  const name = () => `${verb} با ${MODELS[model()].title}`;
  const button = el('button', { cls: 'btn pack', onclick }, name());
  return el('div', { cls: 'chooser' }, picker(() => { button.textContent = name(); }), button);
}

const API = {
  claude: { keys: 'https://platform.claude.com/settings/keys', key: 'sk-ant-…', help: 'هزینه از حساب Claude Console شما کم می‌شود و از اشتراک Pro یا Max جداست.', note: 'مدل پیش‌فرض، Opus 5.6، به نگه‌داری ۳۰روزهٔ داده در Anthropic نیاز دارد. اگر درخواستی به‌اشتباه رد شود، خود Anthropic آن را با مدل دیگری تمام می‌کند.' },
  openai: { keys: 'https://platform.openai.com/api-keys', key: 'sk-…', help: 'هزینه از حساب API در OpenAI کم می‌شود و از اشتراک ChatGPT جداست.', note: 'درخواست با گزینهٔ «ذخیره نشود» فرستاده می‌شود.' },
  gemini: { keys: 'https://aistudio.google.com/apikey', key: 'AIza…', help: 'هزینه از حساب Google AI Studio کم می‌شود. بعضی مدل‌ها سطح رایگان دارند.', note: 'در سطح رایگان، گوگل ممکن است متن را برای بهبود محصولاتش استفاده کند. برای دادهٔ مشتری سطح پولی مناسب‌تر است.' },
};

/** کارت‌های کلید API در «اتصال‌ها»، فقط برای مدیر. */
export async function apiCards(reload) {
  const all = await api('GET', '/api/models');
  return el('div', { cls: 'two cards three' }, Object.entries(API).map(([id, s]) => {
    const card = el('section', { cls: 'panel form' });
    const send = (body, done) => busy(async () => { const info = await api('POST', `/api/models/${id}`, body()); await reload(); draw(info); toast(done(info)); });
    const draw = (info) => {
      const key = el('input', { type: 'password', dir: 'ltr', autocomplete: 'off', placeholder: s.key });
      const pick = el('select', { onchange: send(() => ({ model: pick.value }), () => 'مدل عوض شد.') }, info.models.map((m) => el('option', { value: m.id, selected: m.id === info.model }, m.name)));
      const enter = [field('کلید API', key), el('p', { cls: 'small' }, el('a', { href: s.keys, target: '_blank', rel: 'noreferrer' }, 'ساخت کلید'))];
      const save = el('button', { cls: `btn${info.connected ? '' : ' main'}`, onclick: send(() => ({ key: key.value }), (r) => `کلید درست بود و ذخیره شد. ${num(r.models.length)} مدل در دسترس است.`) }, 'آزمایش و ذخیره');
      card.replaceChildren(...[el('h2', {}, info.title), el('p', { cls: 'muted small' }, s.help),
        info.connected && el('p', { cls: 'small up' }, 'وصل است.'), info.connected && field('مدل', pick), el('p', { cls: 'muted small' }, s.note),
        ...(info.connected ? [el('details', {}, el('summary', { cls: 'small' }, 'کلید تازه'), el('div', { cls: 'form', style: 'margin-top:.6rem' }, enter, el('div', {}, save)))] : enter),
        el('div', { cls: 'row' }, !info.connected && save,
          info.connected && el('button', { cls: 'link small', onclick: (e) => { if (confirm(`کلید ${info.title} از سرور پاک شود؟`)) send(() => ({ off: true }), () => 'کلید پاک شد.')(e); } }, 'قطع اتصال'))].filter(Boolean));
    };
    draw(all[id]);
    return card;
  }));
}
