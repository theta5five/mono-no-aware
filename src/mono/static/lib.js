// Small helpers: DOM building (always text, never HTML strings), money, server calls.
export const $ = (s, root = document) => root.querySelector(s)

export function h(tag, props = {}, ...kids) {
  const el = document.createElement(tag)
  for (const [k, v] of Object.entries(props || {})) {
    if (v == null || v === false) continue
    if (k.startsWith('on')) el.addEventListener(k.slice(2), v)
    else if (k === 'value') el.value = v
    else if (k === 'checked') el.checked = v
    else if (k === 'class') el.className = v
    else el.setAttribute(k, v === true ? '' : v)
  }
  el.append(...kids.flat(Infinity).filter(k => k != null && k !== false))
  if (tag === 'select' && props?.value != null) el.value = props.value
  return el
}
export function svg(tag, props = {}, ...kids) {
  const el = document.createElementNS('http://www.w3.org/2000/svg', tag)
  for (const [k, v] of Object.entries(props)) k.startsWith('on') ? el.addEventListener(k.slice(2), v) : el.setAttribute(k, v)
  el.append(...kids)
  return el
}

export class ApiError extends Error {}
export async function api(path, { method = 'GET', body, form } = {}) {
  const headers = { 'X-Mono': '1' }
  if (body) headers['Content-Type'] = 'application/json'
  let r
  try { r = await fetch('/api' + path, { method, headers, body: form || (body && JSON.stringify(body)) }) }
  catch { throw new ApiError("Can't reach the app. Check that it's still running.") }
  const data = await r.json().catch(() => ({}))
  if (!r.ok) throw new ApiError(typeof data.detail === 'string' ? data.detail : 'Something in that form is missing or out of range.')
  return data
}
export const post = (path, body = {}) => api(path, { method: 'POST', body })

export const plain = (cents, currency = 'USD') => {
  try { return (cents / 100).toLocaleString(undefined, { style: 'currency', currency }) } catch { return (cents / 100).toFixed(2) + ' ' + currency }
}
const SAYS = { ink: 'amount proven', pencil: 'amount not proven yet', guess: 'estimate' }
export const amt = (cents, currency, trust = 'pencil') =>
  cents == null ? h('span', { class: 'sub' }, 'unknown') : h('span', { class: `amt ${trust}`, title: SAYS[trust] }, plain(cents, currency))
export const trustOf = row => row.approx ? 'guess' : row.true || row.status === 'confirmed' ? 'ink' : 'pencil'

/** "1,234.5" to 123450. Null when it isn't an amount. Works on text so no cents go missing. */
export function toCents(text) {
  const m = String(text).replace(/[$€£,\s]/g, '').match(/^([-+]?)(\d*)(?:\.(\d{1,2}))?$/)
  if (!m || (!m[2] && !m[3])) return null
  return (m[1] === '-' ? -1 : 1) * (Number(m[2] || 0) * 100 + Number((m[3] || '0').padEnd(2, '0')))
}
export const fromCents = c => (c / 100).toFixed(2)
export const today = () => { const d = new Date(); return new Date(d - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10) }
export const when = iso => iso ? iso.slice(0, 16).replace('T', ' ') : 'no date'
export const distance = (m, unit = 'mi') => m == null ? '' : `${(m / (unit === 'mi' ? 1609.344 : 1000)).toFixed(1)} ${unit}`

let timer
export function toast(text, action) {
  clearTimeout(timer)
  $('#toast').replaceChildren(text, ...(action ? [h('button', { class: 'link', onclick: action.run }, action.label)] : []))
  timer = setTimeout(() => $('#toast').replaceChildren(), action ? 9000 : 5000)
}
// The parts every page is made of. A page never makes its own version of one of these, so that all of them look and work alike.
/** heads: a word each, with ">" before it when the column holds amounts, or an element. kind: a class for the table. */
export const table = (heads, rows, kind) => h('div', { class: 'scroll' }, h('table', { class: kind }, h('thead', {}, h('tr', {}, heads.map(x => typeof x === 'string' ? h('th', { class: x.startsWith('>') && 'r' }, x.replace('>', '')) : h('th', {}, x)))), h('tbody', {}, rows)))
/** A cell for an amount, and a line in small print. */
export const r = (...x) => h('td', { class: 'r' }, ...x)
export const sub = (...x) => h('div', { class: 'sub small' }, ...x)
/** A row of choices of which one is on. options: [[key, words]] */
export const seg = (options, value, set, label) => h('div', { class: 'seg', role: 'group', 'aria-label': label }, options.map(([k, t]) => h('button', { 'aria-pressed': String(k === value), onclick: () => set(k) }, t)))
/** What stands on a page that has nothing to show yet. */
export const empty = (title, text, ...more) => h('div', { class: 'empty' }, h('h1', {}, title), h('p', {}, text), ...more)
export const field = (label, id, control) => { control.id = id; return [h('label', { for: id }, label), h('div', {}, control)] }
export const pick = (options, value, blank) => h('select', { value: value ?? '' }, blank != null && h('option', { value: '' }, blank),
  options.map(o => h('option', { value: o.id ?? o }, o.name ?? o)))
/**
 * A slider with a box beside it to type the number in, as a thumb is hard to place on a small screen.
 * o: {id, label, min, max, step, value, set(v), words(v): what it means, money: cents, typed as dollars, most: the largest that may be typed, late: only when let go, whole: no fractions}
 * Gives {el, show(v, {max, off})}, to write another value into both without calling set.
 */
export function slider(o) {
  const range = h('input', { type: 'range', id: o.id, min: o.min, max: o.max, step: o.step }), says = h('output', { for: o.id, class: 'sub small' }), unit = o.money ? 100 : 1, most = o.most ?? o.max
  const text = v => String(Math.round(v / unit * 100) / 100), size = v => o.money ? `$${(v / 100).toLocaleString()}` : v
  const commit = () => {
    const n = Math.round(Number(typed.value.replace(/[$€£%,\s]/g, '')) * unit * (o.whole ? 1 : 1000)) / (o.whole ? 1 : 1000)
    if (!typed.value.trim() || !Number.isFinite(n) || n < o.min || n > most) { typed.setCustomValidity(`Write a number from ${size(o.min)} to ${size(most)}.`); typed.reportValidity(); return }
    show(n); o.set(n)
  }
  const typed = h('input', { class: 'typed', inputmode: o.min < 0 ? 'text' : 'decimal', autocomplete: 'off', 'aria-label': `${o.label}, typed`, onfocus: () => typed.select(), oninput: () => typed.setCustomValidity(''), onchange: commit, onkeydown: e => { if (e.key === 'Enter') { e.preventDefault(); typed.blur() } } })
  function show(v, { max, off } = {}) {
    if (max != null) range.max = max
    if (v > Number(range.max)) range.max = v
    range.value = v; typed.value = text(v); typed.setCustomValidity('')
    says.textContent = o.words ? o.words(v) : ''; range.disabled = typed.disabled = !!off
  }
  range.oninput = () => { const v = Number(range.value); typed.value = text(v); typed.setCustomValidity(''); says.textContent = o.words ? o.words(v) : ''; if (!o.late) o.set(v) }
  if (o.late) range.onchange = () => o.set(Number(range.value))
  show(o.value ?? o.min)
  return { el: h('div', { class: 'slide' }, h('label', { for: o.id }, o.label), typed, range, says), show }
}
export function ask(title, body, action, run) {
  const d = $('#dialog'), error = h('p', { class: 'warn', role: 'alert' })
  const form = h('form', { onsubmit: async e => {
    e.preventDefault()
    try { await run(); d.close() } catch (x) { error.textContent = x.message }
  } }, h('h1', {}, title), body, error, h('div', { class: 'row' },
    h('button', { type: 'button', onclick: () => d.close() }, 'Cancel'), h('button', { class: 'primary' }, action)))
  d.replaceChildren(form)
  d.showModal()
}

export const KINDS = { income: 'Income', expense: 'Expense', debt: 'Debt payment', saving: 'Saving', transfer: 'Transfer' }
export const NEEDS = { fixed: 'necessary, predictable', variable: 'necessary, varies', choice: 'optional', '': '' }
export const kindTag = kind => h('span', { class: `kind ${kind}` }, KINDS[kind] || 'By direction')
export const groupsOf = cats => { const g = new Map(); cats.forEach(c => { const k = c.parent || c.name; g.has(k) || g.set(k, []); g.get(k).push(c) }); return g }
/** Every category in its group. Ones never used are dimmed but can still be chosen. */
export function categorySelect(app, value, blank) {
  const cats = app.status.categories, known = cats.some(c => c.name === value)
  return h('select', { value: value ?? '' }, blank != null && h('option', { value: '' }, blank), !known && value && h('option', { value }, value), value !== 'Uncategorised' && blank == null && h('option', { value: 'Uncategorised' }, 'Uncategorised'),
    [...groupsOf(cats)].map(([name, list]) => h('optgroup', { label: name }, list.map(c => h('option', { value: c.name, class: c.used ? '' : 'idle' }, c.name + (c.parent ? '' : list.length > 1 ? ' (general)' : ''))))))
}

/** A category you can click to search and change in place. */
export function categoryBox(app, value, checked, onpick) {
  const wrap = h('div', { class: 'combo' }), open = h('button', { type: 'button', class: `link ${checked ? '' : 'sub'}`, 'aria-haspopup': 'listbox', title: checked ? 'Change the category' : 'Suggested. Click to choose' }, value)
  let box
  const close = () => { box?.remove(); box = null; document.removeEventListener('pointerdown', outside, true) }
  const outside = e => { if (!wrap.contains(e.target)) close() }
  const choose = name => { close(); onpick(name) }
  open.onclick = () => {
    if (box) return close()
    const find = h('input', { type: 'search', placeholder: 'Find a category', 'aria-label': 'Find a category' }), list = h('div', { class: 'combolist', role: 'listbox' })
    let hits = [], mark = 0
    const light = () => hits.forEach((x, n) => { x.el.setAttribute('aria-selected', String(n === mark)); if (n === mark) x.el.scrollIntoView({ block: 'nearest' }) })
    const draw = () => {
      const w = find.value.trim().toLowerCase(), rank = c => c.name.toLowerCase().startsWith(w) ? 0 : c.name.toLowerCase().includes(w) ? 1 : 2
      let cats = app.status.categories.filter(c => !w || c.name.toLowerCase().includes(w) || (c.parent || '').toLowerCase().includes(w))
      if (w) cats = [...cats].sort((a, b) => rank(a) - rank(b))
      else if (value !== 'Uncategorised') cats = [...cats.filter(c => c.name === value), ...cats.filter(c => c.name !== value)]
      hits = cats.map(c => ({ c, el: h('div', { role: 'option', class: c.used ? '' : 'idle', onclick: () => choose(c.name) }, h('span', {}, c.name), h('small', { class: 'sub' }, c.parent ? c.parent : 'general', ' ', c.kind_says.toLowerCase())) }))
      list.replaceChildren(...(hits.length ? hits.map(x => x.el) : [h('p', { class: 'sub' }, 'No category like that')])); mark = 0; light()
    }
    find.oninput = draw
    find.onkeydown = e => {
      if (e.key === 'Escape') { e.stopPropagation(); close(); open.focus() } else if (e.key === 'Enter') { e.preventDefault(); hits[mark] && choose(hits[mark].c.name) }
      else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); mark = Math.max(0, Math.min(hits.length - 1, mark + (e.key === 'ArrowDown' ? 1 : -1))); light() }
    }
    box = h('div', { class: 'combobox' }, find, list); wrap.append(box); draw(); find.focus()
    if (box.getBoundingClientRect().bottom > innerHeight - 60) box.classList.add('up')
    document.addEventListener('pointerdown', outside, true)
  }
  wrap.append(open)
  return wrap
}
/** Choose an institution or type a new one. The ones in use stay at the top, also while searching. */
export function institutionInput(app, value, placeholder) {
  const input = h('input', { value: value || '', placeholder, maxlength: 80, autocomplete: 'off', role: 'combobox', 'aria-expanded': 'false' }), list = h('div', { class: 'insts', role: 'listbox', hidden: true }), wrap = h('div', { class: 'combo' }, input, list)
  let hits = [], mark = -1, last = input.value
  const used = app.status.institutions.filter(i => i.used).map(i => i.name), rest = [...app.status.institutions.filter(i => !i.used).map(i => i.name), ...app.status.known_institutions].filter((n, k, all) => !used.includes(n) && all.indexOf(n) === k).sort()
  const done = () => { list.hidden = true; input.setAttribute('aria-expanded', 'false'); if (input.value.trim() !== last.trim()) { last = input.value; wrap.onchange?.() } }
  const take = name => { input.value = name; done() }
  const light = () => hits.forEach((x, n) => { x.setAttribute('aria-selected', String(n === mark)); if (n === mark) x.scrollIntoView({ block: 'nearest' }) })
  const draw = (all) => {
    const w = all ? '' : input.value.trim().toLowerCase(), fit = names => names.filter(n => n.toLowerCase().includes(w)), make = n => h('div', { role: 'option', onpointerdown: e => { e.preventDefault(); take(n) } }, n), top = fit(used).map(make), others = fit(rest).map(make)
    hits = [...top, ...others]; mark = -1
    list.replaceChildren(...(top.length ? [h('small', {}, 'Yours'), ...top] : []), ...(others.length ? [h('small', {}, 'Others'), ...others] : []), ...(hits.length ? [] : [h('small', {}, 'New. It will be added.')]))
    list.hidden = false; input.setAttribute('aria-expanded', 'true')
    const r = input.getBoundingClientRect(), floor = input.closest('dialog')?.querySelector('.row')?.getBoundingClientRect().top ?? innerHeight   // floats, so nothing moves when it closes, and never covers the buttons
    Object.assign(list.style, { left: `${r.left}px`, width: `${r.width}px`, top: `${r.bottom}px`, maxHeight: `${Math.max(96, Math.min(256, floor - r.bottom - 8))}px` })
  }
  input.onclick = () => list.hidden && draw(true); input.oninput = () => draw(); input.onblur = done
  input.onkeydown = e => {
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); if (list.hidden) draw(true); mark = Math.max(0, Math.min(hits.length - 1, mark + (e.key === 'ArrowDown' ? 1 : -1))); light() }
    else if (e.key === 'Enter' && !list.hidden) { if (hits[mark]) { e.preventDefault(); take(hits[mark].textContent) } else done() } else if (e.key === 'Escape' && !list.hidden) { e.preventDefault(); e.stopPropagation(); list.hidden = true }
  }
  Object.defineProperty(wrap, 'value', { get: () => input.value }); Object.defineProperty(wrap, 'id', { get: () => input.id, set: v => { input.id = v } })
  return [wrap, null]
}

/** Where a category nobody chose came from, with a way to the rule when there is one. */
export const whyLine = (app, why, name) => !why ? null : why.shop ? h('button', { class: 'link why', title: 'See or change what is remembered for each name', onclick: e => { e.stopPropagation(); app.go('rules', { tab: 'shops', find: name || '' }) } }, why.says) : why.regular ? h('button', { class: 'link why', onclick: e => { e.stopPropagation(); app.go('regular', { id: why.regular }) } }, why.says) : why.rule ? h('button', { class: 'link why', onclick: e => { e.stopPropagation(); app.go('rule', { id: why.rule }) } }, why.says) : h('small', { class: 'why' }, why.says)
