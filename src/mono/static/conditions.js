// The editor for conditions, shared by category rules and reading rules. Which fields there are is up to the caller:
// { key: [label, [[test, 'is', 'is not'], ...], kind of value] }
import { fromCents, h, pick, toast, toCents } from './lib.js'

export const TEXTS = [['contains', 'contains', 'doesn’t contain'], ['word', 'has the word', 'doesn’t have the word'], ['is', 'is exactly', 'isn’t exactly'], ['starts', 'starts with', 'doesn’t start with'], ['pattern', 'fits the pattern', 'doesn’t fit the pattern']]
export const IS = [['is', 'is', 'is not']], RANGE = [['between', 'is between', 'is not between']]
export const leafOf = (fields, f = Object.keys(fields)[0]) => ({ field: f, test: fields[f][1][0][0], values: ['money', 'days', 'dates'].includes(fields[f][2]) ? [[null, null]] : [], not: false })
export const pickOf = (options, value, set, label) => { const s = pick(options.map(([id, name]) => ({ id, name })), value); s.setAttribute('aria-label', label); s.onchange = () => set(s.value); return s }
export const strip = n => n.op ? { op: n.op, of: n.of.map(strip) } : { field: n.field, test: n.test, values: n.values, not: n.not }
/** Is anything still to be filled in? */
export const gaps = n => n.op ? n.of.some(gaps) || !n.of.length : !n.values.length || (n.test === 'between' && n.values.some(v => n.field === 'day' ? v[0] == null || v[1] == null : v[0] == null && v[1] == null))

/** Edits `root` in place and calls `changed` each time. */
export function conditionEditor(fields, choicesFor, root, changed) {
  const tree = h('div'), draw = () => tree.replaceChildren(groupBox(root)), redraw = () => { draw(); changed() }
  function groupBox(g, remove) {
    return h('div', { class: 'cond group' }, h('div', { class: 'head' }, pickOf([['all', 'All of these are true'], ['any', 'Any of these is true'], ['none', 'None of these is true']], g.op, v => { g.op = v; changed() }, 'How these combine'), remove && h('button', { class: 'link', onclick: remove }, 'Remove group')),
      g.of.map((n, k) => { const drop = () => { g.of.splice(k, 1); redraw() }; return n.op ? groupBox(n, drop) : leafRow(n, drop) }),
      h('div', { class: 'head' }, h('button', { onclick: () => { g.of.push(leafOf(fields)); redraw() } }, 'Add a condition'), h('button', { onclick: () => { g.of.push({ op: 'any', of: [leafOf(fields), leafOf(fields)] }); redraw() } }, 'Add a group')))
  }
  function leafRow(n, remove) {
    const [, tests, type] = fields[n.field], shown = n.test === 'shop' ? [['shop', 'is the shop', 'isn’t the shop']] : tests
    return h('div', { class: 'cond leaf' }, pickOf(Object.entries(fields).map(([k, v]) => [k, v[0]]), n.field, v => { Object.assign(n, leafOf(fields, v)); redraw() }, 'What to look at'),
      pickOf(shown.flatMap(([t, yes, no]) => [[t, yes], [`${t}!`, no]]), n.test + (n.not ? '!' : ''), v => { const t = v.replace('!', ''); if ((t === 'between') !== (n.test === 'between')) n.values = t === 'between' ? [[null, null]] : []; n.test = t; n.not = v.endsWith('!'); redraw() }, 'Comparison'),
      h('div', { class: 'vals' }, editor(n, type)), h('button', { class: 'link', 'aria-label': 'Remove condition', onclick: remove }, 'Remove'))
  }
  function editor(n, type) {
    if (type === 'text' || n.test === 'exact') return chips(n, n.test === 'exact')
    if (type === 'choice') return choices(n, choicesFor[n.field])
    const one = (v, k, end) => {
      const money = type === 'money', i = h('input', { type: type === 'dates' ? 'date' : 'text', inputmode: type === 'dates' ? null : 'decimal', class: 'short', 'aria-label': end ? 'Up to' : 'From', placeholder: type === 'days' ? (end ? '31' : '1') : money ? (end ? 'no limit' : '0.00') : '', value: v[end] == null ? '' : money ? fromCents(v[end]) : v[end] })
      i.oninput = () => { const t = i.value.trim(), x = !t ? null : money ? toCents(t) : type === 'days' ? (/^\d+$/.test(t) ? +t : null) : t; v[end] = money && x != null ? Math.abs(x) : x; changed() }
      return i
    }
    return [n.values.map((v, k) => h('span', { class: 'range' }, k ? 'or ' : '', one(v, k, 0), ' to ', one(v, k, 1), n.values.length > 1 && h('button', { class: 'link', 'aria-label': 'Remove range', onclick: () => { n.values.splice(k, 1); redraw() } }, '✕'))), h('button', { class: 'link', onclick: () => { n.values.push([null, null]); redraw() } }, 'or another range')]
  }
  function chips(n, money) {
    const box = h('span', { class: 'chips' }), i = h('input', { class: 'short wide', placeholder: n.values.length ? 'or…' : money ? '12.50' : 'Type and press Enter', 'aria-label': 'Add a value' })
    const add = () => { const t = i.value.trim(); if (!t) return; const v = money ? Math.abs(toCents(t) ?? NaN) : t; if (money && !v) return toast('Write the amount like 12.50.'); if (!n.values.includes(v)) n.values.push(v); i.value = ''; i.placeholder = 'or…'; draw(); changed() }
    i.onkeydown = e => { if (e.key === 'Enter') { e.preventDefault(); add(); i.focus() } else if (e.key === 'Backspace' && !i.value && n.values.length) { n.values.pop(); draw(); i.focus(); changed() } }
    i.onblur = add
    const draw = () => box.replaceChildren(...n.values.map((v, k) => h('span', { class: 'chip' }, money ? fromCents(v) : v, h('button', { 'aria-label': `Remove ${money ? fromCents(v) : v}`, onclick: () => { n.values.splice(k, 1); draw(); changed() } }, '✕'))), i)
    draw(); return box
  }
  function choices(n, options) {
    if (!options.length) return h('span', { class: 'sub' }, 'Nothing to choose from yet')
    if (options.length <= 12) return h('span', { class: 'chips' }, options.map(([v, name]) => { const b = h('button', { class: 'cat', 'aria-pressed': String(n.values.includes(v)), onclick: () => { n.values.includes(v) ? n.values.splice(n.values.indexOf(v), 1) : n.values.push(v); b.setAttribute('aria-pressed', String(n.values.includes(v))); changed() } }, name); return b }))
    const left = options.filter(([v]) => !n.values.includes(v)), s = pick(left.map(([id, name]) => ({ id, name })), '', n.values.length ? 'or…' : 'Choose…')
    s.setAttribute('aria-label', 'Add a value'); s.onchange = () => { n.values.push(left.find(([v]) => String(v) === s.value)[0]); redraw() }
    return h('span', { class: 'chips' }, n.values.map((v, k) => h('span', { class: 'chip' }, options.find(o => o[0] === v)?.[1] ?? 'removed', h('button', { 'aria-label': 'Remove', onclick: () => { n.values.splice(k, 1); redraw() } }, '✕'))), s)
  }
  draw()
  return tree
}
