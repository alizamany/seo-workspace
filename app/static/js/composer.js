import { badge, el, go } from './core.js';
import { icon } from './icons.js';
import { MODELS, model } from './models.js';

const MODEL_KEY = 'model', LAST = 'project';
const ICON = { 'page-review': 'review', 'category-brief': 'briefs', 'article-brief': 'briefs', brief: 'briefs', 'map-review': 'map', 'content-plan': 'briefs', cannibalization: 'map', 'content-refresh': 'content', 'monthly-report': 'report', 'query-drop': 'dashboard', 'title-meta': 'keywords', 'seed-ideas': 'keywords', 'site-structure': 'structure', 'blog-ideas': 'content' };
/** پروژه‌ای که آخرین بار باز بوده؛ خانه همان را پیشنهاد می‌دهد. */
export const remember = (slug) => localStorage.setItem(LAST, slug);
export const recent = (projects) => projects.find((p) => p.slug === localStorage.getItem(LAST)) || projects.find((p) => !p.sample) || projects[0];

/**
 * کادر «چه کار کنیم؟»: تسک آزاد، پروژه و مدل. ابزار مدل ندارد؛ بستهٔ آماده با دادهٔ همان پروژه ساخته می‌شود.
 * با projects، پروژه هم همین‌جا انتخاب می‌شود.
 */
export function composer({ project, projects = null, changed = () => {}, sample = '' }) {
  let now = project;
  const send = () => { if (text.value.trim()) go(now.slug, 'pack', { task: text.value.trim().slice(0, 1500) }); else text.focus(); };
  const text = el('textarea', { rows: 2, 'aria-label': 'تسک', placeholder: sample, onkeydown: (e) => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); send(); } } });
  const mark = el('span', {}, badge(now.name));
  const pick = projects && el('select', { 'aria-label': 'پروژه', onchange: () => { now = projects.find((p) => p.slug === pick.value); remember(now.slug); mark.replaceChildren(badge(now.name)); changed(now); } }, projects.map((p) => el('option', { value: p.slug, selected: p.slug === now.slug }, p.name)));
  const by = el('select', { 'aria-label': 'مدل', onchange: () => localStorage.setItem(MODEL_KEY, by.value) }, Object.entries(MODELS).map(([key, m]) => el('option', { value: key, selected: key === model() }, m.title)));
  return el('div', { cls: 'composer' }, projects && el('div', { cls: 'chip' }, mark, pick), text,
    el('div', { cls: 'row spread' }, by, el('button', { type: 'button', cls: 'round', 'aria-label': 'ساخت بسته', title: 'ساخت بسته', onclick: send }, icon('send'))));
}

// پرکاربردترین تسک هر مسیر اول می‌آید؛ بقیه به ترتیب خود پلی‌بوک‌ها
const FIRST = { new: ['seed-ideas', 'map-review', 'site-structure', 'blog-ideas'], optimize: ['content-refresh', 'cannibalization', 'title-meta', 'monthly-report', 'map-review', 'content-plan', 'blog-ideas'] };
/** تسک‌های آماده‌ای که ورودی لازم ندارند، برای مسیر همین پروژه. */
export const ready = (books, project) => {
  const mode = project.mode || (project.gsc ? 'optimize' : 'new'), rank = (b) => (FIRST[mode].includes(b.id) ? FIRST[mode].indexOf(b.id) : 99);
  return books.filter((b) => (!b.mode || b.mode === mode) && !b.required.length && !/^(site-|calendar-|brief$)/.test(b.id.replace('site-structure', ''))).sort((a, b) => rank(a) - rank(b));
};
export const quick = (slug, books) => el('div', { cls: 'pills' }, books.map((b) => el('button', { type: 'button', cls: 'pick', title: b.description, onclick: () => go(slug, 'pack', { playbook: b.id }) }, b.title)));
/** فهرست دوستونهٔ تسک‌ها با توضیح؛ برای کاربری که نام تسک‌ها را نمی‌شناسد. */
export const features = (slug, books) => el('div', { cls: 'feats' }, books.map((b) => el('button', { type: 'button', cls: 'feat', onclick: () => go(slug, 'pack', { playbook: b.id }) }, icon(ICON[b.id] || 'pack'), el('strong', {}, b.title), el('span', {}, b.description))));
