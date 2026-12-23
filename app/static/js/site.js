import { ago, api, busy, el, field, go, num, toast } from './core.js';
import { chooser } from './models.js';

const WP = ['woocommerce', 'wordpress'];
const ROLES = { administrator: 'مدیر کل', shop_manager: 'مدیر فروشگاه', editor: 'ویرایشگر', author: 'نویسنده' };
const SEO = { yoast: 'Yoast', rankmath: 'Rank Math' };
const path = (url) => el('bdi', { cls: 'url small' }, url.replace(/^https?:\/\/[^/]+/, '') || '/');

/** پیاده‌سازی ساختار: چند پرسش، وصل کردن سایت، پیش‌نمایش و ساخت با تأیید. */
export async function site({ root, project, state, params }) {
  const { slug } = project;
  const data = await api('GET', `/api/projects/${slug}/site`);
  const act = (action, body) => api('POST', `/api/projects/${slug}/site/${action}`, body);
  const again = async () => { const y = scrollY; await site({ root, project, state, params }); scrollTo(0, y); };
  const does = (work, message) => busy(async () => { const r = await work(); if (r === false) return; if (message) toast(typeof message === 'function' ? message(r) : message); await again(); });
  const ask = (playbook) => () => go(slug, 'pack', { playbook, step: params.step || (project.mode === 'new' && 'site') });
  const admin = state.user.role === 'admin', wordpress = WP.includes(data.platform), info = data.site;
  if (data.login) toast(data.login.message);

  // ---------- پرسش‌ها ----------
  const building = project.mode === 'new';
  const asked = data.questions.filter((q) => (building || q.id === 'platform') && !(q.id === 'platform' && info));
  const question = (q) => el('div', { cls: 'question' }, el('h3', {}, q.title), q.why && el('p', { cls: 'muted small' }, q.why),
    el('div', { cls: 'pills' }, Object.entries(q.options).map(([key, title]) => el('button', { cls: 'pick', 'aria-pressed': String(data.answers[q.id] === key), onclick: does(() => act('answer', { [q.id]: key })) }, title, q.best === key && el('span', {}, 'پیشنهاد ما')))),
    q.id === 'slugs' && data.odd_slugs > 0 && el('div', { cls: 'follow' }, el('p', {}, `${num(data.odd_slugs)} صفحهٔ ساخته‌نشده هنوز اسلاگ ${data.answers.slugs === 'latin' ? 'فارسی' : 'انگلیسی'} دارد. مدل فقط اسلاگ‌ها را عوض می‌کند و درخت همان می‌ماند.`), chooser('یک‌دست کردن', ask('site-slugs'))));
  const answers = asked.length > 0 && el('section', { cls: 'panel' }, el('h2', {}, info ? 'انتخاب‌های شما' : 'چند پرسش پیش از ساخت'), asked.map(question));

  // ---------- ویژگی‌های محصول ----------
  const lines = data.attributes.map((a) => ({ name: el('input', { value: a.name, 'aria-label': 'نام ویژگی' }), slug: el('input', { value: a.slug, dir: 'ltr', 'aria-label': 'اسلاگ' }), values: el('input', { value: a.values.join('، '), 'aria-label': 'مقدارها' }), for: a.for, id: a.id }));
  const rows = el('tbody');
  const drawRows = () => rows.replaceChildren(...lines.map((l) => el('tr', {}, el('td', {}, l.name), el('td', {}, l.slug), el('td', {}, l.values, l.for && el('div', { cls: 'muted small' }, `برای ${l.for}`)),
    el('td', { cls: 'small' }, l.id ? el('span', { cls: 'up' }, 'در سایت') : el('button', { cls: 'link', onclick: () => { lines.splice(lines.indexOf(l), 1); drawRows(); } }, 'برداشتن')))));
  drawRows();
  const attributes = building && data.platform === 'woocommerce' && data.answers.attributes === 'yes' && el('section', { cls: 'panel' }, el('header', {}, el('div', {}, el('h2', {}, 'ویژگی‌های محصول'),
    el('p', { cls: 'muted small' }, 'مقدارها را با «،» جدا کنید. این‌ها همراه ساختار ساخته می‌شوند و بعد هنگام ثبت محصول انتخابشان می‌کنید.'))),
  lines.length > 0 && el('div', { cls: 'table map attrs' }, el('table', {}, el('thead', {}, el('tr', {}, ['ویژگی', 'اسلاگ انگلیسی', 'مقدارها', ''].map((h) => el('th', { scope: 'col' }, h)))), rows)),
  el('div', { cls: 'row', style: 'margin-top:.8rem' }, chooser(lines.length ? 'تکمیل' : 'پیشنهاد', ask('site-attributes')),
    el('button', { cls: 'btn', onclick: () => { if (!lines.length) return act('attributes', { items: [{ name: 'ویژگی تازه' }] }).then(again); lines.push({ name: el('input'), slug: el('input', { dir: 'ltr' }), values: el('input') }); drawRows(); return null; } }, 'افزودن دستی'),
    lines.length > 0 && el('button', { cls: 'btn main', onclick: does(() => act('attributes', { items: lines.map((l) => ({ name: l.name.value, slug: l.slug.value, values: l.values.value, for: l.for || '' })) }), (r) => `${num(r.count)} ویژگی ذخیره شد.`) }, 'ذخیرهٔ ویژگی‌ها')));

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
        el('div', { cls: 'row' }, el('button', { cls: 'btn', onclick: does(() => act('refresh'), 'وضعیت سایت تازه شد.') }, 'بررسی دوباره'), el('button', { cls: 'link small', onclick: does(() => confirm('اتصال قطع و رمز از سرور پاک شود؟ چیزی در سایت عوض نمی‌شود.') && act('forget'), 'اتصال قطع شد.') }, 'قطع اتصال'))),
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

  // ---------- پیش‌نمایش و ساخت ----------
  const zone = el('div', { 'aria-live': 'polite' });
  const blocked = !data.approved && 'اول ساختار سایت را تأیید کنید؛ چیزی که ساخته می‌شود همان درخت تأییدشده است.';
  const TAG = { create: ['ساخته می‌شود', 'mid'], exists: ['در سایت هست', ''], later: ['همراه محتوایش', ''], skip: ['', ''] };
  const openAt = (r) => (r.kind === 'product_cat' ? 'فوراً دیده می‌شود' : 'پیش‌نویس');
  async function preview() {
    const plan = await act('plan');
    const fresh = plan.rows.filter((r) => r.action === 'create'), traits = data.answers.attributes === 'yes' ? data.attributes.filter((a) => !a.id) : [];
    const cats = fresh.filter((r) => r.kind === 'product_cat').length, drafts = fresh.length - cats;
    const says = [cats && `${num(cats)} دستهٔ محصول که همان لحظه در سایت باز می‌شوند (وردپرس برای دسته پیش‌نویس ندارد)`, drafts && `${num(drafts)} برگهٔ پیش‌نویس که فقط در پیشخوان دیده می‌شوند`, traits.length && `${num(traits.length)} ویژگی محصول`].filter(Boolean);
    const cells = new Map();
    const table = el('div', { cls: 'table map pages-tree' }, el('table', {}, el('thead', {}, el('tr', {}, ['صفحه', 'آدرس در سایت', 'در وردپرس', 'نتیجه'].map((h) => el('th', { scope: 'col' }, h)))),
      el('tbody', {}, plan.rows.map((r) => {
        const [text, level] = TAG[r.action], cell = el('td', {}, text && el('span', { cls: `tag ${level}` }, text), r.action === 'create' && el('div', { cls: 'muted small' }, openAt(r)));
        cells.set(r.key, cell);
        return el('tr', { cls: r.action === 'skip' ? 'dim' : null }, el('td', { cls: 'leaf', style: `--d:${r.depth}` }, el('div', {}, r.title, r.note && el('div', { cls: 'muted small' }, r.note))), el('td', { cls: 'goal' }, path(r.url)), el('td', {}, r.type), cell);
      }))));
    const total = fresh.length + traits.length;
    const bar = el('i', { style: 'width:0' }), said = el('p', { cls: 'small' }), problems = el('ul', { cls: 'decide' });
    let stop = false;
    const start = el('button', { cls: 'btn main', onclick: async () => {
      if (!confirm(`این‌ها در سایت ساخته شوند؟\n\n${says.map((t) => `• ${t}`).join('\n')}\n\nچیزی حذف یا بازنویسی نمی‌شود.`)) return;
      start.replaceWith(el('button', { cls: 'btn', onclick: (e) => { stop = true; e.currentTarget.disabled = true; } }, 'توقف'));
      let done = 0;
      const failed = new Set(), jobs = [...fresh.map((r) => ({ name: r.title, key: r.key, up: r.after, run: () => act('build', { key: r.key }) })), ...traits.map((a) => ({ name: `ویژگی ${a.name}`, run: () => act('attribute', { name: a.name }) }))];
      for (const job of jobs) {
        if (stop) break;
        said.textContent = `${num(done + 1)} از ${num(total)}: ${job.name}`;
        try {
          if (job.up && failed.has(job.up)) throw new Error('والدش ساخته نشد.');
          await job.run();
          cells.get(job.key)?.replaceChildren(el('span', { cls: 'up' }, '✓ ساخته شد'));
        } catch (error) {
          failed.add(job.key);
          cells.get(job.key)?.replaceChildren(el('span', { cls: 'down' }, 'انجام نشد'));
          problems.append(el('li', {}, el('p', {}, `«${job.name}»: ${error.message}`)));
        }
        done += 1;
        bar.style.width = `${(done / total) * 100}%`;
      }
      const good = done - problems.children.length;
      toast(problems.children.length ? `${num(good)} مورد ساخته شد و ${num(problems.children.length)} مورد نه.` : stop ? `متوقف شد؛ ${num(good)} مورد ساخته شد.` : 'همهٔ صفحه‌ها ساخته شدند.');
      if (problems.children.length) { said.textContent = `${num(good)} مورد ساخته شد. بقیه را بعد از رفع مشکل دوباره پیش‌نمایش بگیرید و بسازید.`; return; }
      await again();
    } }, `تأیید و ساخت ${num(total)} مورد`);
    implement.hidden = true;
    zone.replaceChildren(el('section', { cls: 'panel' }, el('header', {}, el('div', {}, el('h2', {}, total ? 'این ساختار در سایت پیاده شود؟' : 'همهٔ دسته‌ها و صفحه‌ها در سایت هستند'),
      total ? el('ul', { cls: 'plain' }, says.map((t) => el('li', {}, t))) : el('p', { cls: 'muted small' }, 'چیزی برای ساختن نمانده است.'), plan.later > 0 && el('p', { cls: 'muted small' }, `${num(plan.later)} مقاله و محصول وقتی محتوایشان آماده شد ساخته می‌شوند، تا صفحهٔ خالی در سایت نماند.`)),
    el('div', { cls: 'row' }, el('button', { cls: 'link small', onclick: busy(preview) }, 'پیش‌نمایش دوباره'), total > 0 && start)), total > 0 && [el('div', { cls: 'progress' }, bar), said, problems], table));
  }

  const made = data.progress, finished = made.done;
  const implement = building && info && admin && el('section', { cls: `panel${finished || blocked ? '' : ' spot'}` }, el('div', {}, el('h2', {}, finished ? 'ساختار در سایت پیاده شده است' : 'می‌خواهید این ساختار در سایت شما پیاده شود؟'),
    el('p', { cls: 'small' }, blocked || (finished ? `${num(made.made)} دسته و صفحه در سایت هست. اگر درخت را عوض کردید، دوباره پیش‌نمایش بگیرید.` : 'اول پیش‌نمایش را می‌بینید: چه چیزی، با چه آدرسی و زیر کدام دسته ساخته می‌شود. تا تأیید نکنید چیزی در سایت عوض نمی‌شود.'))),
  blocked ? el('button', { cls: 'btn main', onclick: () => go(slug, 'structure', { step: 'structure' }) }, 'رفتن به ساختار سایت') : el('button', { cls: `btn${finished ? '' : ' main'}`, onclick: busy(preview) }, 'دیدن پیش‌نمایش'));

  // ---------- سایتی که ابزار به آن دسترسی ندارد ----------
  const hand = (title) => el('section', { cls: 'panel' }, el('h2', {}, title), el('p', { style: 'margin:.3rem 0 .8rem' }, 'دستور کار کامل با درخت سایت، آدرس‌ها، ویژگی‌ها و متن‌های تأییدشده آماده می‌شود. آن را به Claude، GPT یا Antigravity بدهید که به کد یا پنل سایت دسترسی دارد، یا مستقیم به برنامه‌نویس. مدل اول نقشهٔ کار را نشان می‌دهد و پیش از تأیید شما چیزی نمی‌سازد.'),
    el('div', { cls: 'row' }, chooser('سپردن اجرا', ask('site-build')), el('a', { cls: 'btn', href: `/api/projects/${slug}/handover.zip` }, 'دانلود محتوای تأییدشده (ZIP)')),
    building && data.approved && !wordpress && el('div', { cls: 'row', style: 'margin-top:1rem' }, data.confirmed ? [el('span', { cls: 'up' }, '✓ گفته‌اید ساختار در سایت ساخته شده است.'), el('button', { cls: 'link small', onclick: does(() => act('confirm', { on: false })) }, 'هنوز نه')]
      : el('button', { cls: 'btn', onclick: does(() => act('confirm', { on: true }), 'ثبت شد.') }, 'ساختار در سایت ساخته شد')));
  const outside = data.platform === 'none' ? el('section', { cls: 'panel' }, el('h2', {}, 'سایت هنوز بالا نیامده است'), el('p', {}, 'تقویم، بریف و محتوا را همین حالا جلو ببرید؛ سایت که آماده شد اینجا وصلش کنید تا همه‌چیز یکجا در آن گذاشته شود.'))
    : data.platform && !wordpress ? hand('اجرا را به مدل یا برنامه‌نویس بسپارید') : wordpress && el('details', { cls: 'hand' }, el('summary', {}, 'بدون اتصال: سپردن اجرا به مدل یا برنامه‌نویس'), hand('اجرا بیرون از این ابزار'));

  const after = building && finished && wordpress && el('section', { cls: 'panel' }, el('h2', {}, 'کارهایی که در خود وردپرس می‌ماند'), el('ul', { cls: 'todo plain' }, [
    'دسته‌ها و برگه‌های اصلی را در منو بگذارید: نمایش ← فهرست‌ها، به همان ترتیب درخت.',
    'برگهٔ «بلاگ» را در تنظیمات ← خواندن به‌عنوان برگهٔ نوشته‌ها انتخاب کنید.',
    'در افزونهٔ سئو breadcrumb را روشن کنید و ببینید نقشهٔ سایت، دستهٔ محصول و برگه‌ها را دارد.',
    'در افزونهٔ سئو صفحه‌های برچسب و فیلتر محصول را noindex بگذارید تا صفحهٔ کم‌محتوا ایندکس نشود.'].map((t) => el('li', {}, t))));
  const log = data.log.length > 0 && el('details', { cls: 'panel' }, el('summary', {}, 'کارهایی که ابزار در سایت انجام داده'), el('ul', { cls: 'plain small', style: 'margin-top:.6rem' }, data.log.map((l) => el('li', {}, /^https?:/.test(l.url) ? el('a', { href: l.url, target: '_blank', rel: 'noreferrer' }, l.text) : l.text, el('span', { cls: 'muted' }, ` ${ago(l.at)}`)))));
  root.replaceChildren(...[implement && !blocked && implement, zone, answers, attributes, wordpress && connection(), implement && blocked && implement, outside, after, log].filter(Boolean));
}
