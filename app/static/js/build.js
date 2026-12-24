import { ago, approve, busy, el, go, num, toast } from './core.js';
import { chooser } from './models.js';

const wave = (n) => `موج ${num(n)}`;
const short = (url) => el('bdi', { cls: 'url small' }, url.replace(/^https?:\/\/[^/]+/, '') || '/');
const SEEN = { ok: ['در سایت هست', 'done'], moved: ['به آدرس دیگری می‌رود', 'mid'], missing: ['هنوز در سایت نیست', 'mid'], blocked: ['سایت اجازه نداد', 'strong'], error: ['باز نشد', 'strong'] };
const PLAN = { create: ['ساخته می‌شود', 'mid'], exists: ['در سایت هست', 'done'], later: ['همراه متنش', ''], skip: ['', ''] };

/**
 * صفحه‌های ساختار در سایت. سه حالت دارد: فقط فهرست، بررسی سایت از بیرون (سایتی که دیگری می‌سازد)،
 * و در سایت وردپرسی وصل‌شده پیش‌نمایش و ساخت صفحه‌های انتخاب‌شده.
 */
export function pagesPanel({ slug, data, act, does, again, ask, builds, traits, keep, carry }) {
  const { pages, progress, probe } = data;
  const count = (rows) => [1, 2, 3].map((n) => [n, rows.filter((r) => r.wave === n).length]).filter(([, c]) => c).map(([n, c]) => `${num(c)} در ${wave(n)}`).join('، ');
  const box = el('div'), tools = el('div'), said = el('p', { cls: 'small', 'aria-live': 'polite' }), bar = el('i', { style: 'width:0' }), meter = el('div', { hidden: true }, el('div', { cls: 'progress' }, bar), said);
  const step = (done, total, name) => { meter.hidden = false; bar.style.width = `${(done / total) * 100}%`; said.textContent = name; };
  const table = (heads, rows) => el('div', { cls: 'table map pages-tree' }, el('table', {}, el('thead', {}, el('tr', {}, heads.map((h) => el('th', { scope: 'col' }, h)))), el('tbody', {}, rows)));
  const leaf = (r, ...more) => el('td', { cls: 'leaf', style: `--d:${r.depth}` }, el('div', {}, r.title, more));

  // ---------- فهرست و بررسی از بیرون ----------
  const same = (key, url, message) => does(() => act('same', { key, url }), message);
  const found = (r) => {
    const s = r.seen, [text, level] = s ? SEEN[s.state] : r.there ? SEEN.ok : ['بررسی نشده', ''];
    return el('td', { cls: 'small' }, el('span', { cls: `tag ${level}` }, text), s && !['ok', 'missing'].includes(s.state) && s.code >= 400 ? ` کد ${num(s.code)}` : '',
      s && s.notes.length > 0 && el('ul', { cls: 'plain down' }, s.notes.map((n) => el('li', {}, n))),
      s?.state === 'moved' && el('div', {}, short(s.to), ' ', el('button', { cls: 'link', onclick: same(r.key, s.to, 'آدرس صفحه در ساختار عوض شد.') }, 'آدرس درست همین است')),
      r.like && el('div', {}, 'شاید همین است: ', short(r.like), ' ', el('button', { cls: 'link', onclick: same(r.key, r.like, 'آدرس صفحه در ساختار عوض شد.') }, 'بله، همین است')),
      s && r.key !== '/' && !r.there && !r.like && s.state !== 'moved' && el('div', {}, el('button', { cls: 'link', onclick: does(async () => {
        const url = prompt(`آدرس «${r.title}» در سایت`, s.url);
        return url === null ? false : act('same', { key: r.key, url });
      }, 'آدرس صفحه ثبت شد.') }, 'هست، آدرسش را می‌نویسم')));
  };
  const list = () => box.replaceChildren(table(['صفحه', 'آدرس', builds ? 'در وردپرس' : 'نوع', 'موج', 'وضعیت'], pages.map((r) => el('tr', {}, leaf(r), el('td', { cls: 'goal' }, short(r.url)), el('td', {}, (builds && r.type) || r.section), el('td', {}, num(r.wave)), found(r)))));

  const inspect = async (e) => {
    const button = e.currentTarget;
    let stop = false, done = 0;
    button.disabled = true;
    step(0, 1, 'باز کردن سایت، robots.txt و نقشهٔ سایت…');
    try {
      const { keys } = await act('survey'), halt = el('button', { cls: 'btn', onclick: () => { stop = true; halt.disabled = true; } }, 'توقف');
      button.replaceWith(halt);
      const states = [], rest = keys.filter((k) => k !== '/');
      for (let i = 0; i < rest.length && !stop; i += i ? 4 : 3) {
        step(done, rest.length, `بررسی ${num(done + 1)} از ${num(rest.length)} صفحه`);
        const { seen } = await act('check', { keys: i ? rest.slice(i, i + 4) : ['/', ...rest.slice(0, 3)] });
        const some = Object.entries(seen).filter(([k]) => k !== '/').map(([, s]) => s);
        states.push(...some);
        done += some.length;
        if (i === 0 && some.length && some.every((s) => s === 'blocked')) throw new Error('سایت صفحهٔ اصلی را باز کرد ولی صفحه‌های دیگر را به این سرور نشان نداد. IP سرور را در فایروال سایت مجاز کنید.');
      }
      const ok = states.filter((s) => s === 'ok').length;
      toast(`${num(ok)} صفحه در سایت هست و ${num(states.length - ok)} صفحه نیست یا باز نشد.`);
    } catch (error) { toast(error.message); }
    await again();
  };

  // ---------- پیش‌نمایش و ساخت در وردپرس ----------
  const preview = async (problems = []) => {
    await keep();
    const plan = await act('plan'), fresh = plan.rows.filter((r) => r.action === 'create'), byKey = new Map(fresh.map((r) => [r.key, r]));
    const waves = [...new Set(fresh.map((r) => r.wave))].sort(), picked = new Set(), boxes = new Map(), cells = new Map();
    // والد ساخته‌نشده همراه فرزندش می‌آید و فرزند بدون والد نمی‌ماند
    const add = (key) => { for (let r = byKey.get(key); r; r = byKey.get(r.after)) picked.add(r.key); };
    const drop = (key) => { picked.delete(key); fresh.filter((r) => r.after === key && picked.has(r.key)).forEach((r) => drop(r.key)); };
    const only = (rows) => { picked.clear(); rows.forEach((r) => add(r.key)); };
    // موج اول پیش‌فرض است؛ موج‌های بعد را کاربر خودش انتخاب می‌کند تا دستهٔ خالی زودتر از متنش در سایت نیاید
    only(progress.done ? [] : fresh.filter((r) => r.wave === waves[0]));
    const news = traits(), withTraits = el('input', { type: 'checkbox', checked: news.length > 0, onchange: () => draw() });
    const chosen = () => fresh.filter((r) => picked.has(r.key)), extra = () => (withTraits.checked ? news : []);
    const says = () => {
      const cats = chosen().filter((r) => r.kind === 'product_cat').length, drafts = picked.size - cats;
      return [cats && `${num(cats)} دستهٔ محصول که همان لحظه در سایت دیده می‌شوند`, drafts && `${num(drafts)} برگهٔ پیش‌نویس`, extra().length && `${num(extra().length)} ویژگی محصول`].filter(Boolean);
    };
    const start = el('button', { cls: 'btn main', onclick: () => run() }), hint = el('p', { cls: 'small' });
    const draw = () => {
      boxes.forEach((input, key) => { input.checked = picked.has(key); });
      const total = picked.size + extra().length;
      start.textContent = `ساخت ${num(total)} مورد در سایت`;
      start.disabled = !total;
      hint.textContent = total ? `${says().join('، ')}.` : 'چیزی انتخاب نشده است.';
      pills.replaceChildren(...sets.map(([title, rows]) => el('button', { cls: 'pick', 'aria-pressed': String(rows.length === picked.size && rows.every((r) => picked.has(r.key))), onclick: () => { only(rows); draw(); } }, title, el('span', { cls: 'muted' }, num(rows.length)))));
    };
    const upto = (n) => fresh.filter((r) => r.wave <= n);
    const sets = [...waves.slice(0, -1).map((n, i) => [i ? `تا ${wave(n)}` : wave(n), upto(n)]), ['همه', fresh], ['هیچ‌کدام', []]], pills = el('div', { cls: 'pills' });

    async function run() {
      const cats = chosen().some((r) => r.kind === 'product_cat');
      if (!await approve('ساخت در سایت', { items: says(), note: `${cats ? 'دسته‌ها تا متنشان منتشر نشود خالی‌اند. ' : ''}چیزی حذف یا بازنویسی نمی‌شود.`, ok: 'ساختن در سایت' })) return;
      let stop = false, done = 0;
      const failed = new Set(), errors = [], halt = el('button', { cls: 'btn', onclick: () => { stop = true; halt.disabled = true; } }, 'توقف');
      const jobs = [...chosen().map((r) => ({ name: r.title, key: r.key, up: r.after, run: () => act('build', { key: r.key }) })), ...extra().map((a) => ({ name: `ویژگی ${a.name}`, run: () => act('attribute', { name: a.name }) }))];
      tools.querySelectorAll('button,input').forEach((b) => { b.disabled = true; });
      boxes.forEach((input) => { input.disabled = true; });
      start.replaceWith(halt);
      for (const job of jobs) {
        if (stop) break;
        step(done, jobs.length, `${num(done + 1)} از ${num(jobs.length)}: ${job.name}`);
        try {
          if (job.up && failed.has(job.up)) throw new Error('والدش ساخته نشد.');
          await job.run();
          cells.get(job.key)?.replaceChildren(el('span', { cls: 'tag done' }, 'ساخته شد'));
        } catch (error) {
          failed.add(job.key);
          errors.push(`«${job.name}»: ${error.message}`);
          cells.get(job.key)?.replaceChildren(el('span', { cls: 'tag strong' }, 'ساخته نشد'));
        }
        done += 1;
      }
      const good = done - errors.length;
      toast(errors.length ? `${num(good)} مورد ساخته شد و ${num(errors.length)} مورد نه.` : stop ? `متوقف شد؛ ${num(good)} مورد ساخته شد.` : `${num(good)} مورد در سایت ساخته شد.`);
      await again({ preview: true, problems: errors });
    }

    meter.hidden = true;
    box.replaceChildren(table(['صفحه', 'آدرس در سایت', 'در وردپرس', 'موج', 'نتیجه'], plan.rows.map((r) => {
      const [text, level] = PLAN[r.action], cell = el('td', { cls: 'small' }, text && el('span', { cls: `tag ${level}` }, text), r.action === 'create' && el('div', { cls: 'muted' }, r.kind === 'product_cat' ? 'فوراً دیده می‌شود' : 'پیش‌نویس'));
      const tick = r.action === 'create' && el('input', { type: 'checkbox', 'aria-label': `ساخت ${r.title}`, onchange: (e) => { (e.target.checked ? add : drop)(r.key); draw(); } });
      if (tick) boxes.set(r.key, tick);
      cells.set(r.key, cell);
      return el('tr', { cls: r.action === 'skip' ? 'dim' : null }, el('td', { cls: 'leaf', style: `--d:${r.depth}` }, el('div', {}, tick ? el('label', {}, tick, r.title) : r.title, r.note && el('div', { cls: 'muted small' }, r.note))), el('td', { cls: 'goal' }, short(r.url)), el('td', {}, r.type), el('td', {}, num(r.wave)), cell);
    })));
    tools.replaceChildren(...[
      problems.length > 0 && el('div', { cls: 'notice bad' }, el('strong', {}, 'این‌ها ساخته نشدند'), el('ul', { cls: 'plain small' }, problems.map((t) => el('li', {}, t))), el('p', { cls: 'small' }, 'بعد از رفع مشکل دوباره «ساخت» را بزنید؛ چیزی که ساخته شده دوباره ساخته نمی‌شود.')),
      fresh.length || news.length ? el('div', { cls: 'choose' }, fresh.length > 0 && el('div', {}, el('h3', {}, 'چه چیزی ساخته شود؟'), progress.done && el('p', { cls: 'small', style: 'margin-bottom:.5rem' }, 'موج اول در سایت است. موج بعد را وقتی بسازید که متن‌هایش نزدیک آماده شدن است.'), pills), news.length > 0 && el('label', { cls: 'check' }, withTraits, `${num(news.length)} ویژگی محصول هم ساخته شود`),
        el('div', { cls: 'row' }, start, hint)) : el('p', { cls: 'up' }, '✓ همهٔ دسته‌ها و برگه‌های ساختار در سایت هستند.'),
      plan.later > 0 && el('p', { cls: 'muted small' }, `${num(plan.later)} مقاله و محصول همراه متنشان ساخته می‌شوند تا صفحهٔ خالی در سایت نماند.`)].filter(Boolean));
    draw();
  };

  // ---------- چیزهایی که پیش از ساخت باید روشن شوند ----------
  const latin = data.answers.slugs === 'latin';
  const before = [
    data.unclear > 0 && el('li', {}, el('p', {}, `${num(data.unclear)} مورد در ساختار سایت هنوز روشن نشده است، مثل آدرس تکراری یا خوشهٔ جاافتاده.`), el('div', { cls: 'row' }, el('button', { cls: 'btn', onclick: () => go(slug, 'structure', { step: 'structure' }) }, 'دیدن در ساختار'))),
    data.odd_slugs > 0 && el('li', {}, el('p', {}, data.answers.slugs ? `${num(data.odd_slugs)} صفحهٔ ساخته‌نشده هنوز اسلاگ ${latin ? 'فارسی' : 'انگلیسی'} دارد.` : 'اسلاگ‌ها یک‌دست نیستند: چند تا فارسی و چند تا انگلیسی.', ' پیش از ساخت یک‌دستشان کنید؛ بعد از انتشار، عوض کردن آدرس ریدایرکت می‌خواهد.'), chooser('یک‌دست کردن', ask('site-slugs')))].filter(Boolean);

  // ---------- یافته‌های بررسی سایت ----------
  const flaws = probe ? [
    probe.closed && 'robots.txt صفحهٔ اصلی را به روی گوگل بسته است؛ تا باز نشود هیچ صفحه‌ای ایندکس نمی‌شود.',
    probe.hidden && 'صفحهٔ اصلی noindex دارد و در گوگل نمی‌آید.',
    probe.always && 'آدرسی که وجود ندارد هم با کد ۲۰۰ باز می‌شود. برنامه‌نویس باید برای صفحهٔ ناموجود کد ۴۰۴ برگرداند، وگرنه گوگل صفحه‌های بی‌معنی ایندکس می‌کند.',
    !probe.sitemap && 'نقشهٔ سایت (‎/sitemap.xml) پیدا نشد؛ برای ایندکس سریع‌تر صفحه‌های تازه لازم است.'].filter(Boolean) : [];
  const findings = flaws.length > 0 && el('ul', { cls: 'decide' }, flaws.map((t) => el('li', {}, el('p', {}, t))));
  const others = probe?.others.length > 0 && el('details', { style: 'margin-top:1rem' }, el('summary', {}, `${num(probe.others.length + probe.more)} صفحهٔ سایت در این ساختار نیست`),
    el('p', { cls: 'small', style: 'margin:.4rem 0' }, 'اگر یکی از این‌ها همان صفحهٔ درخت با آدرس دیگری است، صفحهٔ تکراری نسازید؛ جلوی همان ردیف «هست، آدرسش را می‌نویسم» را بزنید.'),
    el('ul', { cls: 'plain small' }, probe.others.map((u) => el('li', {}, el('a', { href: u, target: '_blank', rel: 'noreferrer' }, short(u))))));

  const main = !data.approved ? el('button', { cls: 'btn main', onclick: () => go(slug, 'structure', { step: 'structure' }) }, 'رفتن به ساختار سایت')
    : builds ? el('button', { cls: 'btn main', onclick: busy(() => preview()) }, 'پیش‌نمایش در سایت') : !data.site && data.platform && el('button', { cls: `btn${data.platform === 'custom' ? ' main' : ''}`, onclick: inspect }, probe ? 'بررسی دوبارهٔ سایت' : 'بررسی سایت');
  const why = !data.approved ? 'اول ساختار سایت را تأیید کنید؛ چیزی که ساخته می‌شود همان درخت تأییدشده است.'
    : builds ? 'اول پیش‌نمایش را می‌بینید: چه چیزی، با چه آدرسی و زیر کدام دسته. بعد انتخاب می‌کنید کدام‌ها ساخته شوند؛ بهتر است از موج ۱ شروع کنید.'
      : data.platform === 'custom' ? 'بعد از کار برنامه‌نویس «بررسی سایت» را بزنید. ابزار مثل گوگل هر آدرس را باز می‌کند و کد پاسخ، noindex، canonical، Title و H1 را می‌بیند. چیزی در سایت عوض نمی‌شود.'
        : data.site ? 'ساختن صفحه‌ها در سایت با مدیر ابزار است.' : data.platform === 'none' ? 'سایت که بالا آمد «بررسی سایت» را بزنید تا معلوم شود چه چیزی ساخته شده است.' : data.platform ? 'بعد از اتصال، وضعیت هر صفحه و آدرس دقیقش در وردپرس اینجا می‌آید. دسته‌های ووکامرس معمولاً پیشوندی مثل ‎/product-category/‎ می‌گیرند.' : 'همین‌ها ساخته می‌شوند. اول بگویید سایت با چه ساخته می‌شود.';
  list();
  const panel = el('section', { cls: 'panel' }, el('header', {}, el('div', {}, el('h2', {}, 'صفحه‌ها در سایت'),
    el('p', { cls: 'muted small' }, `${num(pages.length)} صفحه: ${count(pages)}. ${progress.made ? `${num(progress.made)} از ${num(progress.total)} در سایت هست.` : ''}${probe ? ` آخرین بررسی ${ago(probe.at)}.` : ''}`)),
  el('div', { cls: 'row' }, el('button', { cls: 'link small', onclick: () => go(slug, 'structure', { step: 'structure' }) }, 'ویرایش ساختار'), main)),
  el('p', { cls: 'small', style: 'margin-bottom:.8rem' }, why), before.length > 0 && el('ul', { cls: 'decide' }, before), findings, meter, tools, box, others);
  if (carry?.preview && builds) preview(carry.problems).catch((error) => toast(error.message));
  return panel;
}
