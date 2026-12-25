import { SVG, day, el, num } from './core.js';

const tip = el('div', { cls: 'tip', hidden: true });
document.body.append(tip);
const showTip = (event, ...lines) => {
  tip.replaceChildren(...lines.map((l) => el('div', {}, l)));
  tip.hidden = false;
  const width = tip.offsetWidth;
  tip.style.left = `${Math.min(event.clientX + 14, innerWidth - width - 8)}px`;
  tip.style.top = `${event.clientY + 14}px`;
};
const hideTip = () => { tip.hidden = true; };
addEventListener('hashchange', hideTip);

const niceMax = (v) => { const p = 10 ** Math.floor(Math.log10(v || 1)); return Math.max(4, [1, 2, 4, 5, 8, 10].find((m) => m * p >= v) * p); };

/** روند روزانه: دورهٔ فعلی رنگی، دورهٔ قبل خاکستری؛ روز به روز روی هم. زمان از چپ به راست. */
export function trend(current, previous, metric, mark) {
  const W = 1100, H = 230, L = 52, R = 12, T = 12, B = 28;
  const count = Math.max(current.length, previous.length);
  const top = niceMax(Math.max(...[...current, ...previous].map((r) => r[metric])));
  const x = (i) => L + (i * (W - L - R)) / Math.max(1, count - 1);
  const y = (v) => H - B - (v * (H - T - B)) / top;
  const path = (rows) => rows.map((r, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)} ${y(r[metric]).toFixed(1)}`).join('');
  const svg = SVG('svg', { viewBox: `0 0 ${W} ${H}`, role: 'img', 'aria-label': 'روند روزانه' });
  for (const part of [0, 0.5, 1]) {
    svg.append(SVG('line', { x1: L, x2: W - R, y1: y(top * part), y2: y(top * part), stroke: '#e3e0d6' }),
      SVG('text', { x: L - 8, y: y(top * part) + 4, 'text-anchor': 'end' }, num(top * part)));
  }
  const labels = current.length ? current : previous;
  for (let i = 0; i < labels.length; i += Math.ceil(labels.length / 6)) svg.append(SVG('text', { x: x(i), y: H - 6, 'text-anchor': 'middle', direction: 'rtl' }, day(labels[i].date)));
  svg.append(SVG('path', { d: path(previous), fill: 'none', stroke: '#8f8b7e', 'stroke-width': 2 }),
    SVG('path', { d: path(current), fill: 'none', stroke: '#5f5b16', 'stroke-width': 2.5, 'stroke-linejoin': 'round' }));
  if (mark && mark.date > current[0]?.date && mark.date <= current.at(-1).date) {
    const at = x((new Date(mark.date) - new Date(current[0].date)) / (new Date(current.at(-1).date) - new Date(current[0].date)) * (count - 1));
    svg.append(SVG('line', { x1: at, x2: at, y1: T, y2: H - B, stroke: '#d3cc7c', 'stroke-width': 4 }), SVG('text', { x: at + 8, y: T + 10, class: 'lab', 'text-anchor': 'end', direction: 'rtl' }, mark.label));
  }
  const cross = SVG('line', { y1: T, y2: H - B, stroke: '#1d1c16', 'stroke-dasharray': '3 3', visibility: 'hidden' });
  svg.append(cross, SVG('rect', {
    x: L, y: 0, width: W - L - R, height: H - B, fill: 'transparent',
    onpointermove: (event) => {
      const box = svg.getBoundingClientRect();
      const i = Math.max(0, Math.min(count - 1, Math.round((((event.clientX - box.left) * W) / box.width - L) / ((W - L - R) / Math.max(1, count - 1)))));
      cross.setAttribute('x1', x(i)); cross.setAttribute('x2', x(i)); cross.setAttribute('visibility', 'visible');
      showTip(event, ...[current[i], previous[i]].filter(Boolean).map((r) => `${day(r.date)}: ${num(r[metric])}`));
    },
    onpointerleave: () => { cross.setAttribute('visibility', 'hidden'); hideTip(); },
  }));
  return svg;
}

/**
 * مسیر یک صفحه، هفته‌به‌هفته. جایگاه برعکس رسم می‌شود تا بالا رفتن خط یعنی بهتر شدن، و زمینهٔ رنگی صفحهٔ اول گوگل است.
 * هفتهٔ بدون نمایش جایگاه ندارد و خط در آن قطع می‌شود. marks کارهایی است که روی صفحه انجام شده.
 */
export function climb(weeks, metric, marks = []) {
  const W = 1100, H = 240, L = 52, R = 16, T = 16, B = 30, place = metric === 'position';
  const has = (w) => (place ? w.impressions > 0 : true), values = weeks.filter(has).map((w) => w[metric]);
  const top = place ? Math.max(20, ...values) : niceMax(Math.max(...values));
  const x = (i) => L + (i * (W - L - R)) / Math.max(1, weeks.length - 1), y = (v) => (place ? T + ((v - 1) * (H - T - B)) / (top - 1) : H - B - (v * (H - T - B)) / top);
  const svg = SVG('svg', { viewBox: `0 0 ${W} ${H}`, role: 'img', 'aria-label': `${{ position: 'جایگاه', impressions: 'نمایش', clicks: 'کلیک' }[metric]} هفتگی` });
  if (place) svg.append(SVG('rect', { x: L, y: T, width: W - L - R, height: y(10.5) - T, fill: '#f4f2e2' }), SVG('text', { x: W - R - 8, y: T + 16, 'text-anchor': 'start', direction: 'rtl' }, 'صفحهٔ اول'));
  for (const tick of place ? [1, 10, 20, 30, 50, 80].filter((v) => v <= top) : [0, top / 2, top]) svg.append(SVG('line', { x1: L, x2: W - R, y1: y(tick), y2: y(tick), stroke: '#e3e0d6' }), SVG('text', { x: L - 8, y: y(tick) + 4, 'text-anchor': 'end' }, num(tick)));
  for (let i = 0; i < weeks.length; i += Math.ceil(weeks.length / 6)) svg.append(SVG('text', { x: x(i), y: H - 7, 'text-anchor': i === 0 ? 'end' : i === weeks.length - 1 ? 'start' : 'middle', direction: 'rtl' }, day(weeks[i].date)));
  const first = new Date(weeks[0].date), last = new Date(weeks.at(-1).date);
  for (const mark of marks.filter((m) => new Date(m.date) >= first)) {
    const at = x(Math.min(weeks.length - 1, ((new Date(mark.date) - first) / (last - first || 1)) * (weeks.length - 1)));
    svg.append(SVG('line', { x1: at, x2: at, y1: T, y2: H - B, stroke: '#d3cc7c', 'stroke-width': 4 }));
  }
  let pen = '';
  svg.append(SVG('path', { d: weeks.map((w, i) => { if (!has(w)) { pen = ''; return ''; } const step = `${pen ? 'L' : 'M'}${x(i).toFixed(1)} ${y(w[metric]).toFixed(1)}`; pen = 'on'; return step; }).join(''), fill: 'none', stroke: '#5f5b16', 'stroke-width': 2, 'stroke-linejoin': 'round' }));
  weeks.forEach((w, i) => has(w) && svg.append(SVG('circle', { cx: x(i), cy: y(w[metric]), r: 4.5, fill: '#5f5b16', stroke: '#fff', 'stroke-width': 2 })));
  // هدف نشانگر یک هفتهٔ کامل است، نه خود نقطه
  weeks.forEach((w, i) => { const half = (W - L - R) / Math.max(1, weeks.length - 1) / 2; svg.append(SVG('rect', { x: Math.max(L, x(i) - half), y: 0, width: Math.min(W - R, x(i) + half) - Math.max(L, x(i) - half), height: H, fill: 'transparent', onpointermove: (event) => showTip(event, `هفتهٔ ${day(w.date)}`, has(w) && w.impressions ? `جایگاه ${num(w.position)}` : 'بدون نمایش', `${num(w.impressions)} نمایش، ${num(w.clicks)} کلیک`), onpointerleave: hideTip })); });
  return svg;
}

/** یک سنجهٔ جمع‌شدنی، هفته به هفته: ستون، چون هر هفته مقدار جداست. marks روزهای کار ثبت‌شده است. */
export function weekly(weeks, key, title, show, marks = []) {
  const W = 1100, H = 230, L = 96, R = 8, T = 14, B = 28, top = niceMax(Math.max(...weeks.map((w) => w[key]))), slot = (W - L - R) / weeks.length, wide = Math.min(24, slot * 0.68);
  const x = (i) => L + i * slot + (slot - wide) / 2, y = (v) => H - B - (v * (H - T - B)) / top;
  const svg = SVG('svg', { viewBox: `0 0 ${W} ${H}`, role: 'img', 'aria-label': `${title} در هر هفته` });
  for (const tick of [0, top / 2, top]) svg.append(SVG('line', { x1: L, x2: W - R, y1: y(tick), y2: y(tick), stroke: '#e3e0d6' }), SVG('text', { x: L - 8, y: y(tick) + 4, 'text-anchor': 'start', direction: 'rtl' }, show(tick)));
  const first = new Date(weeks[0].date);
  for (const mark of marks) { const at = L + ((new Date(mark.date) - first) / 6048e5) * slot; if (at >= L && at <= W - R) svg.append(SVG('line', { x1: at, x2: at, y1: T, y2: H - B, stroke: '#d3cc7c', 'stroke-width': 4 })); }
  weeks.forEach((w, i) => { const h = y(0) - y(w[key]), r = Math.min(4, h, wide / 2); if (h > 0) svg.append(SVG('path', { d: `M${x(i)} ${y(0)}V${y(w[key]) + r}q0 ${-r} ${r} ${-r}h${wide - 2 * r}q${r} 0 ${r} ${r}V${y(0)}z`, fill: '#5f5b16' })); });
  for (let i = 0; i < weeks.length; i += Math.ceil(weeks.length / 7)) svg.append(SVG('text', { x: x(i) + wide / 2, y: H - 7, 'text-anchor': 'middle', direction: 'rtl' }, day(weeks[i].date)));
  weeks.forEach((w, i) => svg.append(SVG('rect', { x: L + i * slot, y: 0, width: slot, height: H, fill: 'transparent', onpointermove: (event) => showTip(event, `هفتهٔ ${day(w.date)}`, `${title}: ${show(w[key])}`), onpointerleave: hideTip })));
  return svg;
}

/** رنگ جایگاه‌ها: یک رنگ، از پررنگ (سه نتیجهٔ اول) تا کم‌رنگ (صفحهٔ دوم). */
export const BANDS = ['#5f5b16', '#938a3a', '#bdb66b'];

/**
 * چند کلمه در هر جایگاه است، هفته به هفته؛ زمان از چپ به راست و سه نتیجهٔ اول پایین ستون.
 * هفتهٔ بی‌داده ستون ندارد و جایش نوشته می‌شود. turns هفته‌هایی است که تغییرهای ماندگار از آنجا شروع شده.
 */
export function stacks(weeks, names, turns = []) {
  const W = 1100, H = 236, L = 40, R = 8, T = 22, B = 28, shown = (w) => w.counts.slice(0, 3), sum = (list) => list.reduce((a, b) => a + b, 0);
  const most = Math.max(4, ...weeks.map((w) => (w.blank ? 0 : sum(shown(w))))), top = most > 10 ? Math.ceil(most / 10) * 10 : Math.ceil(most / 2) * 2, slot = (W - L - R) / weeks.length, wide = Math.min(24, slot * 0.68);
  const x = (i) => L + i * slot + (slot - wide) / 2, y = (v) => H - B - (v * (H - T - B)) / top;
  const svg = SVG('svg', { viewBox: `0 0 ${W} ${H}`, role: 'img', 'aria-label': 'شمار کلمه‌ها در صفحهٔ اول و دوم گوگل، هفته به هفته' });
  for (const tick of [0, top / 2, top]) svg.append(SVG('line', { x1: L, x2: W - R, y1: y(tick), y2: y(tick), stroke: '#e3e0d6' }), SVG('text', { x: L - 8, y: y(tick) + 4, 'text-anchor': 'end' }, num(tick)));
  for (let i = 0; i < weeks.length; i += Math.ceil(weeks.length / 7)) svg.append(SVG('text', { x: x(i) + wide / 2, y: H - 7, 'text-anchor': i ? 'middle' : 'end', direction: 'rtl' }, day(weeks[i].date)));
  weeks.forEach((w, i) => {
    let from = 0;
    if (!w.blank) shown(w).forEach((n, band) => { if (n) { svg.append(SVG('rect', { x: x(i), y: y(from + n) + 1, width: wide, height: Math.max(1, y(from) - y(from + n) - 2), rx: 2, fill: BANDS[band] })); from += n; } });
  });
  for (let i = 0; i < weeks.length; i += 1) {
    if (!weeks[i].blank || weeks[i - 1]?.blank) continue;
    let end = i;
    while (weeks[end + 1]?.blank) end += 1;
    svg.append(SVG('rect', { x: L + i * slot, y: T, width: (end - i + 1) * slot, height: H - T - B, fill: '#f1efea' }));
    if ((end - i + 1) * slot > 60) svg.append(SVG('text', { x: L + ((i + end + 1) / 2) * slot, y: (H - B + T) / 2, 'text-anchor': 'middle', direction: 'rtl' }, 'بدون داده'));
  }
  for (const at of turns.map((t) => weeks.findIndex((w) => w.date === t.date)).filter((i) => i > 0)) svg.append(SVG('line', { x1: L + at * slot, x2: L + at * slot, y1: 4, y2: H - B, stroke: '#1b1a17', 'stroke-width': 1.5, 'stroke-dasharray': '4 3' }));
  weeks.forEach((w, i) => svg.append(SVG('rect', { x: L + i * slot, y: 0, width: slot, height: H, fill: 'transparent', onpointermove: (event) => showTip(event, `هفتهٔ ${day(w.date)}`, ...(w.blank ? ['تقریباً نمایشی ثبت نشده'] : [...names.slice(0, 4).map((name, band) => `${name}: ${num(w.counts[band])}`), `${num(w.clicks)} کلیک`])), onpointerleave: hideTip })));
  return svg;
}

/** جایگاه یک کلمه در هفته‌های اخیر، در یک خانهٔ جدول؛ بالا یعنی بهتر و خط افقی مرز صفحهٔ اول است. */
export function ranked(values) {
  const W = 116, H = 34, deep = 30, x = (i) => 3 + (i * (W - 6)) / Math.max(1, values.length - 1), y = (v) => 3 + ((Math.min(v, deep) - 1) * (H - 6)) / (deep - 1);
  let pen = false;
  const known = values.map((v, i) => [v, i]).filter(([v]) => v !== null), last = known.at(-1);
  const said = known.length ? `جایگاه هفتگی، قدیمی‌ترین اول: ${known.map(([v]) => num(v)).join('، ')}` : 'بدون نمایش';
  const svg = SVG('svg', { viewBox: `0 0 ${W} ${H}`, class: 'mini', role: 'img', 'aria-label': said });
  svg.append(SVG('title', {}, said), SVG('line', { x1: 0, x2: W, y1: y(10.5), y2: y(10.5), stroke: '#d9d6cc' }), SVG('path', { d: values.map((v, i) => { if (v === null) { pen = false; return ''; } const step = `${pen ? 'L' : 'M'}${x(i).toFixed(1)} ${y(v).toFixed(1)}`; pen = true; return step; }).join(''), fill: 'none', stroke: '#8c8332', 'stroke-width': 1.8, 'stroke-linejoin': 'round', 'stroke-linecap': 'round' }));
  if (last) svg.append(SVG('circle', { cx: x(last[1]), cy: y(last[0]), r: 2.8, fill: '#5f5b16' }));
  return svg;
}

/** نقشهٔ فاصله تا صفحهٔ اول: محور افقی جایگاه (۱ در راست)، محور عمودی نمایش با مقیاس لگاریتمی. */
export function rankMap(rows, onPick) {
  const W = 1100, H = 290, L = 20, R = 62, T = 26, B = 32;
  const deepest = Math.max(20, ...rows.map((r) => r.position));
  const logs = rows.map((r) => Math.log10(Math.max(1, r.impressions)));
  const low = Math.min(...logs) - 0.1, high = Math.max(...logs) + 0.1;
  const x = (p) => W - R - ((p - 1) * (W - L - R)) / (deepest - 1);
  const y = (v) => H - B - ((Math.log10(Math.max(1, v)) - low) * (H - T - B)) / (high - low || 1);
  const svg = SVG('svg', { viewBox: `0 0 ${W} ${H}`, role: 'group', 'aria-label': 'عبارت‌ها بر اساس جایگاه و نمایش' });
  svg.append(SVG('rect', { x: x(10.5), y: T, width: x(1) - x(10.5) + 12, height: H - T - B, fill: '#f3f1dc' }));
  for (const p of [1, 5, 10, 15, 20]) svg.append(SVG('text', { x: x(p), y: H - 10, 'text-anchor': 'middle' }, num(p)));
  for (const v of [30, 100, 300, 1000, 3000, 10000, 30000, 100000]) {
    if (Math.log10(v) > low && Math.log10(v) < high) {
      svg.append(SVG('line', { x1: L, x2: W - R + 12, y1: y(v), y2: y(v), stroke: '#e3e0d6' }), SVG('text', { x: W - R + 18, y: y(v) + 4 }, num(v)));
    }
  }
  svg.append(SVG('line', { x1: x(10.5), x2: x(10.5), y1: 4, y2: H - B, stroke: '#d3cc7c', 'stroke-width': 5 }),
    SVG('text', { x: x(10.5) + 10, y: 16, class: 'lab' }, 'صفحهٔ اول'), SVG('text', { x: x(10.5) - 10, y: 16, 'text-anchor': 'end', class: 'lab' }, 'صفحهٔ دوم'));
  // نقطه‌ها هم جا می‌گیرند تا برچسبی روی آن‌ها نیفتد
  const placed = rows.slice(0, 15).map((r) => ({ l: x(r.position) - 6, r: x(r.position) + 6, t: y(r.impressions) - 6, b: y(r.impressions) + 6 }));
  const fits = (box) => box.l > 0 && box.r < W - R + 12 && box.t > T - 2 && box.b < H - B
    && !(box.l < x(10.5) + 4 && box.r > x(10.5) - 4)
    && placed.every((o) => box.r < o.l || box.l > o.r || box.b < o.t || box.t > o.b);
  for (const row of rows.slice(0, 60)) {
    const cx = x(row.position), cy = y(row.impressions);
    const label = row.query.length > 28 ? `${row.query.slice(0, 27)}…` : row.query;
    const width = label.length * 6.6;
    const boxes = [cy - 24, cy + 8].map((t) => ({ l: cx - width / 2, r: cx + width / 2, t, b: t + 16 }));
    const box = boxes.find((b) => placed.length < 30 && fits(b));
    if (box) {
      placed.push(box);
      svg.append(SVG('text', { x: cx, y: box.t + 13, 'text-anchor': 'middle', class: 'lab', direction: 'rtl' }, label));
    }
    const pick = () => { hideTip(); onPick(row); };
    svg.append(SVG('circle', {
      cx, cy, r: 5.5, fill: '#5f5b16', stroke: '#fff', 'stroke-width': 2, class: 'dot', tabindex: 0, role: 'button',
      'aria-label': `${row.query}، جایگاه ${num(row.position)}، ${num(row.impressions)} نمایش. ساخت بریف`,
      onclick: pick, onkeydown: (e) => { if (e.key === 'Enter') pick(); },
      onpointermove: (e) => showTip(e, row.query, `جایگاه ${num(row.position)}، ${num(row.impressions)} نمایش، ${num(row.clicks)} کلیک`), onpointerleave: hideTip,
    }));
  }
  return svg;
}

/** یک سنجهٔ سرعت، هفته به هفته: پایین‌تر بهتر است و زمینهٔ رنگی محدودهٔ خوب گوگل است. */
export function vital(weeks, key, title, good, show) {
  const W = 1100, H = 230, L = 96, R = 14, T = 14, B = 28, seen = weeks.filter((w) => w[key] !== null), top = Math.max(good * 1.5, ...seen.map((w) => w[key] * 1.12));
  const slot = (W - L - R) / Math.max(1, weeks.length - 1), x = (i) => L + i * slot, y = (v) => H - B - (v * (H - T - B)) / top;
  const svg = SVG('svg', { viewBox: `0 0 ${W} ${H}`, role: 'img', 'aria-label': `${title}، هفته به هفته` });
  svg.append(SVG('rect', { x: L, y: y(good), width: W - L - R, height: y(0) - y(good), fill: '#f4f2e2' }), SVG('text', { x: W - R - 8, y: y(0) - 10, 'text-anchor': 'start', direction: 'rtl' }, 'محدودهٔ خوب'));
  for (const tick of [0, good, ...(top / 1.12 > good * 1.25 ? [top / 1.12] : [])]) svg.append(SVG('line', { x1: L, x2: W - R, y1: y(tick), y2: y(tick), stroke: tick === good ? '#d3cc7c' : '#e3e0d6' }), SVG('text', { x: L - 8, y: y(tick) + 4, 'text-anchor': 'start', direction: 'rtl' }, tick ? show(tick) : num(0)));
  let pen = '';
  svg.append(SVG('path', { d: weeks.map((w, i) => { if (w[key] === null) { pen = ''; return ''; } const step = `${pen ? 'L' : 'M'}${x(i).toFixed(1)} ${y(w[key]).toFixed(1)}`; pen = 'on'; return step; }).join(''), fill: 'none', stroke: '#5f5b16', 'stroke-width': 2, 'stroke-linejoin': 'round' }));
  const last = weeks.findLastIndex((w) => w[key] !== null);
  svg.append(SVG('circle', { cx: x(last), cy: y(weeks[last][key]), r: 4.5, fill: '#5f5b16', stroke: '#fff', 'stroke-width': 2 }));
  for (let i = 0; i < weeks.length; i += Math.ceil(weeks.length / 7)) svg.append(SVG('text', { x: x(i), y: H - 7, 'text-anchor': i ? 'middle' : 'end', direction: 'rtl' }, day(weeks[i].date)));
  weeks.forEach((w, i) => svg.append(SVG('rect', { x: Math.max(L, x(i) - slot / 2), y: 0, width: slot, height: H, fill: 'transparent', onpointermove: (event) => showTip(event, `تا ${day(w.date)}`, `${title}: ${show(w[key])}`), onpointerleave: hideTip })));
  return svg;
}
