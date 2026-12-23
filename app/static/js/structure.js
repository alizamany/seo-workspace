import { ago, api, busy, csv, el, field, go, num, toast } from './core.js';
import { chooser } from './models.js';

const WAVES = [1, 2, 3];
const wave = (n) => `موج ${num(n)}`;
/** صفحه‌های لازم هر سایت که عبارت کلیدی ندارند: [نام، اسلاگ لاتین، اسلاگ به زبان سایت] */
const TRUST = {
  fa: [['درباره ما', 'about-us', 'درباره-ما'], ['تماس با ما', 'contact-us', 'تماس-با-ما'], ['شرایط و قوانین', 'terms', 'شرایط-و-قوانین']],
  de: [['Über uns', 'ueber-uns'], ['Kontakt', 'kontakt'], ['Impressum', 'impressum'], ['Datenschutz', 'datenschutz']],
  en: [['About us', 'about-us'], ['Contact', 'contact'], ['Privacy policy', 'privacy-policy']],
};
// ستون‌های انگلیسی برای تحویل به طراح و برنامه‌نویس
const SITE_CSV = (names) => Object.entries({
  page_title: (r) => r.title, url: (r) => r.label, parent_url: (r) => (r.parent ? names.get(r.parent).label : ''), level: (r) => r.depth, section: (r) => r.section, wave: (r) => r.wave,
  primary_keyword: (r) => r.clusters.map((c) => c.primary).join(' | '), secondary_keywords: (r) => r.clusters.flatMap((c) => c.keywords.slice(1)).join(' | '), search_volume: (r) => r.volume,
}).map(([title, raw]) => ({ title, raw }));

export async function structure({ root, project, state, params }) {
  const { slug } = project;
  const [data, { answers }] = await Promise.all([api('GET', `/api/projects/${slug}/structure`), api('GET', `/api/projects/${slug}/answers?playbook=site-structure`)]);
  const again = async () => { const y = scrollY; await structure({ root, project, state, params }); scrollTo(0, y); };
  const act = (action, body) => api('POST', `/api/projects/${slug}/structure/${action}`, body);
  const does = (work, message) => busy(async () => { const r = await work(); if (r === false) return; if (message) toast(typeof message === 'function' ? message(r) : message); await again(); });
  if (!data.clusters) {
    return root.replaceChildren(el('section', { cls: 'panel' }, el('p', {}, 'ساختار سایت از کیورد مپ ساخته می‌شود و هنوز خوشه‌ای نیست.'),
      el('button', { cls: 'btn main', style: 'margin-top:.6rem', onclick: () => go(slug, 'keywords', { step: params.step && 'keywords' }) }, 'افزودن کلمات')));
  }
  const { rows, issues } = data, byKey = new Map(rows.map((r) => [r.key, r]));
  const ask = () => go(slug, 'pack', { playbook: 'site-structure', step: params.step || (project.mode === 'new' && 'structure') });
  const names = (items) => `${items.slice(0, 10).map((i) => i.title || i.name || i).join('، ')}${items.length > 10 ? ` و ${num(items.length - 10)} مورد دیگر` : ''}`;
  const path = (r) => el('bdi', { cls: 'url small' }, r.label.replace(/^https?:\/\/[^/]+/, '') || '/');

  // ---------- چیزهایی که پیش از تأیید باید روشن شوند ----------
  const separate = (issue, c) => el('button', { cls: 'link', onclick: does(async () => {
    const url = prompt(`آدرس تازهٔ «${c.name}»`, `${issue.url.replace(/\/$/, '')}-2/`);
    return url === null ? false : act('save', { key: issue.key, cluster: c.id, url });
  }, 'آدرس جدا شد.') }, `آدرس جدا برای «${c.name}»`);
  const SHOW = {
    same_url: (i) => [[el('span', { cls: 'tag strong' }, 'لازم'), ` ${i.clusters.map((c) => `«${c.name}»`).join(' و ')} با هم آدرس `, el('bdi', { cls: 'url' }, i.url), ' را دارند. اگر یک صفحه جواب همه را می‌دهد، یکی‌شان کنید.'],
      [el('button', { cls: 'btn', onclick: does(() => api('POST', `/api/projects/${slug}/keywords/merge`, { ids: i.clusters.map((c) => c.id) }), (r) => `${num(r.merged)} خوشه در «${r.name}» یکی شد.`) }, 'یکی کردن'), i.clusters.slice(1).map((c) => separate(i, c))]],
    missing: (i) => [`${num(i.clusters.length)} خوشه ${i.late ? 'بعد از تأیید ساختار به کیورد مپ اضافه شده' : 'در جواب مدل نبود'} و ابزار جایشان را حدس زده است: ${names(i.clusters)}`,
      [el('button', { cls: 'btn', onclick: does(() => act('place', { ids: i.clusters.map((c) => c.id) }), 'جای این خوشه‌ها ثبت شد.') }, 'همین جا بمانند'),
        el('button', { cls: 'link', onclick: does(() => act('skip', { ids: i.clusters.map((c) => c.id), on: true }), 'این خوشه‌ها از ساختار و بریف‌ها کنار رفتند.') }, 'صفحه نمی‌خواهند')]],
    lost_parent: (i) => [['والد ', names(i.titles), ' آدرس ', el('bdi', { cls: 'url' }, i.url), ' است، ولی خود این صفحه در ساختار نیست.'],
      [el('button', { cls: 'btn', onclick: does(() => act('add', { url: i.url, title: i.url.replace(/\/$/, '').split('/').pop().replace(/-/g, ' '), section: 'دسته' }), 'صفحه اضافه شد؛ نامش را در درخت بازبینی کنید.') }, 'افزودن این صفحه')]],
    late_parent: (i) => [`«${i.title}» در ${wave(i.wave)} است، ولی زیرصفحه‌اش در ${wave(i.need)} ساخته می‌شود.`, [el('button', { cls: 'btn', onclick: does(() => act('save', { key: i.key, wave: i.need }), 'موج صفحه عوض شد.') }, `بردن به ${wave(i.need)}`)]],
    deep: (i) => [`${num(i.pages.length)} صفحه بیش از سه کلیک از صفحهٔ اصلی فاصله دارد: ${names(i.pages)}`],
    mixed_slugs: (i) => [`آدرس‌ها یکدست نیستند. بیشتر اسلاگ‌ها ${i.latin ? 'غیرلاتین‌اند، ولی این‌ها لاتین‌اند' : 'لاتین‌اند، ولی این‌ها نیستند'}: ${names(i.pages)}`],
  };
  const open = issues.length > 0 && el('section', { cls: 'panel' }, el('h2', {}, issues.every((i) => ['deep', 'mixed_slugs'].includes(i.type)) ? 'پیشنهاد برای بهتر شدن ساختار' : data.approved ? 'این‌ها را روشن کنید' : 'پیش از تأیید، این‌ها را روشن کنید'),
    el('ul', { cls: 'decide' }, issues.map((i) => { const [text, buttons] = SHOW[i.type](i); return el('li', {}, el('p', {}, text), buttons && el('div', { cls: 'row' }, buttons)); })));

  // ---------- درخت ----------
  const kids = (key) => rows.filter((r) => r.parent === key);
  const under = (r, key) => { for (let k = r.key; k; k = byKey.get(k).parent) if (k === key) return true; return false; };
  const parents = (current, own) => el('select', {}, rows.filter((r) => !own || !under(r, own)).map((r) => el('option', { value: r.key, selected: r.key === current }, `${'\u00a0\u00a0\u00a0'.repeat(r.depth)}${r.title}`)));
  const sections = (current) => el('select', {}, data.sections.map((s) => el('option', { value: s, selected: s === current }, s)));
  const editor = (r) => {
    const input = { title: el('input', { value: r.title }), url: el('input', { dir: 'ltr', value: r.label }), section: sections(r.section), parent: parents(r.parent, r.key) };
    return el('div', { cls: 'edit form' }, r.clusters.map((c) => el('p', { cls: 'small' }, `عبارت‌ها: ${c.keywords.join('، ')}${c.count > c.keywords.length ? ` و ${num(c.count - c.keywords.length)} عبارت دیگر` : ''}`)),
      el('div', { cls: 'pair' }, field('نام صفحه در منو', input.title), field(kids(r.key).length ? 'آدرس (مسیر زیرصفحه‌ها هم همراهش عوض می‌شود)' : 'آدرس', input.url)), el('div', { cls: 'pair' }, field('صفحهٔ والد', input.parent), field('نوع صفحه', input.section)),
      el('div', { cls: 'row' }, el('button', { cls: 'btn main', onclick: does(() => act('save', { key: r.key, title: input.title.value, section: input.section.value,
        ...(input.url.value.trim() !== r.label && { url: input.url.value }), ...(input.parent.value !== r.parent && { parent: input.parent.value }) }), (x) => (x.moved ? `صفحه ذخیره شد و آدرس ${num(x.moved)} زیرصفحه هم عوض شد.` : 'صفحه ذخیره شد.')) }, 'ذخیرهٔ صفحه'),
      r.extra ? el('button', { cls: 'link', onclick: does(() => act('drop', { key: r.key }), 'صفحه از ساختار حذف شد.') }, 'حذف از ساختار')
        : el('button', { cls: 'link', onclick: does(() => act('skip', { ids: r.clusters.map((c) => c.id), on: true }), 'این خوشه از ساختار و بریف‌ها کنار رفت.') }, 'این خوشه صفحه نمی‌خواهد')));
  };
  const text = el('input', { placeholder: 'فیلتر نام، آدرس یا عبارت', 'aria-label': 'فیلتر ساختار' });
  const only = el('select', { 'aria-label': 'موج' }, el('option', { value: '' }, 'همهٔ موج‌ها'), WAVES.map((n) => el('option', { value: n }, wave(n))));
  const box = el('div'), closed = new Set();
  const fold = el('button', { cls: 'link small', onclick: () => { const all = rows.filter((r) => r.depth > 0 && kids(r.key).length); if (closed.size) closed.clear(); else all.forEach((r) => closed.add(r.key)); draw(); } });
  function draw() {
    const word = text.value.trim(), filtering = Boolean(word || only.value);
    const hit = (r) => (!only.value || r.wave === +only.value) && `${r.title} ${r.label} ${r.clusters.map((c) => c.keywords.join(' ')).join(' ')}`.includes(word);
    // والد صفحه‌های پیداشده کم‌رنگ می‌ماند تا جای صفحه در درخت معلوم باشد
    const keep = new Set(), found = filtering ? rows.filter(hit) : rows;
    for (const r of found) for (let k = r.key; k; k = byKey.get(k).parent) keep.add(k);
    const hiddenBy = (r) => { for (let k = r.parent; k; k = byKey.get(k).parent) if (closed.has(k)) return true; return false; };
    const shown = rows.filter((r) => keep.has(r.key) && (filtering || !hiddenBy(r)));
    fold.textContent = closed.size ? 'باز کردن همهٔ شاخه‌ها' : 'بستن شاخه‌ها';
    fold.hidden = filtering || !rows.some((r) => r.depth > 1);
    box.replaceChildren(found.length ? el('div', { cls: 'table map pages-tree' }, el('table', {}, el('thead', {}, el('tr', {}, ['صفحه', 'آدرس', 'نوع', 'حجم', 'موج ساخت'].map((h) => el('th', { scope: 'col' }, h)))),
      el('tbody', {}, shown.flatMap((r) => {
        const inside = kids(r.key).length, fixed = r.key === '/' && r.extra;
        const detail = el('tr', { hidden: true }, el('td', { colspan: 5 }));
        const name = fixed ? el('strong', {}, r.title) : el('button', { cls: 'link', 'aria-expanded': 'false', onclick: () => {
          if (!detail.firstChild.firstChild) detail.firstChild.append(editor(r));
          detail.hidden = !detail.hidden; name.setAttribute('aria-expanded', String(!detail.hidden));
        } }, r.title);
        const words = r.clusters.length ? r.clusters.flatMap((c) => c.keywords).filter((k) => k !== r.title).slice(0, 3).join('، ') : fixed ? '' : 'بدون عبارت کلیدی';
        const when = el('select', { 'aria-label': `موج ${r.title}`, onchange: async (e) => {
          try { await act('save', { key: r.key, wave: e.target.value }); toast('موج صفحه عوض شد.'); await again(); } catch (error) { toast(error.message); }
        } }, WAVES.map((n) => el('option', { value: n, selected: n === r.wave }, wave(n))));
        return [el('tr', { cls: filtering && !found.includes(r) ? 'dim' : null }, el('td', { cls: 'leaf', style: `--d:${r.depth}` }, el('div', {},
          el('div', {}, name, inside > 0 && r.depth > 0 && !filtering && el('button', { cls: 'pick fold', 'aria-expanded': String(!closed.has(r.key)), 'aria-label': `زیرصفحه‌های ${r.title}`, onclick: () => { if (!closed.delete(r.key)) closed.add(r.key); draw(); } }, closed.has(r.key) ? `${num(inside)} زیرصفحه +` : `${num(inside)} زیرصفحه −`)),
          words && el('div', { cls: 'muted small' }, words))),
        el('td', { cls: 'goal' }, path(r), r.exists && el('div', { cls: 'muted small' }, 'موجود')), el('td', {}, r.section), el('td', { cls: 'n' }, num(r.volume)), el('td', {}, fixed ? wave(r.wave) : when)), detail];
      })))) : el('p', { cls: 'muted' }, 'صفحه‌ای با این فیلتر پیدا نشد.'));
  }
  [text, only].forEach((i) => i.addEventListener('input', draw));
  draw();

  // ---------- صفحه‌های بدون عبارت ----------
  const mine = rows.filter((r) => r.clusters.length && r.key !== '/'), latin = mine.filter((r) => /^[\x20-\x7e]*$/.test(r.key)).length > mine.length / 2;
  const trust = (TRUST[project.language] || TRUST.en).map(([title, en, own]) => ({ title, url: `/${latin || !own ? en : own}/`, all: [en, own] })).filter((t) => !rows.some((r) => r.title === t.title || t.all.some((s) => s && r.key === `/${s}/`)));
  const extra = { title: el('input'), url: el('input', { dir: 'ltr', placeholder: '/services/' }), section: sections('سایر'), parent: parents('/') };
  const more = el('details', { style: 'margin-top:1rem' }, el('summary', {}, 'افزودن صفحه‌ای که عبارت کلیدی ندارد'), el('div', { cls: 'form', style: 'margin-top:.7rem' },
    trust.length > 0 && el('div', { cls: 'pills' }, trust.map((t) => el('button', { cls: 'pick', onclick: does(() => act('add', { title: t.title, url: t.url, section: 'سایر', wave: 1 }), `«${t.title}» اضافه شد.`) }, `+ ${t.title}`))),
    el('div', { cls: 'pair' }, field('نام صفحه', extra.title), field('آدرس', extra.url)), el('div', { cls: 'pair' }, field('صفحهٔ والد', extra.parent), field('نوع صفحه', extra.section)),
    el('div', {}, el('button', { cls: 'btn', onclick: does(() => act('add', { title: extra.title.value, url: extra.url.value, section: extra.section.value, parent: extra.parent.value }), 'صفحه اضافه شد.') }, 'افزودن صفحه'))));

  const begin = !data.started && el('section', { cls: 'panel tidy' }, el('h2', {}, 'ساختار را چطور بسازیم؟'),
    el('p', { cls: 'muted small' }, `درخت پایین پیشنهاد خود ابزار از روی ${num(data.clusters)} خوشهٔ کیورد مپ است: دسته‌های اصلی در موج ۱، زیردسته‌ها در موج ۲ و مقاله‌ها در موج ۳.`),
    data.clusters < 15 && el('p', { cls: 'small few' }, `کیورد مپ فقط ${num(data.clusters)} خوشه دارد و ساختار هر سایتی از روی آن کوچک درمی‌آید. پیش از ساختن، عبارت‌های بیشتری اضافه کنید: `, el('button', { cls: 'link', onclick: () => go(slug, 'keywords', { step: 'keywords' }) }, 'تحقیق کلمه'), ' یا ', el('button', { cls: 'link', onclick: () => go(slug, 'keywords', { step: 'rivals' }) }, 'کلمات رقبا')),
    el('div', { cls: 'two' },
      el('div', {}, el('h3', {}, 'با مدل زبانی (پیشنهاد ما)'), el('p', { cls: 'small' }, 'دسته‌بندی و آدرس‌ها را با شناخت کسب‌وکار می‌چیند و منو، لینک داخلی و چک‌لیست فنی هم می‌دهد. جوابش را که برگردانید، همین درخت ساخته می‌شود.'), chooser('ساختن', ask)),
      el('div', {}, el('h3', {}, 'دستی'), el('p', { cls: 'small' }, 'از درخت پایین شروع کنید: روی نام هر صفحه بزنید و نام، آدرس یا والدش را عوض کنید. آخر کار «تأیید ساختار» را بزنید.'))));
  const waiting = !data.approved || issues.some((i) => i.type === 'missing');
  const count = (n) => rows.filter((r) => r.wave === n).length;
  const answer = answers[0] && (() => {
    const body = el('div', { cls: 'answer preview' });
    body.innerHTML = answers[0].html; // render_html.py همهٔ متن را escape می‌کند
    return el('details', { cls: 'panel' }, el('summary', {}, el('strong', {}, 'منو، لینک داخلی و چک‌لیست فنی'), el('span', { cls: 'muted small' }, ` از جواب ذخیره‌شدهٔ مدل، ${ago(answers[0].at)}`)), body);
  })();
  const put = data.skipped.length > 0 && el('details', { cls: 'panel' }, el('summary', {}, `${num(data.skipped.length)} خوشه صفحه نمی‌گیرد`),
    el('ul', { cls: 'decide' }, data.skipped.map((c) => el('li', {}, el('p', {}, c.name, c.volume ? el('span', { cls: 'muted small' }, ` حجم ${num(c.volume)}`) : ''), el('div', { cls: 'row' }, el('button', { cls: 'link', onclick: does(() => act('skip', { ids: [c.id], on: false }), `«${c.name}» به ساختار برگشت.`) }, 'برگرداندن به ساختار'))))));
  root.replaceChildren(begin || '', open || '', el('section', { cls: 'panel' },
    el('header', {}, el('div', {}, el('h2', {}, 'درخت سایت'), el('p', { cls: 'muted small' }, `${num(rows.length)} صفحه: ${WAVES.map((n) => `${num(count(n))} در ${wave(n)}`).join('، ')}.${waiting ? '' : ' این ساختار تأیید شده است.'}`)),
      el('div', { cls: 'row' }, el('button', { cls: 'link small', onclick: () => csv(`${slug}-site-structure`, SITE_CSV(byKey), rows) }, 'خروجی CSV'), !begin && el('button', { cls: 'btn', onclick: ask }, 'بازبینی با مدل'),
        waiting && el('button', { cls: 'btn main', onclick: does(() => act('approve'), (r) => `ساختار با ${num(r.pages)} صفحه تأیید شد.`) }, 'تأیید ساختار'))),
    el('div', { cls: 'row inline', style: 'margin-bottom:.7rem' }, text, only, fold), box, more), put || '', answer || '');
}
