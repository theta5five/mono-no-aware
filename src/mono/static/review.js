// What needs a look: something doesn't add up, may be double, or isn't proven yet. And one item with everything about it.
// The list of categories to check is in check.js.
import { expectAgain } from './ahead.js'
import { projectPick } from './things.js'
import { regularPart } from './regular.js'
import { activityPick } from './time.js'
import { amt, api, ask, categorySelect, distance, field, fromCents, h, kindTag, pick, plain, post, toast, toCents, trustOf, when, whyLine } from './lib.js'
import { wherePart } from './place.js'
import { selectionBar } from './select.js'
import { movedButtons } from './accounts.js'
import { closingButtons } from './views.js'
import { noteLine } from './upkeep.js'

let current = null, order = [], chosen = new Set()
const finding = { word: '', category: '', account: '', source: '', start: '', end: '', way: '', low: '', high: '', unchosen: false, open: false }
const looking = () => ['word', 'category', 'account', 'source', 'start', 'end', 'way', 'low', 'high'].some(k => finding[k] !== '') || finding.unchosen

/** Search everything by name, category, account, document, dates, direction and size. */
async function findBar(app) {
  const set = patch => { Object.assign(finding, patch); chosen.clear(); app.redraw() }
  const word = h('input', { type: 'search', placeholder: 'Find items by name', 'aria-label': 'Find items by name', value: finding.word, onchange: e => set({ word: e.target.value.trim() }) })
  const more = h('button', { 'aria-expanded': String(finding.open), onclick: () => { finding.open = !finding.open; app.redraw() } }, finding.open ? 'Fewer filters' : 'More filters')
  const out = [h('div', { class: 'find' }, word, more, looking() && h('button', { class: 'link', onclick: () => set({ word: '', category: '', account: '', source: '', start: '', end: '', way: '', low: '', high: '', unchosen: false }) }, 'Clear'))]
  if (finding.open) {
    const sources = await api('/sources')
    const cat = categorySelect(app, finding.category, 'Any category'), acct = pick([{ id: 0, name: 'No account' }, ...app.status.accounts], finding.account, 'Any account')
    const doc = pick(sources.filter(x => x.records).map(x => ({ id: x.id, name: x.name })), finding.source, 'Any document'), way = pick([{ id: 'out', name: 'Money out' }, { id: 'in', name: 'Money in' }], finding.way, 'In or out')
    cat.onchange = () => set({ category: cat.value }); acct.onchange = () => set({ account: acct.value }); doc.onchange = () => set({ source: doc.value }); way.onchange = () => set({ way: way.value })
    ;[[cat, 'Category'], [acct, 'Account'], [doc, 'Document'], [way, 'Money in or out']].forEach(([el, t]) => el.setAttribute('aria-label', t))
    const money = k => h('input', { inputmode: 'decimal', placeholder: k === 'low' ? 'from' : 'to', 'aria-label': k === 'low' ? 'Amount from' : 'Amount to', class: 'short', value: finding[k] ? fromCents(+finding[k]) : '',
      onchange: e => { const c = e.target.value.trim() ? toCents(e.target.value) : ''; if (c === null) return toast('Write an amount like 25.00.'); set({ [k]: c === '' ? '' : String(Math.abs(c)) }) } })
    out.push(h('div', { class: 'find more' }, cat, acct, doc, way,
      h('label', {}, 'From ', h('input', { type: 'date', value: finding.start, onchange: e => set({ start: e.target.value }) })), h('label', {}, 'to ', h('input', { type: 'date', value: finding.end, onchange: e => set({ end: e.target.value }) })),
      h('span', {}, 'Amount ', money('low'), ' ', money('high')),
      h('label', {}, h('input', { type: 'checkbox', checked: finding.unchosen, onchange: e => set({ unchosen: e.target.checked }) }), ' Only categories you didn’t choose')))
  }
  return out
}

async function found() {
  const f = finding, q = new URLSearchParams({ level: 'item', start: f.start || '2000-01-01', ...(f.end && { end: f.end }), ...(f.word && { find: f.word }), ...(f.category && { category: f.category }),
    ...(f.account !== '' && { account_id: f.account }), ...(f.source && { source_id: f.source }), ...(f.way && { way: f.way }), ...(f.low && { low: f.low }), ...(f.high && { high: f.high }), ...(f.unchosen && { chosen: 'no' }) })
  return (await api('/ledger?' + q)).rows
}
export const openItem = () => current?.kind === 'item' ? current : null

export function docCard(e, footer) {
  if (e.role === 'typed') return h('article', { class: 'doc' }, h('header', {}, h('b', {}, 'Typed by you')), h('pre', {}, e.excerpt?.[0]?.text.replace('You typed: ', '') || ''), footer && h('footer', {}, footer))
  const id = e.source_id ?? e.id, url = `/api/sources/${id}/file`, mime = e.mime || ''
  const page = e.locator?.page ? `#page=${e.locator.page}` : ''
  const body = mime.startsWith('image/') ? h('a', { href: url, target: '_blank' }, h('img', { src: url, alt: `Photo: ${e.source_name || e.name}`, loading: 'lazy' }))
    : mime === 'application/pdf' ? h('iframe', { src: url + page, title: e.source_name || e.name, loading: 'lazy' }) : null
  const lines = e.excerpt?.length ? h('pre', {}, e.excerpt.map(l => l.hit ? h('span', { class: 'hit' }, `${l.n}  ${l.text}`) : `${l.n}  ${l.text}\n`)) : null
  return h('article', { class: 'doc' }, h('header', {}, h('b', {}, e.source_name || e.name), h('a', { href: url + page, target: '_blank' }, 'Open original')), body, lines, footer && h('footer', {}, footer))
}

export function clearDesk() { current = null; order = [] }

/** One item on its own, opened from a list. */
export async function itemAlone(app, id) {
  order = []; current = { kind: 'item', id }
  const q = await api('/review'), content = await itemDesk(app, q, 'item', id)
  app.noteAbout()
  return [h('p', {}, h('button', { onclick: () => app.go('review') }, '← Back to the list')), h('div', { class: 'open alone' }, content)]
}

export async function deskView(app, wanted) {
  const [q, searched, bar] = await Promise.all([api('/review'), looking() ? found() : null, findBar(app)])
  const list = h('div', { class: 'queue' }), desk = h('div', { class: 'open' })
  order = []
  chosen = new Set([...chosen].filter(id => (searched || q.items).some(i => i.id === id)))
  const entry = (kind, id, title, figure, small, box) => {
    const go = () => show(kind, id)
    const el = h('div', { class: 'q', onclick: go }, box || h('span'), h('button', { class: 'what', title }, title), figure || h('span'), small && h('small', {}, small))
    order.push({ kind, id, el, go })
    return el
  }
  const group = (title, rows, make) => rows.length ? [h('h2', {}, `${title} (${rows.length})`), rows.map(make)] : []
  const bulk = h('div'), drawBulk = () => bulk.replaceChildren(chosen.size ? selectionBar(app, [...chosen], () => chosen.clear()) : '')
  const tick = i => h('input', { type: 'checkbox', 'aria-label': `Select ${i.merchant}`, checked: chosen.has(i.id), onclick: e => e.stopPropagation(), onchange: e => { e.target.checked ? chosen.add(i.id) : chosen.delete(i.id); drawBulk() } })
  list.append(...bar, bulk)
  if (searched) {
    const all = h('label', { class: 'sub' }, h('input', { type: 'checkbox', checked: searched.length > 0 && searched.every(i => chosen.has(i.id)), onchange: e => { searched.forEach(i => e.target.checked ? chosen.add(i.id) : chosen.delete(i.id)); app.redraw() } }), ` Tick all ${searched.length}`)
    list.append(h('h2', {}, `Found (${searched.length})`), searched.length ? all : h('p', { class: 'sub' }, 'Nothing fits. Loosen a filter.'),
      ...searched.slice(0, 500).map(i => entry('item', i.id, i.merchant, amt(i.amount, i.currency, trustOf(i)), [i.date, i.category + (i.sorted ? '' : ' (suggested)'), i.account].filter(Boolean).join(', '), tick(i))),
      searched.length > 500 ? h('p', { class: 'sub' }, `Showing 500 of ${searched.length}. Tick all still takes every one.`) : '')
  } else list.append(...[
    group('Closed accounts?', q.findings.filter(f => ['closing', 'moved'].includes(f.kind)), f => entry('finding', f.key, f.title, null, 'Account')),
    group("Doesn't add up", q.findings.filter(f => !['closing', 'moved'].includes(f.kind)), f => entry('finding', f.key, f.title, null, { balance: 'Balance', odometer: 'Odometer', place: 'Places', time: 'Dates', expected: 'Expected, not seen', closed: 'Closed account' }[f.kind])),
    group('Same or separate?', q.questions.filter(x => x.kind !== 'transfer' || (wanted?.kind === 'question' && wanted.id === x.id)), x => entry('question', x.id, x.kind === 'transfer' ? `Transfer? ${x.a.merchant}` : `Duplicate? ${x.b.merchant}`, amt(x.b.amount, x.b.currency), x.reason)),
    group('New documents for confirmed items', q.new_evidence, i => entry('item', i.id, i.merchant, amt(i.amount, i.currency, 'ink'), i.date)),
    group('Waiting for a bank statement. Nothing to do', q.items, i => entry('item', i.id, i.merchant, amt(i.amount, i.currency, trustOf(i)),
      [i.date, i.category, i.documents > 1 && `${i.documents} documents`, i.documents === 0 && 'typed by you', i.approx && 'rough', i.confidence < .7 && 'hard to read'].filter(Boolean).join(', '),
      tick(i))),
    group('Trips', q.trips, t => entry('trip', t.id, t.asset || t.source_name, null, `${when(t.started_at)}, ${distance(t.distance_m)}`)),
    group('Odometer', q.readings, r => entry('reading', r.id, r.asset || r.source_name || 'Reading', null, when(r.at))),
  ].flat(Infinity))
  if (q.snoozed) list.append(h('p', { class: 'sub' }, `${q.snoozed} put off until later`))
  drawBulk()
  if (!order.length && !looking()) {
    current = null
    return [h('div', { class: 'findtop' }, ...bar), h('div', { class: 'empty' }, h('h1', {}, 'Nothing needs a look'), h('p', {}, 'Everything adds up. If a document doesn’t fit the others, or something may be counted twice, it shows here.'))]
  }

  async function show(kind, id) {
    current = { kind, id }
    order.forEach(o => o.kind === kind && o.id === id ? o.el.setAttribute('aria-current', 'true') : o.el.removeAttribute('aria-current'))
    order.find(o => o.kind === kind && o.id === id)?.el.scrollIntoView({ block: 'nearest' })
    const here = current
    try {
      const content = await ({ item: itemDesk, question: questionDesk, finding: findingDesk, trip: simpleDesk, reading: simpleDesk }[kind])(app, q, kind, id)
      if (here !== current) return                // moved on while loading
      desk.replaceChildren(...content); desk.scrollTop = 0
      app.noteAbout()
    } catch (e) { app.fail(e) }
  }
  const start = order.find(o => wanted && o.kind === wanted.kind && o.id === wanted.id)
  if (start || (!wanted && order.length)) await (start || order[0]).go()
  else if (wanted) await show(wanted.kind, wanted.id)
  else desk.replaceChildren(h('div', { class: 'empty' }, h('p', {}, 'Nothing fits these filters.')))
  return [h('div', { class: 'desk under' }, list, desk)]
}

/** What to show after a decision: the next entry down, so the queue keeps moving. */
export function nextUp() {
  const at = order.findIndex(o => o.kind === current?.kind && o.id === current?.id)
  const n = order[at + 1] || order[at - 1]
  return n && { kind: n.kind, id: n.id }
}
export function move(step) {
  const at = order.findIndex(o => o.kind === current?.kind && o.id === current?.id)
  order[at + step]?.go()
}

/** Whether this one has a receipt, or needs one. */
function receiptLine(app, r, i) {
  const say = (about, key, wants, said) => h('button', { class: 'link', onclick: () => app.act(() => post('/receipts/choice', [{ about, key, wants }]), said, null, { kind: 'item', id: i.id }) }, said)
  const has = !['missing', 'none'].includes(r.state), about = [r.place, r.order && `order ${r.order}`, r.card && `card ending in ${r.card}`, r.job && `for “${r.job}”`].filter(Boolean).join(', ')
  return h('p', {}, h('b', { class: 'ink' }, 'Receipt: '), h('span', { class: r.state === 'full' ? 'goodtext' : r.state === 'missing' ? 'warn' : 'sub' }, `${r.state === 'full' ? '✓ ' : ''}${r.says}`), h('span', { class: 'sub' }, has ? about && `. ${about}` : ` (${r.why})`), '. ',
    !has && [r.state === 'missing' ? say('item', String(i.id), false, 'None needed here') : say('item', String(i.id), true, 'Expect one here'), ' ', say('shop', r.shop, r.state !== 'missing', r.state === 'missing' ? 'Never for this shop' : 'Always for this shop'), r.said && [' ', say('item', String(i.id), null, 'As usual again')]])
}

async function itemDesk(app, q, _, id) {
  const b = await api(`/items/${id}`), i = b.item
  current.name = i.merchant
  const ro = !['confirmed', 'unconfirmed'].includes(i.status)
  const inputs = {
    date: h('input', { type: 'date', value: i.date }), amount: h('input', { value: fromCents(i.amount), inputmode: 'decimal' }), merchant: h('input', { value: i.merchant }),
    category: categorySelect(app, i.category), account_id: pick(app.status.accounts, i.account_id, 'Not set'), asset_id: pick(app.status.assets, i.asset_id, 'Nothing in particular'),
  }
  const show = (f, v) => f === 'amount' ? plain(v, i.currency) : v
  const row = (label, f, note) => {
    const [l, box] = field(label, `f-${f}`, inputs[f])
    if (ro) inputs[f].disabled = true
    if (b.differs[f]) {
      const alts = b.differs[f].map(a => h('button', { type: 'button', onclick: () => { inputs[f].value = f === 'amount' ? fromCents(a.value) : a.value; mark() } }, `${show(f, a.value)} (${a.from.join(', ')})`))
      const mark = () => b.differs[f].forEach((a, n) => alts[n].setAttribute('aria-pressed', String((f === 'amount' ? toCents(inputs[f].value) : inputs[f].value) === a.value)))
      inputs[f].addEventListener('input', mark); mark()
      box.append(h('div', { class: 'alts' }, alts))
    }
    if (note) box.append(h('small', { class: 'sub' }, note))
    return [l, box]
  }
  const confirm = () => {
    const fields = {}, amount = toCents(inputs.amount.value)
    if (amount == null) return app.fail(new Error("The amount isn't a number like -12.50."))
    const now = { date: inputs.date.value, amount, merchant: inputs.merchant.value.trim(), category: inputs.category.value.trim(), account_id: +inputs.account_id.value || null, asset_id: +inputs.asset_id.value || null }
    for (const k in now) if (now[k] !== i[k] || (k === 'category' && now[k] !== 'Uncategorised')) fields[k] = now[k]
    app.act(() => post('/confirm', { ids: [id], fields }), `Confirmed ${now.merchant}`)
  }
  const typed = ['date', 'amount', 'merchant'].filter(f => i.basis[f] === 'user')
  const held = b.evidence.filter(e => e.link_status !== 'rejected'), docs = held.filter(e => e.role !== 'typed'), out = []
  out.push(h('div', { class: 'head' }, h('h1', {}, i.merchant), amt(i.amount, i.currency, trustOf(i)), kindTag(i.kind),
    ['rejected', 'merged'].includes(i.status) && h('span', { class: 'sub' }, i.status === 'rejected' ? 'Rejected' : 'Merged into another item')))
  const settled = ['user', 'rule'].includes(i.basis.category)
  if (b.regular) out.push(regularPart(app, b.regular, i))
  if (!ro) out.push(h('div', { class: 'twobars states' },
    h('p', {}, h('b', { class: 'ink' }, 'Amount and date: '), i.status === 'confirmed' ? h('span', { class: 'goodtext' }, '✓ confirmed by you') : i.accepted ? [h('span', { class: 'goodtext' }, '✓ proven'), h('span', { class: 'sub' }, `. ${i.accepted}.`)] : h('span', { class: 'sub' }, 'not on a bank statement yet, so nothing proves it')),
    h('p', {}, h('b', { class: 'ink' }, 'Category: '), settled ? h('span', { class: 'goodtext' }, i.basis.category === 'user' ? '✓ checked by you' : '✓ settled by your rule') : h('span', { class: 'warn' }, i.category === 'Uncategorised' ? 'none yet' : 'suggested, not checked'), ' ',
      !settled && i.category !== 'Uncategorised' && h('button', { onclick: () => app.act(() => post('/check', { ids: [id] }), `${i.merchant}: ${i.category} is right`) }, `${i.category} is right`))))
  if (b.questions.length) out.push(h('p', { class: 'warn' }, 'This may be a duplicate or a transfer. Answer that question first.'))
  out.push(h('div', { class: 'fields' },
    row('Date', 'date'), row('Amount', 'amount', 'Minus means money out'), row('Who', 'merchant'), row('Category', 'category', i.basis.category !== 'user' && (i.why.shop ? whyLine(app, i.why) : i.why.says)),
    row('Account', 'account_id'), row('For', 'asset_id')))
  if (typed.length) out.push(h('p', { class: 'sub' }, `No document shows this ${typed.join(', ')}. It rests on what you typed.`))
  if (!ro && b.receipt) out.push(receiptLine(app, b.receipt, i))
  out.push(h('section', {}, h('h2', {}, docs.length ? `Documents for this (${docs.length})` : 'No documents yet'),
    !docs.length && h('p', {}, 'When a bank export or receipt with the same amount and name arrives, it will be attached here.'),
    h('div', { class: 'docs' }, held.map(e => docCard(e, [h('div', {}, e.reason), held.length > 1 && !ro && h('button', { class: 'link', onclick: () => app.act(() => post(`/links/${e.link_id}/split`), 'Separated into its own item', null, { kind: 'item', id }) }, "This isn't about this purchase")])))))
  if (!ro && i.amount < 0) out.push(wherePart(app, id))
  if (!ro && !b.lines.length) out.push(h('p', {}, h('button', { class: 'link', onclick: () => divideForm(app, i, []) }, 'Divide it over several categories')))
  if (b.lines.length) {
    const read = b.lines.reduce((s, n) => s + n.amount, 0)
    out.push(h('section', {}, h('h2', {}, b.divided ? 'Divided by you' : 'Receipt lines', !ro && b.divided && [' ', h('button', { class: 'link', onclick: () => divideForm(app, i, b.lines) }, 'Change'), ' ', h('button', { class: 'link', onclick: () => app.act(() => post(`/items/${id}/parts`, { parts: [] }), 'Division taken away', null, { kind: 'item', id }) }, 'Take away')]), h('table', {}, b.lines.map(n => h('tr', {}, h('td', {}, (n.quantity ? `${n.quantity} × ` : '') + n.description), h('td', { class: 'r' }, amt(n.amount, i.currency, trustOf(n))))),
      read !== i.amount && h('tr', {}, h('td', { class: 'sub' }, 'Not itemised'), h('td', { class: 'r' }, amt(i.amount - read, i.currency))))))
  }
  if (!ro) {
    const months = pick([[1, 'Only its own month'], [2, '2 months'], [3, '3 months'], [6, '6 months'], [12, 'A year'], [24, '2 years'], [36, '3 years']].map(([id_, name]) => ({ id: id_, name })), i.covers, 'Not said'); months.setAttribute('aria-label', 'How long this is for')
    months.onchange = () => app.act(() => post(`/items/${id}/covers`, { months: +months.value || null }), 'Saved', null, { kind: 'item', id })
    out.push(h('p', {}, h('label', {}, 'This pays for ', months), i.amount > 0 ? h('span', { class: 'sub' }, ' Money back on a bill that comes less often? Give it that bill’s category and the same number of months, and the bill counts as lower.') : h('span', { class: 'sub' }, ' From 2 months on, each month carries a part of it in averages, plans and forecasts, and the next one is expected when this one runs out.')))
    out.push(b.expected ? h('p', {}, h('b', { class: 'ink' }, 'Comes again: '), `expected as ${b.expected.name}. `, h('button', { class: 'link', onclick: () => app.go('ahead') }, 'See it in Coming up'))
      : h('p', {}, h('button', { onclick: () => expectAgain(app, i) }, 'This comes again'), h('span', { class: 'sub' }, ' Say how often, even if this is the first one, such as a new yearly subscription.')))
  }
  if (!ro) out.push(activityPick(app, b))
  if (!ro && i.amount < 0) out.push(h('p', {}, h('button', { onclick: () => projectPick(app, id, b.divided ? [] : b.lines).catch(app.fail) }, 'Part of a project'), h('span', { class: 'sub' }, ' Such as brewing. Its category stays as it is.')))
  if (!ro) out.push(assessed(b.assessment))
  if (held.length) out.push(worked(id))
  if (b.observations.length) out.push(h('section', {}, h('h2', {}, 'Your notes'), h('ul', { class: 'notes' }, b.observations.map(o => h('li', {}, o.text, ' ', noteLine(app, o))))))
  if (b.trips.length || b.related.length) out.push(h('section', {}, h('h2', {}, 'From the same days'),
    b.trips.map(t => h('p', {}, `${t.asset || 'Trip'}, ${when(t.started_at)}, ${distance(t.distance_m)}`)), h('div', { class: 'docs' }, b.related.map(s => docCard(s, h('span', {}, when(s.occurred_at)))))))
  if (b.history.length) out.push(h('section', {}, h('h2', {}, 'Earlier with the same name'), h('table', {}, b.history.map(x => h('tr', { class: 'go', onclick: () => app.go('review', { kind: 'item', id: x.id }) }, h('td', {}, x.date), h('td', {}, x.category), h('td', { class: 'r' }, amt(x.amount, x.currency, trustOf(x))))))))
  const alike = q.items.filter(x => x.merchant === i.merchant)
  if (alike.length > 1) out.push(h('p', {}, h('button', { onclick: () => { alike.forEach(x => chosen.add(x.id)); app.go('review', { kind: 'item', id }) } }, `Select all ${alike.length} waiting from ${i.merchant}`)))
  const blocked = b.questions.some(x => x.kind === 'duplicate' && x.b_id === id)
  out.push(h('div', { class: 'acts' }, ro ? i.status === 'rejected' && h('button', { onclick: () => app.act(() => post(`/items/${id}/reopen`), 'Reopened', null, { kind: 'item', id }) }, 'Reopen') : [
    h('button', { class: 'primary', 'data-key': 'c', disabled: blocked, onclick: confirm }, i.status === 'confirmed' || i.accepted ? 'Save' : 'Confirm it happened'),
    i.status === 'unconfirmed' && h('button', { 'data-key': 's', onclick: () => app.act(() => post(`/items/${id}/snooze`, { days: 7 }), 'Put off for a week') }, 'Not now'),
    h('button', { 'data-key': 'x', onclick: () => app.act(() => post(`/items/${id}/reject`), `Rejected ${i.merchant}`) }, "Reject, this didn't happen"),
    h('span', { class: 'sub' }, h('kbd', {}, 'c'), ' confirm ', h('kbd', {}, 's'), ' not now ', h('kbd', {}, 'j'), h('kbd', {}, 'k'), ' move')]))
  return out
}

/** The user says what one amount was made of. */
function divideForm(app, i, lines) {
  const sign = i.amount < 0 ? -1 : 1, parts = (lines.length ? lines : [{}, {}]).map(n => ({ category: n.category || '', amount: n.amount ? fromCents(Math.abs(n.amount)) : '' })), box = h('div'), rest = h('p', { class: 'sub' })
  const left = () => Math.abs(i.amount) - parts.reduce((s, p) => s + Math.abs(toCents(p.amount) || 0), 0), say = () => { const n = left(); rest.textContent = n === 0 ? 'That’s all of it.' : n > 0 ? `${plain(n, i.currency)} stays under ${i.category}.` : `${plain(-n, i.currency)} too much.` }
  const draw = () => { box.replaceChildren(...parts.map((p, k) => { const c = categorySelect(app, p.category, 'Choose a category'), a = h('input', { inputmode: 'decimal', value: p.amount, placeholder: '0.00', 'aria-label': `Amount ${k + 1}` }); c.setAttribute('aria-label', `Category ${k + 1}`); c.onchange = () => { p.category = c.value }; a.oninput = () => { p.amount = a.value; say() }; return h('div', { class: 'pair splitrow' }, c, a, h('button', { type: 'button', 'aria-label': `Remove part ${k + 1}`, onclick: () => { parts.splice(k, 1); draw() } }, '✕')) }), h('button', { type: 'button', onclick: () => { const n = left(); parts.push({ category: '', amount: n > 0 ? fromCents(n) : '' }); draw() } }, 'Add a part')); say() }
  draw()
  ask(`Divide ${i.merchant}, ${plain(Math.abs(i.amount), i.currency)}`, [h('p', {}, 'The purchase itself stays one item, with its amount and documents.'), box, rest], 'Save', async () => {
    const body = parts.filter(p => p.category || p.amount).map(p => ({ category: p.category, amount: sign * Math.abs(toCents(p.amount) || 0) }))
    if (!body.length || body.some(p => !p.category || !p.amount)) throw new Error('Each part needs a category and an amount.')
    await post(`/items/${i.id}/parts`, { parts: body }); await app.go('review', { kind: 'item', id: i.id }); toast('Divided')
  })
}

async function questionDesk(app, q, _, id) {
  const x = q.questions.find(y => y.id === id), transfer = x.kind === 'transfer'
  const [a, b] = await Promise.all([api(`/items/${x.a_id}`), api(`/items/${x.b_id}`)])
  const reply = (yes, said) => app.act(() => post(`/questions/${id}`, { yes }), said)
  const side = s => h('div', {}, h('h2', {}, s.item.merchant), h('p', {}, s.item.date, ', ', amt(s.item.amount, s.item.currency, trustOf(s.item))), s.evidence.filter(e => e.link_status !== 'rejected').map(e => docCard(e)))
  return [h('div', { class: 'head' }, h('h1', {}, transfer ? 'Is this money moving between your own accounts?' : 'Are these the same purchase?')), h('p', {}, x.reason + '.'),
    h('p', { class: 'sub' }, transfer ? 'Until you answer, neither side counts as spending or income.' : 'Until you answer, only the first one counts in totals.'),
    h('div', { class: 'two' }, side(a), side(b)), h('div', { class: 'acts' },
      h('button', { class: 'primary', onclick: () => reply(true, transfer ? 'Marked as a transfer' : 'Joined into one purchase') }, transfer ? "Yes, it's a transfer" : 'Same purchase'),
      h('button', { onclick: () => reply(false, transfer ? 'Kept as separate items' : 'Kept as two purchases') }, transfer ? 'No' : 'Two separate purchases'))]
}

async function simpleDesk(app, q, kind, id) {
  const x = { trip: q.trips, reading: q.readings }[kind].find(y => y.id === id), cars = app.status.assets
  const asset = kind !== 'balance' && pick(cars, x.asset_id, 'Not set'), unit = x.distance_unit || 'mi'
  const source = x.source_id ? await api(`/sources/${x.source_id}`) : null
  const title = { balance: () => `${x.account} balance on ${x.as_of}`, trip: () => `Trip on ${when(x.started_at)}`, reading: () => `Odometer on ${when(x.at)}` }[kind]()
  const figure = { balance: () => amt(x.amount, x.currency), trip: () => distance(x.distance_m), reading: () => distance(x.value * 1000, unit) }[kind]()
  const settle = (accept, said) => app.act(() => post(`/settle/${kind}/${id}`, { accept, asset_id: asset ? +asset.value || null : null }), said)
  return [h('div', { class: 'head' }, h('h1', {}, title), h('span', { class: 'ink' }, figure)), asset && h('div', { class: 'fields' }, field('For', 'f-asset', asset)),
    source ? h('div', { class: 'docs' }, docCard(source)) : h('p', {}, 'You typed this. No document shows it.'),
    h('div', { class: 'acts' }, h('button', { class: 'primary', 'data-key': 'c', onclick: () => settle(true, 'Confirmed') }, 'Confirm'), h('button', { 'data-key': 'x', onclick: () => settle(false, 'Rejected') }, 'Reject'))].filter(Boolean)
}

const ROWS = [['amount', 'Amount'], ['date', 'Date'], ['merchant', 'Who'], ['category', 'Category'], ['account', 'Account'], ['receipt', 'Receipt'], ['asset', 'For']]
function assessed(a) {
  return h('section', {}, h('h2', {}, 'How good is this'), h('table', {}, h('tbody', {}, a.enough_for.map(p => h('tr', {}, h('td', {}, p.title), h('td', { class: p.enough ? 'ink' : 'sub' }, p.enough ? 'Good enough' : `Not yet: ${p.short.join(', ')}`))))),
    h('details', {}, h('summary', { class: 'sub' }, 'Field by field'), h('table', {}, h('thead', {}, h('tr', {}, h('th', {}, 'Field'), h('th', {}, 'How sure'), h('th', {}, 'How exact'))),
      h('tbody', {}, ROWS.map(([k, name]) => [name, a.fields[k]]).map(([name, f]) => h('tr', {}, h('td', {}, name), h('td', { class: f.state === 'known' ? '' : 'sub' }, f.says), h('td', {}, f.state === 'known' ? f.exact_says || '' : ''))))),
      h('p', { class: 'sub' }, `${a.independent_sources} separate source(s). Copies of the same receipt count once.${a.balance_proves ? ' The account balance before and after confirms the amount.' : ''}`)))
}
function worked(id) {
  const box = h('div'), el = h('details', { ontoggle: async () => {
    if (!el.open || box.childElementCount) return
    try {
      const g = await api(`/items/${id}/graph`), node = Object.fromEntries(g.nodes.map(n => [n.id, n])), next = from => g.edges.find(e => e.from === from)
      box.append(h('ol', {}, g.nodes.filter(n => n.type === 'assertion').map(n => {
        const ev = g.edges.find(e => e.to === n.id).from, an = g.edges.find(e => e.to === ev).from, ar = g.edges.find(e => e.to === an).from, last = next(n.id)
        return h('li', { class: last.status === 'rejected' ? 'sub' : '' }, `${node[ar].label}, read by “${node[an].label}”${node[an].version ? ` v${node[an].version}` : ''}, ${node[ev].label}: ${n.says.merchant}, ${n.says.date}, ${plain(n.says.amount)}. ${last.reason}${last.status === 'rejected' ? ' (no longer used)' : ''}.`)
      })))
    } catch (e) { box.append(e.message) }
  } }, h('summary', { class: 'sub' }, 'How this was worked out'), box)
  return h('section', {}, el)
}

async function findingDesk(app, q, _, key) {
  const f = q.findings.find(x => x.key === key)
  return [h('div', { class: 'head' }, h('h1', {}, f.title)), h('p', {}, f.detail),
    f.clues.length > 0 && h('section', {}, h('h2', {}, 'What could explain it'), h('ul', {}, f.clues.map(c => h('li', {}, c.item_id ? h('button', { class: 'link', onclick: () => app.go('review', { kind: 'item', id: c.item_id }) }, c.text) : c.text)))),
    !['closing', 'moved'].includes(f.kind) && h('p', { class: 'sub' }, 'This goes away by itself once the records agree.'),
    h('div', { class: 'acts' }, f.kind === 'closing' ? closingButtons(app, f) : f.kind === 'moved' ? movedButtons(app, f) : [f.kind === 'closed' && h('button', { class: 'primary', onclick: () => app.act(() => api(`/accounts/${f.account_id}/closed`, { method: 'DELETE' }), 'Open again') }, 'Open it again'), h('button', { onclick: () => app.act(() => post('/findings/dismiss', { key }), 'Set aside') }, 'Set aside')], ['balance', 'closed'].includes(f.kind) && h('button', { onclick: () => app.go('accounts') }, 'See the account'))].filter(Boolean)
}
