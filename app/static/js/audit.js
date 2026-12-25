import { ago, api, approve, busy, copy, csv, day, digits, el, filePicker, go, num, pageLink, shortUrl, table, toast } from './core.js';

const LEVEL = { critical: 'strong', high: 'mid', medium: '', low: '' };
const WHEN = { critical: 'همین امروز رفع شود', high: 'همین هفته', medium: 'در برنامهٔ ماه', low: 'اگر وقت بود' };
// با دو صفحهٔ هم‌زمان و مکث بین درخواست‌ها؛ سایت کند به عدد بزرگ‌تر نزدیک است
const TIME = { 500: '۴ تا ۱۰ دقیقه', 2500: '۲۰ تا ۵۰ دقیقه', 7500: 'یک تا دو ساعت و نیم' };
const STAGE = { survey: 'خواندن robots.txt، نقشهٔ سایت و دادهٔ سرچ کنسول', google: 'پرسیدن وضعیت ایندکس از گوگل', judge: 'کنار هم گذاشتن داده‌ها و ساختن نتیجه' };
const STOPPED = { user: 'خواندن سایت را نگه داشته‌اید.', restart: 'سرور ابزار وسط کار دوباره راه افتاد.', down: 'سایت چند بار پشت هم پاسخ نداد؛ برای اینکه فشار بیشتری به آن نیاید، نگه داشته شد.' };
const EVERY = 2500, SHOWN = 10;

const dayOf = (iso) => day(iso.slice(0, 10));
const several = (n, one) => (n === 1 ? `یک ${one}` : `${num(n)} ${one}`);

export async function audit(place) {
  const { root, project } = place, { slug } = project;
  const data = await api('GET', `/api/projects/${slug}/audit`);
  const { run, result } = data, running = run?.status === 'running';
  const act = (action, body = {}) => api('POST', `/api/projects/${slug}/audit/${action}`, body);
  const again = async () => { if (!root.isConnected) return; const y = scrollY; await audit(place); scrollTo(0, y); };
  const pack = () => go(slug, 'pack', { playbook: 'technical-audit' });

  // ---------- پیشرفت ----------
  const work = el('div', { 'aria-live': 'polite' });
  const follow = async (first) => {
    const bar = el('i', { style: 'width:0' }), text = el('p', {}), note = el('p', { cls: 'muted small' }), stop = el('button', { cls: 'btn', onclick: busy(async () => { await act('stop'); note.textContent = 'بعد از صفحه‌ای که باز است می‌ایستد.'; }) }, 'نگه داشتن');
    const box = el('section', { cls: 'panel' }, el('div', { cls: 'row spread' }, el('div', {}, text, note), stop), el('div', { cls: 'progress' }, bar));
    const title = first.rule && result?.found.find((f) => f.id === first.rule)?.title;
    const draw = (r) => {
      const reading = r.stage === 'crawl' && !r.rule, share = r.goal ? r.done / r.goal : 0;
      text.textContent = title ? `بررسی دوبارهٔ «${title}»${r.goal ? `: ${num(r.done)} از ${num(r.goal)} صفحه` : ''}` : reading ? `${num(r.done)} صفحه خوانده شد${r.goal > r.done ? `، ${num(r.goal - r.done)} آدرس در صف است` : ''}` : `${STAGE[r.stage] || STAGE.judge}${r.goal && r.stage === 'google' ? `: ${num(r.done)} از ${num(r.goal)}` : ''}`;
      if (!r.stopping) note.textContent = title ? '' : [reading && r.minutes > 0 && `حدود ${num(r.minutes)} دقیقه مانده.`, 'می‌توانید این صفحه را ببندید؛ کار روی سرور ادامه دارد.'].filter(Boolean).join(' ');
      stop.hidden = !reading || r.stopping;
      bar.style.width = `${reading ? 5 + share * 80 : title ? Math.max(5, share * 95) : { survey: 3, google: 88, judge: 96 }[r.stage] || 96}%`;
    };
    draw(first);
    work.replaceChildren(box);
    for (;;) {
      await new Promise((r) => { setTimeout(r, first.rule ? 900 : EVERY); });
      if (!box.isConnected) return;
      if (document.hidden) continue;
      const now = (await api('GET', `/api/projects/${slug}/audit/progress`).catch(() => null))?.run;
      if (!box.isConnected) return;
      if (now?.status === 'running') draw(now);
      else if (now) return again();
    }
  };
  const begin = (action, body) => async () => { await act(action, body); await again(); };

  // ---------- شروع ----------
  const starter = () => {
    const biggest = Math.max(...data.sizes), hint = result ? Math.max(result.facts.mapped, result.facts.submitted, result.run.read) : 0;
    let size = data.sizes.find((s) => s >= hint * 1.15) || biggest;
    if (!hint) [, size] = data.sizes;
    const about = el('p', { cls: 'muted small', 'aria-live': 'polite' });
    const seg = el('div', { cls: 'seg', role: 'group', 'aria-label': 'حداکثر تعداد صفحه' }, data.sizes.map((s) => el('button', { type: 'button', 'data-size': s, onclick: () => choose(s) }, `${num(s)} صفحه`)));
    const choose = (s) => { size = s; for (const b of seg.children) b.setAttribute('aria-pressed', String(+b.dataset.size === s)); about.textContent = `معمولاً ${TIME[s]}، بسته به سرعت سایت. اگر سایت کوچک‌تر باشد زودتر تمام می‌شود؛ اگر بزرگ‌تر باشد، اول صفحه‌های پرکلیک و هدف خوانده می‌شوند.`; };
    choose(size);
    return el('div', { cls: 'form' }, el('div', {}, el('p', { cls: 'small muted', style: 'margin-bottom:.3rem' }, 'حداکثر چند صفحه خوانده شود؟'), seg, about), el('div', {}, el('button', { cls: 'btn main', onclick: busy(() => begin('start', { limit: size })()) }, result ? 'شروع ممیزی تازه' : 'شروع ممیزی')));
  };
  const others = (open) => el('details', { cls: result ? 'more' : 'panel', open }, el('summary', {}, el('strong', {}, 'سایت این سرور را راه نمی‌دهد؟')), el('ul', { cls: 'decide' },
    data.ip && el('li', {}, el('p', {}, el('strong', {}, 'مجاز کردن IP، بهترین راه. '), 'از مدیر هاست یا فایروال سایت بخواهید این IP را مجاز کند، بعد همین‌جا ممیزی را شروع کنید: ', el('bdi', { cls: 'url' }, data.ip)), el('button', { cls: 'btn', onclick: async () => { await copy(data.ip); toast('IP کپی شد.'); } }, 'کپی IP')),
    el('li', {}, el('p', {}, el('strong', {}, 'فایل Screaming Frog. '), 'سایت را با کامپیوتر خودتان بخزید، در تب ', el('bdi', {}, 'Internal'), ' دکمهٔ ', el('bdi', {}, 'Export'), ' را بزنید و فایل CSV را اینجا بدهید. اگر پیش از خزش Search Console را هم در آن وصل کنید لازم نیست؛ ابزار خودش وصل است.'),
      filePicker('انتخاب فایل CSV', { accept: '.csv,text/csv' }, async ([file]) => {
        if (file.size > 14e6) throw new Error('فایل بزرگ‌تر از ۱۴ مگابایت است. در Screaming Frog فیلتر HTML را بزنید و دوباره خروجی بگیرید.');
        await begin('table', { text: await file.text() })();
      })),
    data.gsc && el('li', {}, el('p', {}, el('strong', {}, 'فقط سرچ کنسول. '), 'صفحه‌ها باز نمی‌شوند؛ فقط صفحه‌هایی که از نتایج افتاده‌اند، وضعیت ایندکس صفحه‌های مهم و نقشهٔ سایت سنجیده می‌شود. چند دقیقه طول می‌کشد.'), el('button', { cls: 'btn', onclick: busy(begin('console')) }, 'ممیزی از سرچ کنسول'))));

  const paused = () => {
    const blocked = run.stopped === 'blocked' || run.status === 'blocked', from = run.source === 'crawl' && run.read > 0;
    return el('section', { cls: 'panel' }, el('h2', {}, run.status === 'failed' ? 'ممیزی کامل نشد' : blocked ? 'سایت این سرور را راه نداد' : 'ممیزی نیمه‌کاره است'), el('p', { style: 'margin:.3rem 0 .9rem;max-width:85ch' }, run.message || STOPPED[run.stopped] || '', run.status === 'paused' && from && ` ${num(run.read)} صفحه خوانده شده و از همان‌جا ادامه پیدا می‌کند.`),
      el('div', { cls: 'row' }, run.status === 'paused' && from && [el('button', { cls: 'btn main', onclick: busy(begin('resume')) }, 'ادامهٔ ممیزی'), run.read >= 5 && el('button', { cls: 'btn', onclick: busy(begin('finish')) }, `نتیجه از همین ${num(run.read)} صفحه`)], !(run.status === 'paused' && from) && !data.sample && run.source === 'crawl' && el('button', { cls: 'btn', onclick: busy(begin('start', { limit: run.limit })) }, 'امتحان دوباره')));
  };

  const top = [];
  if (data.sample) top.push(el('div', { cls: 'notice' }, 'این پروژه نمونه است و سایت واقعی ندارد. برای ممیزی، پروژهٔ خودتان را باز کنید.'));
  if (data.watch.alarms.length) top.push(el('div', { cls: 'notice bad' }, el('strong', {}, 'در سر زدن روزانه مشکل تازه دیده شد'), el('ul', { cls: 'turns' }, data.watch.alarms.map((a) => el('li', {}, pageLink(a.url, a.url), `: ${digits(a.what)} (از ${day(a.since)})`)))));
  const unfinished = run && !running && ['paused', 'blocked', 'failed'].includes(run.status);
  if (!result) {
    const blocked = run?.status === 'blocked' || run?.stopped === 'blocked';
    root.replaceChildren(...[...top, work, unfinished && paused(), !running && !data.sample && !blocked && el(unfinished ? 'details' : 'section', { cls: 'panel' }, unfinished ? el('summary', {}, el('strong', {}, 'شروع از نو')) : el('h2', {}, 'اولین ممیزی سایت'),
      !unfinished && el('p', { style: 'margin:.3rem 0 1rem;max-width:85ch' }, 'ابزار سایت را صفحه‌به‌صفحه مثل ربات گوگل باز می‌کند، با دادهٔ سرچ کنسول کنار هم می‌گذارد و می‌گوید کدام مشکل فنی به کدام صفحهٔ باارزش آسیب می‌زند، چرا و چطور رفع می‌شود. فقط می‌خواند؛ چیزی در سایت عوض نمی‌شود و سهمیه‌ای مصرف نمی‌کند.'), el('div', { style: unfinished && 'margin-top:.8rem' }, starter())), !running && !data.sample && others(blocked)].filter(Boolean));
    if (running) follow(run);
    return;
  }

  // ---------- یک مشکل ----------
  const checkable = result.run.source === 'crawl' && result.files && run?.id === result.run.id && !unfinished;
  const mark = (f, state, text) => busy(async () => { await act('mark', { rule: f.id, state }); toast(text); await again(); });
  const recheck = (f) => busy(async () => { await act('recheck', { rule: f.id }); place.checked = f; await again(); root.querySelector('.progress')?.scrollIntoView({ block: 'center' }); });
  const buttons = (f, d) => [checkable && !f.later && f.count > 0 && el('button', { cls: 'btn', onclick: recheck(f) }, 'بررسی دوباره'), f.count > 0 && el('button', { cls: 'btn', onclick: async () => { await copy(d.ticket); toast('کپی شد؛ برای کسی که رفعش می‌کند بفرستید.'); } }, 'کپی دستور کار'),
    ['orphans', 'deep'].includes(f.id) && project.gsc && el('button', { cls: 'link small', onclick: () => go(slug, 'links') }, 'لینک‌های پیشنهادی'), ['google_canonical', 'text_same'].includes(f.id) && project.gsc && el('button', { cls: 'link small', onclick: () => go(slug, 'pack', { playbook: 'cannibalization' }) }, 'ممیزی هم‌خوری با مدل'),
    ['slow', 'heavy'].includes(f.id) && el('button', { cls: 'link small', onclick: () => go(slug, 'speed') }, 'سرعت برای کاربران'),
    f.state === 'open' && el('button', { cls: 'link small', onclick: mark(f, 'done', checkable && !f.later ? 'ثبت شد. با «بررسی دوباره» مطمئن شوید.' : 'ثبت شد. در ممیزی بعدی سنجیده می‌شود.') }, 'انجام شد'),
    f.state === 'open' ? el('button', { cls: 'link small', onclick: mark(f, 'waived', 'کنار گذاشته شد؛ پایین همین صفحه می‌ماند.') }, 'لازم نیست') : el('button', { cls: 'link small', onclick: mark(f, '', 'به فهرست کارها برگشت.') }, 'برگرداندن به کارها')];
  const origin = (r) => {
    const [first, ...rest] = r.from || [];
    return [r.frame && el('div', {}, 'منو یا فوتر: ', el('bdi', {}, `«${r.frame}»`)), first && el('div', {}, pageLink(first[0], first[0]), first[1] && el('span', { cls: 'muted small' }, ' با متن ', el('bdi', {}, `«${first[1]}»`))), rest.length > 0 && el('details', { cls: 'small' }, el('summary', {}, `${num(rest.length)} صفحهٔ دیگر`), el('ul', { cls: 'turns' }, rest.map(([url, label]) => el('li', {}, pageLink(url, url), label && el('span', { cls: 'muted' }, ' ', el('bdi', {}, `«${label}»`))))))].filter(Boolean);
  };
  const places = (f, rows, aside) => {
    const has = (key) => rows.some((r) => (Array.isArray(r[key]) ? r[key].length : r[key]));
    const wave = (r, on) => busy(async () => { await act('skip', { rule: f.id, urls: [r.url], on }); toast(on ? 'این آدرس دیگر مشکل حساب نمی‌شود.' : 'به فهرست برگشت.'); await again(); });
    const columns = [{ title: f.site ? 'آدرس' : 'صفحه', raw: (r) => r.url, cell: (r) => el('div', {}, pageLink(r.url, r.url), r.note && el('div', { cls: 'small muted' }, digits(r.note))) }, has('group') && { title: 'یکسان در', raw: (r) => r.group, cell: (r) => el('span', { cls: 'small' }, el('bdi', {}, r.group || '')) }, { title: 'توضیح', raw: (r) => r.note },
      has('to') && { title: f.id === 'gone_traffic' ? 'مقصد پیشنهادی' : 'مقصد', raw: (r) => r.to, cell: (r) => (r.to ? pageLink(r.to, r.to) : '–') }, (has('from') || has('frame')) && { title: 'لینک در', raw: (r) => (r.from || []).map((s) => s[0]).join(' '), cell: (r) => { const found = origin(r); return el('div', {}, found.length ? found : '–'); } },
      has('clicks') && { title: 'کلیک ۹۰ روز', n: 1, raw: (r) => r.clicks, cell: (r) => num(r.clicks) }, has('impressions') && { title: 'نمایش ۹۰ روز', n: 1, raw: (r) => r.impressions, cell: (r) => num(r.impressions) }, has('past') && { title: 'کلیک ۱۶ ماه', n: 1, raw: (r) => r.past, cell: (r) => num(r.past || 0) },
      !f.site && { title: '', cell: (r) => el('button', { cls: 'link small', 'aria-label': `${aside ? 'برگرداندن' : 'عمدی است'}: ${r.url}`, onclick: wave(r, !aside) }, aside ? 'برگرداندن' : 'عمدی است') }].filter(Boolean);
    const box = el('div'), shown = columns.filter((c) => c.cell);
    let all = false;
    const draw = () => box.replaceChildren(table(shown, all ? rows : rows.slice(0, SHOWN)), el('div', { cls: 'row small', style: 'margin-top:.6rem;gap:1.2rem' }, rows.length > SHOWN && el('button', { cls: 'link', onclick: () => { all = !all; draw(); } }, all ? 'نمایش کمتر' : `نمایش هر ${num(rows.length)} مورد`), el('button', { cls: 'link', onclick: () => csv(`${slug}-${f.id}`, columns, rows) }, 'خروجی CSV'), f.count > rows.length && !aside && el('span', { cls: 'muted' }, `از ${num(f.count)} مورد، ${num(rows.length)} مورد مهم‌تر اینجاست.`)));
    draw();
    return box;
  };
  const inside = (f, d) => [el('div', { cls: 'two' }, el('section', {}, el('h3', {}, 'چرا مهم است'), el('p', {}, digits(f.why)), f.cause && el('p', { cls: 'few' }, digits(f.cause)), f.back && el('p', { cls: 'few' }, `${dayOf(f.back)} رفع‌شده یا انجام‌شده ثبت شده بود، ولی دوباره دیده شد.`)),
    el('section', {}, el('h3', {}, 'راه‌حل'), el('p', {}, digits(f.fix)), f.place && el('p', { style: 'margin-top:.35rem' }, el('strong', {}, 'کجا: '), f.place), f.check && el('p', { cls: 'muted small', style: 'margin-top:.35rem' }, 'بعد از رفع: ', digits(f.check)))),
  el('div', { cls: 'row' }, buttons(f, d)), f.later && el('p', { cls: 'muted small' }, 'این مورد با باز کردن دوبارهٔ صفحه معلوم نمی‌شود و در ممیزی بعدی سنجیده می‌شود.'), d.rows.length > 0 && places(f, d.rows), d.aside_rows.length > 0 && el('details', { cls: 'small' }, el('summary', {}, `${num(d.aside_rows.length)} آدرس را عمدی علامت زده‌اید`), places(f, d.aside_rows, true))].filter(Boolean);

  const connected = result.facts.connected;
  const row = (f) => {
    const body = el('div', { cls: 'inner' }), under = el('tr', { hidden: true, id: `find-${f.id}` }, el('td', { colspan: connected ? 5 : 4 }, body));
    const open = async (on) => {
      under.hidden = !on;
      place.open = on ? f.id : '';
      name.setAttribute('aria-expanded', String(on));
      if (!on || body.firstChild) return;
      body.replaceChildren(el('p', { cls: 'muted' }, 'در حال خواندن'));
      try { body.replaceChildren(...inside(f, await api('GET', `/api/projects/${slug}/audit/finding?rule=${f.id}`))); } catch (error) { body.replaceChildren(el('p', { cls: 'down' }, error.message)); }
    };
    const name = el('button', { cls: 'link word', 'aria-expanded': 'false', 'aria-controls': under.id, onclick: () => open(under.hidden) }, f.title);
    const kinds = f.site ? 'کل سایت' : f.kinds.map(([label, n, of]) => (of > n ? `${label} ${num(n)} از ${num(of)}` : `${label} ${num(n)}`)).join('، ');
    const main = el('tr', {}, el('td', {}, el('div', { cls: 'named' }, el('span', { cls: `tag ${LEVEL[f.level]}` }, data.levels[f.level]), el('div', {}, name, el('div', { cls: 'small muted' }, kinds, f.state === 'done' && el('span', { cls: 'tag done' }, f.later ? 'انجام شد؛ منتظر ممیزی بعد' : 'انجام شد؛ هنوز بررسی نشده'), f.back && f.state === 'open' && el('span', { cls: 'tag mid' }, 'برگشته'))))),
      el('td', { cls: 'n' }, f.site ? '–' : el('strong', {}, num(f.count)), f.fresh > 0 && !f.site && el('div', { cls: 'small down' }, f.fresh === f.count ? 'تازه' : `${num(f.fresh)} تازه`), f.less > 0 && el('div', { cls: 'small up' }, `${num(f.less)} رفع شد`)),
      connected && el('td', { cls: 'n extra' }, f.clicks ? num(f.clicks) : f.past ? [num(f.past), el('div', { cls: 'small muted' }, 'در ۱۶ ماه')] : '–'), el('td', { cls: 'extra' }, f.who), el('td', { cls: 'extra' }, f.effort));
    return { id: f.id, nodes: [main, under], open: () => open(true) };
  };
  const grid = (list) => {
    const rows = list.map(row);
    return { rows, node: el('table', { cls: 'words finds' }, el('thead', {}, el('tr', {}, ['مشکل', 'تعداد', connected && 'کلیک ۹۰ روز', 'مسئول', 'حجم کار'].filter(Boolean).map((t, i) => el('th', { scope: 'col', cls: i === 1 || (connected && i === 2) ? `n${i === 2 ? ' extra' : ''}` : i ? 'extra' : null }, t)))), el('tbody', {}, rows.map((r) => r.nodes))) };
  };

  // ---------- نتیجه ----------
  const { facts } = result, mine = result.found.filter((f) => f.state !== 'waived' && f.count > 0), away = result.found.filter((f) => f.state === 'waived' || !f.count);
  const count = (level) => mine.filter((f) => f.level === level && f.state === 'open').length;
  const scope = { crawl: result.run.left ? `${num(result.run.read)} صفحه خوانده شد و ${num(result.run.left)} آدرس دیگر هنوز خوانده نشده؛ پس این نتیجه یک نمونه است و صفحه‌های بی‌لینک سنجیده نشده‌اند.` : result.run.stopped ? `${num(result.run.read)} صفحه خوانده شد و خواندن نیمه‌کاره ماند؛ این نتیجه یک نمونه است.` : `همهٔ ${num(result.run.read)} صفحه‌ای که پیدا شد خوانده شد.`,
    table: `از فایل Screaming Frog با ${num(result.run.read)} صفحه. چیزهایی که در فایل نیست، پایین صفحه در «سنجیده نشد» آمده است.`, console: 'فقط از دادهٔ سرچ کنسول؛ خود صفحه‌ها باز نشده‌اند، پس بیشتر مشکل‌های فنی سنجیده نشده است.' }[result.run.source];
  const urgent = ['critical', 'high'].map((k) => [count(k), data.levels[k]]).filter(([n]) => n);
  const headline = !mine.length ? 'مشکلی پیدا نشد.' : urgent.length ? `${urgent.map(([n, t]) => several(n, `مشکل ${t}`)).join(' و ')} باز است؛ از بالای فهرست شروع کنید.` : 'مشکل بحرانی یا مهمی باز نیست.';
  const pagesAll = Math.max(facts.mapped, facts.indexable, facts.submitted, facts.seen, 1);
  const steps = [[facts.mapped || facts.submitted, 'در نقشهٔ سایت'], result.run.source !== 'console' && [facts.indexable, 'قابل ایندکس'], connected && [facts.seen, 'دیده‌شده در گوگل، ۹۰ روز']].filter(Boolean);
  const hidden = connected && result.run.source !== 'console' && facts.indexable >= 50 && facts.seen < facts.indexable / 2;
  const next = data.sizes.find((s) => s > result.run.limit);
  const more = result.run.source === 'crawl' && checkable && result.run.left > 0 && next && el('button', { cls: 'link', onclick: busy(begin('resume', { limit: next })) }, `خواندن تا ${num(next)} صفحه`);
  const summary = el('section', { cls: 'panel' }, el('header', {}, el('div', {}, el('h2', {}, headline), el('p', { cls: 'muted' }, `ممیزی ${dayOf(result.run.started)}. ${scope} `, more)),
    el('div', { cls: 'row' }, el('button', { cls: 'btn main', onclick: pack }, 'برنامهٔ رفع با مدل'), el('a', { cls: 'btn', href: `/api/projects/${slug}/audit/excel` }, 'دانلود Excel'), !running && el('button', { cls: 'link', onclick: () => { fresh.open = true; fresh.scrollIntoView({ block: 'center', behavior: 'smooth' }); } }, 'ممیزی دوباره'))),
  el('ol', { cls: 'ladder three' }, steps.map(([n, title]) => el('li', {}, el('strong', {}, num(n)), el('i', { style: `--n:${n / pagesAll}` }), el('span', {}, title)))),
  hidden && el('p', { cls: 'small few' }, `بیشتر صفحه‌های قابل ایندکس در ۹۰ روز حتی یک نمایش هم نگرفته‌اند. جدول «بخش‌های سایت» نشان می‌دهد کدام نوع صفحه‌ها.`));

  const newer = result.since ? mine.filter((f) => f.fresh > 0) : [];
  const past = result.fixed.length + newer.length > 0 && el('details', { cls: 'panel' }, el('summary', {}, el('strong', {}, result.since ? `از ممیزی ${dayOf(result.since)} تا حالا` : 'بعد از این ممیزی'), el('span', { cls: 'muted' }, `: ${[result.fixed.length && `${several(result.fixed.length, 'مشکل')} رفع شده`, newer.length && `${several(newer.length, 'مشکل')} صفحهٔ تازه دارد`].filter(Boolean).join('، ')}`)),
    el('ul', { cls: 'turns', style: 'margin-top:.6rem' }, result.fixed.map((f) => el('li', {}, el('span', { cls: 'up' }, 'رفع شد: '), f.title, f.count > 1 && ` (${num(f.count)} مورد)`, el('span', { cls: 'muted' }, `، ${dayOf(f.at)}`))), newer.map((f) => el('li', {}, el('span', { cls: 'down' }, 'تازه: '), f.title, !f.site && ` (${num(f.fresh)} مورد)`))));

  const owners = [...new Set(mine.map((f) => f.who))], list = el('div'), said_ = el('p', { cls: 'muted small' });
  const tabs = el('div', { cls: 'pills', role: 'group', 'aria-label': 'اهمیت' }), who = el('select', { 'aria-label': 'مسئول', onchange: () => draw() }, el('option', { value: '' }, 'همهٔ مسئول‌ها'), owners.map((o) => el('option', { value: o, selected: place.who === o }, o)));
  let level = place.level || 'all';
  const draw = () => {
    place.level = level;
    place.who = who.value;
    const fitting = mine.filter((f) => !who.value || f.who === who.value), levels = Object.keys(data.levels).filter((k) => fitting.some((f) => f.level === k));
    if (level !== 'all' && !levels.includes(level)) level = 'all';
    tabs.replaceChildren(...['all', ...levels].map((k) => el('button', { cls: 'pick tab', 'aria-pressed': String(level === k), onclick: () => { level = k; draw(); } }, k === 'all' ? 'همه' : data.levels[k], el('span', {}, num(fitting.filter((f) => k === 'all' || f.level === k).length)))));
    said_.textContent = level === 'all' ? '' : WHEN[level];
    said_.hidden = !said_.textContent;
    // کم‌اهمیت‌ها کار مهم را گم نکنند؛ اگر چیز دیگری هست، بسته می‌مانند
    const low = fitting.filter((f) => f.level === 'low'), fold = level === 'all' && !place.low && low.length < fitting.length && !low.some((f) => f.id === place.open) ? low : [];
    const { node, rows } = grid(fitting.filter((f) => (level === 'all' ? !fold.includes(f) : f.level === level)));
    list.replaceChildren(node, fold.length ? el('button', { cls: 'btn', style: 'margin-top:.9rem', onclick: () => { place.low = true; draw(); } }, `نمایش ${num(fold.length)} مورد کم‌اهمیت`) : '');
    rows.find((r) => r.id === place.open)?.open();
  };
  const found = mine.length > 0 && el('section', { cls: 'panel' }, el('header', {}, el('div', {}, el('h2', {}, 'مشکل‌ها، مهم‌ترین اول'), el('p', { cls: 'muted small' }, 'اهمیت از اثر روی صفحه‌های پرکلیک و هدف می‌آید، نه از تعداد. روی هر مشکل بزنید تا دلیل، راه‌حل و آدرس‌ها را ببینید.')), owners.length > 1 && who), tabs, said_, list);
  if (mine.length) draw();

  const opened = result.run.source !== 'console';
  const parts = result.sections.length > 1 && el('section', { cls: 'panel' }, el('header', {}, el('div', {}, el('h2', {}, 'بخش‌های سایت'), el('p', { cls: 'muted small' }, 'نوعی که صفحهٔ زیاد دارد ولی کم در گوگل دیده می‌شود، اولین جای تصمیم است: تقویت، ادغام یا بیرون آوردن از نقشهٔ سایت. نوعی را که کلیک می‌گیرد یک‌جا noindex نکنید.'))),
    table([{ title: 'نوع صفحه', cell: (s) => el('strong', {}, s.label) }, { title: 'صفحه', n: 1, cell: (s) => num(s.pages) }, facts.mapped > 0 && { title: 'در نقشه', n: 1, cell: (s) => num(s.mapped) }, opened && { title: 'قابل ایندکس', n: 1, cell: (s) => (s.read ? num(s.indexable) : '–') }, connected && { title: 'دیده‌شده در گوگل', n: 1, cell: (s) => num(s.seen) }, connected && { title: 'کلیک ۹۰ روز', n: 1, cell: (s) => num(s.clicks) }, opened && { title: 'میانهٔ واژه', n: 1, cell: (s) => num(s.words) }].filter(Boolean), result.sections));

  const rest = el('div', { cls: 'two' }, el('details', { cls: 'panel' }, el('summary', {}, el('strong', {}, `سنجیده شد و سالم بود (${num(result.healthy.length)})`)), el('ul', { cls: 'turns', style: 'margin-top:.6rem' }, result.healthy.map((t) => el('li', {}, t)))),
    result.unchecked.length > 0 && el('details', { cls: 'panel' }, el('summary', {}, el('strong', {}, `سنجیده نشد (${num(result.unchecked.length)})`)), el('ul', { cls: 'turns', style: 'margin-top:.6rem' }, result.unchecked.map(([t, why]) => el('li', {}, t, el('span', { cls: 'muted' }, `: ${why}`))))));
  const aside = away.length > 0 && el('details', { cls: 'panel' }, el('summary', {}, el('strong', {}, `کنار گذاشته‌شده (${num(away.length)})`)), grid(away).node);

  const w = data.watch, eye = result.run.source === 'crawl' && w.pages.length > 0 && el('section', { cls: 'panel' }, el('div', { cls: 'row spread' }, el('div', { style: 'flex:1 1 30rem' }, el('h2', {}, 'سر زدن روزانه'), el('p', { cls: 'muted' }, `هر روز ${num(w.pages.length)} صفحهٔ مهم باز می‌شود. اگر یکی noindex شود، خطا بدهد، ریدایرکت شود یا robots.txt آن را ببندد، همان روز در «همهٔ پروژه‌ها» هشدار می‌آید.`,
    w.on && w.at && ` آخرین بار ${ago(w.at)}${w.blocked ? '؛ سایت این سرور را راه نداد.' : w.alarms.length ? '.' : '؛ همه سالم بودند.'}`)), el('button', { cls: 'btn', onclick: busy(async () => { await act('watch', { on: !w.on }); toast(w.on ? 'سر زدن روزانه خاموش شد.' : 'سر زدن روزانه روشن شد.'); await again(); }) }, w.on ? 'خاموش کردن' : 'روشن کردن')));
  const said2 = (h) => ['critical', 'high'].filter((k) => h.levels?.[k]).map((k) => `${num(h.levels[k])} ${data.levels[k]}`).join('، ') || 'بدون مشکل بحرانی یا مهم';
  const history = data.history.length > 1 && el('details', { cls: 'more' }, el('summary', {}, 'ممیزی‌های قبلی'), el('ul', { cls: 'turns' }, [...data.history].reverse().map((h) => el('li', {}, `${dayOf(h.at)}: ${said2(h)}`, el('span', { cls: 'muted' }, h.read ? `، ${num(h.read)} صفحه` : '')))));
  const fresh = !running && !data.sample && el('details', { cls: 'panel', open: Boolean(unfinished) }, el('summary', {}, el('strong', {}, 'ممیزی تازه')), el('div', { style: 'margin-top:.8rem' }, starter()), others(run?.status === 'blocked' || run?.stopped === 'blocked'), history);
  root.replaceChildren(...[...top, work, unfinished && paused(), summary, past, found, aside, parts, rest, eye, fresh].filter(Boolean));
  if (running) follow(run);
  else if (place.checked) {
    const left = mine.find((f) => f.id === place.checked.id);
    toast(run.message || (left ? `${left.site ? 'هنوز هست' : `${num(left.count)} مورد هنوز هست`}: ${left.title}` : `رفع شده است: ${place.checked.title}`));
    place.checked = null;
  }
}
