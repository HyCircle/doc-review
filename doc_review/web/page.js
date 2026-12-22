'use strict';
const $ = id => document.getElementById(id), name = location.pathname.split('/')[2];
const hidden = new Set(), drafts = {};
let S = null, active = null, draft = null, picked = null, at = -1;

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
  drawDoc(); drawCards();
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
function fill(box, b) {
  const on = b.marked && !hidden.has(b.id);
  box.className = 'block' + (b.marked ? ' pend' : '') + (b.old ? ' old' : '');
  const body = box.querySelector('.body');
  // Block HTML is cleaned on the server, and the page policy blocks inline scripts
  body.innerHTML = on ? b.marked : b.html ?? '';
  body.hidden = !on && b.html === null;
  box.querySelectorAll('.fold,.left').forEach(e => e.remove());
  if (b.marked) box.append(button(on ? '收起标记' : b.html === null ? '展开标记（此处已删去一段）' : '展开标记', () => {
    hidden.has(b.id) ? hidden.delete(b.id) : hidden.add(b.id);
    fill(box, b); drawBar(); light(); place();
  }, 'fold'));
  if (b.old) box.append(make('span', 'left', '以前遗留'));
}
function drawDoc() {
  $('doc').replaceChildren(...S.blocks.map(b => {
    const box = make('section', 'block');
    box.dataset.id = b.id;
    const plus = button('+', () => start(b.id, ''), 'plus');
    plus.title = '评论这一段';
    box.append(plus, make('div', 'body'));
    fill(box, b);
    return box;
  }));
  drawBar();
}
const boxOf = id => document.querySelector(`.block[data-id="${CSS.escape(id ?? '')}"]`);

function start(block, quote) {
  if (draft && drafts.new?.trim()) { say('还有一条没发出的评论。'); return; }
  draft = {block, quote}; active = 'new'; $('add').hidden = true;
  drawCards();
  document.querySelector('.card.active textarea')?.focus();
}
function box(key, placeholder, label, fn, value) {
  const f = make('div'), t = make('textarea'), row = make('div', 'row');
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
function card(t) {
  const c = make('div', 'card' + (t.resolved ? ' closed' : ''));
  c.dataset.t = t.id; c.dataset.b = t.block ?? '';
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
  const flip = button(t.resolved ? '重新打开' : t.covers.length ? '关闭并接受改动' : '关闭', async () => {
    if (await send('resolve', {thread: t.id, resolved: !t.resolved})) { drawDoc(); drawCards(); }
  });
  if (t.resolved) c.append(flip);
  else { const [f, row] = box(t.id, '回复', '回复', v => send('reply', {thread: t.id, text: v})); row.append(flip); c.append(f); }
  c.addEventListener('click', () => { if (active !== t.id) { active = t.id; light(); place(); } });
  return c;
}
function drawCards() {
  const order = new Map(S.blocks.map((b, i) => [b.id, i]));
  const list = S.threads.filter(t => !t.resolved || $('done').checked)
    .sort((a, b) => (order.get(a.block) ?? -1) - (order.get(b.block) ?? -1)).map(card);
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

// Quotes are found again by their text, so they survive edits elsewhere
function find(el, quote) {
  const w = document.createTreeWalker(el, NodeFilter.SHOW_TEXT), map = [];
  let s = '';
  for (let n; (n = w.nextNode());) {
    if (n.parentElement.closest('annotation')) continue;
    for (let i = 0; i < n.data.length; i++) {
      const sp = /\s/.test(n.data[i]);
      if (sp && s.endsWith(' ')) continue;
      s += sp ? ' ' : n.data[i]; map.push([n, i]);
    }
  }
  const i = s.indexOf(quote);
  if (i < 0 || !quote) return null;
  const r = document.createRange(), [a, x] = map[i], [b, y] = map[i + quote.length - 1];
  r.setStart(a, x); r.setEnd(b, y + 1);
  return r;
}
let ranges = {};
function light() {
  ranges = {};
  const all = [], act = [];
  document.querySelectorAll('.whole').forEach(e => e.classList.remove('whole', 'on'));
  for (const c of $('cards').children) {
    const id = c.dataset.t, t = id === 'new' ? draft : S.threads.find(t => t.id === id), b = boxOf(t.block);
    const r = b && t.quote ? find(b.querySelector('.body'), t.quote) : null;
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
  const cards = [...$('cards').children];
  if (matchMedia('(max-width:1000px)').matches) return;
  const top0 = $('cards').getBoundingClientRect().top;
  const want = cards.map(c => {
    const y = (ranges[c.dataset.t] ?? boxOf(c.dataset.b))?.getBoundingClientRect().top;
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
  const b = a?.startContainer.parentElement?.closest('.body');
  if (!b) { $('add').hidden = true; return; }
  const r = a.cloneRange();
  if (!b.contains(r.endContainer)) r.setEnd(b, b.childNodes.length);
  const text = r.toString().replace(/\s+/g, ' ').trim();
  if (!text) { $('add').hidden = true; return; }
  picked = {block: b.parentElement.dataset.id, quote: text};
  const q = r.getBoundingClientRect();
  $('add').hidden = false;
  $('add').style.left = scrollX + q.left + 'px';
  $('add').style.top = scrollY + q.bottom + 6 + 'px';
});
$('add').addEventListener('mousedown', e => e.preventDefault());
$('add').addEventListener('click', () => { start(picked.block, picked.quote); getSelection().removeAllRanges(); });
$('doc').addEventListener('click', e => {
  if (!getSelection().isCollapsed) return;
  const hit = Object.entries(ranges).find(([, r]) => [...r.getClientRects()].some(q =>
    e.clientX >= q.left && e.clientX <= q.right && e.clientY >= q.top && e.clientY <= q.bottom));
  if (hit) { active = hit[0]; light(); place(); }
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
