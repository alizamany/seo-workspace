import { api, busy, el, field, go, listing, num, toast } from './core.js';
import { openBrief } from './flow.js';

/** بریف‌ها پشت سر هم: خوشهٔ بعدی بالای صفحه است و بقیه در فهرست. */
export async function briefs({ root, project }) {
  const { slug } = project;
  const { items } = await api('GET', `/api/projects/${slug}/briefs`);
  if (!items.length) {
    return root.replaceChildren(el('section', { cls: 'panel' }, el('p', {}, 'بریف‌ها از روی خوشه‌های کیورد مپ ساخته می‌شوند و هنوز خوشه‌ای نیست.'),
      el('button', { cls: 'btn main', style: 'margin-top:.6rem', onclick: () => go(slug, 'keywords', { step: 'keywords' }) }, 'افزودن کلمات')));
  }
  const next = items.find((b) => !b.ready), path = (b) => b.target_label.replace(/^https?:\/\/[^/]+/, '') || '/';
  root.replaceChildren(
    next ? el('section', { cls: 'panel spot' }, el('div', {}, el('p', { cls: 'muted small' }, 'بریف بعدی'), el('h2', {}, next.name),
      el('p', { cls: 'small' }, `${next.section}، ${next.work_type}${next.wave ? `، موج ${num(next.wave)}` : ''}${next.volume === null ? '' : `، حجم ماهانه ${num(next.volume)}`}، `, el('bdi', { cls: 'url' }, path(next)))),
    el('button', { cls: 'btn main', onclick: () => openBrief(slug, next) }, 'ساخت این بریف'))
      : el('div', { cls: 'notice' }, 'برای همهٔ خوشه‌ها بریف ساخته شده است.'),
    el('section', { cls: 'panel' }, el('header', {}, el('div', {}, el('h2', {}, 'همهٔ بریف‌ها'), el('p', { cls: 'muted small' }, 'خوشه‌های تأییدشده اول می‌آیند. ترتیب بقیه را موج ساخت و اولویت کیورد مپ تعیین می‌کند.'))),
      listing([{ title: 'خوشه', raw: (b) => b.name, cell: (b) => b.name }, { title: 'نوع صفحه', raw: (b) => b.section, cell: (b) => b.section }, { title: 'صفحهٔ هدف', raw: (b) => b.target_label, cell: (b) => el('bdi', { cls: 'url small' }, path(b)) },
        ...(items.some((b) => b.wave) ? [{ title: 'موج ساخت', raw: (b) => b.wave, cell: (b) => (b.wave ? num(b.wave) : '–') }] : []),
        { title: 'حجم ماهانه', n: 1, raw: (b) => b.volume, cell: (b) => num(b.volume) }, { title: 'وضعیت', raw: (b) => b.status, cell: (b) => (b.ready ? el('span', { cls: 'up' }, b.status) : b.status) },
        { title: '', cell: (b) => el('button', { cls: 'btn', 'aria-label': `${b.ready ? 'دیدن' : 'ساخت'} بریف ${b.name}`, onclick: () => openBrief(slug, b) }, b.ready ? 'دیدن' : 'ساخت') }], items, { empty: '', name: `${slug}-briefs`, step: 25 })));
}

/** پایان مسیر «از صفر»: سایت بالا آمده و سرچ کنسول به پروژه وصل می‌شود. */
export async function launch({ root, project, state, reload }) {
  const { slug } = project;
  if (project.gsc) {
    return root.replaceChildren(el('section', { cls: 'panel' }, el('h2', {}, 'سرچ کنسول به این پروژه وصل است'), el('p', { cls: 'muted', style: 'margin:.3rem 0 .9rem' }, 'سرچ کنسول با حدود دو روز تأخیر عدد می‌دهد؛ برای سایت تازه چند روز اول داشبورد خالی است.'),
      el('div', { cls: 'row' }, el('button', { cls: 'btn main', onclick: () => go(slug, 'data') }, 'گرفتن داده'), el('button', { cls: 'btn', onclick: () => go(slug, 'dashboard') }, 'دیدن داشبورد'))));
  }
  const before = el('section', { cls: 'panel' }, el('h2', {}, 'پیش از اتصال'), el('ol', { cls: 'todo' }, ['سایت روی دامنهٔ نهایی باز شود و صفحه‌ها noindex نباشند.', 'دامنه را در Google Search Console اضافه و مالکیتش را تأیید کنید.', 'نقشهٔ سایت (sitemap.xml) را در سرچ کنسول ثبت کنید.', 'حساب گوگلی که به MarketMetrik وصل است به این Property دسترسی داشته باشد.'].map((t) => el('li', {}, t))));
  if (state.user.role !== 'admin') return root.replaceChildren(before, el('div', { cls: 'notice' }, 'اتصال سرچ کنسول را مدیر ابزار انجام می‌دهد.'));
  const host = project.site_url.replace(/^(sc-domain:|https?:\/\/)/, '').replace(/\/$/, '');
  const site = el('input', { dir: 'ltr', list: 'properties', value: `sc-domain:${host}` }), names = el('datalist', { id: 'properties' }), found = el('p', { cls: 'small muted' });
  root.replaceChildren(before, el('section', { cls: 'panel form' }, el('h2', {}, 'اتصال سرچ کنسول'), field('Property در سرچ کنسول', site), names, found,
    el('div', {}, el('button', { cls: 'btn main', onclick: busy(async () => {
      await api('PUT', `/api/projects/${slug}`, { gsc: 'yes', site_url: site.value });
      await reload();
      toast('سرچ کنسول وصل شد. دادهٔ سایت را از همین‌جا بگیرید.');
      go(slug, 'data');
    }) }, 'وصل کردن سرچ کنسول'))));
  if (!state.mcp) return found.replaceChildren('MarketMetrik وصل نیست و بدون آن داده‌ای نمی‌آید. ', el('a', { href: '#/connections' }, 'اتصال MarketMetrik'));
  try {
    const sites = (await api('GET', '/api/sites')).sites.filter((s) => s.permission !== 'siteUnverifiedUser').map((s) => s.site_url);
    names.replaceChildren(...sites.map((s) => el('option', { value: s })));
    const mine = sites.find((s) => s.replace(/^(sc-domain:|https?:\/\/)(www\.)?/, '').replace(/\/$/, '') === host);
    if (mine) site.value = mine;
    found.textContent = mine ? 'این سایت در حساب سرچ کنسول شما پیدا شد.' : `«${host}» هنوز در حساب سرچ کنسول شما دیده نمی‌شود؛ اول آن را در سرچ کنسول اضافه کنید.`;
  } catch (error) { found.textContent = error.message; }
}
