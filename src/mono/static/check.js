// Review: is the category right? New ones in a list, older ones in groups that share an answer, and whatever really needs a look.
import { papersPart, reminderPart } from './upkeep.js'
import { amt, api, categoryBox, h, kindTag, pick, plain, post, table, trustOf, whyLine } from './lib.js'
import { receiptTab } from './receipts.js'
import { photosTab } from './albums.js'
import { lonePart } from './lone.js'
import { clearDesk, deskView, itemAlone } from './review.js'

const checklist = (heads, rows) => table(heads, rows, 'tocheck')
const state = { tab: 'new', checked: false, source_id: null, source: '', word: '', bare: false, open: new Set(), shown: {} }
const UNKNOWN = 'Uncategorised'
let marks = [], at = -1

/** Keys on the list: j and k move, c says it's right, e opens the category. */
export function checkKey(e) {
  if (!marks.length) return false
  if (e.key === 'j' || e.key === 'k' || e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); mark(at + (e.key === 'j' || e.key === 'ArrowDown' ? 1 : -1)) }
  else if (e.key === 'c' || e.key === 'Enter') { if (e.key === 'Enter' && e.target.tagName === 'BUTTON') return false; marks[at]?.querySelector('.right:not([disabled])')?.click() }
  else if (e.key === 'e') { const b = marks[at]?.querySelector('.combo > button'); if (b) { e.preventDefault(); b.click() } }
  else return false
  return true
}
function mark(n, quiet) {
  at = Math.max(0, Math.min(marks.length - 1, n))
  marks.forEach((r, k) => r.classList.toggle('on', k === at))
  if (!quiet) marks[at]?.scrollIntoView({ block: 'nearest' })
}

const count = (n, one, many) => `${n.toLocaleString()} ${n === 1 ? one : many || one + 's'}`
/** Whether the amount is proven. Never mixed up with the category. */
const proof = i => i.approx ? h('div', { class: 'sub' }, 'rough amount') : i.proof ? h('div', { class: 'goodtext small', title: i.proof }, '✓ amount proven') : i.status === 'confirmed' ? h('div', { class: 'goodtext small' }, '✓ amount confirmed by you')
  : h('div', { class: 'sub small', title: 'A bank statement that covers this day will prove it' }, 'not on a statement yet')

function rowOf(app, i) {
  if (i.pair) return pairRow(app, i.pair, `${i.account} → ${i.to}`, i.rule, i.to_type === 'loan')
  const none = i.category === UNKNOWN, say = category => app.act(() => post('/check', { ids: [i.id], category }), category ? `${i.merchant}: ${category}` : `${i.merchant}: ${i.category} is right`)
  return h('tr', {}, h('td', {}, i.done ? h('button', { class: 'right yes', title: 'Click to check it again', onclick: () => app.act(() => post(`/items/${i.id}/recheck`), 'To be checked again') }, '✓') : h('button', { class: 'right', disabled: none, title: none ? 'Choose a category first' : `Yes, it’s ${i.category}`, 'aria-label': `${i.category} is right for ${i.merchant}`, onclick: () => say(null) }, '✓')),
    h('td', { class: 'nowrap' }, i.date), h('td', {}, h('button', { class: 'link', onclick: () => app.go('review', { kind: 'item', id: i.id }) }, i.merchant), h('div', { class: 'sub small' }, i.account || h('span', { class: 'warn' }, 'no account'), i.held_for && h('span', { class: 'warn' }, ', maybe a duplicate'))),
    h('td', {}, none ? h('div', { class: 'choose' }, categoryBox(app, 'Choose…', true, say)) : categoryBox(app, i.category, i.done, say), !none && h('div', { class: 'small' }, i.done ? whyLine(app, i.why) : why(app, i.why))),
    h('td', { class: 'r' }, amt(i.amount, i.currency, trustOf(i)), proof(i)))
}
const why = (app, w) => w.transfer ? h('button', { class: 'link why', onclick: () => app.go('rules', { tab: 'transfers' }) }, w.says) : whyLine(app, w)

/** What the money that left counts as. Choosing one settles these. A payment to a loan can be a debt payment. */
function pairKind(app, ids, category, toLoan, label) {
  const s = pick(app.status.categories.filter(c => c.kind === 'transfer' || (toLoan && c.kind === 'debt')).map(c => c.name), category); s.setAttribute('aria-label', label)
  s.onchange = () => app.act(() => post('/transfers', { ids, yes: true, category: s.value }), `${count(ids.length, 'payment')}: ${s.value}`)
  return s
}

function pairRow(app, p, way, rule, toLoan) {
  const reply = yes => app.act(() => post('/transfers', { ids: [p.id], yes }), yes ? 'It’s a transfer' : 'Not a transfer')
  return h('tr', {}, h('td', {}, h('button', { class: 'right', title: 'Yes, a transfer between my accounts', 'aria-label': `Yes, ${way} is a transfer`, onclick: () => reply(true) }, '✓')), h('td', { class: 'nowrap' }, p.a.date),
    h('td', {}, h('b', { class: 'ink' }, way), h('div', { class: 'sub small' }, h('button', { class: 'link', onclick: () => app.go('review', { kind: 'item', id: p.a.id }) }, p.a.merchant), ' and ', h('button', { class: 'link', onclick: () => app.go('review', { kind: 'item', id: p.b.id }) }, p.b.merchant), p.b.date !== p.a.date && `, arrived ${p.b.date}`)),
    h('td', {}, pairKind(app, [p.id], p.a.category, toLoan, `What ${way} on ${p.a.date} counts as`), ' ', kindTag(p.a.kind), rule && h('div', { class: 'small' }, why(app, { transfer: true, says: `Transfer rule “${rule}”` })), h('button', { class: 'link small', onclick: () => reply(false) }, 'Not a transfer')),
    h('td', { class: 'r' }, amt(p.b.amount, p.b.currency, trustOf(p.a)), proof(p.a)))
}

function newTab(app, d) {
  const ready = d.new.filter(i => !i.pair && !i.done && i.category !== UNKNOWN), pairs = d.new.filter(i => i.pair), bare = d.new.filter(i => !i.pair && !i.done && i.category === UNKNOWN), n = ready.length + pairs.length
  const all = async () => { if (ready.length) await post('/check', { ids: ready.map(i => i.id) }); if (pairs.length) await post('/transfers', { ids: pairs.map(i => i.pair.id), yes: true }) }
  const limit = state.shown.new || 200
  marks = []
  const rows = d.new.slice(0, limit).map(i => { const r = rowOf(app, i); marks.push(r); return r })
  return [!state.source_id && app.status.sources > 0 && papersPart(app), h('div', { class: 'head' }, state.source_id ? h('span', {}, `From ${state.source}. `, h('button', { class: 'link', onclick: () => { state.source_id = null; app.redraw() } }, 'Show all')) : h('span', { class: 'sub' }, `Since ${d.since}, newest first.`),
      h('label', {}, h('input', { type: 'checkbox', checked: state.checked, onchange: e => { state.checked = e.target.checked; app.redraw() } }), ' Also show checked ones'), h('span', { class: 'grow' }),
      n > 1 && h('button', { title: 'Those without a category stay', onclick: () => app.act(all, `${n} checked`) }, bare.length ? `The ${n} with a category are right` : `All ${n} are right`)),
    d.new.length ? [checklist(['', 'Date', 'Who', 'Category', '>Amount'], rows), d.new.length > limit && h('button', { onclick: () => { state.shown.new = limit + 300; app.redraw() } }, `Show more (${d.new.length - limit} left)`),
      h('p', { class: 'sub keys' }, h('kbd', {}, 'j'), h('kbd', {}, 'k'), ' move ', h('kbd', {}, 'c'), ' it’s right ', h('kbd', {}, 'e'), ' change the category')]
      : h('div', { class: 'empty' }, h('h1', {}, app.status.sources ? 'Nothing new to check' : 'Start with any file'), h('p', {}, app.status.sources ? d.older.length ? 'Every recent transaction has a category you or a rule settled. The older ones are in the next tab.' : 'Every transaction has a category you or a rule settled.'
        : 'Bank exports (CSV, OFX), statements and receipts as PDF or photo, GPX tracks and OBD2 logs all work. The app reads them, matches what belongs together and asks you to check.'), h('button', { class: 'primary', onclick: app.addFiles }, 'Add files'))]
}

const unfold = (app, key) => h('button', { class: 'link small', 'aria-expanded': String(state.open.has(key)), onclick: () => { state.open.has(key) ? state.open.delete(key) : state.open.add(key); app.redraw() } }, state.open.has(key) ? 'Hide' : 'Show each')
const span = g => g.first === g.last ? g.first : `${g.first} to ${g.last}`

function olderTab(app, d) {
  const w = state.word.toLowerCase(), fits = d.older.filter(g => (!state.bare || g.category === UNKNOWN) && (!w || [g.name, g.example, g.category, ...g.accounts].some(t => t.toLowerCase().includes(w)))), limit = state.shown.older || 60
  const find = h('input', { type: 'search', placeholder: 'Name, category or account', 'aria-label': 'Find a group', value: state.word }); find.onchange = () => { state.word = find.value.trim(); app.redraw() }
  marks = []
  const rows = fits.slice(0, limit).flatMap(g => {
    const key = `${g.name}|${g.incoming}|${g.category}`, none = g.category === UNKNOWN, ids = g.items.map(i => i.id), open = state.open.has(key), n = ids.length
    const say = category => app.act(() => post('/check', { ids, category }), `${n === 1 ? g.example : `${n} × ${g.name}`}: ${category || g.category}`)
    const draft = async () => { try { const r = await post('/rules/draft', { ids }); app.go('rule', { draft: none ? r : { ...r, category: g.category } }) } catch (e) { app.fail(e) } }
    const row = h('tr', { class: 'grouped' }, h('td', {}, h('button', { class: 'right', disabled: none, title: none ? 'Choose a category first' : `Yes, all ${n} are ${g.category}`, 'aria-label': `${g.category} is right for all ${n} from ${g.name}`, onclick: () => say(null) }, '✓')),
      h('td', {}, h('b', { class: 'ink' }, g.name), ` × ${n}`, h('div', { class: 'sub small' }, [span(g), ...g.accounts].join(', ')), g.general && n > 1 && h('div', { class: 'warn small' }, 'A general name, so these may not belong together'),
        h('div', { class: 'pair' }, unfold(app, key), n > 1 && h('button', { class: 'link small', title: 'So new ones like these are settled the same way', onclick: draft }, 'Make a rule'))),
      h('td', {}, none ? h('div', { class: 'choose' }, categoryBox(app, 'Choose…', true, say)) : categoryBox(app, g.category, false, say), ' ', !none && kindTag(g.kind), !none && h('div', { class: 'small' }, why(app, g.why))),
      h('td', { class: 'r' }, amt(g.total, g.currency, g.unproven ? 'pencil' : 'ink'), h('div', { class: 'sub small' }, n === 1 ? '' : g.low === g.high ? `${plain(g.low, g.currency)} each` : `${plain(g.low, g.currency)} to ${plain(g.high, g.currency)}`), g.unproven ? h('div', { class: 'sub small' }, `${g.unproven} not on a statement yet`) : h('div', { class: 'goodtext small' }, n === 1 ? '✓ amount proven' : '✓ amounts proven')))
    marks.push(row)
    const more = state.shown[key] || 50
    return [row, open && h('tr', { class: 'inside' }, h('td', { colspan: 4 }, checklist(['', 'Date', 'As written', 'Category', '>Amount'], g.items.slice(0, more).map(i => rowOf(app, i))), n > more && h('button', { onclick: () => { state.shown[key] = more + 200; app.redraw() } }, `Show more (${n - more} left)`)))]
  })
  const easy = fits.filter(g => g.category !== UNKNOWN)
  return [h('p', { class: 'sub' }, `${count(d.older.reduce((s, g) => s + g.count, 0), 'transaction')} from before ${d.since}, in ${count(d.older.length, 'group')} with the same name, direction and category. One answer settles a whole group.`),
    h('div', { class: 'head' }, find, h('label', {}, h('input', { type: 'checkbox', checked: state.bare, onchange: e => { state.bare = e.target.checked; app.redraw() } }), ` Only without a category (${d.older.filter(g => g.category === UNKNOWN).length})`), (state.word || state.bare) && h('span', { class: 'sub' }, `${count(fits.length, 'group')}, ${easy.length} with a category`)),
    rows.length ? checklist(['', 'Name', 'Category', '>Total'], rows.filter(Boolean)) : h('p', {}, d.older.length ? 'No group fits.' : 'All older transactions are checked.'), fits.length > limit && h('button', { onclick: () => { state.shown.older = limit + 100; app.redraw() } }, `Show more (${fits.length - limit} left)`)]
}

function transferTab(app, d) {
  marks = []
  return [h('p', { class: 'sub' }, 'The same amount left one of your accounts and arrived in another. Money moved between your own accounts is neither spending nor income; a loan payment counts as a debt payment. Choose another category to change what they count as. ', h('button', { class: 'link', onclick: () => app.go('rules', { tab: 'transfers' }) }, 'See or change the rules that find them')),
    d.transfers.length ? checklist(['', 'From and to', 'Counts as', '>Total'], d.transfers.flatMap(w => {
      const key = `${w.from}|${w.to}|${w.rule}|${w.category}`, ids = w.pairs.map(p => p.id), n = ids.length, reply = yes => app.act(() => post('/transfers', { ids, yes }), yes ? `${count(n, 'transfer')} settled` : `${count(n, 'pair')} kept apart`)
      const row = h('tr', { class: 'grouped' }, h('td', {}, h('button', { class: 'right', title: `Yes, all ${n} are transfers`, 'aria-label': `All ${n} from ${w.from} to ${w.to} are transfers`, onclick: () => reply(true) }, '✓')),
        h('td', {}, h('b', { class: 'ink' }, `${w.from} → ${w.to}`), ` × ${n}`, h('div', { class: 'sub small' }, span(w)), w.from_level !== w.to_level && h('div', { class: 'small' }, `${w.from_level} → ${w.to_level}`), unfold(app, key)),
        h('td', {}, pairKind(app, ids, w.category, w.to_type === 'loan', `What ${w.from} to ${w.to} counts as`), ' ', kindTag(w.kind), h('div', { class: 'small' }, why(app, { transfer: true, says: `“${w.rule}”` }))), h('td', { class: 'r' }, amt(w.total, w.currency, 'ink')))
      marks.push(row)
      return [row, state.open.has(key) && h('tr', { class: 'inside' }, h('td', { colspan: 4 }, checklist(['', 'Date', 'Between', 'Category', '>Amount'], w.pairs.map(p => pairRow(app, p, `${w.from} → ${w.to}`, null, w.to_type === 'loan')))))].filter(Boolean)
    })) : h('p', {}, 'No older transfers wait for an answer.'), !state.source_id && lonePart(app)].filter(Boolean)
}

export async function checkView(app, arg) {
  const wanted = arg?.tab
  if (arg?.tab) { Object.assign(state, { tab: arg.tab, word: arg.word ?? '', bare: false, source_id: null }); delete arg.tab }
  if (arg?.source_id) { Object.assign(state, { tab: wanted || 'new', source_id: arg.source_id, source: arg.source, checked: false }); arg.source_id = null }
  marks = []
  if (arg?.kind === 'item' && state.tab !== 'look') return itemAlone(app, arg.id)
  if (arg?.kind && arg.kind !== 'item') state.tab = 'look'
  const d = await api('/check?' + new URLSearchParams({ ...(state.source_id && { source_id: state.source_id }), checked: state.checked })), a = d.amounts, c = d.categories, look = app.status.look
  const older = d.older.length, pairs = d.transfers.reduce((s, w) => s + w.count, 0)
  if (state.source_id && !['new', 'transfers', 'receipts'].includes(state.tab)) state.tab = 'new'
  const bar = (parts, total) => h('div', { class: 'progress', role: 'img', 'aria-label': parts.map(([n, , t]) => `${n} ${t}`).join(', ') }, parts.filter(([n]) => n).map(([n, k, t]) => h('i', { class: k, style: `flex-grow:${n / Math.max(total, 1)}`, title: `${n} ${t}` })))
  if (!arg?.kind) app.here({ tab: state.tab, ...(state.source_id && { source_id: state.source_id, source: state.source }), ...(state.word && { word: state.word }) })
  const go = tab => app.go('review', { tab, ...(state.source_id && { source_id: state.source_id, source: state.source }) })
  const head = [h('div', { class: 'head' }, h('h1', {}, 'Review'), h('div', { class: 'seg', role: 'group', 'aria-label': 'What to review' }, [['new', 'New', d.new.filter(i => !i.done).length], ['older', 'Older', older], ['transfers', 'Transfers', pairs], ['receipts', 'Receipts', app.status.receipts], ...(app.status.albums || state.tab === 'photos' ? [['photos', 'Photos', app.status.album_photos]] : []), ['look', 'Needs a look', look]].map(([k, t, n]) => h('button', { 'aria-pressed': String(state.tab === k), onclick: () => go(k) }, `${t} ${n}`)))),
    a.total > 0 && h('div', { class: 'twobars' },
      h('div', {}, h('p', {}, h('b', { class: 'ink' }, 'Amounts: '), `${(a.statement + a.you).toLocaleString()} of ${a.total.toLocaleString()} proven`, a.left ? h('span', {}, '. ', h('button', { class: 'link', onclick: () => go('look') }, `${a.left} not on a bank statement yet`)) : '. Nothing to do.'),
        bar([[a.statement, 'ok', 'proven by statements'], [a.you, 'mine', 'confirmed by you'], [a.left, 'left', 'not proven yet']], a.total), h('p', { class: 'sub small' }, 'Statements settle these, not you. ', h('button', { class: 'link', onclick: () => app.go('documents', { criteria: true }) }, 'How a statement counts as read correctly'))),
      h('div', {}, h('p', {}, h('b', { class: 'ink' }, 'Categories: '), `${(c.you + c.rule).toLocaleString()} of ${c.total.toLocaleString()} settled`, c.left ? `. ${(c.left - c.none).toLocaleString()} suggested, ${c.none.toLocaleString()} without one` : '. All done.'),
        bar([[c.you, 'mine', 'checked by you'], [c.rule, 'ok', 'settled by your rules'], [c.left - c.none, 'maybe', 'suggested'], [c.none, 'left', 'without a category']], c.total), h('p', { class: 'sub small' }, 'These are yours to judge. ', h('button', { class: 'link', onclick: () => app.go('rules', { tab: 'category' }) }, 'The rules behind the suggestions'))))]
  for (const p of app.status.proposed) head.push(h('p', { class: 'needs' }, h('b', { class: 'ink' }, `A rule is proposed: ${p.name}. `), `${p.says}. `, h('button', { class: 'link', onclick: () => app.go('rules', { tab: 'regular' }) }, 'Look it over')))
  head.splice(1, 0, reminderPart(app))
  if (state.tab === 'look') return [...head, ...await deskView(app, arg?.kind ? arg : null)]
  clearDesk()
  if (state.tab === 'receipts') return [...head, ...await receiptTab(app)]
  if (state.tab === 'photos') return [...head, ...await photosTab(app)]
  const body = { new: newTab, older: olderTab, transfers: transferTab }[state.tab](app, d)
  if (marks.length) setTimeout(() => mark(Math.max(at, 0), true), 0)
  return [...head, ...body.flat()]
}
