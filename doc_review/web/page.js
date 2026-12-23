'use strict';
// Looked up before the document is drawn, so its ids cannot shadow the page's own
const ui = Object.fromEntries([...document.querySelectorAll('[id]')].map(e => [e.id, e]));
const $ = id => ui[id], name = location.pathname.split('/')[2];
const hidden = new Set(), drafts = {}, home = {}, units = new Map();
let S = null, active = null, draft = null, picked = null, at = -1;

// The page follows the system until the reader chooses
const system = matchMedia('(prefers-color-scheme: dark)');
const shade = () => localStorage.getItem('theme') ?? (system.matches ? 'dark' : 'light');
function theme() {
  document.documentElement.dataset.theme = shade();
  $('theme').textContent = shade() === 'dark' ? '日间模式' : '夜间模式';
  if (S) dress(S.css);
}
$('theme').addEventListener('click', () => {
  localStorage.setItem('theme', shade() === 'dark' ? 'light' : 'dark');
  theme();
});
system.addEventListener('change', theme);
addEventListener('storage', theme);
theme();

function make(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined) e.textContent = text;
  return e;
}
function button(text, fn, cls) {
  const b = make('button', cls, text);
  b.addEventListener('click', e => { e.stopPropagation(); fn(); });
  return b;
}
const say = t => { $('msg').textContent = t; };

async function send(op, data) {
  try {
    const r = await fetch(`/act/${name}/${op}`, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(data)});
    const j = await r.json();
    if (!r.ok) throw Error(j.error);
    say(''); S = j; return true;
  } catch (e) { say('没有保存成功：' + e.message); return false; }
}
async function load() {
  S = await (await fetch('/state/' + name)).json();
  document.title = '审阅 ' + S.name;
  dress(S.css); drawDoc(); drawCards();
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
function drawBar() {
  const p = pend().length, o = S.threads.filter(t => !t.resolved).length;
  $('name').textContent = S.name;
  $('count').textContent = `第 ${S.round} 轮，${p} 处改动未接受，${o} 条评论未关`;
  $('next').disabled = !p;
  $('marks').disabled = !p;
  $('marks').textContent = p && pend().every(b => hidden.has(b.id)) ? '展开全部标记' : '收起全部标记';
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
  point(null); drawBar();
}
const boxOf = id => units.get(id);
const textOf = u => u.querySelector(':scope > doc-body') ?? u;

// A row has no room for buttons, so one set floats beside the block under the pointer
const rails = make('div'), side = make('div'), plus = button('+', () => start(pointed, {quote: ''}), 'plus');
rails.id = 'rails'; side.id = 'side'; plus.title = '评论这一段';
let pointed = null;
function point(id) {
  pointed = id;
  plus.hidden = side.hidden = !id;
  if (!id) return;
  const b = S.blocks.find(b => b.id === id), on = !hidden.has(id);
  side.replaceChildren(...b.old ? [make('span', 'left', '以前遗留')] : [], ...b.marked ? [button(on ? '收起标记' : '展开标记', () => {
    on ? hidden.add(id) : hidden.delete(id);
    boxOf(id).replaceWith(unit(b)[0]);
    drawBar(); light(); place(); point(id);
  })] : []);
  const top0 = $('doc').getBoundingClientRect().top, r = boxOf(id).getBoundingClientRect();
  plus.style.top = (r.top + r.bottom - plus.offsetHeight) / 2 - top0 + 'px';
  side.style.top = r.bottom - side.offsetHeight - 2 - top0 + 'px';
}
$('doc').addEventListener('pointermove', e => {
  if (plus.contains(e.target) || side.contains(e.target)) return;
  const u = e.target.closest('[data-doc-review]') ?? [...e.target.closest('doc-block')?.querySelectorAll('[data-doc-review]') ?? []]
    .find(u => { const r = u.getBoundingClientRect(); return e.clientY >= r.top && e.clientY < r.bottom; });
  if (u && u.dataset.docReview !== pointed) point(u.dataset.docReview);
});
$('doc').addEventListener('pointerleave', () => point(null));
// The bars that show the state of a block stand in the margins
function drawRails() {
  const top0 = $('doc').getBoundingClientRect().top;
  rails.replaceChildren(...[...units.values()].flatMap(u => {
    const c = u.classList, r = u.getBoundingClientRect();
    return [(c.contains('pend') || c.contains('linked')) && 'state', c.contains('whole') && 'all'].filter(Boolean).map(kind => {
      const i = make('i', [kind, ...['old', 'linked', 'on'].filter(x => c.contains(x))].join(' '));
      i.style.top = r.top - top0 + 'px'; i.style.height = r.height + 'px';
      return i;
    });
  }));
}

function start(block, anchor) {
  if (draft && drafts.new?.trim()) { say('还有一条没发出的评论。'); return; }
  draft = {block, ...anchor}; active = 'new'; $('add').hidden = true;
  drawCards(); write();
}
// The card may sit off screen: move only as far as needed to show it
function write() {
  const c = document.querySelector('.card.active');
  c?.querySelector('textarea')?.focus({preventScroll: true});
  c?.scrollIntoView({block: 'nearest'});
}
function activate(id) {
  if (active === id) return false;
  active = id; light(); place();
  return true;
}
function box(key, placeholder, label, fn, value) {
  const f = make('div', 'reply'), t = make('textarea'), row = make('div', 'row');
  t.placeholder = placeholder; t.value = drafts[key] ?? value ?? '';
  t.setAttribute('aria-label', placeholder);
  const go = async () => {
    if (!t.value.trim()) return;
    ok.disabled = true;
    if (await fn(t.value)) { delete drafts[key]; drawDoc(); drawCards(); } else ok.disabled = false;
  };
  const ok = button(label, go);
  t.addEventListener('input', () => { drafts[key] = t.value; t.style.height = 'auto'; t.style.height = t.scrollHeight + 'px'; place(); });
  t.addEventListener('keydown', e => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) go(); });
  row.append(ok); f.append(t, row);
  return [f, row];
}
let editing = null;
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
function bring(t, block) { home[t.id] = block; active = t.id; drawCards(); }
const number = t => make('span', 'num', '#' + t.id);
function stub(t, block, label) {
  const c = make('div', 'card stub'), m = t.messages.findLast(m => m.by === 'agent') ?? t.messages[0];
  c.dataset.t = ''; c.dataset.b = block;
  c.append(make('span', 'when', `同一条评论 ${label} `), m.text);
  c.prepend(number(t));
  c.addEventListener('click', () => bring(t, block));
  return c;
}
function card(t) {
  const c = make('div', 'card' + (t.resolved ? ' closed' : ''));
  const all = places(t), here = all.indexOf(spot(t));
  c.dataset.t = t.id; c.dataset.b = spot(t) ?? '';
  if (spot(t) !== t.block) c.dataset.away = 1;
  c.append(button(t.resolved ? '重新打开' : t.covers.length ? '关闭并接受改动' : '关闭', async () => {
    if (await send('resolve', {thread: t.id, resolved: !t.resolved})) { drawDoc(); drawCards(); }
  }, 'flip'));
  c.append(number(t));
  if (t.quote) c.append(make('p', 'q', t.quote));
  t.messages.forEach((m, i) => {
    const d = make('div', m.by), key = `${t.id}:${i}`;
    d.append(make('span', 'who', m.by === 'user' ? '你' : 'Agent'), ' ', make('span', 'when', m.at));
    if (editing === key) d.append(box(key, '修改评论', '保存', async v => {
      const ok = await send('edit', {thread: t.id, index: i, text: v}); if (ok) editing = null; return ok; }, m.text)[0]);
    else {
      if (m.by === 'user' && !t.resolved) d.append(button('修改', () => { editing = key; drawCards(); }, 'link'));
      d.append(make('p', '', m.text));
    }
    c.append(d);
  });
  if (all.length > 1) c.append(button(`第 ${here + 1}/${all.length} 处 · 看下一处`, () => {
    bring(t, all[(here + 1) % all.length]);
    boxOf(spot(t)).scrollIntoView({block: 'center'});
  }, 'hop'));
  if (!t.resolved) c.append(box(t.id, '回复', '回复', v => send('reply', {thread: t.id, text: v}))[0]);
  c.addEventListener('click', () => { if (getSelection().isCollapsed && activate(t.id)) write(); });
  return c;
}
function drawCards() {
  const order = new Map(S.blocks.map((b, i) => [b.id, i]));
  const list = S.threads.filter(t => !t.resolved || $('done').checked)
    .flatMap(t => places(t).map((b, i, all) => b === spot(t) ? card(t) : stub(t, b, `${i + 1}/${all.length}`))
      .concat(places(t).length ? [] : card(t)))
    .sort((a, b) => (order.get(a.dataset.b) ?? -1) - (order.get(b.dataset.b) ?? -1));
  if (draft) {
    const c = make('div', 'card'); c.dataset.t = 'new'; c.dataset.b = draft.block;
    if (draft.quote) c.append(make('p', 'q', draft.quote));
    const [f, row] = box('new', '写评论，Ctrl+Enter 发送', '发送', async v => {
      const ok = await send('comment', {...draft, text: v}); if (ok) draft = null; return ok; });
    row.append(button('取消', () => { draft = null; delete drafts.new; drawCards(); }));
    c.append(f); list.push(c);
  }
  $('cards').replaceChildren(...list);
  drawBar(); light(); place();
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
  document.querySelectorAll('.whole,.linked').forEach(e => e.classList.remove('whole', 'on', 'linked'));
  S.threads.find(t => t.id === active && !t.resolved)?.covers.forEach(id => boxOf(id)?.classList.add('linked'));
  for (const c of $('cards').children) {
    if (!c.dataset.t) continue;
    const id = c.dataset.t, t = id === 'new' ? draft : S.threads.find(t => t.id === id), b = boxOf(t.block);
    const r = b && t.quote ? find(textOf(b), t) : null;
    if (r) { ranges[id] = r; (id === active ? act : all).push(r); }
    c.classList.toggle('active', id === active);
    if (b && !t.quote) { b.classList.add('whole'); if (id === active) b.classList.add('on'); }
  }
  if (window.Highlight) {
    CSS.highlights.set('quote', new Highlight(...all));
    CSS.highlights.set('active', new Highlight(...act));
  }
}
function place() {
  drawRails();
  const cards = [...$('cards').children];
  if (matchMedia('(max-width:1000px)').matches) return;
  const top0 = $('cards').getBoundingClientRect().top;
  const want = cards.map(c => {
    const y = (c.dataset.away ? boxOf(c.dataset.b) : ranges[c.dataset.t] ?? boxOf(c.dataset.b))?.getBoundingClientRect().top;
    return y === undefined ? 0 : y - top0;
  });
  const idx = cards.map((_, i) => i).sort((a, b) => want[a] - want[b] || a - b);
  const pos = [...want], k = idx.findIndex(i => cards[i].dataset.t === active);
  // The active card sits beside its text and pushes its neighbours away
  for (let n = Math.max(k, 0) + 1; n < idx.length; n++) pos[idx[n]] = Math.max(want[idx[n]], pos[idx[n - 1]] + cards[idx[n - 1]].offsetHeight + 8);
  for (let n = k - 1; n >= 0; n--) pos[idx[n]] = Math.min(want[idx[n]], pos[idx[n + 1]] - cards[idx[n]].offsetHeight - 8);
  // Cards above the active one may not leave the page
  for (let n = 0, y = 0; n < idx.length; n++) { pos[idx[n]] = Math.max(pos[idx[n]], y); y = pos[idx[n]] + cards[idx[n]].offsetHeight + 8; }
  cards.forEach((c, i) => { c.style.top = pos[i] + 'px'; });
  const last = idx.at(-1);
  $('cards').style.minHeight = last === undefined ? '' : pos[last] + cards[last].offsetHeight + 'px';
}

document.addEventListener('selectionchange', () => {
  const s = getSelection();
  const a = !s.isCollapsed && s.rangeCount ? s.getRangeAt(0) : null;
  const n = a?.startContainer, u = (n?.nodeType === 1 ? n : n?.parentElement)?.closest('[data-doc-review]');
  if (!u) { $('add').hidden = true; return; }
  const b = textOf(u);
  const r = a.cloneRange();
  if (!b.contains(r.endContainer)) r.setEnd(b, b.childNodes.length);
  if (!r.toString().trim()) { $('add').hidden = true; return; }
  picked = {id: u.dataset.docReview, body: b, range: r};
  const q = r.getBoundingClientRect();
  $('add').hidden = false;
  $('add').style.left = scrollX + q.left + 'px';
  $('add').style.top = scrollY + q.bottom + 6 + 'px';
});
$('add').addEventListener('mousedown', e => e.preventDefault());
$('add').addEventListener('click', () => {
  const a = anchor(picked.body, picked.range);
  // Clearing the selection later would take the caret out of the new text box
  getSelection().removeAllRanges();
  if (a) start(picked.id, a);
});
$('doc').addEventListener('click', e => {
  if (!getSelection().isCollapsed) return;
  const change = e.target.closest('.pend[data-doc-review]')?.dataset.docReview;
  const hit = Object.entries(ranges).find(([id, r]) => !(change && S.threads.find(t => t.id === id)?.resolved) && [...r.getClientRects()].some(q =>
    e.clientX >= q.left && e.clientX <= q.right && e.clientY >= q.top && e.clientY <= q.bottom));
  if (!hit) {
    // A click on a change calls its comment here, and further clicks go through them
    const all = S.threads.filter(t => !t.resolved && t.covers.includes(change));
    if (all.length) bring(all[(all.findIndex(t => t.id === active) + 1) % all.length], change);
    return;
  }
  const t = S.threads.find(t => t.id === hit[0]);
  if (t && spot(t) !== t.block) bring(t, t.block); else activate(hit[0]);
});
$('next').addEventListener('click', () => {
  const p = pend(); at = (at + 1) % p.length;
  boxOf(p[at].id).scrollIntoView({block: 'center'});
});
$('marks').addEventListener('click', () => {
  const all = pend().every(b => hidden.has(b.id));
  pend().forEach(b => all ? hidden.delete(b.id) : hidden.add(b.id));
  drawDoc(); light(); place();
});
$('done').addEventListener('change', drawCards);
addEventListener('resize', place);
new ResizeObserver(place).observe($('doc'));
addEventListener('beforeunload', e => { if (Object.values(drafts).some(v => v.trim())) e.preventDefault(); });
setInterval(async () => {
  try {
    const v = (await (await fetch('/version/' + name)).json()).version;
    if (v === S.version) { if ($('msg').textContent.startsWith('连不上')) say(''); return; }
    // Never redraw over unsent text
    if (Object.values(drafts).some(v => v.trim())) say('文档有更新，发出或取消正在写的评论后会自动刷新。');
    else { say(''); await load(); }
  } catch { say('连不上本地服务，评论暂时存不了。'); }
}, 3000);
load().catch(e => say('打不开：' + e.message)).then(() => document.fonts?.ready).then(place);
