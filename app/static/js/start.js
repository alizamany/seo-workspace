import { api, busy, el, go, num, toast } from './core.js';

export async function start({ root, project, state }) {
  const { mode, steps, plan } = await api('GET', `/api/projects/${project.slug}/workflow`);
  const next = steps.find((s) => !s.done);
  const task = el('textarea', { rows: 2, 'aria-label': 'تسک', placeholder: 'مثلاً: برای سه دستهٔ اصلی Title و Meta تازه پیشنهاد بده', onkeydown: (e) => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); send(); } } });
  const send = () => { if (task.value.trim()) go(project.slug, 'pack', { task: task.value.trim().slice(0, 1500) }); else task.focus(); };
  const books = state.playbooks.filter((b) => (!b.mode || b.mode === mode) && !b.required.length).slice(0, 4);
  root.replaceChildren(el('section', { cls: 'hello' }, el('h2', {}, `برای ${project.name} چه کار کنیم؟`),
    el('div', { cls: 'composer' }, task, el('div', { cls: 'row spread' }, el('span', { cls: 'muted small' }, 'با داده‌های پروژه بسته می‌شود تا در Claude یا Gemini بگذارید.'), el('button', { cls: 'btn main', onclick: send }, 'ساخت بسته'))),
    el('div', { cls: 'pills' }, books.map((b) => el('button', { cls: 'pick', title: b.description, onclick: () => go(project.slug, 'pack', { playbook: b.id }) }, b.title)))),
  !mode && el('div', { cls: 'notice' }, 'مسیر این پروژه مشخص نیست: از صفر شروع می‌شود یا بهینه‌سازی سایت موجود است؟ ', el('button', { cls: 'link', onclick: () => go(project.slug, 'intake') }, 'انتخاب مسیر')) || '',
  el('ol', { cls: 'steps' }, steps.map((s) => el('li', { cls: s.done ? 'done' : s === next ? 'next' : null },
    el('div', {}, el('strong', {}, s.title), el('p', { cls: 'muted small' }, s.why)),
    el('span', { cls: 'small' }, (s.done ? `انجام شد: ${s.state}` : s.state).replace(/\d+/g, (n) => num(+n))),
    el('button', { cls: `btn${s === next ? ' main' : ''}`, 'aria-label': `رفتن به ${s.title}`, onclick: () => go(project.slug, s.tab, s.playbook ? { playbook: s.playbook } : {}) }, s.done ? 'مرور' : 'شروع')))),
  plan === 'content-plan' ? el('p', {}, el('button', { cls: 'link', onclick: () => go(project.slug, 'pack', { playbook: plan }) }, 'ساخت برنامهٔ ۹۰روزه از همین داده‌ها')) : '');
}

const SERVERS = {
  marketmetrik: { title: 'MarketMetrik (سرچ کنسول)', key: 'mcp', help: 'همان URL کانکتور MarketMetrik در تنظیمات Connectors در Claude. مقایسهٔ دوره‌ای، فرصت‌ها و کوئری‌ها از اینجا می‌آید.', label: 'هدر احراز هویت (فقط اگر لازم است)', sample: 'Authorization: Bearer …' },
  seosignal: { title: 'سئو سیگنال (تحقیق کلمه)', key: 'signal', help: 'URL کانکتور سئو سیگنال در Claude. اگر کلید داخل خود URL نیست، آن را از «حساب کاربری، API» در سئو سیگنال به شکل ایمیل:توکن بگذارید.', label: 'کلید API (ایمیل:توکن)', sample: 'you@example.com:token' },
  triboon: { title: 'تریبون (رسانهٔ رپورتاژ)', key: 'triboon', help: 'URL کانکتور تریبون در Claude. فقط جست‌وجوی رسانه خوانده می‌شود؛ سفارشی ثبت نمی‌شود. اگر وصل نشد، بخش رپورتاژ با کانکتور خود Claude هم کار می‌کند.', label: 'هدر احراز هویت (فقط اگر لازم است)', sample: 'Authorization: Bearer …' },
};

export function connections({ root, state, reload }) {
  root.replaceChildren(el('h1', { style: 'margin-bottom:.4rem' }, 'اتصال‌ها'),
    el('p', { cls: 'muted', style: 'margin-bottom:1rem' }, 'اتصال پیش از ذخیره آزمایش می‌شود. آدرس و کلید فقط روی همین سرور می‌مانند و دیگر در صفحه نمایش داده نمی‌شوند.'),
    el('div', { cls: 'two cards' }, Object.entries(SERVERS).map(([id, s]) => {
      const url = el('input', { type: 'password', dir: 'ltr', autocomplete: 'off', placeholder: 'https://…' });
      const header = el('input', { type: 'password', dir: 'ltr', autocomplete: 'off', placeholder: s.sample });
      const status = el('p', { cls: 'small' }, state[s.key] ? 'آدرس ذخیره شده است. برای تغییر، مقدار تازه بدهید.' : 'هنوز وصل نیست.');
      return el('section', { cls: 'panel form' }, el('h2', {}, s.title), el('p', { cls: 'muted small' }, s.help),
        el('label', {}, el('span', {}, 'آدرس MCP'), url), el('label', {}, el('span', {}, s.label), header), status,
        el('div', {}, el('button', { cls: 'btn main', onclick: busy(async () => {
          const result = await api('POST', `/api/connections/${id}`, { url: url.value, header: header.value });
          url.value = ''; header.value = '';
          await reload();
          status.className = 'small up';
          status.textContent = id === 'triboon' ? 'وصل شد.' : `وصل شد. ${num(result.sites)} سایت در این حساب دیده می‌شود.`;
          toast('اتصال ذخیره شد.');
        }) }, 'آزمایش و ذخیره')));
    })));
}
