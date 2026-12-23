import { ago, api, busy, copy, el, field, go, num, range, table, toast } from './core.js';

const KINDS = { compare_page: 'مقایسهٔ صفحات', compare_query: 'مقایسهٔ عبارت‌ها', opportunities: 'فرصت‌ها', query_page: 'عبارت و صفحه', pages: 'صفحه‌ها', daily: 'روند روزانه', keyword: 'یک عبارت' };
const SOURCES = { mcp: 'MCP', import: 'ورود دستی', file: 'فایل پوشه', sample: 'ساختگی' };

export async function data({ root, project, state }) {
  const { slug } = project;
  const { snapshots } = await api('GET', `/api/projects/${slug}/snapshots`);
  const days = el('select', {}, [7, 28, 90].map((d) => el('option', { value: d, selected: d === 28 }, `${num(d)} روز اخیر`)));
  const compare = el('select', {}, el('option', { value: 'previous' }, 'دورهٔ قبل'), el('option', { value: 'year' }, 'همین دوره در سال قبل'));
  const force = el('input', { type: 'checkbox' });
  const log = el('div', { 'aria-live': 'polite' });

  const run = busy(async () => {
    const jobs = Object.entries(state.jobs);
    const bar = el('i', { style: 'width:0' }), lines = el('ul', { cls: 'small' });
    log.replaceChildren(el('div', { cls: 'progress' }, bar), lines);
    let failed = 0;
    for (const [index, [job, title]] of jobs.entries()) {
      const line = el('li', {}, `${title}: در حال گرفتن`);
      lines.append(line);
      try {
        const result = await api('POST', `/api/projects/${slug}/fetch`, { job, days: days.value, compare: compare.value, force: force.checked });
        line.textContent = `${title}: ${result.from_cache ? `از کش (${ago(result.fetched_at)})` : 'گرفته شد'}${result.warnings.length ? `. هشدار: ${result.warnings.join('، ')}` : ''}`;
      } catch (error) {
        failed += 1;
        line.className = 'down';
        line.textContent = `${title}: ${error.message}`;
      }
      bar.style.width = `${((index + 1) / jobs.length) * 100}%`;
    }
    if (failed < jobs.length) log.append(el('button', { cls: 'btn main', onclick: () => go(slug) }, 'دیدن داشبورد'));
    toast(failed ? `${num(failed)} مورد ناموفق بود.` : 'داده‌ها به‌روز شد.');
  });

  const text = el('textarea', { rows: 6, dir: 'ltr', placeholder: '{ "site_url": "…" }' });
  const imported = el('div', { cls: 'small' });
  const importNow = busy(async () => {
    const result = await api('POST', `/api/projects/${slug}/import`, { text: text.value });
    if (result.saved.length && !result.errors.length) { toast(`${num(result.saved.length)} خروجی ذخیره شد.`); return go(slug); }
    imported.replaceChildren(result.saved.length ? el('p', {}, `ذخیره شد: ${result.saved.map((k) => KINDS[k]).join('، ')}`) : '', ...result.errors.map((e) => el('p', { cls: 'down' }, e)));
  });

  root.replaceChildren(
    project.sample ? el('div', { cls: 'notice' }, 'پروژهٔ نمونه به MCP وصل نمی‌شود. برای دادهٔ واقعی یک پروژهٔ تازه بسازید.') : el('div', { cls: 'two' },
      el('section', { cls: 'panel form' }, el('h2', {}, 'گرفتن مستقیم از MarketMetrik'),
        state.mcp ? [el('div', { cls: 'pair' }, field('بازه', days), field('مقایسه با', compare)),
          el('label', { cls: 'row' }, force, 'کش را نادیده بگیر و دوباره بگیر'),
          el('div', {}, el('button', { cls: 'btn main', onclick: run }, 'گرفتن داده')), log]
          : el('div', { cls: 'notice' }, 'اتصال مستقیم تنظیم نشده است. فایل ', el('bdi', {}, '.env.example'), ' را با نام ', el('bdi', {}, '.env'), ' کپی کنید و ', el('bdi', {}, 'MARKETMETRIK_MCP_URL'), ' را پر کنید. تا آن زمان از ورود دستی استفاده کنید.')),
      el('section', { cls: 'panel form' }, el('h2', {}, 'ورود دستی از Claude'),
        el('ol', { style: 'margin:0;padding-inline-start:1.3rem' },
          el('li', {}, el('button', { cls: 'link', onclick: busy(async () => {
            const { prompt } = await api('GET', `/api/projects/${slug}/claude-prompt?days=${days.value}&compare=${compare.value}`);
            await copy(prompt); toast('درخواست کپی شد.');
          }) }, 'کپی درخواست آماده'), ' و اجرای آن در Claude با کانکتور MarketMetrik'),
          el('li', {}, 'چسباندن پاسخ یا انتخاب فایل JSON')),
        text, el('input', { type: 'file', accept: '.json,.txt,.md', 'aria-label': 'فایل JSON', onchange: async (e) => { if (e.target.files[0]) text.value = await e.target.files[0].text(); } }),
        el('div', {}, el('button', { cls: 'btn main', onclick: importNow }, 'ذخیره در پروژه')), imported)),
    el('section', { cls: 'panel' }, el('header', {}, el('h2', {}, 'اسنپ‌شات‌های ذخیره‌شده'), el('bdi', { cls: 'muted small ltr' }, `projects/${slug}/snapshots/`)),
      snapshots.length ? table([{ title: 'نوع', cell: (s) => KINDS[s.kind] + (s.query ? `: ${s.query}` : '') }, { title: 'بازه', cell: (s) => range(s.range) },
        { title: 'منبع', cell: (s) => SOURCES[s.source] || s.source }, { title: 'زمان ذخیره', cell: (s) => el('span', { title: s.fetched_at }, ago(s.fetched_at)) },
        { title: 'فایل', cell: (s) => el('bdi', { cls: 'url small' }, s.file) }], snapshots) : el('p', { cls: 'muted' }, 'هنوز فایلی ذخیره نشده است.')));
}
