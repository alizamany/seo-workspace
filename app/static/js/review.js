import { ago, api, busy, el, field, go, num, pageLink, range, signed, table, toast } from './core.js';
import { trend } from './charts.js';

const LEVEL = { bad: ['مشکل', 'strong'], warn: ['بررسی شود', 'mid'], info: ['وضعیت', ''], good: ['فرصت یا رشد', ''] };

/** رقم‌ها فارسی می‌شوند، مگر متن آدرس یا تاریخ داشته باشد. */
const digits = (text) => (/\d-\d|[a-z]\//i.test(text) ? text : text.replace(/\d+(\.\d+)?/g, (n) => num(+n, 2)));

export const findings = (report) => el('ul', { cls: 'findings' }, report.findings.map((f) => el('li', {}, el('span', { cls: `tag ${LEVEL[f.level][1]}` }, LEVEL[f.level][0]),
  el('div', {}, el('strong', {}, digits(f.title)), f.meaning && el('p', {}, f.meaning), f.action && el('p', {}, el('b', {}, 'کار بعدی: '), f.action), el('p', { cls: 'small muted' }, digits(f.evidence))))));

export async function review({ root, project, state }) {
  const { slug } = project;
  const data = await api('GET', `/api/projects/${slug}/review`);
  const again = () => review({ root, project, state });
  const act = (action, body) => api('POST', `/api/projects/${slug}/review/${action}`, body);
  const live = state.mcp && project.gsc && !project.sample;
  const baseline = el('select', {}, Object.entries(data.baselines).map(([k, v]) => el('option', { value: k, selected: k === (data.baselines.start ? 'start' : 'previous') }, v)));
  const lines = el('textarea', { rows: 3, dir: 'auto', placeholder: '/shop/example/ | افت کلیک از مهر' });
  const progress = el('span', { cls: 'small', 'aria-live': 'polite' });
  const add = async (text) => {
    const result = await act('add', { text });
    toast(result.skipped.length ? `این آدرس‌ها از سایت همین پروژه نیستند: ${result.skipped.join('، ')}` : `${num(result.added)} صفحه اضافه شد.`);
    await again();
  };
  const fetchAll = busy(async () => {
    const failed = [];
    for (const [i, page] of data.pages.entries()) {
      progress.textContent = `${num(i + 1)} از ${num(data.pages.length)}`;
      try { await act('fetch', { url: page.url, baseline: baseline.value }); } catch (error) { failed.push(error.message); }
    }
    await again();
    toast(failed.length ? `${num(failed.length)} صفحه خوانده نشد: ${failed[0]}` : 'بررسی صفحه‌ها کامل شد.');
  });

  const compare = [{ title: 'عبارت', cell: (r) => el('bdi', {}, r.label) }, { title: 'کلیک', n: 1, cell: (r) => num(r.clicks_cur) }, { title: 'تغییر', n: 1, cell: (r) => signed(r.clicks_delta) },
    { title: 'نمایش', n: 1, cell: (r) => num(r.impr_cur) }, { title: 'جایگاه', n: 1, cell: (r) => el('span', {}, num(r.pos_cur), el('span', { cls: 'muted small' }, ` از ${num(r.pos_prev)}`)) }];
  const card = (page) => {
    const r = page.report;
    const figure = (title, key, suffix = '') => el('div', {}, el('span', { cls: 'muted small' }, title), el('strong', {}, `${num(r.current[key])}${r.current[key] === null ? '' : suffix}`), el('span', { cls: 'small muted' }, `قبل: ${num(r.previous[key])}`));
    return el('section', { cls: 'panel' }, el('header', {}, el('h2', {}, pageLink(page.url, page.label)), el('div', { cls: 'row' },
      live && el('button', { cls: `btn${r ? '' : ' main'}`, onclick: busy(async () => { await act('fetch', { url: page.url, baseline: baseline.value }); await again(); }) }, r ? 'بررسی دوباره' : 'بررسی این صفحه'),
      r && el('button', { cls: 'btn pack', onclick: () => go(slug, 'pack', { playbook: 'page-review', url: page.url }) }, page.answered ? 'دیدن برنامهٔ اصلاح' : 'گرفتن برنامهٔ اصلاح'),
      el('button', { cls: 'link small', onclick: busy(async () => { await act('remove', { url: page.url }); await again(); }) }, 'حذف از فهرست'))),
    page.note && el('p', {}, `شرح مشکل: ${page.note}`),
    !r ? el('p', { cls: 'muted' }, 'هنوز بررسی نشده است.') : [
      el('p', { cls: 'muted small' }, `${range(r.span.current)}، در مقایسه با ${range(r.span.previous)} (${ago(r.at)})`),
      el('div', { cls: 'figures flat' }, figure('کلیک', 'clicks'), figure('نمایش', 'impressions'), figure('CTR', 'ctr', '٪'), figure('جایگاه', 'position')),
      findings(r),
      r.weeks.length > 1 && [el('h3', {}, 'کلیک هفتگی'), el('div', { cls: 'plot' }, trend(r.weeks, [], 'clicks', data.work_started && { date: data.work_started, label: 'شروع کار سئو' }))],
      el('details', {}, el('summary', {}, 'عبارت‌های این صفحه'), el('div', { cls: 'two', style: 'margin-top:.6rem' },
        [['رو به افت', r.losers], ['جایگاه ۴ تا ۲۰', r.near]].map(([title, rows]) => el('div', {}, el('h3', {}, title), rows.length ? table(compare, rows.slice(0, 15)) : el('p', { cls: 'muted' }, 'موردی نیست.'))))),
      r.index.inspection_link && el('p', { cls: 'small', style: 'margin-top:.6rem' }, el('a', { href: r.index.inspection_link, target: '_blank', rel: 'noreferrer' }, 'باز کردن در سرچ کنسول'))]);
  };

  root.replaceChildren(
    !live && el('div', { cls: 'notice' }, project.sample ? 'پروژهٔ نمونه به سرچ کنسول وصل نیست.' : !project.gsc ? 'این پروژه سرچ کنسول ندارد. اگر دسترسی گرفته‌اید، در «زمینه و قوانین» آن را روشن کنید.' : ['MarketMetrik وصل نیست. ', el('a', { href: '#/connections' }, 'اتصال MarketMetrik')]) || '',
    el('section', { cls: 'panel form' }, el('h2', {}, 'صفحه‌های مشکل‌دار'), field('هر سطر یک آدرس؛ شرح مشکل را بعد از | بنویسید', lines),
      data.losing.length > 0 && el('div', { cls: 'small' }, 'بیشترین افت در داشبورد: ', data.losing.map((p) => el('button', { cls: 'link', style: 'margin-inline-end:.9rem', title: 'افزودن به فهرست', onclick: busy(() => add(p.url)) }, el('bdi', { cls: 'url' }, p.label), ` (${signed(p.delta)})`))),
      el('div', { cls: 'row inline' }, el('button', { cls: 'btn', onclick: busy(() => add(lines.value)) }, 'افزودن به فهرست'),
        live && data.pages.length > 0 && [el('label', { cls: 'row' }, 'مقایسه با', baseline), el('button', { cls: 'btn main', onclick: fetchAll }, 'بررسی همهٔ صفحه‌ها'), progress])),
    ...data.pages.map(card));
}
