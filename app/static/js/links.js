import { api, approve, busy, csv, digits, el, go, num, pageLink, toast } from './core.js';
import { icon } from './icons.js';

const STATE = { missing: ['لینک ندارد', 'mid'], unknown: ['بررسی نشده', ''], error: ['صفحه باز نشد', ''], linked: ['لینک دارد', 'done'], done: ['انجام شد', 'done'], dismissed: ['لازم نیست', ''] };
const open = (l) => !['linked', 'done', 'dismissed'].includes(l.state);
const path = (url) => url.replace(/^https?:\/\/[^/]+/, '') || '/';

export async function links({ root, project, state, params }) {
  const { slug } = project, admin = state.user.role === 'admin';
  const data = await api('GET', `/api/projects/${slug}/links`);
  const again = () => links({ root, project, state, params });
  const act = (action, body) => api('POST', `/api/projects/${slug}/links/${action}`, body);
  // از «پیگیری» یا «رتبه‌ها» با یک صفحهٔ مقصد مشخص آمده‌اند
  const plain = (url) => { try { return decodeURIComponent(url).replace(/^https?:\/\/(www\.)?|\/$/g, ''); } catch { return url; } };
  const only = params.target && data.targets.find((t) => plain(t.url) === plain(params.target));
  const aim = params.target ? el('div', { cls: 'notice' }, only ? el('p', {}, 'فقط لینک‌های پیشنهادی همین صفحه نشان داده می‌شود.') : [el('p', {}, el('strong', {}, 'برای '), pageLink(params.target, path(params.target)), el('strong', {}, ' صفحهٔ مرتبطی در سایت پیدا نشد.')), el('p', { cls: 'small' }, 'از دستهٔ والد، منو یا یک نوشتهٔ پربازدید خودتان به آن لینک بدهید و بعد در «پیگیری» «انجام دادم» را بزنید.')],
    el('div', { cls: 'row', style: 'margin-top:.4rem' }, el('button', { cls: 'link', onclick: () => go(slug, params.from || 'follow') }, { ranks: 'برگشت به رتبه‌ها', sales: 'برگشت به فروش و لید' }[params.from] || 'برگشت به پیگیری'), only && data.targets.length > 1 && el('button', { cls: 'link', onclick: () => go(slug, 'links') }, 'دیدن همهٔ صفحه‌ها'))) : '';

  if (!data.targets.length && !data.past.length) {
    return root.replaceChildren(aim, el('section', { cls: 'panel' }, el('h2', {}, 'هنوز پیشنهادی نیست'),
      el('p', { style: 'margin:.4rem 0 1rem' }, data.gsc ? 'صفحه‌ای در جایگاه ۴ تا ۲۰ پیدا نشد که صفحهٔ مرتبط دیگری برای لینک دادن به آن باشد.' : `پیشنهادها از جایگاه صفحه‌ها در گوگل ساخته می‌شوند. ${project.gsc ? 'اول کوئری‌های خود سایت را از سرچ کنسول به بانک کلمات بیاورید.' : 'تا سرچ کنسول وصل نشود این بخش خالی می‌ماند؛ لینک‌های صفحه‌های تازه در بریف هرکدام نوشته می‌شود.'}`),
      !data.gsc && el('button', { cls: 'btn main', onclick: () => go(slug, project.gsc ? 'keywords' : 'launch') }, project.gsc ? 'رفتن به کلمات کلیدی' : 'وصل کردن سرچ کنسول')));
  }

  // ---------- خواندن صفحه‌های مبدأ، چندتا چندتا ----------
  const progress = el('span', { cls: 'muted small', role: 'status' });
  const scan = busy(async () => {
    let fresh = data.read >= data.sources;
    for (;;) {
      const r = await act('check', { again: fresh });
      fresh = false;
      progress.textContent = `${num(r.read)} از ${num(data.sources)} صفحه خوانده شد`;
      if (r.blocked || !r.left) break;
    }
    await again();
  });

  // ---------- گذاشتن لینک در وردپرس ----------
  const insert = (target, l) => busy(async () => {
    const look = await act('insert', { id: l.id });
    if (look.there) { toast('این صفحه همین حالا به مقصد لینک دارد.'); return again(); }
    if (look.missing) {
      return void await approve('عبارت مناسبی در متن این صفحه نیست', { facts: [['صفحه', path(l.label)], ['متن لینک پیشنهادی', l.anchor]], note: 'ابزار فقط عبارتی را لینک می‌کند که همین حالا در متن هست. یک جملهٔ طبیعی با این عبارت در صفحه بنویسید و لینک بدهید، بعد «انجام شد» را بزنید.', ok: 'باز کردن در وردپرس' })
        && window.open(look.edit, '_blank', 'noopener');
    }
    const sure = await approve('گذاشتن لینک در سایت', { mark: icon('links'), facts: [['در صفحهٔ', path(l.label)], ['به صفحهٔ', path(target.label)]],
      items: [el('span', {}, `… ${look.before} `, el('mark', {}, look.phrase), ` ${look.after} …`)], note: `فقط همین عبارت لینک می‌شود و بقیهٔ متن دست نمی‌خورد.${look.live ? ' این صفحه منتشرشده است و لینک همان لحظه دیده می‌شود.' : ''} بعداً می‌توانید همین لینک را بردارید.`, ok: 'گذاشتن لینک' });
    if (!sure) return undefined;
    const done = await act('insert', { id: l.id, sure: true });
    toast(done.there ? 'این صفحه همین حالا به مقصد لینک دارد.' : `«${done.phrase}» لینک شد.`);
    return again();
  });

  const mark = (l, status, said) => busy(async () => { await act('mark', { ids: [l.id], state: status }); toast(said); await again(); });
  const hint = (l) => (l.state === 'missing' && l.says ? `«${l.says}» همین حالا در متن هست؛ کافی است لینک شود.` : l.state === 'missing' ? 'عبارت در متن نیست؛ یک جمله لازم دارد.' : l.state === 'error' ? l.error : '');
  const source = (target) => (l) => el('li', { cls: open(l) ? '' : 'closed' },
    el('div', {}, pageLink(l.url, l.label), el('p', { cls: 'muted small' }, l.why, l.clicks > 0 && `؛ ${num(l.clicks)} کلیک در ۹۰ روز`), hint(l) && el('p', { cls: 'small' }, digits(hint(l)))),
    el('div', {}, el('span', { cls: 'muted small' }, 'متن لینک'), el('strong', {}, l.anchor)), el('span', { cls: `tag ${STATE[l.state][1]}` }, STATE[l.state][0]),
    el('div', { cls: 'do' }, open(l) && [data.wordpress && admin && el('button', { cls: 'btn', 'aria-label': `گذاشتن لینک از ${path(l.label)}`, onclick: insert(target, l) }, 'گذاشتن در سایت'),
      el('button', { cls: data.wordpress && admin ? 'link small' : 'btn', onclick: mark(l, 'done', 'ثبت شد. اثرش بعد از دو هفته در «اقدام‌ها» سنجیده می‌شود.') }, 'انجام شد'), el('button', { cls: 'link small', onclick: mark(l, 'dismissed', 'کنار گذاشته شد.') }, 'لازم نیست')]));
  const why = (t) => [t.position !== null && `جایگاه ${num(t.position)}`, t.reach > 0 && `حدود ${num(t.reach)} کلیک ماهانهٔ بیشتر`].filter(Boolean).join('، ') || 'صفحهٔ تازه';
  const card = (t) => {
    const todo = t.links.filter(open), closed = t.links.length - todo.length;
    return el('li', { cls: 'choice link-row' }, el('div', { cls: 'about' }, el('h3', {}, t.name), el('p', {}, pageLink(t.url, t.label)), el('p', { cls: 'muted small' }, why(t)), t.followed && el('p', {}, el('span', { cls: 'tag' }, 'زیر نظر در پیگیری')), closed > 0 && el('p', { cls: 'small up' }, `${num(closed)} صفحه لینک داده یا بسته شده`)),
      el('ul', { cls: 'sources' }, (todo.length ? todo : t.links).map(source(t))));
  };

  // ---------- فهرست ----------
  const word = el('input', { type: 'search', placeholder: 'فیلتر صفحه یا عبارت', 'aria-label': 'فیلتر لینک‌ها' }), box = el('div');
  const waiting = data.targets.filter((t) => t.links.some(open));
  let step = 8;
  const draw = () => {
    const text = word.value.trim(), found = (only ? [only] : text ? data.targets : waiting).filter((t) => `${t.name} ${t.label} ${t.links.map((l) => `${l.label} ${l.anchor}`).join(' ')}`.includes(text));
    box.replaceChildren(found.length ? el('ul', { cls: 'choices' }, found.slice(0, step).map(card)) : el('p', { cls: 'muted' }, text ? 'صفحه‌ای با این فیلتر پیدا نشد.' : 'همهٔ پیشنهادها انجام یا بسته شده‌اند.'),
      found.length > step ? el('button', { cls: 'btn', style: 'margin-top:.8rem', onclick: () => { step += 10; draw(); } }, `نمایش بیشتر (${num(found.length - step)} صفحه)`) : '');
  };
  word.addEventListener('input', draw);
  draw();
  const COLUMNS = [['target_page', (r) => r.t.label], ['target_keyword', (r) => r.t.name], ['target_position', (r) => r.t.position], ['source_page', (r) => r.l.label], ['anchor', (r) => r.l.anchor], ['reason', (r) => r.l.why], ['source_clicks_90d', (r) => r.l.clicks], ['status', (r) => STATE[r.l.state][0]]].map(([title, raw]) => ({ title, raw }));
  const count = data.targets.reduce((n, t) => n + t.links.filter(open).length, 0);
  root.replaceChildren(aim, el('section', { cls: 'panel' },
    el('header', {}, el('div', {}, el('h2', {}, `${num(count)} لینک پیشنهادی برای ${num(waiting.length)} صفحه`), el('p', { cls: 'muted small', style: 'max-width:80ch' }, 'این صفحه‌ها تازه منتشر شده‌اند یا نزدیک نتیجه‌های بالا هستند و لینک از صفحه‌های مرتبط خود سایت می‌تواند کمکشان کند. هر پیشنهاد متن لینک و دلیل دارد.')),
      el('div', { cls: 'row' }, progress, !data.sample && el('button', { cls: 'btn', onclick: scan }, data.read >= data.sources ? 'بررسی دوباره' : data.read ? 'ادامهٔ بررسی سایت' : 'بررسی لینک‌های فعلی'), el('button', { cls: 'link small', onclick: () => csv('internal-links', COLUMNS, data.targets.flatMap((t) => t.links.map((l) => ({ t, l })))) }, 'خروجی CSV'))),
    data.blocked ? el('div', { cls: 'notice' }, el('p', {}, data.blocked.replace(/ کد صفحه را.*$/, '')), el('p', { cls: 'small' }, `پیشنهادها درست‌اند ولی معلوم نیست کدام لینک از قبل هست.${data.ip ? ` از مدیر هاست بخواهید IP ${data.ip} را مجاز کند،` : ''} یا پیش از کار خودتان صفحه را ببینید.`))
      : data.read < data.sources && !data.sample && el('p', { cls: 'small muted', style: 'margin-bottom:.8rem' }, `هنوز معلوم نیست کدام لینک از قبل هست. «بررسی لینک‌های فعلی» ${num(data.sources - data.read)} صفحه را می‌خواند و چیزی را در سایت عوض نمی‌کند.`),
    data.targets.length > 8 && !only && el('div', { cls: 'row inline', style: 'margin-bottom:.4rem' }, word), box),
  data.past.length ? el('details', { cls: 'panel' }, el('summary', {}, `انجام‌شده و بسته‌شده (${num(data.past.length)})`), el('ul', { cls: 'sources' }, data.past.map((p) => el('li', {},
    el('div', {}, pageLink(p.source, p.source), el('p', { cls: 'muted small' }, 'به ', el('bdi', {}, path(p.target)))), el('strong', {}, p.anchor), el('span', { cls: `tag ${STATE[p.state][1]}` }, p.placed ? 'ابزار گذاشت' : STATE[p.state][0]),
    el('div', { cls: 'do' }, p.placed ? admin && el('button', { cls: 'link small', onclick: busy(async () => {
      if (!await approve('برداشتن لینک از سایت', { facts: [['صفحه', path(p.source)], ['متن لینک', p.anchor]], note: 'فقط لینک برداشته می‌شود و خود عبارت در متن می‌ماند.', ok: 'برداشتن لینک' })) return;
      const r = await act('undo', { id: p.id });
      toast(r.gone ? 'این لینک دیگر در متن نبود؛ از فهرست برداشته شد.' : 'لینک از سایت برداشته شد.');
      await again();
    }) }, 'برداشتن لینک') : el('button', { cls: 'link small', onclick: mark(p, '', 'به فهرست برگشت.') }, 'برگرداندن')))))) : '');
  return undefined;
}
