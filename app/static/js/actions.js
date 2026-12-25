import { api, busy, day, digits, el, field, go, money, num, pageLink, range, signed, toast } from './core.js';

const BOOK = { technical: 'page-review', recover: 'page-review', strengthen: 'page-review', cannibal: 'cannibalization', title: 'page-review', content: 'page-review', create: 'brief' };
const LEVEL = { good: 'up', bad: 'down', info: 'muted' };

export async function actions({ root, project, state, params }) {
  const { slug } = project, edit = state.user.role !== 'viewer';
  const data = await api('GET', `/api/projects/${slug}/actions`);
  const again = () => actions({ root, project, state, params });
  const live = state.mcp && project.gsc && !project.sample;
  if (data.empty && !data.done.length) {
    return root.replaceChildren(el('section', { cls: 'panel' }, el('h2', {}, 'هنوز داده‌ای برای پیشنهاد نیست'), el('p', { style: 'margin:.4rem 0 1rem' }, 'اقدام‌ها از دادهٔ سرچ کنسول ساخته می‌شوند.'), edit && el('button', { cls: 'btn main', onclick: () => go(slug, project.gsc ? 'data' : 'launch') }, project.gsc ? 'گرفتن داده' : 'وصل کردن سرچ کنسول')));
  }
  const change = (item, body) => api('POST', `/api/projects/${slug}/actions`, { url: item.url, ...body });
  const set = (item, status, message) => busy(async () => { await change(item, { status }); toast(message); await again(); });
  let kind = '';

  const open = (item) => {
    const book = item.kinds.length === 1 ? BOOK[item.kinds[0]] : item.kinds.includes('create') ? 'brief' : 'page-review';
    go(slug, 'pack', book === 'page-review' ? { playbook: book, url: item.url } : { playbook: book, query: item.query });
  };
  /** تاریخ انجام و توضیح، تا بعد معلوم باشد چه چیزی عوض شده است. */
  const finish = (item, box) => {
    const when = el('input', { type: 'date', value: item.done_at || new Date().toLocaleDateString('en-CA'), max: new Date().toLocaleDateString('en-CA') });
    const note = el('input', { value: item.note || '', maxlength: 1000, placeholder: 'مثلاً: Title و H1 عوض شد، سه لینک داخلی اضافه شد' });
    box.replaceChildren(el('div', { cls: 'finish' }, field('تاریخ انتشار تغییر', when), field('چه چیزی عوض شد؟', note),
      el('button', { cls: 'btn main', onclick: busy(async () => { await change(item, { status: 'done', done_at: when.value, note: note.value }); toast('ثبت شد. بعد از دو هفته اثرش سنجیده می‌شود.'); await again(); }) }, 'ثبت انجام'),
      el('button', { cls: 'btn', onclick: () => box.replaceChildren() }, 'انصراف')));
    note.focus();
  };

  const worth = (v) => (data.money.main === 'value' ? money(Number(v.toPrecision(2)), data.money.unit) : `${num(v)} فروش یا لید`), priced = data.money && ((i) => i.money > 0 && (data.money.main === 'value' || i.money >= 0.5));
  const row = (item) => {
    const extra = el('div'), more = item.reasons.length > 3;
    const list = (all) => item.reasons.slice(0, all ? undefined : 3).map((r) => el('li', {}, el('span', { cls: `tag ${r.kind === 'technical' ? 'strong' : ''}` }, data.kinds[r.kind]), el('span', {}, r.query && [el('bdi', {}, r.query), ': '], digits(r.why))));
    const why = el('ul', { cls: 'why' }, list(false));
    return el('li', {}, el('div', { cls: 'gain' }, item.gain ? [el('strong', {}, num(item.gain)), el('span', { cls: 'muted small' }, 'کلیک در دسترس'), priced && priced(item) && el('span', { cls: 'small worth' }, `حدود ${worth(item.money)}`)] : el('span', { cls: 'muted small' }, item.kinds.includes('technical') ? 'اول این' : 'بدون برآورد')),
      el('div', {}, el('strong', {}, pageLink(item.url, item.label)), why,
        more && el('button', { cls: 'link small', onclick: (e) => { why.replaceChildren(...list(true)); e.currentTarget.remove(); } }, `${num(item.reasons.length - 3)} دلیل دیگر`), item.note && el('p', { cls: 'small' }, item.note), extra),
      edit && el('div', { cls: 'do' }, item.status === 'doing'
        ? [el('button', { cls: 'btn main', onclick: () => finish(item, extra) }, 'انجام شد'), el('button', { cls: 'btn', onclick: () => open(item) }, 'برنامهٔ کار'), el('button', { cls: 'link small', onclick: set(item, 'todo', 'به فهرست باز برگشت.') }, 'برگرداندن به فهرست')]
        : [el('button', { cls: 'btn', onclick: set(item, 'doing', 'به «در حال انجام» رفت.') }, 'شروع'), el('button', { cls: 'link small', onclick: () => open(item) }, 'برنامهٔ کار'), el('button', { cls: 'link small', onclick: set(item, 'dismissed', 'کنار گذاشته شد.') }, 'کنار بگذار')]));
  };

  const result = (item) => {
    const r = item.result;
    if (!r) return el('p', { cls: 'muted small' }, `اثر از ${day(item.ready_on)} قابل سنجش است.`);
    return el('div', {}, el('strong', { cls: LEVEL[r.level] }, r.text), el('p', { cls: 'small' }, `کلیک هفتگی ${num(r.clicks[0])} به ${num(r.clicks[1])}`, r.page_pct !== null && ` (${signed(r.page_pct)}٪)`, `؛ کل سایت ${signed(r.site_pct)}٪؛ جایگاه ${num(r.position[0])} به ${num(r.position[1])}`),
      el('p', { cls: 'muted small' }, `۲۸ روز پیش از کار، در برابر ${num(r.days)} روز بعد از آن`));
  };
  const finished = (item) => {
    const extra = el('div');
    return el('li', {}, el('div', { cls: 'gain small muted' }, day(item.done_at)), el('div', {}, el('strong', {}, pageLink(item.url, item.label)), item.note && el('p', {}, item.note), result(item), extra),
      edit && el('div', { cls: 'do' }, el('button', { cls: 'link small', onclick: () => finish(item, extra) }, 'ویرایش'), el('button', { cls: 'link small', onclick: set(item, 'doing', 'دوباره باز شد.') }, 'باز کردن دوباره')));
  };

  const board = el('section', { cls: 'panel' });
  const draw = () => {
    const rows = data.todo.filter((i) => !kind || i.kinds.includes(kind));
    const kinds = Object.keys(data.kinds).filter((k) => data.todo.some((i) => i.kinds.includes(k)));
    board.replaceChildren(el('header', {}, el('h2', {}, 'پیشنهادها'), el('span', { cls: 'muted small' }, data.view ? range(data.view.current) : '')),
      el('div', { cls: 'pills tabset' }, ['', ...kinds].map((k) => el('button', { cls: 'pick', 'aria-pressed': String(k === kind), onclick: () => { kind = k; draw(); } }, k ? data.kinds[k] : 'همه', ' ', el('span', { cls: 'muted small' }, num(k ? data.todo.filter((i) => i.kinds.includes(k)).length : data.todo.length))))),
      rows.length ? el('ul', { cls: 'tasks' }, rows.map(row)) : el('p', { cls: 'muted' }, 'پیشنهاد بازی نیست.'),
      data.more ? el('p', { cls: 'muted small' }, `${num(data.more)} صفحهٔ کم‌اثرتر نشان داده نشده است.`) : '',
      el('p', { cls: 'muted small', style: 'margin-top:.8rem' }, 'کلیک در دسترس برآورد است، نه وعده: کلیک ازدست‌رفته، یا کلیکی که با رسیدن به جایگاه ۳ تا ۵ یا CTR معمول خود سایت ممکن است در همین بازه بیاید.', data.money && ' مبلغ یا شمار فروش زیر آن، همان کلیک ضربدر ارزش هر بازدید این صفحه یا صفحه‌های هم‌نوعش در GA4 است؛ کار پول‌سازتر بالاتر آمده است.'));
  };
  draw();
  const url = el('input', { dir: 'ltr', placeholder: '/shop/example/', 'aria-label': 'آدرس صفحه' }), past = el('div');
  root.replaceChildren(
    data.doing.length ? el('section', { cls: 'panel' }, el('h2', {}, 'در حال انجام'), el('ul', { cls: 'tasks' }, data.doing.map(row))) : '',
    board,
    data.done.length || edit ? el('section', { cls: 'panel' }, el('header', {}, el('h2', {}, 'انجام‌شده و اثر آن'), live && edit && data.done.length > 0 && el('button', { cls: 'btn', onclick: busy(async () => {
      const { measured, errors } = await api('POST', `/api/projects/${slug}/actions/measure`, {});
      toast(errors.length ? errors[0] : measured ? `اثر ${num(measured)} کار تازه شد.` : 'هنوز چیزی برای سنجش تازه نیست.');
      await again();
    }) }, 'سنجش اثر')),
    data.done.length ? el('ul', { cls: 'tasks' }, data.done.map(finished)) : el('p', { cls: 'muted' }, 'کاری ثبت نشده است.'),
    edit && el('details', { style: 'margin-top:.8rem' }, el('summary', {}, 'ثبت کاری که قبلاً انجام شده'), el('div', { cls: 'row grow', style: 'margin-top:.6rem' }, url, el('button', { cls: 'btn', onclick: () => { if (url.value.trim()) finish({ url: url.value.trim() }, past); else url.focus(); } }, 'ادامه')), past),
    el('p', { cls: 'muted small', style: 'margin-top:.8rem' }, 'هم‌زمانی علت را ثابت نمی‌کند: فصل، رقیب و به‌روزرسانی گوگل هم اثر دارند. برای همین تغییر صفحه کنار تغییر کل سایت می‌آید.')) : '',
    data.dismissed.length ? el('details', { cls: 'panel' }, el('summary', {}, `کنار گذاشته‌ها (${num(data.dismissed.length)})`), el('ul', { cls: 'tasks' }, data.dismissed.map((i) => el('li', {}, el('span'), el('div', {}, pageLink(i.url, i.label)), edit && el('button', { cls: 'link small', onclick: set(i, 'todo', 'به فهرست برگشت.') }, 'برگرداندن'))))) : '');
  return undefined;
}
