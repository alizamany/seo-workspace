import { api, busy, el, go, num, toast } from './core.js';

export async function start({ root, project }) {
  const { mode, steps, plan } = await api('GET', `/api/projects/${project.slug}/workflow`);
  const next = steps.find((s) => !s.done);
  root.replaceChildren(!mode && el('div', { cls: 'notice' }, 'مسیر این پروژه مشخص نیست: از صفر شروع می‌شود یا بهینه‌سازی سایت موجود است؟ ', el('button', { cls: 'link', onclick: () => go(project.slug, 'intake') }, 'انتخاب مسیر')) || '',
  el('ol', { cls: 'steps' }, steps.map((s) => el('li', { cls: s.done ? 'done' : s === next ? 'next' : null },
    el('div', {}, el('strong', {}, s.title), el('p', { cls: 'muted small' }, s.why)),
    el('span', { cls: 'small' }, (s.done ? `انجام شد: ${s.state}` : s.state).replace(/\d+/g, (n) => num(+n))),
    el('button', { cls: `btn${s === next ? ' main' : ''}`, 'aria-label': `رفتن به ${s.title}`, onclick: () => go(project.slug, s.tab, s.playbook ? { playbook: s.playbook } : {}) }, s.done ? 'مرور' : 'شروع')))),
  plan === 'content-plan' ? el('p', {}, el('button', { cls: 'link', onclick: () => go(project.slug, 'pack', { playbook: plan }) }, 'ساخت برنامهٔ ۹۰روزه از همین داده‌ها')) : '');
}

const SERVERS = {
  marketmetrik: { title: 'MarketMetrik (سرچ کنسول)', key: 'mcp', help: 'همان URL کانکتور MarketMetrik در تنظیمات Connectors در Claude. مقایسهٔ دوره‌ای، فرصت‌ها و کوئری‌ها از اینجا می‌آید.', label: 'هدر احراز هویت (فقط اگر لازم است)', sample: 'Authorization: Bearer …' },
  seosignal: { title: 'سئو سیگنال (تحقیق کلمه)', key: 'signal', help: 'URL کانکتور سئو سیگنال در Claude. اگر کلید داخل خود URL نیست، آن را از «حساب کاربری، API» در سئو سیگنال به شکل ایمیل:توکن بگذارید.', label: 'کلید API (ایمیل:توکن)', sample: 'you@example.com:token' },
};

export function connections({ root, state, reload }) {
  root.replaceChildren(el('h1', { style: 'margin-bottom:.4rem' }, 'اتصال‌ها'),
    el('p', { cls: 'muted', style: 'margin-bottom:1rem' }, 'اتصال پیش از ذخیره آزمایش می‌شود. آدرس و کلید فقط روی همین سرور می‌مانند و دیگر در صفحه نمایش داده نمی‌شوند.'),
    el('div', { cls: 'two' }, Object.entries(SERVERS).map(([id, s]) => {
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
          status.textContent = `وصل شد. ${num(result.sites)} سایت در این حساب دیده می‌شود.`;
          toast('اتصال ذخیره شد.');
        }) }, 'آزمایش و ذخیره')));
    })));
}
