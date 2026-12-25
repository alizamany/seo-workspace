import { api, busy, copy, el, field, filePicker, go, logo, num, sheet, toast } from './core.js';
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

/** کلید سرویس‌اکانت گوگل؛ یک بار برای همهٔ سایت‌ها، بعد هر Property با ایمیلش به اشتراک گذاشته می‌شود. */
function analyticsForm(info, done) {
  const go2 = (path, title) => el('a', { href: `https://console.cloud.google.com/${path}`, target: '_blank', rel: 'noreferrer' }, title), box = el('div', { cls: 'form' });
  const share = () => el('div', {}, el('p', {}, 'برای هر سایت، در GA4 بخش ', el('bdi', {}, 'Admin > Property access management'), ' را باز کنید و این ایمیل را با نقش ', el('bdi', {}, 'Viewer'), ' اضافه کنید:'), el('div', { cls: 'address' }, el('code', { dir: 'ltr' }, info.email), el('button', { cls: 'btn', onclick: () => copy(info.email, 'ایمیل کپی شد.') }, 'کپی')), el('p', { cls: 'muted small' }, 'بعد در هر پروژه، «فروش و لید» را باز و Property همان سایت را انتخاب کنید.'));
  const picker = filePicker('انتخاب فایل JSON کلید', { accept: '.json,application/json' }, async ([file]) => { info = await api('POST', '/api/analytics', { key: await file.text() }); toast(info.properties ? `وصل شد. ${num(info.properties)} Property دیده می‌شود.` : 'کلید پذیرفته شد. حالا ایمیل سرویس‌اکانت را به GA4 اضافه کنید.'); draw(); });
  const steps = el('ol', { cls: 'howto' }, el('li', {}, 'در Google Cloud یک پروژه ', go2('projectcreate', 'بسازید'), ' یا یکی را انتخاب کنید.'), el('li', {}, 'این دو را Enable کنید: ', go2('apis/library/analyticsdata.googleapis.com', 'Google Analytics Data API'), ' و ', go2('apis/library/analyticsadmin.googleapis.com', 'Google Analytics Admin API'), '.'),
    el('li', {}, 'یک ', go2('iam-admin/serviceaccounts', 'Service account'), ' بسازید. نقشی لازم ندارد.'), el('li', {}, 'روی همان حساب، ', el('bdi', {}, 'Keys > Add key > Create new key > JSON'), ' را بزنید و فایل دانلودشده را اینجا بدهید.'));
  const draw = () => box.replaceChildren(...(info.connected ? [el('p', {}, 'کلید گوگل وصل است.'), share(), el('details', {}, el('summary', {}, 'عوض کردن یا برداشتن کلید'), steps, picker, el('p', {}, el('button', { cls: 'link', onclick: busy(async () => { info = await api('POST', '/api/analytics', { off: true }); toast('کلید از این سرور پاک شد. اگر لازمش ندارید، در Google Cloud هم حذفش کنید.'); draw(); }) }, 'برداشتن کلید'))), el('div', { cls: 'row' }, el('button', { cls: 'btn main', onclick: done }, 'تمام'))]
    : [el('p', { cls: 'muted' }, 'یک بار انجام می‌شود و برای همهٔ سایت‌ها کافی است. دسترسی فقط خواندن است.'), steps, picker, el('p', { cls: 'muted small' }, 'کلید فقط روی همین سرور می‌ماند، دیگر نمایش داده نمی‌شود و در نسخهٔ پشتیبان نیست. آن را در گفت‌وگو یا ایمیل نفرستید. اگر گوگل ساختن کلید را اجازه نداد، سیاست امنیتی سازمان شما جلویش را گرفته است؛ مدیر Google Cloud می‌تواند بازش کند، یا در «فروش و لید» فایل CSV وارد کنید.')]));
  draw();
  return box;
}

/** کلید API گوگل برای سرعت؛ یکی برای همهٔ سایت‌ها. */
function speedForm(info, done) {
  const go2 = (path, title) => el('a', { href: `https://console.cloud.google.com/${path}`, target: '_blank', rel: 'noreferrer' }, title), box = el('div', { cls: 'form' });
  const key = el('input', { type: 'password', dir: 'ltr', autocomplete: 'off', placeholder: 'AIza…', maxlength: 300 });
  const save = el('button', { cls: 'btn main', onclick: busy(async () => { info = await api('POST', '/api/pagespeed', { key: key.value }); key.value = ''; toast('گوگل کلید را پذیرفت و ذخیره شد.'); draw(); }) }, 'آزمایش و ذخیره');
  const steps = el('ol', { cls: 'howto' }, el('li', {}, 'در Google Cloud یک پروژه ', go2('projectcreate', 'بسازید'), ' یا یکی را انتخاب کنید. همان پروژهٔ Google Analytics هم خوب است.'), el('li', {}, 'این دو را Enable کنید: ', go2('apis/library/pagespeedonline.googleapis.com', 'PageSpeed Insights API'), ' و ', go2('apis/library/chromeuxreport.googleapis.com', 'Chrome UX Report API'), '.'),
    el('li', {}, 'در ', go2('apis/credentials', 'Credentials'), ' گزینهٔ ', el('bdi', {}, 'Create credentials > API key'), ' را بزنید. در ', el('bdi', {}, 'API restrictions'), ' فقط همین دو سرویس را انتخاب کنید.'), el('li', {}, 'کلید را اینجا بگذارید:'));
  const form = () => [steps, field('کلید API', key), el('div', { cls: 'row' }, save)];
  const draw = () => box.replaceChildren(...(info.connected ? [el('p', {}, 'کلید سرعت وصل است. در هر پروژه «سرعت» را باز کنید.'), el('details', {}, el('summary', {}, 'عوض کردن یا برداشتن کلید'), form(), el('p', {}, el('button', { cls: 'link', onclick: busy(async () => { info = await api('POST', '/api/pagespeed', { off: true }); toast('کلید از این سرور پاک شد. اگر لازمش ندارید، در Google Cloud هم حذفش کنید.'); draw(); }) }, 'برداشتن کلید'))), el('div', { cls: 'row' }, el('button', { cls: 'btn main', onclick: done }, 'تمام'))]
    : [el('p', { cls: 'muted' }, 'رایگان است و یک بار برای همهٔ سایت‌ها انجام می‌شود.'), ...form(), el('p', { cls: 'muted small' }, 'این کلید به دادهٔ حساب شما دسترسی نمی‌دهد. فقط روی همین سرور می‌ماند، دیگر نمایش داده نمی‌شود و در نسخهٔ پشتیبان نیست.')]));
  draw();
  return box;
}

export async function connections({ root, state, params, reload }) {
  const admin = state.user.role === 'admin', site = recent(state.projects);
  const [{ result: login }, models, analytics, pace] = await Promise.all([admin ? api('GET', '/api/login-result').catch(() => ({})) : {}, admin ? api('GET', '/api/models') : {}, admin ? api('GET', '/api/analytics') : {}, admin ? api('GET', '/api/pagespeed') : {}]);
  let kind = '', open = null;
  const again = async () => { open?.close(); await reload(); };
  const show = (title, mark, body) => { open = sheet(title, el('div', { cls: 'what' }, mark, el('h2', {}, title)), body); };
  const mark = (name) => el('span', { cls: 'tile' }, logo(name, 25));
  const cards = [
    ...(admin ? Object.entries(SERVERS).map(([id, s]) => ({ kind: 'data', name: id, title: s.title, about: s.about, on: Boolean(state[s.key]), open: () => show(s.title, mark(id), serverForm(id, state, again)) })) : []),
    ...(admin ? [{ kind: 'data', name: 'analytics', title: 'Google Analytics', about: 'فروش، تماس و فرم هر صفحه از بازدید گوگل؛ فقط خواندن', on: analytics.connected, open: () => show('Google Analytics', mark('analytics'), analyticsForm(analytics, again)) },
      { kind: 'data', name: 'pagespeed', title: 'PageSpeed Insights', about: 'سرعت هر سایت برای کاربران واقعی و علت کندی صفحه‌ها؛ رایگان', on: pace.connected, open: () => show('PageSpeed Insights', mark('pagespeed'), speedForm(pace, again)) }] : []),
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
  if (params?.open) cards.find((c) => c.name === params.open)?.open();
}
