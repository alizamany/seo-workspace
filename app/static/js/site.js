import { pagesPanel } from './build.js';
import { ago, api, approve, busy, el, field, go, num, toast } from './core.js';
import { chooser } from './models.js';

const WP = ['woocommerce', 'wordpress'];
const ROLES = { administrator: 'مدیر کل', shop_manager: 'مدیر فروشگاه', editor: 'ویرایشگر', author: 'نویسنده' };
const SEO = { yoast: 'Yoast', rankmath: 'Rank Math' };

/** پیاده‌سازی ساختار: چند پرسش، وصل کردن سایت یا سپردن به برنامه‌نویس، و ساخت یا بررسی صفحه‌ها. */
export async function site({ root, project, state, params, carry }) {
  const { slug } = project;
  const data = await api('GET', `/api/projects/${slug}/site`);
  const act = (action, body) => api('POST', `/api/projects/${slug}/site/${action}`, body);
  const again = async (next) => { const y = scrollY; await site({ root, project, state, params, carry: next }); scrollTo(0, y); };
  const does = (work, message) => busy(async () => { const r = await work(); if (r === false) return; if (message) toast(typeof message === 'function' ? message(r) : message); await again(); });
  const ask = (playbook) => async () => { await keep(); go(slug, 'pack', { playbook, step: params.step || (project.mode === 'new' && 'site') }); };
  const admin = state.user.role === 'admin', wordpress = WP.includes(data.platform), info = data.site;
  if (data.login) toast(data.login.message);

  // ---------- پرسش‌ها ----------
  const building = project.mode === 'new';
  const asked = data.questions.filter((q) => (building || q.id === 'platform') && !(q.id === 'platform' && info));
  const chosen = (q) => q.options[data.answers[q.id]];
  const question = (q) => el('div', { cls: 'question' }, el('h3', {}, q.title), q.why && el('p', { cls: 'muted small' }, q.why),
    el('div', { cls: 'pills' }, Object.entries(q.options).map(([key, title]) => el('button', { cls: 'pick', 'aria-pressed': String(data.answers[q.id] === key), onclick: does(async () => { await keep(); await act('answer', { [q.id]: key }); }) }, title, q.best === key && el('span', {}, 'پیشنهاد ما')))));
  // پرسش‌های جواب‌داده‌شده در یک خط جمع می‌شوند تا کار اصلی صفحه بالا بیاید
  const settled = asked.length > 0 && asked.every(chosen);
  const answers = asked.length > 0 && (settled
    ? el('details', { cls: 'panel chosen' }, el('summary', {}, el('strong', {}, 'انتخاب‌های شما'), ` ${asked.map((q) => `${q.short}: ${chosen(q)}`).join('، ')}`, data.said ? el('span', { cls: 'muted small' }, ' از پرسش‌های شروع پروژه') : '', ' ', el('span', { cls: 'link small' }, 'تغییر')), asked.map(question))
    : el('section', { cls: 'panel' }, el('h2', {}, 'چند پرسش پیش از ساخت'), asked.map(question)));

  // ---------- ویژگی‌های محصول ----------
  const wants = building && data.platform === 'woocommerce' && data.answers.attributes === 'yes';
  let stored = data.attributes, dirty = false, saving = null;
  const status = el('span', { cls: 'muted small', 'aria-live': 'polite' });
  /** هر تغییر خودش ذخیره می‌شود تا با رفتن به مدل یا پیش‌نمایش چیزی گم نشود. */
  const keep = async () => {
    await saving;
    if (!dirty) return;
    dirty = false;
    const items = lines.map((l) => ({ name: l.name.value, slug: l.slug.value, values: l.values.value, for: l.for || '' })).filter((i) => i.name.trim());
    saving = act('attributes', { items }).then(() => { stored = items.map((i) => ({ ...i, id: stored.find((s) => s.name === i.name)?.id })); status.textContent = `${num(items.length)} ویژگی ذخیره شد.`; }, (error) => { dirty = true; toast(error.message); });
    await saving;
  };
  const line = (a = { name: '', slug: '', values: [] }) => {
    const input = (value, label, more) => el('input', { value, 'aria-label': label, oninput: () => { dirty = true; }, onchange: keep, ...more });
    return { name: input(a.name, 'نام ویژگی'), slug: input(a.slug, 'اسلاگ', { dir: 'ltr' }), values: input(a.values.join('، '), 'مقدارها', { placeholder: 'مقدارها با «،» جدا شوند' }), for: a.for, id: a.id };
  };
  const lines = data.attributes.map(line), rows = el('tbody'), grid = el('div', { cls: 'table map attrs' }, el('table', {}, el('thead', {}, el('tr', {}, ['ویژگی', 'اسلاگ انگلیسی', 'مقدارها', ''].map((h) => el('th', { scope: 'col' }, h)))), rows));
  const drawRows = () => {
    grid.hidden = !lines.length;
    rows.replaceChildren(...lines.map((l) => el('tr', {}, el('td', {}, l.name), el('td', {}, l.slug), el('td', {}, l.values, l.for && el('div', { cls: 'muted small' }, `برای ${l.for}`)),
      el('td', { cls: 'small' }, l.id ? el('span', { cls: 'up' }, 'در سایت') : el('button', { cls: 'link', onclick: () => { lines.splice(lines.indexOf(l), 1); dirty = true; drawRows(); keep(); } }, 'برداشتن')))));
  };
  drawRows();
  const attributes = wants && el('section', { cls: 'panel' }, el('header', {}, el('div', {}, el('h2', {}, 'ویژگی‌های محصول'),
    el('p', { cls: 'muted small' }, 'برای فیلتر و مقایسهٔ محصول. همراه صفحه‌ها در سایت ساخته می‌شوند و بعد هنگام ثبت محصول انتخابشان می‌کنید.'))), grid,
  el('div', { cls: 'row', style: 'margin-top:.8rem' }, chooser(lines.length ? 'تکمیل' : 'پیشنهاد', ask('site-attributes')),
    el('button', { cls: 'btn', onclick: () => { lines.push(line()); drawRows(); lines.at(-1).name.focus(); } }, 'افزودن دستی'), status));

  // ---------- اتصال وردپرس ----------
  const connection = () => {
    if (!admin) return el('section', { cls: 'panel' }, el('h2', {}, 'اتصال سایت'), el('p', { cls: 'muted' }, info ? `${info.name} وصل است. ساخت و انتشار را مدیر ابزار انجام می‌دهد.` : 'سایت را مدیر ابزار وصل می‌کند.'));
    if (info) {
      const bad = [info.hidden && ['در وردپرس گزینهٔ «از موتورهای جستجو درخواست کن تا محتوای سایت را بررسی نکنند» روشن است. پیش از شروع سئو باید خاموش شود: تنظیمات ← خواندن.'],
        info.plain && ['پیوندهای یکتا روی «ساده» است و آدرس‌ها ‎?p=12‎ می‌شوند. در تنظیمات ← پیوندهای یکتا «نام نوشته» را انتخاب کنید.'],
        !info.can.includes('publish_pages') && ['این کاربر اجازهٔ ساختن برگه ندارد. با کاربر «مدیر فروشگاه» یا «مدیر کل» دوباره وصل شوید.'],
        info.shop && !info.can.includes('edit_product_terms') && ['این کاربر اجازهٔ ساختن دستهٔ محصول ندارد. با کاربر «مدیر فروشگاه» یا «مدیر کل» دوباره وصل شوید.'],
        data.platform === 'woocommerce' && !info.shop && ['ووکامرس در این سایت فعال نیست.'],
        !info.seo && ['افزونهٔ سئویی مثل Yoast یا Rank Math پیدا نشد؛ Title و Meta Description جایی برای ذخیره ندارند.']].filter(Boolean);
      const old = info.helper && info.helper !== data.helper;
      return el('section', { cls: 'panel' }, el('header', {}, el('div', {}, el('h2', {}, `وصل به ${info.name || project.name}`), el('p', { cls: 'muted small' }, 'با کاربر ', el('bdi', {}, info.user), ` (${info.roles.map((r) => ROLES[r] || r).join('، ')})، ${info.shop ? 'ووکامرس' : 'بدون فروشگاه'}${info.seo ? `، ${SEO[info.seo]}` : ''}، بررسی ${ago(info.checked_at)}`)),
        el('div', { cls: 'row' }, el('button', { cls: 'btn', onclick: does(() => act('refresh'), 'وضعیت سایت تازه شد.') }, 'بررسی دوباره'), el('button', { cls: 'link small', onclick: busy(async () => { if (!await approve('قطع اتصال سایت', { facts: [['سایت', info.name || project.name], ['کاربر', info.user]], note: 'رمز برنامه از این سرور پاک می‌شود. در سایت چیزی عوض نمی‌شود؛ خود رمز را هم می‌توانید در وردپرس باطل کنید.', ok: 'قطع اتصال', danger: true })) return; await act('forget'); toast('اتصال قطع شد.'); await again(); }) }, 'قطع اتصال'))),
      bad.length > 0 && el('ul', { cls: 'decide' }, bad.map(([t]) => el('li', {}, el('p', {}, t)))),
      (!info.helper || old) && el('div', { cls: 'notice', style: 'margin:.8rem 0 0' }, el('strong', {}, old ? 'نسخهٔ تازهٔ افزونهٔ کمکی را نصب کنید' : 'یک افزونهٔ کوچک لازم است'),
        el('p', {}, 'وردپرس تیتر و جدول را از متن دسته حذف می‌کند و Title و Meta را از بیرون نمی‌پذیرد. این افزونه همین دو را ممکن می‌کند. بدون آن ساختار ساخته می‌شود، ولی متن دسته‌ها منتشر نمی‌شود.'),
        el('ol', { cls: 'steps-in' }, el('li', {}, el('a', { href: '/api/helper.zip', download: true }, 'دانلود افزونه')), el('li', {}, 'در وردپرس: افزونه‌ها ← افزودن ← بارگذاری افزونه، همین فایل را بدهید و فعالش کنید.'), el('li', {}, 'اینجا «بررسی دوباره» را بزنید.'))));
    }
    const url = el('input', { dir: 'ltr', value: `https://${data.host}/` }), user = el('input', { dir: 'ltr', autocomplete: 'off' }), pass = el('input', { dir: 'ltr', type: 'password', autocomplete: 'off', placeholder: 'xxxx xxxx xxxx xxxx xxxx xxxx' });
    return el('section', { cls: 'panel form' }, el('div', {}, el('h2', {}, 'اتصال وردپرس'), el('p', { cls: 'muted small' }, 'ابزار با «رمز برنامه» وصل می‌شود، نه رمز اصلی شما، و هر وقت بخواهید در وردپرس باطلش می‌کنید. کاربر «مدیر فروشگاه» کافی است و از «مدیر کل» امن‌تر.')),
      data.login && !data.login.ok && el('div', { cls: 'notice bad' }, data.login.message),
      field('آدرس سایت', url),
      el('div', { cls: 'row' }, el('button', { cls: 'btn main', onclick: busy(async () => { const { go: next } = await act('begin', { url: url.value }); location.href = next; }) }, 'ورود به وردپرس و اتصال')),
      el('details', {}, el('summary', { cls: 'small' }, 'وصل نشد؟ رمز برنامه را دستی وارد کنید'), el('div', { cls: 'form', style: 'margin-top:.7rem' },
        el('p', { cls: 'small' }, 'در وردپرس: کاربران ← شناسنامه ← «رمزهای عبور برنامه». نامی مثل SEO Workspace بنویسید و رمزی را که می‌دهد اینجا بگذارید.'),
        el('div', { cls: 'pair' }, field('نام کاربری وردپرس', user), field('رمز برنامه', pass)),
        el('div', {}, el('button', { cls: 'btn', onclick: does(() => act('connect', { url: url.value, user: user.value, password: pass.value }), 'سایت وصل شد.') }, 'آزمایش و اتصال')))));
  };

  // ---------- صفحه‌ها ----------
  const finished = data.progress.done;
  const pages = building && data.pages.length > 0 && pagesPanel({ slug, data, act, does, again, ask, builds: Boolean(info && admin), keep, carry, traits: () => (wants ? stored.filter((a) => !a.id) : []) });

  // ---------- سپردن اجرا به برنامه‌نویس یا مدل ----------
  const hand = (title) => el('section', { cls: 'panel' }, el('h2', {}, title), el('div', { cls: 'two', style: 'margin-top:.7rem' },
    el('div', {}, el('h3', {}, 'برنامه‌نویس یا طراح'), el('p', { cls: 'small', style: 'margin:.2rem 0 .7rem' }, 'فایل Excel همهٔ صفحه‌ها را به ترتیب ساخت دارد: نام در منو، آدرس، والد، مسیر، عبارت اصلی و چک‌لیست فنی سئو. ZIP همان فایل را با متن و تصویرهای تأییدشده دارد.'),
      el('div', { cls: 'row' }, el('a', { cls: 'btn main', href: `/api/projects/${slug}/pages.xlsx` }, 'دانلود Excel'), el('a', { cls: 'btn', href: `/api/projects/${slug}/handover.zip` }, 'دانلود ZIP'))),
    el('div', {}, el('h3', {}, 'مدلی که به سایت دسترسی دارد'), el('p', { cls: 'small', style: 'margin:.2rem 0 .7rem' }, 'اگر مدل به کد یا پنل سایت دسترسی دارد، دستور کار کامل را به آن بدهید. اول نقشهٔ کار را نشان می‌دهد و پیش از تأیید شما چیزی نمی‌سازد.'), chooser('سپردن اجرا', ask('site-build')))),
  building && data.approved && !info && data.platform !== 'none' && (!finished || data.confirmed) && el('p', { cls: 'small', style: 'margin-top:1rem' }, data.confirmed ? [el('span', { cls: 'up' }, '✓ گفته‌اید ساختار در سایت ساخته شده است. '), el('button', { cls: 'link', onclick: does(() => act('confirm', { on: false })) }, 'هنوز نه')]
    : ['ابزار نمی‌تواند سایت را باز کند؟ ', el('button', { cls: 'link', onclick: does(() => act('confirm', { on: true }), 'ثبت شد.') }, 'خودم دیدم، ساختار ساخته شده است')]));
  const outside = data.platform === 'none' ? hand('فهرست کار برای طراح سایت') : data.platform && !wordpress ? hand('اجرا را به برنامه‌نویس یا مدل بسپارید')
    : wordpress && el('details', { cls: 'hand' }, el('summary', {}, 'بدون اتصال: سپردن اجرا به برنامه‌نویس یا مدل'), hand('اجرا بیرون از این ابزار'));

  const after = building && finished && wordpress && el('section', { cls: 'panel' }, el('h2', {}, 'کارهایی که در خود وردپرس می‌ماند'), el('ul', { cls: 'todo plain' }, [
    'دسته‌ها و برگه‌های اصلی را در منو بگذارید: نمایش ← فهرست‌ها، به همان ترتیب درخت.',
    'برگهٔ «بلاگ» را در تنظیمات ← خواندن به‌عنوان برگهٔ نوشته‌ها انتخاب کنید.',
    'در افزونهٔ سئو breadcrumb را روشن کنید و ببینید نقشهٔ سایت، دستهٔ محصول و برگه‌ها را دارد.',
    'در افزونهٔ سئو صفحه‌های برچسب و فیلتر محصول را noindex بگذارید تا صفحهٔ کم‌محتوا ایندکس نشود.'].map((t) => el('li', {}, t))));
  const log = data.log.length > 0 && el('details', { cls: 'panel' }, el('summary', {}, 'کارهایی که ابزار در سایت انجام داده'), el('ul', { cls: 'plain small', style: 'margin-top:.6rem' }, data.log.map((l) => el('li', {}, /^https?:/.test(l.url) ? el('a', { href: l.url, target: '_blank', rel: 'noreferrer' }, l.text) : l.text, el('span', { cls: 'muted' }, ` ${ago(l.at)}`)))));
  root.replaceChildren(...[answers, wordpress ? connection() : outside, attributes, pages, after, wordpress && outside, log].filter(Boolean));
}
