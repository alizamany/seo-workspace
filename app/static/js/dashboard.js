import { ago, api, el, go, listing, num, pageLink, range, signed } from './core.js';
import { rankMap, trend } from './charts.js';
import { ranksPanel } from './ranks.js';
import { salesPanel } from './sales.js';

const change = (value, goodUp = true, suffix = '') => el('bdi', { cls: !value ? '' : (value > 0) === goodUp ? 'up' : 'down' }, signed(value, suffix));

export async function dashboard({ root, project, params, state }) {
  const { slug } = project, edit = state.user.role !== 'viewer';
  const data = await api('GET', `/api/projects/${slug}/dashboard?view=${encodeURIComponent(params.view || '')}`);
  if (data.empty) {
    return root.replaceChildren(el('section', { cls: 'panel' }, el('h2', {}, 'هنوز داده‌ای ذخیره نشده است'),
      el('p', { style: 'margin:.4rem 0 1rem' }, project.gsc ? 'دادهٔ سرچ کنسول را مستقیم از MarketMetrik بگیرید، یا خروجی JSON آن را از Claude وارد کنید.' : 'داشبورد کلیک، جایگاه و صفحه‌های رو به افت را از سرچ کنسول می‌خواند. اگر سایت بالاست، وصلش کنید؛ تا آن وقت با کلمات کلیدی و کیورد مپ جلو بروید.'),
      project.gsc ? el('button', { cls: 'btn main', onclick: () => go(slug, 'data') }, 'گرفتن داده') : el('button', { cls: 'btn main', onclick: () => go(slug, 'launch') }, 'وصل کردن سرچ کنسول')));
  }
  const view = data.view?.id || '';
  const open = (playbook, extra = {}) => go(slug, 'pack', { playbook, view, ...extra });
  const filters = { text: '', min: 0 };
  const lists = el('div');
  const cell = {
    page: { title: 'صفحه', raw: (r) => r.url || r.page, cell: (r) => pageLink(r.url || r.page, r.page_label || r.label) },
    query: (book, key = 'label') => ({ title: 'عبارت', raw: (r) => r[key], cell: (r) => (edit ? el('button', { cls: 'link q', title: 'باز کردن در پلی‌بوک', onclick: () => open(book, { query: r[key] }) }, el('bdi', {}, r[key])) : el('bdi', { cls: 'q' }, r[key])) }),
    n: (title, key) => ({ title, n: true, raw: (r) => r[key], cell: (r) => num(r[key]) }),
  };
  const clicks = [
    { title: 'کلیک', n: true, raw: (r) => r.clicks_cur, cell: (r) => el('bdi', { title: `دورهٔ قبل: ${num(r.clicks_prev)}` }, num(r.clicks_cur)) },
    { title: 'تغییر', n: true, raw: (r) => r.clicks_delta, cell: (r) => change(r.clicks_delta) },
    { title: 'جایگاه', n: true, raw: (r) => r.pos_cur, cell: (r) => el('span', {}, num(r.pos_cur), el('span', { cls: 'muted small' }, ` از ${num(r.pos_prev)}`)) },
  ];
  const hint = { title: 'سرنخ', raw: (r) => r.hint, cell: (r) => el('span', { cls: 'tag' }, r.hint) };
  const note = (kind) => {
    const source = data.sources[kind];
    return el('span', { cls: 'muted small' }, source ? (source.same_range ? ago(source.fetched_at) : `بازهٔ متفاوت: ${range(source.range)}`) : 'واکشی نشده');
  };
  // نبود داده با «موردی پیدا نشد» فرق دارد
  const panel = (title, kind, ...body) => el('section', { cls: 'panel' }, el('header', {}, el('h2', {}, title), note(kind)),
    ...(data.sources[kind] ? body : [el('p', { cls: 'muted' }, 'دادهٔ این بخش هنوز گرفته نشده است. ', el('button', { cls: 'link', onclick: () => go(slug, 'data') }, 'گرفتن داده'))]));
  const keep = (rows, impressions = (r) => r.impressions) => rows.filter((r) => {
    const text = [r.label, r.query, r.page_label, r.url, ...(r.pages || []).map((p) => p.label)].filter(Boolean).join(' ').toLowerCase();
    return text.includes(filters.text.toLowerCase()) && impressions(r) >= filters.min;
  });
  const either = (r) => Math.max(r.impr_cur, r.impr_prev);

  const draw = () => {
    const striking = keep(data.striking), cases = keep(data.cannibalization);
    const casesBox = el('div');
    let all = false;
    const drawCases = () => casesBox.replaceChildren(
      ...(all ? cases : cases.slice(0, 5)).map((c) => el('div', { cls: 'case' },
        el('div', { cls: 'row' }, el('button', { cls: 'link', onclick: () => open('cannibalization', { query: c.query }) }, el('strong', {}, el('bdi', {}, c.query))),
          el('span', { cls: `tag ${{ قوی: 'strong', متوسط: 'mid' }[c.strength] || ''}` }, c.strength), el('span', { cls: 'muted small' }, `${num(c.impressions)} نمایش`),
          c.variants.length > 1 && el('span', { cls: 'muted small' }, `${num(c.variants.length)} املای مختلف`)),
        c.pages.slice(0, 5).map((p) => el('div', { cls: 'share' }, pageLink(p.page, p.label),
          el('div', { cls: 'gauge' }, el('i', { style: `width:${Math.min(100, p.share)}%` })),
          el('span', {}, `${num(p.share)}٪، جایگاه ${num(p.position)}`))))),
      cases.length > 5 && el('button', { cls: 'link small', onclick: () => { all = !all; drawCases(); } }, all ? 'نمایش کمتر' : `نمایش هر ${num(cases.length)} مورد`) || '',
      cases.length ? '' : el('p', { cls: 'muted' }, 'موردی پیدا نشد.'));
    drawCases();
    lists.replaceChildren(
      el('div', { cls: 'two' },
        panel('صفحه‌های رو به افت', 'compare_page', listing([cell.page, ...clicks, hint], keep(data.pages.losers, either), { empty: 'صفحه‌ای با افت کلیک نیست.', name: `${slug}-losing-pages` })),
        panel('عبارت‌های رو به افت', 'compare_query', listing([cell.query('query-drop'), ...clicks, hint], keep(data.queries.losers, either), { empty: 'عبارتی با افت کلیک نیست.', name: `${slug}-losing-queries` }))),
      panel('عبارت‌های نزدیک صفحهٔ اول', 'opportunities',
        striking.length > 0 && el('p', { cls: 'muted small' }, 'هر نقطه یک عبارت است؛ راست‌تر یعنی جایگاه بهتر و بالاتر یعنی نمایش بیشتر. با انتخاب نقطه، بریف آن عبارت ساخته می‌شود.'),
        striking.length > 0 && el('div', { cls: 'plot' }, rankMap(striking, (r) => open('brief', { query: r.query, url: r.page }))),
        listing([cell.query('brief', 'query'), cell.page, cell.n('جایگاه', 'position'), cell.n('نمایش', 'impressions'), cell.n('کلیک', 'clicks'),
          { title: 'CTR', n: true, raw: (r) => r.ctr, cell: (r) => `${num(r.ctr, 2)}٪` }], striking, { empty: 'عبارتی در این محدوده نیست.', name: `${slug}-striking`, step: 6 })),
      el('div', { cls: 'two' },
        panel('هم‌خوری احتمالی', data.sources.query_page ? 'query_page' : 'opportunities', casesBox),
        panel('بیشترین نمایش بدون کلیک', data.sources.pages ? 'pages' : 'compare_page', listing([cell.page, cell.n('نمایش', 'impressions'), cell.n('جایگاه', 'position')], keep(data.zero_click), { empty: 'صفحه‌ای بدون کلیک با نمایش کافی نیست.', name: `${slug}-zero-click` }))),
      el('div', { cls: 'two' },
        panel('صفحه‌های رو به رشد', 'compare_page', listing([cell.page, ...clicks], keep(data.pages.winners, either), { empty: 'صفحه‌ای با رشد کلیک نیست.', name: `${slug}-winning-pages` })),
        panel('CTR پایین‌تر از میانهٔ سایت', 'opportunities', listing([cell.query('title-meta', 'query'), cell.n('جایگاه', 'position'), { title: 'CTR', n: true, raw: (r) => r.ctr, cell: (r) => `${num(r.ctr, 2)}٪` },
          { title: 'میانهٔ سایت', n: true, raw: (r) => r.site_median_ctr_at_position, cell: (r) => `${num(r.site_median_ctr_at_position, 2)}٪` }], keep(data.low_ctr), { empty: 'موردی پیدا نشد.', name: `${slug}-low-ctr` }))));
  };

  const totals = data.totals;
  const figure = (title, key, { good = true, pct = false, suffix = '' } = {}) => {
    const now = totals.current[key], before = totals.previous[key];
    const delta = pct ? (before ? ((now - before) / before) * 100 : null) : Math.round((now - before) * 100) / 100;
    return el('div', {}, el('span', { cls: 'muted' }, title), el('strong', {}, num(now, 2) + suffix), change(delta, good, pct ? '٪' : ''), el('span', { cls: 'muted small' }, ` از ${num(before, 2)}${suffix}`));
  };
  const chart = el('div', { cls: 'plot' });
  const drawChart = (metric) => chart.replaceChildren(trend(data.daily.current, data.daily.previous, metric));
  const hasDaily = data.daily.current.length > 0;
  if (hasDaily) drawChart('clicks');

  root.replaceChildren(
    el('div', { cls: 'row spread', style: 'margin-bottom:1rem' },
      el('div', { cls: 'row inline' }, data.views.length > 0 && el('select', { 'aria-label': 'بازهٔ مقایسه', onchange: (e) => go(slug, 'dashboard', { view: e.target.value }) },
        data.views.map((v) => el('option', { value: v.id, selected: v.id === view }, `${range(v.current)} در برابر ${range(v.previous)}`)))),
      el('div', { cls: 'row inline' },
        el('input', { type: 'search', placeholder: 'فیلتر صفحه یا عبارت', 'aria-label': 'فیلتر صفحه یا عبارت', oninput: (e) => { filters.text = e.target.value.trim(); draw(); } }),
        el('select', { 'aria-label': 'حداقل نمایش', onchange: (e) => { filters.min = +e.target.value; draw(); } }, [0, 100, 500, 1000, 5000].map((v) => el('option', { value: v }, v ? `نمایش از ${num(v)}` : 'هر تعداد نمایش'))))),
    project.sample ? el('div', { cls: 'notice' }, 'این پروژه دادهٔ ساختگی دارد و فقط برای آشنایی با ابزار است.') : '',
    totals ? el('div', { cls: 'figures' }, figure('کلیک', 'clicks', { pct: true }), figure('نمایش', 'impressions', { pct: true }), figure('CTR', 'ctr', { suffix: '٪' }), figure('میانگین جایگاه', 'position', { good: false })) : '',
    hasDaily ? el('section', { cls: 'panel' }, el('header', {}, el('h2', {}, 'روند روزانه'), el('div', { cls: 'row inline small' },
      el('span', { cls: 'key' }, el('i', { style: 'background:var(--accent)' }), 'دورهٔ فعلی'),
      data.daily.previous.length > 0 && el('span', { cls: 'key' }, el('i', { style: 'background:#8f8b7e' }), 'دورهٔ قبل'),
      el('select', { 'aria-label': 'سنجه', onchange: (e) => drawChart(e.target.value) }, el('option', { value: 'clicks' }, 'کلیک'), el('option', { value: 'impressions' }, 'نمایش')))), chart) : '',
    salesPanel(project, data.sales, view), ranksPanel(project, data.ranks), lists);
  draw();
}
