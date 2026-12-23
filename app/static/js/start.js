import { api, busy, digits, el, go, num, toast } from './core.js';
import { enter } from './flow.js';
import { connectorCard } from './connect.js';
import { apiCards } from './models.js';

export async function start({ root, project, state }) {
  const { mode, steps, plan } = await api('GET', `/api/projects/${project.slug}/workflow`);
  const next = steps.find((s) => !s.done && !s.passed), at = steps.indexOf(next);
  const task = el('textarea', { rows: 2, 'aria-label': 'تسک', placeholder: 'مثلاً: برای سه دستهٔ اصلی Title و Meta تازه پیشنهاد بده', onkeydown: (e) => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); send(); } } });
  const send = () => { if (task.value.trim()) go(project.slug, 'pack', { task: task.value.trim().slice(0, 1500) }); else task.focus(); };
  const books = state.playbooks.filter((b) => (!b.mode || b.mode === mode) && !b.required.length).slice(0, 4);
  // پروژهٔ از صفر یک کار مشخص دارد: ادامه از همان مرحله‌ای که مانده است
  const resume = mode === 'new' && next && el('section', { cls: 'panel spot' }, el('div', {}, el('p', { cls: 'muted small' }, `مرحلهٔ ${num(at + 1)} از ${num(steps.length)}`), el('h2', {}, next.title), el('p', {}, next.how), next.started && el('p', { cls: 'muted small' }, digits(next.state))),
    el('button', { cls: 'btn main', onclick: () => enter(project.slug, next) }, next.started || at ? 'ادامهٔ کار' : 'شروع'));
  const hello = el('section', { cls: 'hello' }, el('h2', {}, `برای ${project.name} چه کار کنیم؟`),
    el('div', { cls: 'composer' }, task, el('div', { cls: 'row spread' }, el('span', { cls: 'muted small' }, 'با داده‌های پروژه بسته می‌شود تا با Claude، GPT، Gemini یا Antigravity اجرا کنید.'), el('button', { cls: 'btn main', onclick: send }, 'ساخت بسته'))),
    el('div', { cls: 'pills' }, books.map((b) => el('button', { cls: 'pick', title: b.description, onclick: () => go(project.slug, 'pack', { playbook: b.id }) }, b.title))));
  const list = el('ol', { cls: 'steps' }, steps.map((s) => el('li', { cls: s.done ? 'done' : s === next ? 'next' : null },
    el('div', {}, el('strong', {}, s.title), el('p', { cls: 'muted small' }, s.how)),
    el('span', { cls: 'small' }, digits(s.done ? `انجام شد: ${s.state}` : s.passed ? `رد شده: ${s.state}` : s.state)),
    el('button', { cls: `btn${s === next && !resume ? ' main' : ''}`, 'aria-label': `رفتن به ${s.title}`, onclick: () => enter(project.slug, s) }, s.done ? 'مرور' : s.passed ? 'تکمیل' : s === next ? 'ادامه' : 'رفتن'))));
  root.replaceChildren(resume || hello,
  !mode && el('div', { cls: 'notice' }, 'مسیر این پروژه مشخص نیست: از صفر شروع می‌شود یا بهینه‌سازی سایت موجود است؟ ', el('button', { cls: 'link', onclick: () => go(project.slug, 'intake') }, 'انتخاب مسیر')) || '',
  list, resume ? hello : '',
  plan === 'content-plan' ? el('p', {}, el('button', { cls: 'link', onclick: () => go(project.slug, 'pack', { playbook: plan }) }, 'ساخت برنامهٔ ۹۰روزه از همین داده‌ها')) : '');
}

const SERVERS = {
  marketmetrik: { title: 'MarketMetrik (سرچ کنسول)', key: 'mcp', help: 'همان URL کانکتور MarketMetrik در تنظیمات Connectors در Claude. مقایسهٔ دوره‌ای، فرصت‌ها و کوئری‌ها از اینجا می‌آید.', label: 'هدر احراز هویت (فقط اگر لازم است)', sample: 'Authorization: Bearer …' },
  seosignal: { title: 'سئو سیگنال (تحقیق کلمه)', key: 'signal', help: 'URL کانکتور سئو سیگنال در Claude. اگر کلید داخل خود URL نیست، آن را از «حساب کاربری، API» در سئو سیگنال به شکل ایمیل:توکن بگذارید.', label: 'کلید API (ایمیل:توکن)', sample: 'you@example.com:token' },
  triboon: { title: 'تریبون (رسانهٔ رپورتاژ)', key: 'triboon', url: 'https://hirefahimeh.com/mcp', action: 'ورود و اتصال', help: 'دکمه را بزنید و در صفحهٔ خود تریبون وارد شوید؛ بعد به همین‌جا برمی‌گردید. ابزار فقط رسانه‌ها را جست‌وجو می‌کند و سفارشی ثبت نمی‌کند.' },
};

export async function connections({ root, state, reload }) {
  const admin = state.user.role === 'admin';
  const [{ result: login }, cards, connector] = await Promise.all([admin ? api('GET', '/api/login-result').catch(() => ({})) : {}, admin && apiCards(reload), connectorCard(reload)]);
  root.replaceChildren(el('h1', { style: 'margin-bottom:.4rem' }, 'اتصال‌ها'),
    el('p', { cls: 'muted', style: 'margin-bottom:1rem' }, admin ? 'اتصال پیش از ذخیره آزمایش می‌شود. آدرس و کلید فقط روی همین سرور می‌مانند و دیگر در صفحه نمایش داده نمی‌شوند.' : 'سرچ کنسول، سئو سیگنال و کلیدهای API را مدیر وصل می‌کند.'),
    login && el('div', { cls: `notice${login.ok ? '' : ' bad'}`, role: 'status' }, login.ok ? `وارد شدید و اتصال «${SERVERS[login.server].title}» آزمایش و ذخیره شد.` : login.message) || '',
    admin && el('h2', { cls: 'part-title' }, 'داده‌های سئو') || '', admin && el('div', { cls: 'two cards' }, Object.entries(SERVERS).map(([id, s]) => {
      const url = el('input', { type: s.url ? 'url' : 'password', dir: 'ltr', autocomplete: 'off', placeholder: 'https://…', value: s.url || '' });
      const header = el('input', { type: 'password', dir: 'ltr', autocomplete: 'off', placeholder: s.sample });
      const known = state.logins.includes(id);
      const connect = (again) => busy(async () => {
        const result = await api('POST', `/api/connections/${id}`, again ? {} : { url: url.value, header: header.value });
        if (result.login) {
          status.textContent = 'به صفحهٔ ورود سرویس می‌روید و بعد به همین‌جا برمی‌گردید.';
          location.href = result.login;
          return;
        }
        url.value = s.url || ''; header.value = '';
        await reload();
        status.className = 'small up';
        status.textContent = id === 'triboon' ? 'وصل شد.' : `وصل شد. ${num(result.sites)} سایت در این حساب دیده می‌شود.`;
        toast('اتصال ذخیره شد.');
      });
      const status = el('p', { cls: 'small' }, known ? 'با ورود مرورگری وصل است.' : state[s.key] ? 'آدرس ذخیره شده است. برای تغییر، مقدار تازه بدهید.' : 'هنوز وصل نیست.');
      return el('section', { cls: 'panel form' }, el('h2', {}, s.title), el('p', { cls: 'muted small' }, s.help),
        el('label', {}, el('span', {}, 'آدرس MCP'), url), s.label && el('label', {}, el('span', {}, s.label), header), status,
        el('div', { cls: 'row' }, el('button', { cls: 'btn main', onclick: connect(false) }, s.action || 'آزمایش و ذخیره'),
          known && !s.action && el('button', { cls: 'btn', onclick: connect(true) }, 'ورود دوباره')));
    })) || '',
    el('h2', { cls: 'part-title' }, 'هوش مصنوعی'),
    el('p', { cls: 'muted', style: 'margin-bottom:1rem' }, 'بدون هیچ اتصالی هم کار می‌کند: متن آماده را کپی و در Claude، ChatGPT یا Gemini اجرا می‌کنید. با کانکتور این کپی لازم نیست.'),
    connector,
    ...(cards ? [el('h3', { cls: 'part-title' }, 'کلید API'), el('p', { cls: 'muted', style: 'margin-bottom:1rem' }, 'با کلید، جواب داخل خود ابزار ساخته می‌شود؛ فقط وقتی خودتان دکمه را بزنید. همکارها هم با همین کلید اجرا می‌کنند.'), cards] : []));
}
