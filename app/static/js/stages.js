import { api, busy, el, field, go, toast } from './core.js';

/** پایان مسیر «از صفر»: سایت بالا آمده و سرچ کنسول به پروژه وصل می‌شود. */
export async function launch({ root, project, state, reload }) {
  const { slug } = project;
  if (project.gsc) {
    return root.replaceChildren(el('section', { cls: 'panel' }, el('h2', {}, 'سرچ کنسول به این پروژه وصل است'), el('p', { cls: 'muted', style: 'margin:.3rem 0 .9rem' }, 'سرچ کنسول با حدود دو روز تأخیر عدد می‌دهد؛ برای سایت تازه چند روز اول داشبورد خالی است.'),
      el('div', { cls: 'row' }, el('button', { cls: 'btn main', onclick: () => go(slug, 'data') }, 'گرفتن داده'), el('button', { cls: 'btn', onclick: () => go(slug, 'dashboard') }, 'دیدن داشبورد'))));
  }
  const before = el('section', { cls: 'panel' }, el('h2', {}, 'پیش از اتصال'), el('ol', { cls: 'todo' }, [['سایت روی دامنهٔ نهایی باز شود و صفحه‌ها noindex نباشند. ', el('button', { cls: 'link', onclick: () => go(slug, 'audit') }, 'ممیزی فنی'), ' همین‌ها و لینک‌های خراب را پیش از انتشار پیدا می‌کند.'], 'دامنه را در Google Search Console اضافه و مالکیتش را تأیید کنید.', 'نقشهٔ سایت (sitemap.xml) را در سرچ کنسول ثبت کنید.', 'حساب گوگلی که به MarketMetrik وصل است به این Property دسترسی داشته باشد.'].map((t) => el('li', {}, t))));
  if (state.user.role !== 'admin') return root.replaceChildren(before, el('div', { cls: 'notice' }, 'اتصال سرچ کنسول را مدیر ابزار انجام می‌دهد.'));
  const host = project.no_domain ? '' : project.site_url.replace(/^(sc-domain:|https?:\/\/)/, '').replace(/\/$/, '');
  const site = el('input', { dir: 'ltr', list: 'properties', value: host && `sc-domain:${host}`, placeholder: 'sc-domain:example.com' }), names = el('datalist', { id: 'properties' }), found = el('p', { cls: 'small muted' });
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
    const mine = host && sites.find((s) => s.replace(/^(sc-domain:|https?:\/\/)(www\.)?/, '').replace(/\/$/, '') === host);
    if (mine) site.value = mine;
    found.textContent = !host ? 'دامنه‌ای را که گرفته‌اید از فهرست انتخاب کنید یا بنویسید.' : mine ? 'این سایت در حساب سرچ کنسول شما پیدا شد.' : `«${host}» هنوز در حساب سرچ کنسول شما دیده نمی‌شود؛ اول آن را در سرچ کنسول اضافه کنید.`;
  } catch (error) { found.textContent = error.message; }
}
