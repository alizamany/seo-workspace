import { ago, api, approve as confirmed, busy, copy, digits, el, field, go, num, toast } from './core.js';
import { stateTag } from './calendar.js';
import { dropFeedback, feedbackBox, quoted } from './feedback.js';
import { openBrief } from './flow.js';
import { chooser, launch, model, place } from './models.js';

const ORDER = ['review', 'ready', 'text', 'draft', 'scheduled', 'live', 'brief'];
const HOW = { draft: 'پیش‌نویس شود', publish: 'منتشر شود', schedule: 'طبق تقویم منتشر شود' };
const path = (url) => url.replace(/^https?:\/\/[^/]+/, '') || '/';
const outer = (url, text) => el('a', { href: url, target: '_blank', rel: 'noreferrer' }, text);
const web = (url) => /^https?:/.test(url || '');

/** چیزی که با زدن «در سایت بگذار» اتفاق می‌افتد، پیش از آنکه اتفاق بیفتد. */
const warning = (items, how) => {
  const now = items.filter((r) => ['product_cat', 'category'].includes(r.kind) || r.state === 'live' || r.site?.status === 'publish'), products = items.filter((r) => r.kind === 'product' && !now.includes(r)), rest = items.length - now.length - products.length;
  return [now.length && `متن ${num(now.length)} صفحه همان لحظه در سایت دیده می‌شود، چون دسته پیش‌نویس ندارد یا صفحه از قبل منتشر است`, products.length && `${num(products.length)} محصول پیش‌نویس می‌ماند تا قیمت و موجودی بگیرد`, rest && `${num(rest)} صفحه ${HOW[how]}`].filter(Boolean);
};

async function send(slug, item, how, replace = false) {
  return api('POST', `/api/projects/${slug}/content/publish`, { id: item.id, how, replace });
}
const told = (r) => ({ publish: 'در سایت منتشر شد.', future: `برای ${r.date?.slice(0, 10)} زمان‌بندی شد.`, draft: 'پیش‌نویس شد.' })[r.status] || 'در سایت گذاشته شد.';
const notes = (r) => [r.lost && 'وردپرس بخشی از قالب متن را حذف کرد؛ صفحه را ببینید و افزونهٔ کمکی را بررسی کنید.', r.seo === 'manual' && 'Title و Meta Description نوشته نشد؛ آن‌ها را در افزونهٔ سئو خودتان بگذارید.', r.pending > 0 && `${num(r.pending)} لینک داخلی منتظر انتشار صفحهٔ مقصد است.`].filter(Boolean);

export async function content(place) {
  return place.params.id ? editor(place) : queue(place);
}

// ---------- فهرست ----------
async function queue({ root, project, state, params }) {
  const { slug } = project;
  const data = await api('GET', `/api/projects/${slug}/content`);
  // صفحه‌های فهرست انتظار تا وقتی به برنامه نیامده‌اند اینجا کاری ندارند
  const items = data.items.filter((r) => r.planned), waiting = data.items.length - items.length, admin = state.user.role === 'admin', linked = Boolean(data.site);
  const again = async () => { const y = scrollY; await queue({ root, project, state, params }); scrollTo(0, y); };
  const open = (r) => go(slug, 'content', { id: r.id, step: params.step || (project.mode === 'new' && 'content') });
  if (!items.length) {
    return root.replaceChildren(el('section', { cls: 'panel' }, el('p', {}, 'محتوا برای صفحه‌های کیورد مپ نوشته می‌شود و هنوز صفحه‌ای نیست.'), el('button', { cls: 'btn main', style: 'margin-top:.6rem', onclick: () => go(slug, 'keywords', { step: params.step && 'keywords' }) }, 'افزودن کلمات')));
  }
  const count = Object.fromEntries(ORDER.map((k) => [k, items.filter((r) => r.state === k).length]));
  const shown = ORDER.filter((k) => count[k]), first = shown.includes(params.state) ? params.state : shown[0];
  let only = first;
  const picked = new Set(), box = el('div'), tools = el('div', { cls: 'row picked', hidden: true }), report = el('div', { 'aria-live': 'polite' });
  const chosen = () => items.filter((r) => picked.has(r.id));

  const approve = busy(async () => {
    const r = await api('POST', `/api/projects/${slug}/content/approve`, { ids: [...picked] });
    if (r.approved) toast(`${num(r.approved)} متن تأیید شد و آمادهٔ سایت است.`);
    if (r.held.length) return report.replaceChildren(el('div', { cls: 'notice bad' }, el('strong', {}, `${num(r.held.length)} متن تأیید نشد`), el('ul', { cls: 'plain' }, r.held.map((h) => el('li', {}, `«${h.name}»: ${digits(h.why)}`))), el('button', { cls: 'link small', onclick: again }, 'تازه کردن فهرست')));
    await again();
  });
  const how = el('select', { 'aria-label': 'روش انتشار' }, Object.entries(HOW).map(([k, v]) => el('option', { value: k }, v)));
  const publish = async (list, way) => {
    if (!await confirmed(`گذاشتن ${num(list.length)} محتوا در سایت`, { facts: [['روش', HOW[way]]], items: warning(list, way), note: 'اگر صفحه‌ای متن دیگری داشته باشد، پیش از جایگزینی جدا پرسیده می‌شود.', ok: 'گذاشتن در سایت' })) return;
    const bar = el('i', { style: 'width:0' }), said = el('p', { cls: 'small' }), lines = el('ul', { cls: 'decide' });
    let stop = false, done = 0, waiting = 0;
    const halt = el('button', { cls: 'btn', onclick: () => { stop = true; halt.disabled = true; } }, 'توقف');
    report.replaceChildren(el('section', { cls: 'panel' }, el('header', {}, el('h2', {}, 'گذاشتن در سایت'), halt), el('div', { cls: 'progress' }, bar), said, lines));
    report.scrollIntoView({ block: 'nearest' });
    tools.hidden = true;
    const line = (r) => {
      const row = el('li');
      lines.append(row);
      const finish = (result) => row.replaceChildren(el('p', {}, el('span', { cls: 'up' }, '✓ '), `«${r.name}» ${told(result)}`, notes(result).map((t) => el('div', { cls: 'muted small' }, t))), web(result.url) ? outer(result.url, 'دیدن در سایت') : result.edit && outer(result.edit, 'باز کردن در وردپرس'));
      const fail = (error) => row.replaceChildren(el('p', {}, el('span', { cls: 'down' }, 'نشد. '), `«${r.name}»: ${error.message}`));
      const run = async (replace) => {
        try {
          const result = await send(slug, r, way, replace);
          if (!result.needs) return finish(result);
          waiting += 1;
          return row.replaceChildren(el('p', {}, el('strong', {}, `«${r.name}» در سایت متن دیگری دارد`), el('span', { cls: 'muted small' }, ` (${num(result.words)} کلمه${result.live ? '، منتشرشده' : ''}): «${result.start}…»`)),
            el('div', { cls: 'row' }, el('button', { cls: 'btn', onclick: busy(async () => { waiting -= 1; await run(true); }) }, 'جایگزین کردن'), web(result.url) && outer(result.url, 'دیدن متن فعلی')));
        } catch (error) { return fail(error); }
      };
      return run(false);
    };
    for (const r of list) {
      if (stop) break;
      said.textContent = `${num(done + 1)} از ${num(list.length)}: ${r.name}`;
      await line(r);
      done += 1;
      bar.style.width = `${(done / list.length) * 100}%`;
    }
    said.textContent = `${stop ? 'متوقف شد. ' : 'تمام شد. '}${waiting ? `${num(waiting)} صفحه متن دیگری دارد و منتظر تصمیم شماست. متن قبلی در ابزار نگه داشته می‌شود و قابل برگشت است.` : 'هر صفحه‌ای که منتشر شده باشد در «پیگیری» زیر نظر می‌ماند.'}`;
    halt.replaceWith(el('button', { cls: 'btn main', onclick: again }, 'تازه کردن فهرست'));
  };
  const drawTools = () => {
    const list = chosen(), can = (k) => list.filter((r) => k.includes(r.state)).length === list.length;
    tools.hidden = !list.length;
    if (!list.length) return;
    tools.replaceChildren(...[el('strong', {}, `${num(list.length)} صفحه`), can(['review']) && el('button', { cls: 'btn main', onclick: approve }, 'تأیید متن‌ها'),
      can(['ready', 'draft']) && admin && linked && [how, el('button', { cls: 'btn main', onclick: busy(() => publish(list, how.value)) }, 'گذاشتن در سایت')],
      can(['ready', 'draft']) && !linked && el('span', { cls: 'small' }, 'سایت وصل نیست. '), el('button', { cls: 'link small', onclick: () => { picked.clear(); draw(); } }, 'برداشتن انتخاب')].flat().filter(Boolean));
  };
  const act = { brief: 'ساخت بریف', text: 'نوشتن متن', review: 'خواندن و تأیید', ready: 'دیدن', draft: 'دیدن', scheduled: 'دیدن', live: 'دیدن' };
  const draw = () => {
    const rows = items.filter((r) => r.state === only), selectable = ['review', 'ready', 'draft'].includes(only);
    const allBox = el('input', { type: 'checkbox', 'aria-label': 'انتخاب همه', checked: rows.length > 0 && rows.every((r) => picked.has(r.id)), onchange: (e) => { rows.forEach((r) => (e.target.checked ? picked.add(r.id) : picked.delete(r.id))); draw(); } });
    box.replaceChildren(el('div', { cls: 'table map' }, el('table', {}, el('thead', {}, el('tr', {}, [selectable ? allBox : null, 'صفحه', 'نوع', 'محتوا', 'در سایت', ''].filter((h) => h !== null).map((h) => el('th', { scope: 'col' }, h)))),
      el('tbody', {}, rows.map((r) => el('tr', {}, selectable && el('td', {}, el('input', { type: 'checkbox', checked: picked.has(r.id), 'aria-label': `انتخاب ${r.name}`, onchange: (e) => { if (e.target.checked) picked.add(r.id); else picked.delete(r.id); drawTools(); allBox.checked = rows.every((x) => picked.has(x.id)); } })),
        el('td', { cls: 'subject' }, el('strong', {}, r.name), el('div', {}, el('bdi', { cls: 'url small' }, path(r.target_label || r.target_url)))), el('td', {}, r.section),
        el('td', { cls: 'small' }, r.content ? [el('div', {}, r.content.title), el('div', { cls: 'muted' }, `${r.content.by ? `${r.content.by}، ` : ''}${ago(r.content.saved_at)}، تصویر ${num(r.content.files)} از ${num(r.content.images)}`)] : '–'),
        el('td', { cls: 'small' }, r.site ? [web(r.site.url) && r.site.status === 'publish' ? outer(r.site.url, 'دیدن') : r.site.edit ? outer(r.site.edit, 'باز کردن در وردپرس') : '–', r.relink && el('div', { cls: 'muted' }, 'لینک‌هایش قابل تکمیل است'), r.site.lost && el('div', { cls: 'down' }, 'قالب متن ناقص رفته')] : '–'),
        el('td', {}, el('button', { cls: 'btn tail', 'aria-label': `${act[r.state]}: ${r.name}`, onclick: () => (r.state === 'brief' ? openBrief(slug, r) : open(r)) }, act[r.state]))))))));
    drawTools();
  };
  const tabs = el('div', { cls: 'pills tabset', role: 'group', 'aria-label': 'وضعیت محتوا' });
  const drawTabs = () => tabs.replaceChildren(...shown.map((k) => el('button', { cls: 'pick', 'aria-pressed': String(k === only), onclick: () => { only = k; picked.clear(); drawTabs(); draw(); } }, data.states[k], el('span', { cls: 'muted' }, num(count[k])))));
  drawTabs();
  draw();
  const relink = items.filter((r) => r.relink && r.state !== 'review' && r.state !== 'text');
  const connect = !linked && ['', 'woocommerce', 'wordpress'].includes(data.platform) && el('div', { cls: 'notice' }, 'سایت هنوز وصل نیست؛ متن‌ها را بنویسید و تأیید کنید و هر وقت سایت وصل شد یکجا در آن بگذارید. ', el('a', { href: `#/${slug}/site${project.mode === 'new' ? '?step=site' : ''}` }, 'وصل کردن سایت'));
  const outside = !linked && count.ready > 0 && el('section', { cls: 'panel' }, el('h2', {}, `${num(count.ready)} متن آماده است`), el('p', { style: 'margin:.3rem 0 .8rem' }, 'سایت به ابزار وصل نیست. فایل‌ها را به برنامه‌نویس بدهید، یا اجرا را به مدلی بسپارید که به سایت شما دسترسی دارد. بعد از انتشار، در صفحهٔ هر متن «خودم منتشر کردم» را بزنید.'),
    el('div', { cls: 'row' }, el('a', { cls: 'btn main', href: `/api/projects/${slug}/handover.zip` }, 'دانلود ZIP (متن، تصویر، جدول)'), chooser('سپردن اجرا', () => go(slug, 'pack', { playbook: 'site-build', step: params.step }))));
  root.replaceChildren(...[connect, outside, linked && admin && relink.length > 0 && el('div', { cls: 'notice' }, `${num(relink.length)} صفحه به صفحه‌هایی لینک دارد که حالا منتشر شده‌اند. `, el('button', { cls: 'link', onclick: busy(() => publish(relink, 'draft')) }, 'تازه کردن لینک‌ها')),
    report, el('section', { cls: 'panel' }, tabs, tools, box), waiting > 0 && el('p', { cls: 'muted small' }, `${num(waiting)} صفحهٔ دیگر در فهرست انتظار برنامه است. `, el('button', { cls: 'link', onclick: () => go(slug, 'briefs', { track: 'waiting', step: params.step && 'brief' }) }, 'دیدن فهرست انتظار'))].filter(Boolean));
}

// ---------- یک صفحه ----------
const LONGEST = 1600;
/** تصویر پیش از فرستادن کوچک می‌شود تا صفحه سبک بماند؛ فایل کوچک دست نمی‌خورد. */
async function shrink(file) {
  const raw = async (blob) => { const bytes = new Uint8Array(await blob.arrayBuffer()); let text = ''; for (let i = 0; i < bytes.length; i += 32768) text += String.fromCharCode(...bytes.subarray(i, i + 32768)); return btoa(text); };
  if (!/^image\/(png|jpeg|webp)$/.test(file.type)) throw new Error('فقط تصویر JPG، PNG یا WebP بدهید.');
  const image = await createImageBitmap(file).catch(() => { throw new Error('این تصویر باز نشد.'); });
  if (image.width <= LONGEST && file.size < 250000) return raw(file);
  const ratio = Math.min(1, LONGEST / image.width), canvas = el('canvas');
  canvas.width = Math.round(image.width * ratio);
  canvas.height = Math.round(image.height * ratio);
  canvas.getContext('2d').drawImage(image, 0, 0, canvas.width, canvas.height);
  const small = await new Promise((done) => { canvas.toBlob(done, 'image/webp', 0.82); });
  return raw(small && small.size < file.size ? small : file);
}

async function editor(given) {
  const { root, project, state, params } = given;
  const { slug } = project;
  const [data, list] = await Promise.all([api('GET', `/api/projects/${slug}/content?${new URLSearchParams({ id: params.id })}`), api('GET', `/api/projects/${slug}/content`)]);
  const again = async () => { const y = scrollY; await editor(given); scrollTo(0, y); };
  const act = (action, body) => api('POST', `/api/projects/${slug}/content/${action}`, { id: params.id, ...body });
  const step = params.step || (project.mode === 'new' && 'content'), admin = state.user.role === 'admin', linked = Boolean(list.site), { item } = data;
  const write = () => go(slug, 'pack', { playbook: 'page-content', cluster: params.id, step });
  const back = el('button', { cls: 'link small', onclick: () => go(slug, 'content', { step }) }, 'فهرست محتوا');
  const top = el('div', { cls: 'row', style: 'margin-bottom:.9rem' }, el('h2', { style: 'font-size:1.35rem' }, data.name), stateTag({ state: data.state, state_title: data.states[data.state] }), el('span', { cls: 'muted small' }, `${data.section}، `, el('bdi', { cls: 'url' }, path(data.target_label || data.target_url))), !step && back);
  const byMe = el('div', { cls: 'row' }, el('button', { cls: 'link small', onclick: busy(async () => {
    const url = prompt('آدرس صفحهٔ منتشرشده در سایت', web(data.target_url) ? data.target_url : `https://${project.site_url.replace(/^(sc-domain:|https?:\/\/)/, '').replace(/\/$/, '')}${data.target_url}`);
    if (url === null) return;
    await act('mark', { url });
    toast('ثبت شد. از حالا در «پیگیری» زیر نظر است.');
    await again();
  }) }, item?.site?.status === 'publish' ? 'نسخهٔ تازه را خودم در سایت گذاشتم' : 'خودم منتشر کردم'));
  if (!item) {
    const first = el('textarea', { rows: 10, 'aria-label': 'متن صفحه', placeholder: 'متن را با ## برای تیتر بنویسید یا بچسبانید' });
    return root.replaceChildren(top, el('section', { cls: 'panel' }, el('h3', {}, data.ready ? 'بریف آماده است؛ متن را بسازیم؟' : 'این صفحه هنوز بریف ندارد'),
      el('p', { style: 'margin:.3rem 0 .8rem' }, data.ready ? 'مدل از روی بریف همین صفحه، متن کامل، Title، Meta، متن جایگزین و دستور ساخت تصویرها را می‌نویسد. بعد همین‌جا می‌خوانید، اصلاح و تأیید می‌کنید.' : 'با بریف، متن به نیت جست‌وجو و صفحه‌های رقیب نزدیک‌تر می‌شود. بدون آن هم می‌شود نوشت.'),
      data.ready ? chooser('نوشتن', write) : el('div', { cls: 'row' }, el('button', { cls: 'btn main', onclick: () => openBrief(slug, data) }, 'ساخت بریف'), el('button', { cls: 'btn', onclick: write }, 'نوشتن بدون بریف'))),
    el('details', { cls: 'panel' }, el('summary', {}, 'متن را خودم یا نویسنده نوشته‌ایم'), el('div', { cls: 'form', style: 'margin-top:.7rem' }, first, el('div', {}, el('button', { cls: 'btn main', onclick: busy(async () => { await act('save', { body: first.value, h1: data.name }); toast('متن ذخیره شد.'); await again(); }) }, 'ذخیرهٔ متن')))), byMe);
  }

  const input = { title: el('input', { value: item.title }), meta: el('textarea', { rows: 2, value: item.meta }), h1: el('input', { value: item.h1 }), excerpt: el('textarea', { rows: 2, value: item.excerpt }), body: el('textarea', { rows: 26, value: item.body, cls: 'writing' }) };
  const alts = {}, counter = (node, low, high) => { const out = el('small', { cls: 'muted' }); const tell = () => { const n = node.value.length; out.textContent = ` ${num(n)} نویسه${n > high ? '، بلند است' : n && n < low ? '، کوتاه است' : ''}`; out.className = n > high ? 'down' : 'muted'; }; node.addEventListener('input', tell); tell(); return out; };
  const labeled = (title, node, extra) => el('label', {}, el('span', {}, title, extra), node);
  let cover = item.cover, seen = item.saved_at;
  // seen نمی‌گذارد این فرم روی نسخهٔ تازه‌ای که همین حالا از مدل رسیده ذخیره شود
  const save = async () => { const r = await act('save', { seen, ...Object.fromEntries(Object.entries(input).map(([k, n]) => [k, n.value])), alts: Object.fromEntries(Object.entries(alts).map(([k, n]) => [k, n.value])), cover }); seen = r.saved_at; return r; };
  let dirty = false;
  root.addEventListener('input', () => { dirty = true; });

  // ---------- تصویرها ----------
  // دستور تصویر به ChatGPT یا Gemini می‌رود، هر مدلی که برای متن انتخاب شده باشد
  const painter = model() === 'gemini' ? 'gemini' : 'openai';
  const shots = el('section', { cls: 'panel' }, el('header', {}, el('div', {}, el('h2', {}, 'تصویرها'), el('p', { cls: 'muted small' }, 'دستور ساخت را به ChatGPT یا Gemini بدهید یا عکس واقعی بگذارید. تصویر بزرگ خودکار کوچک می‌شود.'), item.images.some((i) => i.prompt) && place(painter))),
    el('div', { cls: 'shots' }, item.images.map((i) => {
      alts[i.name] = el('input', { value: i.alt || '' });
      const file = el('input', { type: 'file', accept: 'image/png,image/jpeg,image/webp', hidden: true, onchange: async () => {
        try { if (!file.files[0]) return; const r = await upload(file.files[0], i.name); toast(r.heavy ? 'تصویر ذخیره شد، ولی سنگین است؛ نسخهٔ کوچک‌تری بگذارید.' : 'تصویر ذخیره شد.'); await again(); } catch (error) { toast(error.message); }
      } });
      return el('div', { cls: 'shot' }, i.file ? el('img', { src: `/api/projects/${slug}/media/${i.file}`, alt: i.alt || '' }) : el('div', { cls: 'empty' }, 'بدون تصویر'),
        el('div', { cls: 'form' }, el('div', { cls: 'row' }, el('bdi', { cls: 'url small' }, i.name), item.cover === i.name ? el('span', { cls: 'tag' }, 'شاخص') : i.file && el('button', { cls: 'link small', onclick: busy(async () => { cover = i.name; await save(); await again(); }) }, 'شاخص شود')),
          field('متن جایگزین (alt)', alts[i.name]), i.prompt && el('p', { cls: 'small' }, i.prompt),
          el('div', { cls: 'row' }, el('button', { cls: 'btn', onclick: () => file.click() }, i.file ? 'تصویر دیگر' : 'بارگذاری تصویر'), file,
            i.prompt && el('button', { cls: 'link small', onclick: busy(() => launch(painter, `این تصویر را بساز: ${i.prompt}`)) }, `ساختن با ${painter === 'gemini' ? 'Gemini' : 'ChatGPT'}`),
            el('button', { cls: 'link small', onclick: busy(async () => { if (!await confirmed('برداشتن تصویر', { facts: [['تصویر', i.name]], note: 'تصویر از محتوای این صفحه در ابزار برداشته می‌شود. اگر قبلاً در سایت گذاشته شده باشد، آنجا می‌ماند.', ok: 'برداشتن', danger: true })) return; await act('drop', { name: i.name }); await again(); }) }, 'برداشتن'))));
    })),
    (() => { const file = el('input', { type: 'file', accept: 'image/png,image/jpeg,image/webp', hidden: true, onchange: async () => { try { if (!file.files[0]) return; const r = await upload(file.files[0], ''); toast(`تصویر با نام ${r.name} ذخیره شد. برای جایش در متن بنویسید: ![توضیح](${r.name})`); await again(); } catch (error) { toast(error.message); } } }); return el('div', { style: 'margin-top:.8rem' }, el('button', { cls: 'link small', onclick: () => file.click() }, 'افزودن تصویر دیگر'), file); })());
  // پیش از بارگذاری، نوشتهٔ ذخیره‌نشده ذخیره می‌شود تا با تازه شدن صفحه گم نشود
  async function upload(file, name) { const bytes = await shrink(file); if (dirty) await save(); return act('image', { name, data: bytes, alt: alts[name]?.value || '' }); }

  // ---------- تأیید و انتشار ----------
  const stops = data.checks.filter((c) => c.level === 'stop'), warns = data.checks.filter((c) => c.level !== 'stop');
  const checks = el('section', { cls: 'panel' }, el('h2', {}, stops.length ? 'پیش از تأیید باید درست شود' : warns.length ? 'بهتر است پیش از انتشار ببینید' : 'همهٔ بررسی‌ها درست است'),
    data.checks.length > 0 && el('ul', { cls: 'findings' }, [...stops, ...warns].map((c) => el('li', {}, el('span', { cls: `tag ${c.level === 'stop' ? 'strong' : 'mid'}` }, c.level === 'stop' ? 'لازم' : 'پیشنهاد'), el('span', {}, digits(c.text))))));
  const how = el('select', { 'aria-label': 'روش انتشار', style: 'width:auto' }, Object.entries(HOW).map(([k, v]) => el('option', { value: k }, v)));
  const result = el('div', { 'aria-live': 'polite' });
  const publish = async (replace) => {
    const me = list.items.find((r) => r.id === params.id);
    if (!replace && !await confirmed('گذاشتن محتوا در سایت', { facts: [['صفحه', data.name], ['روش', HOW[how.value]]], items: warning([me], how.value), ok: 'گذاشتن در سایت' })) return;
    const r = await send(slug, me, how.value, replace);
    if (r.needs) {
      result.replaceChildren(el('div', { cls: 'notice' }, el('strong', {}, 'این صفحه در سایت متن دیگری دارد.'), el('p', {}, `${num(r.words)} کلمه${r.live ? '، منتشرشده' : ''}: «${r.start}…»`), el('p', { cls: 'small' }, 'اگر جایگزین کنید، متن فعلی در ابزار نگه داشته می‌شود و می‌توانید برش گردانید.'),
        el('div', { cls: 'row', style: 'margin-top:.5rem' }, el('button', { cls: 'btn main', onclick: busy(() => publish(true)) }, 'جایگزین کردن'), web(r.url) && outer(r.url, 'دیدن متن فعلی'))));
      return;
    }
    toast(told(r));
    await again();
  };
  const at = item.site, live = at?.status === 'publish';
  const status = at && el('p', { cls: 'small' }, `${data.states[data.state === 'ready' ? (live ? 'live' : 'draft') : data.state]}، ${ago(at.at)}. `, web(at.url) && live && [outer(at.url, 'دیدن در سایت'), ' ', el('a', { href: `#/${slug}/follow` }, 'پیگیری نتیجه'), ' '], at.edit && outer(at.edit, 'باز کردن در وردپرس'), data.state === 'ready' && el('span', { cls: 'down' }, ' متن بعد از انتشار عوض شده است.'),
    at.seo === 'manual' && el('span', { cls: 'down' }, ' Title و Meta را در افزونهٔ سئو خودتان بگذارید.'), at.lost && el('span', { cls: 'down' }, ' وردپرس بخشی از قالب متن را حذف کرد.'));
  const approved = Boolean(item.approved_at);
  // ---------- بازخورد به مدل ----------
  const room = el('div'), target = { cluster: params.id };
  const comment = (ready) => {
    if (room.firstChild) return room.replaceChildren();
    const box = feedbackBox({ slug, target, text: data.feedback || ready || '', writing: true, before: async () => { if (dirty) { await save(); dirty = false; } }, send: [['ذخیره و ساخت نسخهٔ تازه', write]],
      note: `${approved ? 'با این کار تأیید متن برداشته می‌شود. ' : ''}مدل همین متن را، با ویرایش‌های خودتان، بر اساس بازخورد اصلاح می‌کند. نسخهٔ فعلی هم می‌ماند و قابل برگشت است.` });
    room.replaceChildren(box);
    return box.focusInput();
  };
  const asked = data.feedback && el('div', { cls: 'given' }, el('strong', {}, 'بازخورد شما، منتظر نسخهٔ تازه'), quoted(data.feedback), el('div', { cls: 'row' }, el('button', { cls: 'btn', onclick: write }, 'ساخت نسخهٔ تازه'), el('button', { cls: 'link small', onclick: dropFeedback(slug, target, again) }, 'برداشتن بازخورد')));
  const next = list.items.find((r) => r.id !== params.id && r.state === 'review') || list.items.find((r) => r.id !== params.id && r.state === 'text');
  const finish = el('section', { cls: 'panel verdict' }, el('div', { cls: 'row spread' }, el('div', {}, el('h2', {}, approved ? 'متن تأیید شده است' : 'متن را خواندید و درست است؟'), status || el('p', { cls: 'muted small' }, approved ? 'هر تغییری در متن، تأیید را برمی‌دارد.' : `${item.by ? `نوشتهٔ ${item.by}، ` : ''}${num(data.words)} کلمه، ${ago(item.saved_at)}`)),
    el('div', { cls: 'row' }, el('button', { cls: `btn${approved ? '' : ''}`, onclick: busy(async () => { const r = await save(); dirty = false; toast(r.changed ? 'تغییرها ذخیره شد.' : 'چیزی عوض نشده بود.'); await again(); }) }, 'ذخیره'),
      el('button', { cls: 'btn', onclick: () => comment() }, data.feedback ? 'ویرایش بازخورد' : 'بازخورد به مدل'),
      !approved && el('button', { cls: 'btn main', onclick: busy(async () => { await save(); dirty = false; const r = await api('POST', `/api/projects/${slug}/content/approve`, { ids: [params.id] }); if (r.held.length) toast(digits(r.held[0].why)); else toast('متن تأیید شد.'); await again(); }) }, 'ذخیره و تأیید'),
      approved && linked && admin && [data.kind !== 'product' && !live && !/_cat$|^category$/.test(data.kind) && how, el('button', { cls: 'btn main', onclick: busy(async () => { if (dirty) throw new Error('تغییر ذخیره‌نشده دارید. اول ذخیره و تأیید کنید.'); await publish(false); }) }, at ? 'به‌روز کردن در سایت' : 'گذاشتن در سایت')],
      approved && next && el('button', { cls: 'btn', onclick: () => go(slug, 'content', { id: next.id, step }) }, `بعدی: ${next.name}`))), result, asked, room,
  approved && !linked && el('p', { cls: 'small', style: 'margin-top:.6rem' }, 'سایت وصل نیست. ', el('a', { href: `#/${slug}/site${step ? '?step=site' : ''}` }, 'وصل کردن سایت'), ' یا متن را خودتان در سایت بگذارید.'));
  const view = el('div', { cls: 'preview page-view', dir: project.language === 'fa' ? 'rtl' : 'ltr' });
  view.innerHTML = data.html; // content.site_html همهٔ متن را escape می‌کند و فقط قالب ساده می‌سازد
  const mark = data.schema, TYPES = { BreadcrumbList: 'مسیر صفحه', Article: 'مقاله', FAQPage: 'پرسش و پاسخ' };
  const coded = mark.types.length > 0 && el('details', { cls: 'panel' }, el('summary', {}, el('strong', {}, 'اسکیما (JSON-LD)'), el('span', { cls: 'muted small' }, ` ${mark.types.map((t) => TYPES[t]).join('، ')}`)),
    el('div', { cls: 'form', style: 'margin-top:.8rem' }, el('p', {}, mark.plugin ? `${mark.plugin} معمولاً مسیر صفحه و نوع مقاله را خودش در سایت می‌گذارد. اول صفحه را در آزمایش گوگل ببینید و فقط چیزی را که نیست اضافه کنید.` : 'این کد را در بخش head همین صفحه بگذارید. از روی متن ذخیره‌شده و ساختار سایت ساخته شده است؛ بعد از تغییر آن‌ها دوباره کپی کنید.'),
      mark.types.includes('FAQPage') && el('p', { cls: 'muted small' }, 'گوگل از مهٔ ۲۰۲۶ برای پرسش و پاسخ نتیجهٔ ویژه نشان نمی‌دهد. پرسش‌ها را برای خواننده نگه دارید؛ از این کد انتظار جای بیشتر در نتیجه‌ها نداشته باشید.'),
      el('pre', { cls: 'code', dir: 'ltr' }, mark.code), el('div', { cls: 'row' }, el('button', { cls: 'btn', onclick: busy(async () => { await copy(mark.code); toast('کد اسکیما کپی شد.'); }) }, 'کپی کد'), outer('https://search.google.com/test/rich-results', 'آزمایش در گوگل'))));
  const both = el('div', { cls: 'write' }, el('section', { cls: 'panel form' }, el('h2', {}, 'متن'), el('p', { cls: 'muted small' }, 'تیتر با ##، فهرست با -، لینک با ', el('bdi', { dir: 'ltr' }, '[متن](/آدرس/)'), data.section === 'دسته' && [' و جای محصول‌ها با ', el('bdi', { dir: 'ltr' }, '<!--more-->')]), input.body),
    el('section', { cls: 'panel' }, el('header', {}, el('h2', {}, 'همان‌طور که در سایت دیده می‌شود'), el('button', { cls: 'link small', onclick: busy(async () => { await copy(data.plain); toast('HTML متن کپی شد.'); }) }, 'کپی HTML')), el('h1', {}, item.h1), view));
  root.replaceChildren(...[top, finish, checks, item.notes && el('div', { cls: 'notice' }, el('strong', {}, 'یادداشت مدل برای شما'), el('div', { cls: 'pre' }, item.notes)),
    el('section', { cls: 'panel form' }, el('h2', {}, 'نتیجهٔ گوگل و عنوان'), labeled('Title', input.title, counter(input.title, 30, 60)), labeled('Meta Description', input.meta, counter(input.meta, 80, 160)), el('div', { cls: data.section === 'محصول' || data.section === 'بلاگ' ? 'pair' : '' }, labeled('H1', input.h1), (data.section === 'محصول' || data.section === 'بلاگ') && labeled('خلاصه (Excerpt)', input.excerpt))),
    both, shots, coded,
    el('div', { cls: 'row' }, el('button', { cls: 'link small', onclick: write }, 'نوشتن از نو یا دیدن نسخه‌های قبلی'), at?.backup && admin && el('button', { cls: 'link small', onclick: busy(async () => { if (!await confirmed('برگرداندن متن قبلی سایت', { facts: [['صفحه', data.name]], note: 'متنی که پیش از جایگزینی در سایت بود دوباره جای متن فعلی می‌نشیند. متن این صفحه در ابزار می‌ماند.', ok: 'برگرداندن متن قبلی' })) return; await act('restore'); toast('متن قبلی به سایت برگشت.'); await again(); }) }, 'برگرداندن متن قبلی سایت'),
      approved && el('button', { cls: 'link small', onclick: busy(async () => { await api('POST', `/api/projects/${slug}/content/approve`, { ids: [params.id], on: false }); await again(); }) }, 'برداشتن تأیید'), (!live || data.state === 'ready') && byMe)].filter(Boolean));
  // از «پیگیری» آمده‌اند: بازخورد آماده، تا مدل همین متن را اصلاح کند
  if (params.page && !data.feedback && !given.asked) {
    given.asked = true;
    const found = await api('GET', `/api/projects/${slug}/follow/${params.page}`).catch(() => null);
    if (found && root.isConnected) comment(found.wish);
  }
}
