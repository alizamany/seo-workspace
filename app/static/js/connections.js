import { api, busy, el, go, logo, num, sheet, toast } from './core.js';
import { recent } from './composer.js';
import { connectorCard } from './connect.js';
import { icon } from './icons.js';
import { API, APPS, MODELS, apiCard } from './models.js';

const SERVERS = {
  marketmetrik: { title: 'MarketMetrik', about: 'سرچ کنسول: مقایسهٔ دوره‌ای، فرصت‌ها، کوئری‌ها و وضعیت ایندکس', key: 'mcp', help: 'همان URL کانکتور MarketMetrik در تنظیمات Connectors در Claude را بگذارید.', label: 'هدر احراز هویت (فقط اگر لازم است)', sample: 'Authorization: Bearer …' },
  seosignal: { title: 'سئو سیگنال', about: 'تحقیق کلمه، حجم جست‌وجو، کلمات رقبا و پروژه‌های پایش حضور در گوگل', key: 'signal', help: 'URL کانکتور سئو سیگنال در Claude را بگذارید. اگر کلید داخل خود URL نیست، آن را از «حساب کاربری، API» در سئو سیگنال به شکل ایمیل:توکن بگذارید.', label: 'کلید API (ایمیل:توکن)', sample: 'you@example.com:token' },
  triboon: { title: 'تریبون', about: 'جست‌وجوی رسانه برای رپورتاژ، با قیمت، ترافیک و سقف کلمه', key: 'triboon', url: 'https://hirefahimeh.com/mcp', action: 'ورود و اتصال', help: 'در صفحهٔ خود تریبون وارد می‌شوید و بعد به همین‌جا برمی‌گردید. ابزار فقط رسانه‌ها را جست‌وجو می‌کند و سفارشی ثبت نمی‌کند.' },
};
const ABOUT = {
  claude: 'تسک را از ابزار می‌گیرد و جواب را در پروژه ذخیره می‌کند؛ با اشتراک خودتان', openai: 'اتصال ChatGPT با اشتراک خودتان؛ بیشتر برای حساب‌های Business و Edu',
  gemini: 'اتصال Gemini با اشتراک خودتان؛ فعلاً فقط برای بعضی حساب‌ها', antigravity: 'اتصال با کلید؛ برای هر برنامهٔ دیگری که MCP را می‌پذیرد هم همین است',
};
const GROUPS = { data: 'داده‌های سئو', ai: 'برنامه‌های هوش مصنوعی', api: 'ساختن داخل ابزار با API', site: 'انتشار در سایت' };

/** فرم یکی از سه سرور داده؛ پیش از ذخیره آزمایش می‌شود. */
function serverForm(id, state, done) {
  const s = SERVERS[id], known = state.logins.includes(id);
  const url = el('input', { type: s.url ? 'url' : 'password', dir: 'ltr', autocomplete: 'off', placeholder: 'https://…', value: s.url || '' });
  const header = el('input', { type: 'password', dir: 'ltr', autocomplete: 'off', placeholder: s.sample });
  const status = el('p', { cls: 'small' }, known ? 'با ورود مرورگری وصل است.' : state[s.key] ? 'آدرس ذخیره شده است. برای تغییر، مقدار تازه بدهید.' : 'هنوز وصل نیست.');
  const connect = (again) => busy(async () => {
    const result = await api('POST', `/api/connections/${id}`, again ? {} : { url: url.value, header: header.value });
    if (result.login) {
      status.textContent = 'به صفحهٔ ورود سرویس می‌روید و بعد به همین‌جا برمی‌گردید.';
      location.href = result.login;
      return;
    }
    toast(id === 'triboon' ? 'تریبون وصل شد.' : `وصل شد. ${num(result.sites)} سایت در این حساب دیده می‌شود.`);
    await done();
  });
  return el('div', { cls: 'form' }, el('p', { cls: 'muted' }, s.help), el('label', {}, el('span', {}, 'آدرس MCP'), url), s.label && el('label', {}, el('span', {}, s.label), header), status,
    el('p', { cls: 'muted small' }, 'آدرس و کلید فقط روی همین سرور می‌مانند و دیگر در صفحه نمایش داده نمی‌شوند.'),
    el('div', { cls: 'row' }, el('button', { cls: 'btn main', onclick: connect(false) }, s.action || 'آزمایش و ذخیره'), known && !s.action && el('button', { cls: 'btn', onclick: connect(true) }, 'ورود دوباره')));
}

export async function connections({ root, state, reload }) {
  const admin = state.user.role === 'admin', site = recent(state.projects);
  const [{ result: login }, models] = await Promise.all([admin ? api('GET', '/api/login-result').catch(() => ({})) : {}, admin ? api('GET', '/api/models') : {}]);
  let kind = '', open = null;
  const again = async () => { open?.close(); await reload(); };
  const show = (title, mark, body) => { open = sheet(title, el('div', { cls: 'what' }, mark, el('h2', {}, title)), body); };
  const mark = (name) => el('span', { cls: 'tile' }, logo(name, 25));
  const cards = [
    ...(admin ? Object.entries(SERVERS).map(([id, s]) => ({ kind: 'data', name: id, title: s.title, about: s.about, on: Boolean(state[s.key]), open: () => show(s.title, mark(id), serverForm(id, state, again)) })) : []),
    ...Object.entries(MODELS).map(([id, m]) => ({ kind: 'ai', name: id, title: m.chat, about: ABOUT[id], on: state.apps.includes(APPS[id]), open: async () => show(`اتصال ${m.chat}`, mark(id), await connectorCard(reload, id)) })),
    ...(admin ? Object.entries(API).map(([id, s]) => ({ kind: 'api', name: id, title: models[id].title, about: s.about, on: models[id].connected, open: () => show(models[id].title, mark(id), apiCard(id, models[id], async (info) => { models[id] = info; await reload(); })) })) : []),
    ...(admin && site ? [{ kind: 'site', name: 'wordpress', title: 'وردپرس و ووکامرس', about: 'ساختن دسته‌ها و گذاشتن محتوای تأییدشده؛ برای هر پروژه جدا وصل می‌شود', on: false, open: () => go(site.slug, 'site') }] : []),
  ];
  const find = el('input', { type: 'search', placeholder: 'جست‌وجوی اتصال', 'aria-label': 'جست‌وجوی اتصال', oninput: () => draw() }), list = el('div'), tabs = el('div', { cls: 'pills', role: 'group', 'aria-label': 'دسته' });
  const card = (c) => el('button', { type: 'button', cls: 'link-card', 'aria-label': `${c.title}، ${c.on ? 'وصل است' : 'وصل نیست'}`, onclick: busy(async () => { await c.open(); }) }, el('span', { cls: 'tile' }, logo(c.name, 25)), el('span', { cls: 'say' }, el('strong', {}, c.title), el('span', {}, c.about)), c.on ? el('span', { cls: 'on' }, 'وصل') : icon('new'));
  function draw() {
    const word = find.value.trim().toLowerCase(), fits = cards.filter((c) => (!kind || (kind === 'on' ? c.on : c.kind === kind)) && `${c.title} ${c.name} ${c.about}`.toLowerCase().includes(word));
    tabs.replaceChildren(...[['', 'همه'], ['on', 'وصل‌شده'], ...Object.entries(GROUPS).filter(([key]) => cards.some((c) => c.kind === key))].map(([key, title]) => el('button', { type: 'button', cls: 'pick tab', 'aria-pressed': String(kind === key), onclick: () => { kind = key; draw(); } }, title)));
    list.replaceChildren(...(fits.length ? Object.entries(GROUPS).map(([key, title]) => { const mine = fits.filter((c) => c.kind === key); return mine.length > 0 && el('section', {}, el('h2', { cls: 'count' }, title, el('bdi', {}, num(mine.length))), el('div', { cls: 'link-cards' }, mine.map(card))); }).filter(Boolean) : [el('p', { cls: 'muted' }, kind === 'on' ? 'هنوز چیزی وصل نیست.' : 'اتصالی با این نام نیست.')]));
  }
  draw();
  root.replaceChildren(...[el('div', { cls: 'head' }, el('div', {}, el('h1', {}, 'اتصال‌ها'), el('p', { cls: 'muted' }, admin ? 'داده را وصل کنید، بعد مدل خودتان را. بدون مدل هم کار می‌کند: متن آماده را کپی و در Claude، ChatGPT یا Gemini اجرا می‌کنید.' : 'سرچ کنسول، سئو سیگنال و کلیدهای API را مدیر وصل می‌کند؛ برنامهٔ خودتان را اینجا وصل کنید.'))),
    login && el('div', { cls: `notice${login.ok ? '' : ' bad'}`, role: 'status' }, login.ok ? `وارد شدید و اتصال «${SERVERS[login.server].title}» آزمایش و ذخیره شد.` : login.message),
    tabs, el('div', { cls: 'find' }, icon('search'), find), list].filter(Boolean));
}
