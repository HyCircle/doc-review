'use strict';
// Looked up before the document is drawn, so its ids cannot shadow the page's own
const ui = Object.fromEntries([...document.querySelectorAll('[id]')].map(e => [e.id, e]));
const $ = id => ui[id], name = location.pathname.split('/').slice(2).join('/');
const hidden = new Set(), drafts = {}, home = {}, units = new Map();
let S = null, active = null, draft = null, editing = null, picked = null, showDone = false;

function make(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined) e.textContent = text;
  return e;
}

const EYE = 'M2 12s3.6-6.5 10-6.5S22 12 22 12s-3.6 6.5-10 6.5S2 12 2 12zM12 9.2a2.8 2.8 0 1 0 0 5.6 2.8 2.8 0 0 0 0-5.6z';
const BUBBLE = 'M4 5h16v11.5h-9L6.5 20v-3.5H4z';
const ICONS = {
  up: 'M6 15l6-6 6 6', down: 'M6 9l6 6 6-6', check: 'M5 12.5l4.5 4.5L19 7.5', close: 'M6 6l12 12M18 6L6 18',
  undo: 'M9 14L4 9l5-5M4 9h10.5a5.5 5.5 0 0 1 0 11H11', send: 'M5 12h13M12.5 6l6 6-6 6',
  eye: EYE, eyeoff: EYE + 'M4 4l16 16', comment: BUBBLE + 'M12 8v5.5M9.2 10.7h5.6', pencil: 'M4.5 19.5l1-4L16 5l3 3L8.5 18.5z',
  closed: 'M12 3.5a8.5 8.5 0 1 0 0 17 8.5 8.5 0 0 0 0-17zM8.2 12.3l2.6 2.6 5-5.3',
  sun: 'M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8zM12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5.3 5.3l1.4 1.4M17.3 17.3l1.4 1.4M5.3 18.7l1.4-1.4M17.3 6.7l1.4-1.4',
  moon: 'M20 14.5A8.5 8.5 0 1 1 9.5 4 7 7 0 0 0 20 14.5z',
};
function icon(kind) {
  const ns = 'http://www.w3.org/2000/svg', s = document.createElementNS(ns, 'svg'), p = document.createElementNS(ns, 'path');
  s.setAttribute('viewBox', '0 0 24 24'); s.setAttribute('class', 'icon'); s.setAttribute('aria-hidden', 'true');
  p.setAttribute('d', ICONS[kind]); s.append(p);
  return s;
}
// A button shows an icon, a text or both. Without a text its label is the tooltip.
function button(kind, label, fn, cls = '', text = '') {
  const b = make('button', cls + (text ? '' : ' square'));
  if (kind) b.append(icon(kind));
  if (text) b.append(make('span', '', text));
  b.title = label; b.setAttribute('aria-label', label);
  b.addEventListener('click', e => { e.stopPropagation(); fn(); });
  return b;
}
function face(b, kind, label) {
  b.replaceChildren(icon(kind)); b.title = label; b.setAttribute('aria-label', label);
}

// Messages appear at the bottom, away from the text. Those that need no answer leave by themselves.
let leaving = 0, told = '';
function toast(text, act, stay) {
  clearTimeout(leaving); told = '';
  $('toast').hidden = !text;
  $('toast').replaceChildren(make('span', '', text), ...act ? [button('', act.label, () => { toast(''); act.run(); }, 'plain', act.label)] : []);
  if (text && !stay) leaving = setTimeout(() => toast(''), 8000);
}

// The page follows the system until the reader chooses
const system = matchMedia('(prefers-color-scheme: dark)');
const shade = () => localStorage.getItem('theme') ?? (system.matches ? 'dark' : 'light');
const themer = button('sun', '', () => { localStorage.setItem('theme', shade() === 'dark' ? 'light' : 'dark'); theme(); });
function theme() {
  document.documentElement.dataset.theme = shade();
  face(themer, shade() === 'dark' ? 'sun' : 'moon', shade() === 'dark' ? '日间模式' : '夜间模式');
  if (S) { dress(S.css); drawMap(); }
}
system.addEventListener('change', theme);
addEventListener('storage', theme);

const marker = button('eye', '', () => {
  const all = pend().every(b => hidden.has(b.id));
  steady(() => { pend().forEach(b => all ? hidden.delete(b.id) : hidden.add(b.id)); draw(); });
});
const doner = button('closed', '', () => { showDone = !showDone; drawCards(); });
const prev = button('up', '上一条等你处理的评论', () => step(-1)), next = button('down', '下一条等你处理的评论', () => step(1));
const where = make('span');
$('pager').append(prev, where, next);
$('tools').append(marker, doner, themer);
theme();

async function send(op, data) {
  try {
    const r = await fetch(`/act/${name}/${op}`, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(data)});
    const j = await r.json();
    if (!r.ok) throw Error(j.error);
    S = j; return true;
  } catch (e) { toast('没有保存成功：' + e.message, null, true); return false; }
}
async function load() {
  const r = await fetch('/state/' + name);
  if (!r.ok) throw Error(r.statusText);
  S = await r.json();
  document.title = '审阅 ' + S.name;
  steady(() => { dress(S.css); draw(); });
}
function draw() { drawDoc(); drawCards(); }
// Redraws without moving what the reader is looking at
function steady(fn) {
  const top = $('bar').offsetHeight, seen = [...units].map(([id, u]) => [id, u.getBoundingClientRect()])
    .filter(([, r]) => r.bottom > top && r.top < innerHeight).map(([id, r]) => [id, r.top]);
  fn();
  const kept = seen.find(([id]) => units.has(id));
  if (kept) scrollBy(0, units.get(kept[0]).getBoundingClientRect().top - kept[1]);
}
// The document keeps its own styles, and they reach nothing outside it.
// They are parsed first, so an unmatched brace cannot end the scope.
const own = new CSSStyleSheet();
document.adoptedStyleSheets = [own];
function dress(css) {
  const s = new CSSStyleSheet();
  s.replaceSync(css);
  const text = [...s.cssRules].map(r => r.cssText).join('\n'), scheme = /\(prefers-color-scheme:\s*(\w+)\)/g;
  // Colours made for white paper stay on it, unless the document declares a dark set
  $('doc').classList.toggle('paper', /(^|[^-\w])(color|background(-color)?)\s*:/.test(text) && !/color-scheme:[^;)]*dark/.test(text));
  // A media query only knows the system's theme, not the one chosen here
  own.replaceSync(`@scope (doc-body) {${text.replace(scheme, (_, want) => want === shade() ? '(min-width:0)' : '(max-width:0)')}}`);
}

const pend = () => S.blocks.filter(b => b.marked);
const get = id => S.threads.find(t => t.id === id);
// Whoever did not speak last has the next move
const yours = t => !t.resolved && t.messages.at(-1).by === 'agent';
const rank = id => S.blocks.findIndex(b => b.id === id);
const queue = () => S.threads.filter(yours).map(t => [t, rank(spot(t))])
  .sort(([a, i], [b, j]) => i - j || (a.at ?? 0) - (b.at ?? 0)).map(([t]) => t);

function drawBar() {
  const q = queue(), i = q.findIndex(t => t.id === active), p = pend(), off = p.length > 0 && p.every(b => hidden.has(b.id));
  const rest = S.threads.filter(t => !t.resolved && !yours(t)).length;
  $('name').textContent = S.name;
  $('round').textContent = `第 ${S.round} 轮` + (p.length ? ` · ${p.length} 处改动未接受` : '') + (rest ? ` · ${rest} 条等 agent` : '');
  where.textContent = !q.length ? '没有等你的评论' : i < 0 ? `${q.length} 条等你` : `${i + 1} / ${q.length} 等你`;
  prev.disabled = next.disabled = !q.length;
  marker.disabled = !p.length;
  face(marker, off ? 'eyeoff' : 'eye', off ? '显示修订标记' : '隐藏修订标记');
  face(doner, 'closed', showDone ? '隐藏已关闭的评论' : '显示已关闭的评论');
  doner.setAttribute('aria-pressed', showDone);
}

// A block is shown as one element: a box of its own, or a row or entry inside
// the table or list it shares with its neighbours
function unit(b) {
  const on = b.marked && !hidden.has(b.id), gone = !on && b.html === null;
  const t = make('template');
  // Block HTML is cleaned on the server, and the page policy blocks inline scripts
  t.innerHTML = on || gone ? b.marked : b.html;
  t.content.querySelectorAll('[id]').forEach(e => { e.id = 'doc-' + e.id; });
  t.content.querySelectorAll('a[href^="#"]').forEach(e => { e.setAttribute('href', '#doc-' + e.getAttribute('href').slice(1)); });
  const shell = t.content.firstElementChild;
  let u;
  if (!b.group) {
    u = make('doc-block'); u.append(make('doc-body')); u.firstChild.append(t.content);
  } else {
    if (shell.tagName === 'TABLE') u = shell.caption ?? shell.rows[0];
    else if (shell.tagName === 'DL') { u = make('doc-entry'); u.append(...shell.childNodes); shell.append(u); }
    else u = shell.firstElementChild;
    for (const c of ['ins', 'del']) if (shell.classList.contains(c)) { shell.classList.remove(c); u.classList.add(c); }
  }
  if (gone) {
    const place = u.tagName === 'TR' ? make('td') : b.group ? u : u.firstChild;
    if (place !== u && b.group) { place.colSpan = [...u.cells].reduce((n, c) => n + c.colSpan, 0); u.replaceChildren(place); } else place.replaceChildren();
    u.classList.remove('del'); place.classList.add('gone');
  }
  u.dataset.docReview = b.id;
  u.classList.toggle('pend', !!b.marked); u.classList.toggle('old', !!b.old);
  units.set(b.id, u);
  return [u, shell];
}
function drawDoc() {
  const out = [];
  let group = null, list = null;
  units.clear();
  for (const b of S.blocks) {
    const [u, shell] = unit(b);
    if (!b.group) out.push(u);
    else if (b.group !== group) {
      const box = make('doc-block'), body = make('doc-body');
      body.append(shell); box.append(body); out.push(box); list = shell;
    } else if (list.tagName !== 'TABLE' || u.tagName === 'CAPTION') list.append(u);
    else if (list.lastElementChild.tagName === u.parentElement.tagName) list.lastElementChild.append(u);
    else list.append(u.parentElement);
    group = b.group;
  }
  $('doc').replaceChildren(...out, rails, plus, side);
  point(null); drawToc();
}
const boxOf = id => units.get(id);
const textOf = u => u.querySelector(':scope > doc-body') ?? u;

// The outline shows the two top levels, and what lies below the current section
let heads = [];
function drawToc() {
  heads = S.blocks.flatMap((b, i) => {
    const m = b.html?.match(/^<h([1-6])/);
    if (!m) return [];
    const t = make('template'); t.innerHTML = b.html;
    t.content.querySelectorAll('annotation').forEach(e => e.remove());
    return [{id: b.id, i, level: +m[1], text: t.content.textContent.trim()}];
  });
  const levels = [...new Set(heads.map(h => h.level))].sort();
  heads.forEach(h => {
    h.depth = levels.indexOf(h.level);
    h.row = make('button', 'depth' + Math.min(h.depth, 3)); h.badge = make('span', 'count');
    h.row.append(make('span', '', h.text), h.badge); h.row.title = h.text;
    h.row.addEventListener('click', () => scrollTo({top: boxOf(h.id).getBoundingClientRect().top + scrollY - $('bar').offsetHeight - 12}));
  });
  $('toc').replaceChildren(...heads.map(h => h.row));
  $('toc').hidden = heads.length < 3;
}
function countToc() {
  const at = queue().map(t => rank(spot(t)));
  heads.forEach((h, k) => {
    // A section on show counts only what its open entries below do not
    const end = heads.slice(k + 1).find(x => x.depth <= (h.depth < 2 && !h.open ? 1 : 9))?.i ?? Infinity;
    const n = at.filter(i => i >= h.i && i < end).length;
    h.badge.textContent = n || '';
  });
}
let current;
function follow(force) {
  const line = $('bar').offsetHeight + innerHeight * .2;
  let k = heads.findLastIndex(h => boxOf(h.id).getBoundingClientRect().top <= line);
  if (k === current && !force) return;
  current = k;
  const top = heads.slice(0, k + 1).findLastIndex(h => h.depth < 2);
  let inside = false;
  heads.forEach((h, i) => {
    if (h.depth < 2) inside = i === top;
    h.open = inside;
    h.row.hidden = h.depth >= 2 && !inside;
    h.row.classList.toggle('here', i === k);
  });
  countToc();
  heads[k]?.row.scrollIntoView({block: 'nearest'});
}

// A row has no room for buttons, so one set floats beside the block under the pointer
const rails = make('div'), side = make('div'), plus = button('comment', '评论这一段', () => start(pointed, {quote: ''}), 'plus');
rails.id = 'rails'; side.id = 'side';
let pointed = null;
function point(id) {
  pointed = id;
  plus.hidden = side.hidden = !id;
  if (!id) return;
  const b = S.blocks.find(b => b.id === id), on = !hidden.has(id);
  side.replaceChildren(...b.marked ? [button(on ? 'eye' : 'eyeoff', (on ? '隐藏这处标记' : '显示这处标记') + (b.old ? '（以前遗留的改动）' : ''), () => {
    on ? hidden.add(id) : hidden.delete(id);
    steady(() => { draw(); }); point(id);
  }, 'small')] : []);
  const top0 = $('doc').getBoundingClientRect().top, r = boxOf(id).getBoundingClientRect();
  // Beside a long block the button stays on screen
  const from = Math.max(r.top, $('bar').offsetHeight), to = Math.min(r.bottom, innerHeight);
  plus.style.top = (from + to - plus.offsetHeight) / 2 - top0 + 'px';
  side.style.top = (from + to - side.offsetHeight) / 2 - top0 + 'px';
}
$('doc').addEventListener('pointermove', e => {
  if (plus.contains(e.target) || side.contains(e.target)) return;
  const u = e.target.closest('[data-doc-review]') ?? [...e.target.closest('doc-block')?.querySelectorAll('[data-doc-review]') ?? []]
    .find(u => { const r = u.getBoundingClientRect(); return e.clientY >= r.top && e.clientY < r.bottom; });
  if (u && u.dataset.docReview !== pointed) point(u.dataset.docReview);
});
$('doc').addEventListener('pointerleave', () => point(null));
// Bars in the margin show the state of a block. A band ties the active card to its text.
function drawRails() {
  const top0 = $('doc').getBoundingClientRect().top, t = active === 'new' ? draft : get(active);
  const here = t && (active === 'new' ? t.block : spot(t)), linked = new Set(t?.covers ?? []);
  rails.replaceChildren(...[...units].flatMap(([id, u]) => {
    const c = u.classList, on = id === here || linked.has(id) && c.contains('pend');
    const kinds = [on && (id === here ? 'band here' : 'band'), c.contains('pend') && 'state' + (c.contains('old') ? ' old' : ''), c.contains('whole') && 'all'].filter(Boolean);
    if (!kinds.length) return [];
    const r = u.getBoundingClientRect();
    return kinds.map(kind => {
      const i = make('i', kind);
      i.style.top = r.top - top0 + 'px'; i.style.height = r.height + 'px';
      return i;
    });
  }));
}

// One comment can explain changes in several places. Its card stands at one of
// them, and a stub at each of the others brings it there. Changes in a row
// count as one place.
function places(t) {
  const own = S.blocks.findIndex(b => b.id === t.block), runs = [];
  if (!t.resolved) S.blocks.forEach((b, i) => {
    if (!b.marked || !t.covers.includes(b.id)) return;
    if (runs.at(-1)?.at(-1) === i - 1) runs.at(-1).push(i); else runs.push([i]);
  });
  if (own >= 0 && !runs.some(r => r.includes(own))) runs.push([own]);
  const moved = S.blocks.findIndex(b => b.id === home[t.id]);
  return runs.map(r => r.includes(moved) ? moved : r.includes(own) ? own : r[0])
    .sort((a, b) => a - b).map(i => S.blocks[i].id);
}
function spot(t) {
  const all = places(t);
  return [home[t.id], t.block].find(b => all.includes(b)) ?? all[0];
}
// Moves the reader to a comment: its text goes to the upper part of the window and its card beside it
function visit(id, block) {
  const t = get(id);
  if (!t) return;
  if (block) home[id] = block;
  active = id; drawCards();
  const c = document.querySelector('.card.active'), y = c.getBoundingClientRect().top, bar = $('bar').offsetHeight;
  const want = c.offsetHeight > innerHeight * .6 ? bar + 16 : bar + (innerHeight - bar) * .25;
  const far = Math.abs(y - want) > 2 * innerHeight || matchMedia('(prefers-reduced-motion:reduce)').matches;
  scrollBy({top: y - want, behavior: far ? 'instant' : 'smooth'});
}
function step(dir) {
  const q = queue();
  if (!q.length) return;
  let i = q.findIndex(t => t.id === active);
  if (i >= 0) i += dir;
  else {
    // Start from what is on screen
    const line = $('bar').offsetHeight, ys = q.map(t => boxOf(spot(t))?.getBoundingClientRect().top ?? 0);
    i = dir > 0 ? Math.max(ys.findIndex(y => y > line), 0) : ys.findLastIndex(y => y < line);
  }
  const t = q[(i + q.length) % q.length];
  delete home[t.id];
  visit(t.id);
}
// The card stays under the pointer, and the text comes to it.
function pick(id, block, c) {
  const before = c.getBoundingClientRect().top;
  if (block) home[id] = block;
  active = id; drawCards();
  const now = document.querySelector('.card.active');
  // It gives way only if it would open past the end of the window
  const y = Math.max(Math.min(before, innerHeight - now.offsetHeight - 12), $('bar').offsetHeight + 12);
  scrollBy({top: now.getBoundingClientRect().top - y, behavior: 'instant'});
  now.querySelector('textarea')?.focus({preventScroll: true});
}
function drop() {
  if (active === null || active === 'new') return;
  active = null; drawCards();
}

function start(block, at) {
  if (draft && drafts.new?.trim()) { toast('还有一条没发出的评论。', {label: '去看看', run: () => { active = 'new'; drawCards(); write(); }}); return; }
  draft = {block, ...at}; active = 'new'; hideAdd();
  drawCards(); write();
}
function cancel() { draft = null; delete drafts.new; active = null; drawCards(); }
// The card may sit off screen: move only as far as needed to show it
function write() {
  const c = document.querySelector('.card.active');
  c?.querySelector('textarea')?.focus({preventScroll: true});
  c?.scrollIntoView({block: 'nearest'});
}
const act = fn => async (...a) => {
  // Text typed while a message is on its way would be lost with its draft
  const lock = on => document.querySelectorAll('.card.active :is(button, textarea)').forEach(b => { b.disabled = on; });
  lock(true);
  if (!await fn(...a)) lock(false);
};
// Once a comment is dealt with, the next one that waits comes up
function onward(id, q) {
  const i = q.findIndex(t => t.id === id), after = i < 0 ? [] : [...q.slice(i + 1), ...q.slice(0, i)];
  active = null; steady(draw);
  const t = after.map(t => get(t.id)).find(yours);
  if (t) { delete home[t.id]; visit(t.id); }
  return !t && i >= 0;
}
const reply = act(async id => {
  const q = queue(), text = drafts[id];
  if (!await send('reply', {thread: id, text})) return false;
  delete drafts[id];
  toast(onward(id, q) ? `已回复 #${id}，没有别的评论等你了` : `已回复 #${id}`, {label: '回到这条', run: () => visit(id)});
  return true;
});
const accept = act(async id => {
  const q = queue(), round = S.round;
  if (drafts[id]?.trim() && !await send('reply', {thread: id, text: drafts[id]})) return false;
  delete drafts[id];
  if (!await send('resolve', {thread: id, resolved: true, round})) { await load().catch(() => {}); return false; }
  toast(onward(id, q) ? `已关闭 #${id}，没有别的评论等你了` : `已关闭 #${id}`, {label: '撤销', run: () => reopen(id)});
  return true;
});
const reopen = act(async id => {
  if (!await send('resolve', {thread: id, resolved: false})) return false;
  steady(draw); visit(id);
  return true;
});

function area(key, hint, go, value = '') {
  const t = make('textarea'), fit = () => { t.style.height = 'auto'; t.style.height = t.scrollHeight + 2 + 'px'; };
  t.rows = 1; t.placeholder = hint; t.setAttribute('aria-label', hint); t.value = drafts[key] ?? value;
  t.addEventListener('input', () => { drafts[key] = t.value; fit(); place(); });
  t.addEventListener('keydown', e => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey) && t.value.trim()) go(); });
  t.fit = fit;
  return t;
}
const dot = t => make('span', 'chip ' + (t.resolved ? 'done' : yours(t) ? 'yours' : 'theirs'), t.resolved ? '已关闭' : yours(t) ? '等你' : '等 agent');
function stub(t, block, i, all) {
  const c = make('div', 'card stub' + (t.id === active ? ' kin' : ''));
  c.dataset.t = ''; c.dataset.b = block;
  c.append(make('span', 'num', '#' + t.id), make('span', 'part', `改动 ${i + 1}/${all.length}`), make('span', 'gist', t.messages.at(-1).text));
  c.addEventListener('click', () => pick(t.id, block, c));
  return c;
}
function card(t) {
  const on = t.id === active, c = make('div', `card ${on ? 'active' : 'folded'}${t.resolved ? ' closed' : yours(t) ? '' : ' waiting'}`);
  const all = places(t), here = all.indexOf(spot(t)), head = make('div', 'head');
  c.dataset.t = t.id; c.dataset.b = spot(t) ?? '';
  if (spot(t) !== t.block) c.dataset.away = 1;
  head.append(make('span', 'num', '#' + t.id), dot(t));
  if (!on && Object.keys(drafts).some(k => k.split(':')[0] === t.id && drafts[k].trim())) head.append(make('span', 'chip', '有草稿'));
  if (S.blocks.find(b => b.id === spot(t))?.old) head.append(make('span', 'chip', '以前遗留'));
  if (all.length > 1) {
    const hop = d => () => visit(t.id, all[(here + d + all.length) % all.length]), hops = make('span', 'hops');
    hops.append(button('up', '上一处改动', hop(-1), 'small'), make('span', '', `改动 ${here + 1}/${all.length}`), button('down', '下一处改动', hop(1), 'small'));
    head.append(hops);
  }
  c.append(head);
  if (!on) {
    // Folded: the question and the latest answer
    const first = t.messages[0], last = t.messages.at(-1);
    if (last !== first) c.append(make('p', 'ask', first.text));
    c.append(make('p', 'last', last.text));
    c.addEventListener('click', () => { if (getSelection().isCollapsed) pick(t.id, null, c); });
    return c;
  }
  if (t.quote) c.append(make('p', 'quote', t.quote));
  t.messages.forEach((m, i) => {
    const d = make('div', 'said ' + m.by), key = `${t.id}:${i}`, by = make('div', 'by');
    by.append(make('strong', '', m.by === 'user' ? '你' : 'Agent'), make('time', '', m.at));
    d.append(by);
    if (editing === key) {
      const save = act(async () => { if (!await send('edit', {thread: t.id, index: i, text: x.value})) return false; stop(); return true; });
      const stop = () => { editing = null; delete drafts[key]; drawCards(); };
      const x = area(key, '修改评论', save, m.text), row = make('div', 'row');
      row.append(button('close', '取消修改', stop, 'plain', '取消'), button('check', '保存（Ctrl+Enter）', () => { if (x.value.trim()) save(); }, 'main', '保存'));
      d.append(x, row);
    } else {
      if (m.by === 'user' && !t.resolved) by.append(button('pencil', '修改', () => { editing = key; drawCards(); document.querySelector('.card.active .said textarea').focus(); }, 'small plain'));
      d.append(make('p', '', m.text));
    }
    c.append(d);
  });
  const row = make('div', 'row');
  if (t.resolved) row.append(button('undo', '重新打开', () => reopen(t.id), '', '重新打开'));
  else {
    const x = area(t.id, '回复', () => reply(t.id)), go = button('send', '回复（Ctrl+Enter）', () => reply(t.id), '', '回复');
    const ok = button('check', '', () => accept(t.id), '', '-');
    const label = () => {
      const some = !!x.value.trim(), text = (some ? '回复并' : '') + (t.covers.length ? '接受改动' : '关闭');
      go.disabled = !some; ok.title = ok.ariaLabel = text; ok.lastChild.textContent = text;
      ok.classList.toggle('main', !some); go.classList.toggle('main', some);
    };
    x.addEventListener('input', label); label();
    row.append(ok, go); c.append(x);
  }
  c.append(row);
  return c;
}
function drawCards() {
  const order = new Map(S.blocks.map((b, i) => [b.id, i]));
  const list = S.threads.filter(t => !t.resolved || showDone || t.id === active)
    .flatMap(t => places(t).map((b, i, all) => b === spot(t) ? card(t) : stub(t, b, i, all)).concat(places(t).length ? [] : card(t)))
    .sort((a, b) => (order.get(a.dataset.b) ?? -1) - (order.get(b.dataset.b) ?? -1));
  if (draft) {
    const c = make('div', 'card' + (active === 'new' ? ' active' : ' folded')); c.dataset.t = 'new'; c.dataset.b = draft.block;
    const go = act(async () => {
      if (!await send('comment', {...draft, text: drafts.new})) return false;
      draft = null; delete drafts.new; active = null; steady(draw);
      return true;
    });
    if (active === 'new') {
      const x = area('new', '写评论', go), row = make('div', 'row'), ok = button('send', '发送（Ctrl+Enter）', go, 'main', '发送');
      ok.disabled = !x.value.trim(); x.addEventListener('input', () => { ok.disabled = !x.value.trim(); });
      if (draft.quote) c.append(make('p', 'quote', draft.quote));
      row.append(button('close', '取消', cancel, 'plain', '取消'), ok); c.append(x, row);
    } else {
      c.append(make('p', 'last', '草稿：' + (drafts.new ?? '')));
      c.addEventListener('click', () => { active = 'new'; drawCards(); write(); });
    }
    list.push(c);
  }
  $('cards').replaceChildren(...list);
  $('cards').querySelectorAll('textarea').forEach(t => t.fit());
  drawBar(); light(); place(); follow(true);
}

// Visible text with single spaces, and the text node and offset of each character
function letters(el, skip = 'annotation') {
  const w = document.createTreeWalker(el, NodeFilter.SHOW_TEXT), map = [];
  let s = '';
  for (let n; (n = w.nextNode());) {
    if (n.parentElement.closest(skip)) continue;
    for (let i = 0; i < n.data.length; i++) {
      const sp = /\s/.test(n.data[i]);
      if (sp && s.endsWith(' ')) continue;
      s += sp ? ' ' : n.data[i]; map.push([n, i]);
    }
  }
  return [s, map];
}
function anchor(el, range) {
  const [s, map] = letters(el);
  const hit = map.map(([n, i]) => range.comparePoint(n, i) === 0 && range.comparePoint(n, i + 1) === 0);
  let a = hit.indexOf(true), b = hit.lastIndexOf(true) + 1;
  while (a < b && s[a] === ' ') a++;
  while (b > a && s[b - 1] === ' ') b--;
  return a < 0 || a === b ? null : {quote: s.slice(a, b), before: s.slice(Math.max(a - 40, 0), a), after: s.slice(b, b + 40), at: a};
}
// Quotes are found again by their text, so they survive edits elsewhere.
// An edit inside the quote splits it, so the text is also searched as it was
// before the change and as it is after.
function find(el, t) {
  const hits = ['annotation', 'annotation,ins,.ins', 'annotation,del,.del'].map(skip => match(letters(el, skip), t));
  return hits.filter(Boolean).sort((a, b) => b.score - a.score || a.far - b.far)[0]?.range ?? null;
}
// The match with the most similar surroundings wins, then the nearest one.
// Unless half of the remembered text agrees, the words are gone.
function match([s, map], {quote, before = '', after = '', at = 0}) {
  if (!quote) return null;
  let best = null;
  for (let k = s.indexOf(quote); k >= 0; k = s.indexOf(quote, k + 1)) {
    let p = 0, q = 0;
    while (p < before.length && s[k - 1 - p] === before.at(-1 - p)) p++;
    while (q < after.length && s[k + quote.length + q] === after[q]) q++;
    const hit = {k, score: p + q, far: Math.abs(k - at)};
    if (!best || hit.score > best.score || hit.score === best.score && hit.far < best.far) best = hit;
  }
  if (!best || 2 * (best.score + quote.length) < before.length + quote.length + after.length) return null;
  const r = document.createRange(), [a, x] = map[best.k], [b, y] = map[best.k + quote.length - 1];
  r.setStart(a, x); r.setEnd(b, y + 1);
  return {...best, range: r};
}
let ranges = {};
function light() {
  ranges = {};
  const all = [], act = [];
  document.querySelectorAll('.whole').forEach(e => e.classList.remove('whole'));
  for (const c of $('cards').children) {
    if (!c.dataset.t) continue;
    const id = c.dataset.t, t = id === 'new' ? draft : get(id), b = boxOf(t.block);
    const r = b && t.quote ? find(textOf(b), t) : null;
    if (r) { ranges[id] = r; (id === active ? act : all).push(r); }
    if (b && !t.quote) b.classList.add('whole');
  }
  if (window.Highlight) {
    CSS.highlights.set('quote', new Highlight(...all));
    CSS.highlights.set('active', new Highlight(...act));
  }
}
const GAP = 8;
function place() {
  if (!S) return;
  drawRails();
  const cards = [...$('cards').children];
  if (!matchMedia('(max-width:1000px)').matches) {
    const top0 = $('cards').getBoundingClientRect().top;
    const want = cards.map(c => {
      const y = (c.dataset.away ? boxOf(c.dataset.b) : ranges[c.dataset.t] ?? boxOf(c.dataset.b))?.getBoundingClientRect().top;
      return y === undefined ? 0 : y - top0;
    });
    const tall = cards.map(c => c.offsetHeight);
    const idx = cards.map((_, i) => i).sort((a, b) => want[a] - want[b] || a - b);
    const pos = [...want], k = idx.findIndex(i => cards[i].dataset.t && cards[i].dataset.t === active);
    // The active card sits beside its text and pushes its neighbours away
    for (let n = Math.max(k, 0) + 1; n < idx.length; n++) pos[idx[n]] = Math.max(want[idx[n]], pos[idx[n - 1]] + tall[idx[n - 1]] + GAP);
    for (let n = k - 1; n >= 0; n--) pos[idx[n]] = Math.min(want[idx[n]], pos[idx[n + 1]] - tall[idx[n]] - GAP);
    // Cards above the active one may not leave the page
    for (let n = 0, y = 0; n < idx.length; n++) { pos[idx[n]] = Math.max(pos[idx[n]], y); y = pos[idx[n]] + tall[idx[n]] + GAP; }
    cards.forEach((c, i) => { c.style.top = pos[i] + 'px'; });
    const last = idx.at(-1);
    $('cards').style.minHeight = last === undefined ? '' : pos[last] + tall[last] + 'px';
  }
  survey(); drawMap();
}

// The overview: the whole document at a small scale, with its changes and comments
let land = {rows: [], pins: [], k: 1};
function survey() {
  const h = innerHeight - $('bar').offsetHeight, total = document.documentElement.scrollHeight;
  const box = $('doc').getBoundingClientRect();
  land.k = Math.min(h / total, 1 / 7);
  land.rows = [...units].map(([id, u]) => {
    const r = u.getBoundingClientRect(), c = u.classList;
    const tag = u.firstElementChild?.firstElementChild?.tagName ?? '';
    return {id, y: r.top + scrollY, h: r.height, x: Math.max(0, (r.left - box.left) / box.width), head: /^H[1-6]$/.test(tag),
      kind: !c.contains('pend') ? '' : c.contains('del') || u.querySelector(':scope > doc-body > .del:only-child') ? 'del' : 'ins'};
  });
  const y = c => (c.dataset.away ? boxOf(c.dataset.b) : ranges[c.dataset.t] ?? boxOf(c.dataset.b))?.getBoundingClientRect().top;
  land.pins = [...$('cards').children].filter(c => c.dataset.t && c.dataset.t !== 'new').map(c => ({t: get(c.dataset.t), y: (y(c) ?? 0) + scrollY}));
}
const INK = {
  light: {line: '#c3c8d0', head: '#7b8390', ins: '#3aa35c', del: '#d9584a', pin: '#d08700', rest: '#a3abb7', band: '#f0a50040', view: '#5a6b8522', edge: '#5a6b8566'},
  dark: {line: '#3f454f', head: '#7e8794', ins: '#3f9c5d', del: '#c2574b', pin: '#f0b030', rest: '#6d7684', band: '#f0b03040', view: '#aab8cf1c', edge: '#aab8cf55'},
};
function drawMap() {
  const m = $('map'), w = m.clientWidth, h = m.clientHeight, dpr = devicePixelRatio;
  if (!S || !w) return;
  if (m.width !== Math.round(w * dpr) || m.height !== Math.round(h * dpr)) { m.width = Math.round(w * dpr); m.height = Math.round(h * dpr); }
  const g = m.getContext('2d'), ink = INK[shade()], k = land.k, text = w - 34;
  const t = get(active), here = t && spot(t);
  g.setTransform(dpr, 0, 0, dpr, 0, 0); g.clearRect(0, 0, w, h);
  for (const r of land.rows) {
    const y = r.y * k, tall = Math.max(r.h * k, 1), x = 12 + r.x * text;
    const on = r.id === here || t?.covers.includes(r.id) && r.kind;
    if (on) { g.fillStyle = ink.band; g.fillRect(0, y - 1.5, w, Math.max(tall, 3) + 3); }
    g.fillStyle = r.head ? ink.head : ink.line;
    const lines = Math.max(1, Math.round(r.h / 27)), pitch = tall / lines;
    if (pitch < 2) g.fillRect(x, y, text - (x - 12), Math.max(tall - 1, 1));
    else for (let i = 0; i < lines; i++) g.fillRect(x, y + i * pitch + pitch * .2, (text - (x - 12)) * (r.head ? .6 : i === lines - 1 ? .55 : 1), Math.max(pitch * .5, 1));
    if (r.kind) { g.fillStyle = ink[r.kind]; g.fillRect(4, y, 4, Math.max(tall, 3)); }
  }
  for (const p of land.pins) {
    const on = p.t.id === active, y = p.y * k;
    g.globalAlpha = t && !on ? .5 : 1;
    g.fillStyle = yours(p.t) || on ? ink.pin : ink.rest;
    g.beginPath(); g.roundRect(on ? w - 18 : w - 14, on ? y - 2 : y, on ? 16 : 9, on ? 8 : 4, 2); g.fill();
    g.globalAlpha = 1;
  }
  g.fillStyle = ink.view; g.strokeStyle = ink.edge;
  g.fillRect(0, scrollY * k, w, innerHeight * k); g.strokeRect(.5, scrollY * k + .5, w - 1, innerHeight * k - 1);
}
const pinAt = e => e.offsetX < $('map').clientWidth - 24 ? null : land.pins.map(p => [Math.abs(p.y * land.k + 2 - e.offsetY), p]).filter(([d]) => d < 6).sort((a, b) => a[0] - b[0])[0]?.[1];
$('map').addEventListener('pointerdown', e => {
  const p = pinAt(e);
  if (p) { delete home[p.t.id]; visit(p.t.id); return; }
  const y = scrollY * land.k, tall = innerHeight * land.k, inside = e.offsetY >= y && e.offsetY <= y + tall;
  const grip = inside ? e.offsetY - y : tall / 2, go = e => scrollTo({top: (e.offsetY - grip) / land.k, behavior: 'instant'});
  $('map').setPointerCapture(e.pointerId); go(e);
  $('map').onpointermove = go;
  $('map').onpointerup = $('map').onpointercancel = () => { $('map').onpointermove = null; };
});
$('map').addEventListener('mousemove', e => {
  const p = pinAt(e);
  $('map').style.cursor = p ? 'pointer' : ''; $('map').title = p ? `#${p.t.id} ${p.t.messages[0].text}` : '';
});
let painting = false;
addEventListener('scroll', () => {
  if (painting) return;
  painting = true;
  requestAnimationFrame(() => { painting = false; if (S) { drawMap(); follow(); } });
}, {passive: true});

// The comment button comes up where the pointer lets go of a selection
const adder = button('comment', '评论选中的文字', () => {
  const a = anchor(picked.body, picked.range);
  // Clearing the selection later would take the caret out of the new text box
  getSelection().removeAllRanges();
  if (a) start(picked.id, a);
}), partly = make('span', '', '只评论第一段');
$('add').append(adder, partly);
$('add').addEventListener('mousedown', e => e.preventDefault());
function hideAdd() { $('add').hidden = true; }
function offer(x, y) {
  const s = getSelection(), a = !s.isCollapsed && s.rangeCount ? s.getRangeAt(0) : null;
  const n = a?.startContainer, u = (n?.nodeType === 1 ? n : n?.parentElement)?.closest('[data-doc-review]');
  if (!u) return hideAdd();
  const b = textOf(u), r = a.cloneRange(), over = !b.contains(r.endContainer);
  if (over) r.setEnd(b, b.childNodes.length);
  if (!r.toString().trim()) return hideAdd();
  picked = {id: u.dataset.docReview, body: b, range: r};
  const rest = a.cloneRange(); rest.setStart(r.endContainer, r.endOffset);
  partly.hidden = !over || !rest.toString().trim();
  $('add').hidden = false;
  $('add').style.left = scrollX + Math.min(x + 10, innerWidth - 180) + 'px';
  $('add').style.top = scrollY + Math.min(y + 12, innerHeight - 50) + 'px';
}
addEventListener('pointerup', e => { if (!$('add').contains(e.target)) setTimeout(() => offer(e.clientX, e.clientY)); });
document.addEventListener('selectionchange', () => { if (getSelection().isCollapsed) hideAdd(); });

$('wrap').addEventListener('click', e => {
  if (!getSelection().isCollapsed || e.target.closest('.card,#toc,a,summary')) return;
  const change = e.target.closest('.pend[data-doc-review]')?.dataset.docReview;
  const hit = Object.entries(ranges).find(([id, r]) => !(change && get(id)?.resolved) && [...r.getClientRects()].some(q =>
    e.clientX >= q.left && e.clientX <= q.right && e.clientY >= q.top && e.clientY <= q.bottom));
  const all = S.threads.filter(t => !t.resolved && t.covers.includes(change));
  // A click on a change calls its comment here, and further clicks go through them
  const [id, block] = hit ? [hit[0], get(hit[0])?.block] : all.length ? [all[(all.findIndex(t => t.id === active) + 1) % all.length].id, change] : [null];
  if (id === null) return drop();
  if (id !== 'new') home[id] = block;
  active = id; drawCards();
  document.querySelector('.card.active')?.scrollIntoView({block: 'nearest'});
});
addEventListener('keydown', e => {
  if (e.key !== 'Escape' || e.isComposing) return;
  const typing = document.activeElement.tagName === 'TEXTAREA' && document.activeElement.value.trim();
  if (typing) document.activeElement.blur();
  else if (active === 'new') cancel();
  else drop();
});
addEventListener('resize', place);
new ResizeObserver(place).observe($('doc'));
addEventListener('beforeunload', e => { if (Object.values(drafts).some(v => v.trim())) e.preventDefault(); });
const warn = text => { if (told !== text) { toast(text, null, true); told = text; } };
setInterval(async () => {
  try {
    const v = (await (await fetch('/version/' + name)).json()).version;
    if (v === S.version) { if (told) warn(''); return; }
    // Never redraw over unsent text
    if (Object.values(drafts).some(v => v.trim())) return warn('文档有更新，发出或取消正在写的内容后会自动刷新。');
    const round = S.round;
    warn(''); await load();
    const n = queue().length;
    if (S.round > round) toast(`第 ${S.round} 轮已到` + (n ? `，${n} 条等你` : ''), n ? {label: '从第一条开始', run: () => visit(queue()[0].id)} : null);
  } catch { warn('连不上本地服务，评论暂时存不了。'); }
}, 3000);
load().then(() => document.fonts?.ready).then(place).catch(e => toast('打不开：' + e.message, null, true));
