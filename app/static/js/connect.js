import { api, busy, copy, el, logo, num, toast } from './core.js';
import { MODELS, model } from './models.js';

const NAME = 'SEO Workspace';
const date = (seconds) => new Date(seconds * 1000).toLocaleDateString('fa-IR-u-ca-gregory', { day: 'numeric', month: 'long' });
const out = (href, text) => el('a', { href, target: '_blank', rel: 'noreferrer' }, text);
const ltr = (text) => el('bdi', { dir: 'ltr' }, text);

/** قدم‌های وصل کردن هر برنامه. منوها مال خود سرویس‌هاست و شاید عوض شوند. */
const STEPS = {
  claude: {
    list: () => [['صفحهٔ ', out('https://claude.ai/customize/connectors', 'کانکتورهای Claude'), ' را باز کنید و ', ltr('+ Add'), ' و بعد ', ltr('Add custom connector'), ' را بزنید.'],
      ['آدرس بالا را بگذارید و ', ltr('Continue'), ' را بزنید. نام را ', ltr(NAME), ' بگذارید.'], ['روش ورود را ', ltr('OAuth'), ' بگذارید؛ اگر پرسید، ', ltr('Automatic registration (DCR)'), '.'], ['به همین ابزار برمی‌گردید؛ «اجازه می‌دهم» را بزنید.']],
    note: 'حساب رایگان Claude فقط یک کانکتور دلخواه می‌پذیرد. در حساب تیمی، مالک حساب آن را اضافه می‌کند.' },
  openai: {
    list: () => [['نسخهٔ وب ', out('https://chatgpt.com/', 'ChatGPT'), ' را باز کنید و به ', ltr('Plugins'), ' بروید.'], ['دکمهٔ ', ltr('+'), ' و بعد ', ltr('Add custom MCP server'), ' را بزنید؛ آدرس بالا و نام ', ltr(NAME), ' را بگذارید و ورود را ', ltr('OAuth'), ' انتخاب کنید.'], ['به همین ابزار برمی‌گردید؛ «اجازه می‌دهم» را بزنید.']],
    note: 'OpenAI این امکان را به‌طور کامل برای حساب‌های Business، Enterprise و Edu اعلام کرده است. در Plus و Pro شاید نباشد یا فقط بخواند؛ آن وقت جواب را خودتان در صفحهٔ تسک بچسبانید.' },
  gemini: {
    list: () => [['نسخهٔ وب ', out('https://gemini.google.com/app', 'Gemini'), ' را باز کنید و در ', ltr('Settings'), ' به ', ltr('Connected Apps'), ' و بعد ', ltr('Custom apps'), ' بروید.'], ['آدرس بالا و نام ', ltr(NAME), ' را بگذارید.'], ['به همین ابزار برمی‌گردید؛ «اجازه می‌دهم» را بزنید.']],
    note: 'طبق گزارش‌ها گوگل این بخش را فعلاً فقط به بعضی حساب‌های شخصی، بیشتر در آمریکا و به زبان انگلیسی، نشان می‌دهد. اگر آن را نمی‌بینید، Antigravity یا کپی متن همان کار را می‌کند.' },
};

/** کارت کانکتور در «اتصال‌ها»: آدرس، قدم‌های هر برنامه و برنامه‌های وصل‌شدهٔ همین کاربر. */
export async function connectorCard(reload) {
  const card = el('section', { cls: 'panel form' });
  let app = model();
  const draw = async (token) => {
    const { url, keys } = await api('GET', '/api/keys');
    const config = token && JSON.stringify({ mcpServers: { 'seo-workspace': { serverUrl: url, headers: { Authorization: `Bearer ${token}` } } } }, null, 2);
    const seg = el('div', { cls: 'seg models', role: 'group', 'aria-label': 'برنامه' }, Object.entries(MODELS).map(([key, m]) => el('button', { type: 'button', 'aria-pressed': String(key === app), onclick: () => { app = key; draw(); } }, m.chat)));
    const steps = (items) => el('ol', { cls: 'small steps-in' }, items.map((i) => el('li', {}, i)));
    const how = app === 'antigravity' ? [
      config ? el('div', { cls: 'notice', role: 'status' }, el('p', {}, el('strong', {}, 'همین حالا کپی کنید؛ کلید دوباره نمایش داده نمی‌شود.')),
        steps([['در Antigravity از منوی «…» پنل عامل، ', ltr('MCP Servers'), ' و بعد ', ltr('Manage MCP Servers'), ' را باز کنید.'], [ltr('View raw config'), ' را بزنید و این متن را بگذارید. اگر سرور دیگری دارید، فقط بخش ', ltr('seo-workspace'), ' را به آن اضافه کنید.'], ['ذخیره کنید و فهرست سرورها را تازه کنید.']]),
        el('pre', { cls: 'code', dir: 'ltr' }, config), el('div', {}, el('button', { cls: 'btn main', onclick: busy(async () => { await copy(config); toast('تنظیم کپی شد.'); }) }, 'کپی تنظیم')))
        : el('p', { cls: 'small' }, 'Antigravity با یک کلید وصل می‌شود، نه با ورود مرورگری. هر برنامهٔ دیگری که MCP با هدر Authorization را می‌پذیرد هم همین کلید را می‌گیرد.'),
      !config && el('div', {}, el('button', { cls: 'btn main', onclick: busy(async () => { const { token: fresh } = await api('POST', '/api/keys/add'); await reload(); await draw(fresh); }) }, 'ساخت کلید اتصال')),
    ] : [
      el('div', { cls: 'address' }, el('code', { dir: 'ltr' }, url), el('button', { cls: 'btn main', onclick: busy(async () => { await copy(url); toast('آدرس کپی شد.'); }) }, 'کپی آدرس')),
      steps(STEPS[app].list()), el('p', { cls: 'small' }, 'اگر برنامه لوگو خواست: ', el('a', { href: '/icons/connector-512.png', download: 'seo-workspace-connector.png' }, 'دانلود لوگوی کانکتور (PNG)')), el('p', { cls: 'muted small' }, STEPS[app].note)];
    card.replaceChildren(...[el('div', { cls: 'titled' }, logo('connector', 40), el('h2', {}, 'کانکتور')),
      el('p', { cls: 'muted small' }, 'برنامه با اشتراک خودتان کار می‌کند: تسک را با دادهٔ پروژه می‌گیرد و جواب را همین‌جا ذخیره می‌کند، بدون کپی و چسباندن. هیچ مرحله‌ای را تأیید یا حذف نمی‌کند، سهمیه خرج نمی‌کند و چیزی را که تأیید کرده‌اید عوض نمی‌کند.'),
      seg, ...how,
      keys.length > 0 && el('div', { cls: 'keys' }, el('h3', {}, 'وصل با حساب شما'), el('ul', { cls: 'small' }, keys.map((k) => el('li', {}, el('strong', {}, k.app || 'کلید Antigravity'), `، از ${date(k.at)}${k.used ? `، آخرین استفاده ${date(k.used)}` : '، هنوز استفاده نشده'} `,
        el('button', { cls: 'link', onclick: busy(async () => { if (!confirm(`اتصال ${k.app || 'این کلید'} قطع شود؟`)) return; await api('POST', '/api/keys/drop', { id: k.id }); await reload(); await draw(); }) }, 'قطع کردن'))))),
    ].flat().filter(Boolean));
  };
  await draw();
  return card;
}

/** صفحه‌ای که Claude، ChatGPT یا Gemini کاربر را برای گرفتن اجازه به آن می‌فرستد. */
export async function consent({ root, state, params }) {
  const say = (title, ...body) => root.replaceChildren(el('div', { cls: 'gate' }, el('div', { cls: 'panel form' }, logo('connector', 52), el('h1', {}, title), body)));
  let ask;
  try { ask = await api('POST', '/api/connect/look', params); } catch (error) { return say('اتصال انجام نشد', el('p', {}, error.message), el('div', {}, el('a', { cls: 'btn', href: '#/home' }, 'رفتن به پروژه‌ها'))); }
  const answer = (action) => busy(async () => { const { url } = await api('POST', `/api/connect/${action}`, params); location.replace(url); });
  if (!ask.can) return say(`اتصال ${ask.app}`, el('p', {}, 'نقش «فقط دیدن» اجازهٔ وصل کردن برنامه ندارد. از مدیر بخواهید نقش شما را عوض کند.'), el('div', {}, el('button', { cls: 'btn', onclick: answer('deny') }, `برگشت به ${ask.app}`)));
  const shown = ask.projects.slice(0, 5);
  return say(`به ${ask.app} اجازه می‌دهید؟`,
    el('p', {}, ask.local ? ['برنامه‌ای روی همین کامپیوتر که خودش را «', el('bdi', {}, ask.app), '» معرفی کرده، می‌خواهد به SEO Workspace وصل شود.'] : `${ask.app} می‌خواهد ${state.user.username ? `با حساب «${state.user.name}» ` : ''}به SEO Workspace وصل شود.`),
    el('div', {}, el('strong', {}, 'می‌تواند'), el('ul', { cls: 'plain' },
      el('li', {}, ask.projects.length ? `پروژه‌هایی را که شما می‌بینید بخواند: ${shown.join('، ')}${ask.projects.length > shown.length ? ` و ${num(ask.projects.length - shown.length)} پروژهٔ دیگر` : ''}` : 'پروژه‌هایی را که بعداً می‌سازید بخواند'), el('li', {}, 'جواب را در پروژه ذخیره کند و پیش‌نویس مرحلهٔ تأییدنشده را به‌روز کند'))),
    el('div', {}, el('strong', {}, 'نمی‌تواند'), el('ul', { cls: 'plain' }, el('li', {}, 'چیزی را حذف یا تأیید کند، سهمیه خرج کند یا سایتی را تغییر دهد'))),
    el('p', { cls: 'notice' }, `متن تسک‌ها، از جمله دادهٔ مشتری، برای ${ask.app} فرستاده می‌شود. فقط اگر همین حالا خودتان اتصال را از داخل ${ask.app} شروع کرده‌اید اجازه بدهید.`),
    el('p', { cls: 'muted small' }, 'بعد از اجازه به این آدرس برمی‌گردید: ', ltr(ask.host)),
    el('div', { cls: 'row' }, el('button', { cls: 'btn main', onclick: answer('allow') }, 'اجازه می‌دهم'), el('button', { cls: 'btn', onclick: answer('deny') }, 'اجازه نمی‌دهم')));
}
