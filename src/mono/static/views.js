// Every screen except the review desk.
import { inflationLine } from './outlook.js'
import { carsPart } from './things.js'
import { holdingsTable, tradesTable } from './investments.js'
import { badge } from './rules.js'
import { again } from './reading.js'
import { selectionBar } from './select.js'
import { coverageOf } from './coverage.js'
import { partOf, readingPart, readingVerdict, verdictPart } from './pageview.js'
import { $, amt, api, ask, categoryBox, categorySelect, distance, field, fromCents, groupsOf, h, institutionInput, kindTag, KINDS, NEEDS, pick, plain, post, svg, toCents, today, toast, trustOf, when, whyLine } from './lib.js'

export const showItemsOf = source_id => Object.assign(state, { level: 'item', source_id, account_id: null, find: null, start: null, end: null, category: null, trust: 'all', sel: new Set() })
const LEVELS = [['month', 'Months'], ['category', 'Categories'], ['item', 'Purchases'], ['line', 'Receipt lines']]
const state = { level: 'month', trust: 'all', start: null, end: null, category: null, currency: null, sel: new Set(), source_id: null, account_id: null, find: null, lens: 'exact' }
const LENSES = [['exact', 'As it happened'], ['cash', 'When cash moved'], ['spread', 'Spread out']]
const LENS_SAYS = { cash: 'Card purchases are left out, and paying the card counts instead.', spread: 'Yearly and quarterly costs are shared over the months they are for. This is only a view: no item changes.' }
const groupTrust = r => r.rough ? 'guess' : r.unconfirmed_count ? 'pencil' : 'ink'
const table = (heads, rows) => h('div', { class: 'scroll' }, h('table', {}, h('thead', {}, h('tr', {}, heads.map(x => typeof x === 'string' ? h('th', { class: x.startsWith('>') && 'r' }, x.replace('>', '')) : h('th', {}, x)))), h('tbody', {}, rows)))
const seg = (options, value, set, label) => h('div', { class: 'seg', role: 'group', 'aria-label': label }, options.map(([k, t]) => h('button', { 'aria-pressed': String(k === value), onclick: () => set(k) }, t)))
const empty = (title, text, ...more) => h('div', { class: 'empty' }, h('h1', {}, title), h('p', {}, text), ...more)

export const stepLevel = n => { const at = LEVELS.findIndex(l => l[0] === state.level) + n; if (LEVELS[at]) { state.level = LEVELS[at][0]; state.category = null; return true } }

export async function ledgerView(app) {
  const set = patch => { Object.assign(state, patch); app.redraw() }
  const params = new URLSearchParams(Object.entries({ level: state.level, trust: state.trust, start: state.start, end: state.end, currency: state.currency, source_id: state.source_id, account_id: state.account_id, find: state.find, lens: ['month', 'category'].includes(state.level) ? state.lens || 'exact' : 'exact' }).filter(([, v]) => v != null && v !== ''))
  const [d, sources] = await Promise.all([api('/ledger?' + params), api('/sources')]), cur = d.currency, rows = state.category ? d.rows.filter(r => r.category === state.category) : d.rows, s = d.summary
  const open = r => app.go('review', { kind: 'item', id: r.item_id ?? r.id })
  const body = {
    month: () => table(['Month', '>Income', '>Spent', '>Saved', '>Left over', 'Amounts proven'], rows.map(r => h('tr', { class: 'go', onclick: () => set({ level: 'category', start: r.month + '-01', end: lastDay(r.month) }) },
      h('td', {}, h('button', { class: 'link' }, r.month)), h('td', { class: 'r' }, amt(r.in, cur, groupTrust(r))), h('td', { class: 'r' }, amt(r.out, cur, groupTrust(r))), h('td', { class: 'r' }, amt(r.saved, cur, groupTrust(r))), h('td', { class: 'r' }, amt(r.total, cur, groupTrust(r))), h('td', {}, meter(r))))),
    category: () => table(['Category', 'Group', 'Kind', '>Total', '>Lines', 'Amounts proven'], rows.map(r => h('tr', { class: 'go', onclick: () => set({ level: 'line', category: r.category }) },
      h('td', {}, h('button', { class: 'link' }, r.category), r.guessed_count > 0 && h('div', { class: 'sub', title: 'The amounts may be proven, but these categories are suggestions until you or a rule of yours choose them' }, `${r.guessed_count} of ${r.count} suggested`)), h('td', { class: 'sub' }, r.group === r.category ? '' : r.group), h('td', {}, kindTag(r.kind), r.need && h('span', { class: 'sub' }, ' ' + NEEDS[r.need])), h('td', { class: 'r' }, amt(r.total, cur, groupTrust(r))), h('td', { class: 'r' }, r.count), h('td', {}, meter(r))))),
    item: () => table([h('input', { type: 'checkbox', 'aria-label': 'Select all shown', checked: rows.length > 0 && rows.every(r => state.sel.has(r.id)), onchange: e => { rows.forEach(r => e.target.checked ? state.sel.add(r.id) : state.sel.delete(r.id)); app.redraw() } }), 'Date', 'Who', 'Category', 'Kind', 'Account', '>Documents', '>Amount'], rows.map(r => h('tr', { class: 'go', onclick: () => open(r) },
      h('td', { onclick: e => e.stopPropagation() }, h('input', { type: 'checkbox', class: 'tick', 'aria-label': `Select ${r.merchant}`, checked: state.sel.has(r.id), onchange: e => { e.target.checked ? state.sel.add(r.id) : state.sel.delete(r.id); drawBar() } })),
      h('td', {}, r.date, r.counts_for && h('div', { class: 'sub small', title: 'The month this pay was earned in' }, `for ${r.counts_for}`)), h('td', {}, h('button', { class: 'link' }, r.merchant)), h('td', { class: r.sorted ? '' : 'sub', title: r.sorted ? '' : 'Suggested, not checked by you' }, r.category, !r.sorted && h('div', {}, whyLine(app, r.why))), h('td', {}, kindTag(r.kind), r.covered && h('div', { class: 'sub small' }, 'in the loan payment')), h('td', {}, r.account || ''), h('td', { class: 'r' }, r.documents), h('td', { class: 'r' }, amt(r.amount, cur, trustOf(r)))))),
    line: () => table(['Date', 'What', 'Where', 'Category', '>Amount'], rows.map(r => h('tr', { class: 'go', onclick: () => open(r) },
      h('td', {}, r.date), h('td', { class: r.id ? '' : 'sub' }, (r.quantity ? `${r.quantity} × ` : '') + r.description), h('td', {}, h('button', { class: 'link' }, r.merchant)), h('td', {}, r.category), h('td', { class: 'r' }, amt(r.amount, cur, trustOf(r)))))),
  }
  state.sel = new Set(state.level === 'item' ? rows.filter(r => state.sel.has(r.id)).map(r => r.id) : [])
  const bar = h('div'), drawBar = () => {
    const ids = [...state.sel], n = ids.length
    if (!n) return bar.replaceChildren()
    const what = pick(app.status.assets, '', 'Set what it’s for…'); what.setAttribute('aria-label', 'Set what it’s for')
    what.onchange = () => what.value && app.act(() => post('/bulk', { ids, set: { asset_id: +what.value } }), `Set on ${n}`, () => state.sel.clear())
    bar.replaceChildren(selectionBar(app, ids, () => state.sel.clear(), [app.status.assets.length ? what : '',
      rows.filter(r => state.sel.has(r.id)).every(r => r.status === 'confirmed') ? h('button', { onclick: () => shareItems(app) }, 'Share') : '']))
  }
  drawBar()
  const from = pick(sources.map(x => ({ id: x.id, name: x.name })), state.source_id, 'Any document'), acct = pick([{ id: 0, name: 'No account' }, ...app.status.accounts], state.account_id, 'Any account'), find = h('input', { type: 'search', placeholder: 'Find by name', value: state.find || '', 'aria-label': 'Find by name' })
  from.setAttribute('aria-label', 'From document'); acct.setAttribute('aria-label', 'In account')
  from.onchange = () => set({ source_id: from.value || null, level: 'item' }); acct.onchange = () => set({ account_id: acct.value === '' ? null : acct.value }); find.onchange = () => set({ find: find.value.trim() || null, level: 'item' })
  return [h('div', { class: 'head' }, h('h1', {}, 'Ledger'), seg(LEVELS, state.level, level => set({ level, category: null }), 'Level of detail'),
      h('span', { class: 'grow' }), seg([['all', 'Everything'], ['confirmed', 'Proven only']], state.trust, trust => set({ trust }), 'Which items'), h('button', { onclick: () => typeItem(app) }, 'Type one in')),
    h('div', { class: 'head' }, h('label', {}, 'From ', h('input', { type: 'date', value: state.start || '', onchange: e => set({ start: e.target.value }) })), h('label', {}, 'to ', h('input', { type: 'date', value: state.end || '', onchange: e => set({ end: e.target.value }) })),
      from, acct, find, (state.start || state.end || state.category || state.source_id || state.account_id != null || state.find) && h('button', { class: 'link', onclick: () => set({ start: null, end: null, category: null, source_id: null, account_id: null, find: null }) }, 'Clear filters'), state.category && h('span', {}, `Only ${state.category}`),
      (d.other_currencies.length || state.currency) && pickCurrency(d, set)),
    ['month', 'category'].includes(state.level) && h('div', { class: 'head' }, seg(LENSES, state.lens || 'exact', lens => set({ lens }), 'How to count time'), LENS_SAYS[state.lens] && h('span', { class: 'sub' }, LENS_SAYS[state.lens])),
    h('div', { class: 'sum' }, h('span', {}, 'Out ', amt(s.out, cur, groupTrust(s))), h('span', {}, 'In ', amt(s.in, cur, groupTrust(s))), h('span', { class: 'sub' }, `${s.count - s.unconfirmed_count} of ${s.count} amounts proven`),
      d.held > 0 && h('button', { class: 'link warn', onclick: () => app.go('review', { tab: 'look' }) }, `${d.held} possible duplicate${d.held > 1 ? 's' : ''} left out`)),
    bar, rows.length ? body[state.level]() : empty('Nothing here', state.trust === 'confirmed' ? 'Nothing here is confirmed or proven yet.' : 'No items in this period. Add files or widen the dates.')]
}
const pickCurrency = (d, set) => { const s = pick([d.currency, ...d.other_currencies], d.currency); s.setAttribute('aria-label', 'Currency'); s.onchange = () => set({ currency: s.value }); return s }
const lastDay = m => { const [y, mo] = m.split('-').map(Number); return `${m}-${new Date(y, mo, 0).getDate()}` }
const meter = r => { const done = (r.count - r.unconfirmed_count) / r.count, bar = h('i'); bar.style.width = `${done * 100}%`; return h('div', { class: 'meter', role: 'img', 'aria-label': `${Math.round(done * 100)}% confirmed`, title: `${r.count - r.unconfirmed_count} of ${r.count} confirmed` }, bar) }

async function shareItems(app) {
  const lines = h('input', { type: 'checkbox', checked: true })
  ask('Share confirmed items', [h('p', {}, `Saves a file with ${state.sel.size} item(s) for someone else to add to their own copy. It includes date, amount, who and category. It leaves out account names, notes and original documents.`), h('p', {}, h('label', {}, lines, ' Include receipt lines'))], 'Save file', async () => {
    const data = await post('/share', { ids: [...state.sel], include_lines: lines.checked })
    const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 1)], { type: 'application/json' }))
    h('a', { href: url, download: `shared-${today()}.json` }).click(); setTimeout(() => URL.revokeObjectURL(url), 1000)
    state.sel.clear(); app.redraw()
  })
}
export function typeItem(app) {
  const f = { date: h('input', { type: 'date', value: today(), required: true }), amount: h('input', { placeholder: '-12.50', required: true, inputmode: 'decimal' }), merchant: h('input', { required: true, placeholder: 'Shell' }), account: pick(app.status.accounts, '', 'Not set'), asset: pick(app.status.assets, '', 'Nothing in particular'),
    about: pick([{ id: '', name: 'Exactly this amount' }, { id: '1', name: 'About this amount' }], ''), when: pick([{ id: 'day', name: 'That day' }, { id: 'few', name: 'Give or take a few days' }, { id: 'month', name: 'Some time that month' }], 'day') }
  f.about.setAttribute('aria-label', 'How exact is the amount'); f.when.setAttribute('aria-label', 'How exact is the date')
  const two = (a, b) => h('div', { class: 'pair' }, a, b)
  ask('Type in a purchase or income', [h('p', {}, 'Rough is fine. When a bank row or receipt that fits arrives, it joins this and fills in the real figures.'), h('div', { class: 'fields' }, field('Who', 't-m', f.merchant), field('Amount', 't-a', f.amount), h('span'), f.about, field('Date', 't-d', f.date), h('span'), f.when, field('Account', 't-c', f.account), field('For', 't-f', f.asset))], 'Add', async () => {
    let matched; const amount = toCents(f.amount.value); if (amount == null) throw new Error('Write the amount like -12.50. Minus means money out.')
    await post('/items', { date: f.date.value, amount, merchant: f.merchant.value.trim(), account_id: +f.account.value || null, asset_id: +f.asset.value || null, amount_about: !!f.about.value, date_about: f.when.value }).then(r => { matched = r.matched }); await app.refresh(); toast(matched ? 'Joined to something you already had.' : 'Added. It is waiting in Review.')
  })
}

const TYPES = [['checking', 'Checking'], ['savings', 'Savings'], ['cash', 'Cash'], ['credit', 'Credit card'], ['loan', 'Loan'], ['investment', 'Investment']].map(([id, name]) => ({ id, name }))
export function accountForm(app, a, done) {
  const [inst, names] = institutionInput(app, a?.institution, 'Chase, a credit union, …')
  const f = { name: h('input', { value: a?.name || '', required: true }), type: pick(TYPES, a?.type || 'checking'), currency: h('input', { value: a?.currency || app.status.currency, maxlength: 3 }), last4: h('input', { value: a?.last4 || '', maxlength: 4, pattern: '\\d{4}', inputmode: 'numeric', placeholder: '1234' }), access: pick([{ id: 'now', name: 'Right away' }, { id: 'days', name: 'Within days' }, { id: 'term', name: 'Locked until a date' }, { id: 'invested', name: 'Invested' }, { id: 'locked', name: 'Retirement or long term' }, { id: 'owed', name: 'It is a debt' }], a?.access, 'Goes by the type') }
  ask(a?.id ? `Edit ${a.name}` : 'Add an account', [names, h('div', { class: 'fields' }, field('Institution', 'a-i', inst), field('Name', 'a-n', f.name), field('Type', 'a-t', f.type), field('Last 4 digits', 'a-l', f.last4), field('Currency', 'a-c', f.currency), field('Money can be used', 'a-u', f.access)), h('p', { class: 'sub' }, 'The institution and last 4 digits help the app see which account a statement is about.')], a?.id ? 'Save' : 'Add account', async () => {
    const r = await api(a?.id ? `/accounts/${a.id}` : '/accounts', { method: a?.id ? 'PATCH' : 'POST', body: { name: f.name.value.trim(), type: f.type.value, currency: f.currency.value.toUpperCase(), institution: inst.value.trim() || null, last4: f.last4.value || null, access: f.access.value || null } }); await (done ? done(r.id) : app.refresh())
  })
}
/** Close an account on a day, or change that day. */
export function closeForm(app, a, on) {
  const debt = ['credit', 'loan'].includes(a.type), f = h('input', { type: 'date', required: true, value: on || a.closed_on || a.last_activity || today(), max: today() })
  ask(`Close ${a.name}`, [h('p', {}, 'From that day on it counts as empty, and no statements or repeating items are expected from it. Everything before stays as it is, and you can open it again.'),
    a.held ? h('p', { class: 'warn' }, `The app still counts ${plain(Math.abs(a.held), a.currency)} ${debt && a.held < 0 ? 'owed on' : 'in'} it. If that is right, something is missing: the payment or transfer that emptied it.`) : '',
    h('div', { class: 'fields' }, field('Closed on', 'x-d', f))], 'Close account', async () => { await api(`/accounts/${a.id}/closed`, { method: 'PUT', body: { on: f.value } }); await app.refresh(); toast(`${a.name} is closed`) })
}
/** Answers to "did it close?". c: {account_id, name, on, key} */
export const closingButtons = (app, c) => [
  h('button', { class: 'primary', onclick: () => app.act(() => api(`/accounts/${c.account_id}/closed`, { method: 'PUT', body: { on: c.on } }), 'Closed') }, `Yes, on ${c.on}`),
  h('button', { onclick: async () => { try { closeForm(app, (await api('/accounts')).find(a => a.id === c.account_id), c.on) } catch (e) { app.fail(e) } } }, 'Yes, on another day'),
  h('button', { onclick: () => app.act(() => post('/findings/dismiss', { key: c.key }), 'It stays open') }, 'No, it’s still open')]
export async function accountsView(app) {
  const [every, covered] = await Promise.all([api('/accounts'), coverageOf(app)]), by = {}, list = every.filter(a => !a.closed_on), shut = every.filter(a => a.closed_on)
  list.filter(a => a.estimate != null).forEach(a => (by[a.currency] ??= []).push(a))
  const why = a => !a.anchor ? 'No balance yet. Add a statement or type the current amount.' :
    (a.anchor.basis === 'manual' ? `You typed ${plain(a.anchor.amount, a.currency)} for ${a.anchor.as_of}` : `${a.anchor.source_name} says ${plain(a.anchor.amount, a.currency)} on ${a.anchor.as_of}${a.anchor.status === 'confirmed' ? ', confirmed' : a.trust === 'confirmed' ? '' : ', not confirmed'}`) +
    (a.since_count ? `, plus ${a.since_count} item(s) since then (${plain(a.since_amount, a.currency)})` : '')
  const cls = { confirmed: 'ink', unconfirmed: 'pencil', estimate: 'guess' }
  const typeIn = a => {
    const debt = ['credit', 'loan'].includes(a.type), f = { amount: h('input', { required: true, inputmode: 'decimal', value: a.estimate == null ? '' : fromCents(debt ? -a.estimate : a.estimate) }), as_of: h('input', { type: 'date', value: today(), max: today() }), note: h('input') }
    ask(`Current amount in ${a.name}`, [h('p', {}, 'Used for estimates only. It never creates a transaction, and a newer statement takes over by itself.'), h('div', { class: 'fields' }, field(debt ? 'Amount owed' : 'Amount', 'b-a', f.amount), field('As of', 'b-d', f.as_of), field('Note', 'b-n', f.note))], 'Use this amount', async () => {
      const c = toCents(f.amount.value); if (c == null) throw new Error('Write the amount like 1234.50.')
      await post(`/accounts/${a.id}/estimate`, { amount: debt ? -c : c, as_of: f.as_of.value, note: f.note.value || null }); app.redraw()
    })
  }
  return [h('div', { class: 'head' }, h('h1', {}, 'Accounts'), h('span', { class: 'grow' }), h('button', { onclick: () => accountForm(app) }, 'Add an account')),
    h('div', { class: 'sum' }, Object.entries(by).map(([c, l]) => h('span', {}, 'All together ', amt(l.reduce((s, a) => s + a.estimate, 0), c, l.some(a => a.trust === 'estimate') ? 'guess' : l.some(a => a.trust !== 'confirmed') ? 'pencil' : 'ink')))),
    list.length ? table(['Institution', 'Account', '>Now', 'Based on', 'Last activity', ''], list.map(a => h('tr', {}, h('td', {}, a.institution || ''), h('td', {}, h('button', { class: 'link', onclick: () => accountForm(app, a) }, a.name), a.last4 && h('span', { class: 'sub' }, ` …${a.last4}`)), h('td', { class: 'r' }, amt(a.estimate, a.currency, cls[a.trust])), h('td', {}, why(a), chainOf(a)), h('td', {}, a.last_activity || ''), h('td', {}, h('div', { class: 'rowacts' }, h('button', { onclick: () => typeIn(a) }, 'Type current amount'), h('button', { onclick: () => closeForm(app, a) }, 'Close…'))))))
      : shut.length ? '' : empty('No accounts yet', 'OFX and QFX files create their account for you. For other files, add the account here, then choose it on the document’s page.'),
    shut.length > 0 && h('details', { class: 'closed' }, h('summary', {}, `Closed accounts (${shut.length})`), table(['Institution', 'Account', 'Closed on', 'Last activity', ''], shut.map(a => h('tr', {}, h('td', {}, a.institution || ''), h('td', {}, h('button', { class: 'link', onclick: () => accountForm(app, a) }, a.name), a.last4 && h('span', { class: 'sub' }, ` …${a.last4}`),
      a.held ? h('div', { class: 'warn' }, `The app still counts ${plain(Math.abs(a.held), a.currency)} in it from before`) : '', chainOf(a)), h('td', {}, a.closed_on), h('td', {}, a.last_activity || ''), h('td', {}, h('div', { class: 'rowacts' }, h('button', { onclick: () => closeForm(app, a) }, 'Change the day'), h('button', { onclick: () => app.act(() => api(`/accounts/${a.id}/closed`, { method: 'DELETE' }), `${a.name} is open again`) }, 'Open again'))))))),
    covered].filter(Boolean)
}

function chainOf(a) {
  if (!a.chain.length) return ''
  const broken = a.chain.filter(s => s.state === 'gap').length, good = a.chain.filter(s => s.state === 'proven').length
  const says = { market: s => `Changed by ${plain(s.gap, a.currency)}, the market included`, proven: () => 'Adds up', agrees: () => 'Agrees with what you typed', gap: s => `Off by ${plain(Math.abs(s.gap), a.currency)}`, estimate: s => `Differs from the typed amount by ${plain(Math.abs(s.gap), a.currency)}` }
  return h('details', {}, h('summary', { class: broken ? 'warn' : 'sub' }, broken ? `${broken} of ${a.chain.length} stretch(es) don't add up` : good ? 'Balances add up' : a.type === 'investment' ? 'Worth over time' : 'Checked against typed amounts'),
    table(['From', 'To', '>Items', '>Expected', '>Stated', ''], a.chain.map(s => h('tr', {}, h('td', {}, s.from.as_of), h('td', {}, s.to.as_of), h('td', { class: 'r' }, s.count), h('td', { class: 'r' }, plain(s.expected, a.currency)), h('td', { class: 'r' }, plain(s.to.amount, a.currency)), h('td', { class: s.state === 'gap' && 'warn' }, says[s.state](s))))))
}

export function assetForm(app) {
  const f = { kind: pick([{ id: 'car', name: 'Car' }, { id: 'house', name: 'House' }, { id: 'other', name: 'Something else' }], 'car'), name: h('input', { required: true, placeholder: 'Civic' }), unit: pick([{ id: 'mi', name: 'Miles' }, { id: 'km', name: 'Kilometres' }], 'mi') }
  ask('Track costs for', h('div', { class: 'fields' }, field('Kind', 's-k', f.kind), field('Name', 's-n', f.name), field('Distance', 's-u', f.unit)), 'Add', async () => { await post('/assets', { kind: f.kind.value, name: f.name.value.trim(), distance_unit: f.unit.value }); await app.refresh() })
}
export async function assetsView(app) {
  const [list, own] = await Promise.all([api('/assets'), api('/cars').catch(() => null)]), cur = app.status.currency
  const odo = a => { const f = { at: h('input', { type: 'date', value: today() }), value: h('input', { inputmode: 'decimal', required: true }) }; ask(`Odometer for ${a.name}`, h('div', { class: 'fields' }, field('Date', 'o-d', f.at), field(`Reading (${a.distance_unit})`, 'o-v', f.value)), 'Add reading', async () => { await post(`/assets/${a.id}/odometer`, { at: f.at.value, value: Number(f.value.value.replace(/,/g, '')) }); await app.refresh() }) }
  const worth = a => { const f = { v: h('input', { inputmode: 'decimal', required: true, value: a.values[0] ? fromCents(a.values[0].amount) : '' }), on: h('input', { type: 'date', value: today(), max: today() }), n: h('input', { placeholder: 'Where the figure comes from', maxlength: 300 }) }; ask(`What ${a.name} is worth`, [h('p', {}, 'An estimate of yours, used in Where it stands from that day on.'), h('div', { class: 'fields' }, field('Worth', 'w-v', f.v), field('On', 'w-d', f.on), field('Note', 'w-n', f.n))], 'Save', async () => { const c = toCents(f.v.value); if (c == null || c < 0) throw new Error('Write the amount like 8000.00.'); await post(`/assets/${a.id}/value`, { amount: c, as_of: f.on.value, note: f.n.value.trim() || null }); await app.refresh() }) }
  const ahead = await Promise.all(list.map(a => api(`/forecast?months=3&asset_id=${a.id}`)))
  return [h('div', { class: 'head' }, h('h1', {}, 'Car, house and other'), h('span', { class: 'grow' }), h('button', { onclick: () => assetForm(app) }, 'Add one')),
    own && carsPart(app, own),
    list.length ? list.map((a, n) => own && a.kind === 'car' && !a.trips.length ? null : h('section', {}, h('div', { class: 'head' }, h('h2', {}, a.name), h('span', {}, 'Spent ', amt(a.summary.out, cur, groupTrust(a.summary))),
        a.cost_per_distance && h('span', {}, `${plain(a.cost_per_distance.cents, cur)} per ${a.distance_unit} over ${a.cost_per_distance.distance.toLocaleString()} ${a.distance_unit}${a.cost_per_distance.confirmed ? '' : ', not all confirmed'}`),
        a.values[0] && h('span', {}, 'Worth ', amt(a.values[0].amount, cur, 'guess'), ` on ${a.values[0].as_of}`), ahead[n].ready && h('span', {}, 'Next full month ', amt(-ahead[n].months[1].expected, cur, 'guess')), h('span', { class: 'grow' }), h('button', { onclick: () => worth(a) }, 'Say what it’s worth'), a.kind === 'car' && h('button', { onclick: () => odo(a) }, 'Add odometer reading')),
      own && a.kind === 'car' ? null : a.categories.length ? table(['Category', '>Total', '>Items', 'Confirmed'], a.categories.map(c => h('tr', {}, h('td', {}, c.category), h('td', { class: 'r' }, amt(c.total, cur, groupTrust(c))), h('td', { class: 'r' }, c.count), h('td', {}, meter(c))))) : h('p', {}, `No costs yet. In Review, set “For” to ${a.name} on anything that belongs to it.`),
      a.trips.length > 0 && table(['Trip', '>Distance', '>Top speed', '>Peak coolant', 'Fault codes'], a.trips.slice(0, 15).map(t => h('tr', {}, h('td', {}, when(t.started_at)), h('td', { class: 'r' }, h('span', { class: trustOf(t) }, distance(t.distance_m, a.distance_unit))), h('td', { class: 'r' }, t.data.max_kmh != null ? distance(t.data.max_kmh * 1000, a.distance_unit) + '/h' : ''), h('td', { class: 'r' }, t.data.max_coolant_c != null ? `${Math.round(t.data.max_coolant_c)} °C` : ''), h('td', { class: 'warn' }, (t.data.codes || []).join(' ')))))))
      : empty('Nothing tracked yet', 'Add your car or house, then point purchases, OBD2 logs and odometer readings at it to see what it really costs.')]
}

export async function placesView() {
  const d = await api('/places'), times = [...d.trips.map(t => ({ ...t, at: t.started_at, trip: true })), ...d.photos.map(p => ({ ...p, at: p.occurred_at }))].sort((a, b) => (b.at || '').localeCompare(a.at || ''))
  return [h('div', { class: 'head' }, h('h1', {}, 'Places')), h('p', { class: 'sub' }, 'Tracks, car logs and photos that carry a location. No map service is contacted, so your locations stay on this machine.'),
    times.length ? table(['When', 'What', '>Distance', 'Where'], times.map(t => h('tr', {}, h('td', {}, when(t.at)), h('td', {}, t.trip ? (t.asset || t.source_name) : h('a', { href: `/api/sources/${t.id}/file`, target: '_blank' }, t.name)), h('td', { class: 'r' }, t.trip ? h('span', { class: trustOf(t) }, distance(t.distance_m)) : ''), h('td', {}, t.trip ? path(t.path) : `${t.lat.toFixed(4)}, ${t.lon.toFixed(4)}`))))
      : empty('No places yet', 'Add a GPX track, an OBD2 log with GPS, or photos taken with location turned on.')]
}
function path(points) {
  if (points.length < 2) return ''
  const la = points.map(p => p[0]), lo = points.map(p => p[1]), k = Math.cos(la[0] * Math.PI / 180), x0 = Math.min(...lo), y1 = Math.max(...la)
  const w = Math.max((Math.max(...lo) - x0) * k, 1e-6), t = Math.max(y1 - Math.min(...la), 1e-6), s = 100 / Math.max(w, t)
  return svg('svg', { class: 'path', viewBox: `-8 -8 ${w * s + 16} ${t * s + 16}`, role: 'img', 'aria-label': 'Shape of the route' }, svg('path', { d: 'M' + points.map(p => `${((p[1] - x0) * k * s).toFixed(1)} ${((y1 - p[0]) * s).toFixed(1)}`).join('L') }))
}

let fTrust = 'all'
let fEven = false
export async function forecastView(app) {
  const f = await api(`/forecast?months=6&trust=${fTrust}`), cur = app.status.currency
  const head = h('div', { class: 'head' }, h('h1', {}, 'Forecast'), seg([['all', 'Learn from everything'], ['confirmed', 'Confirmed only']], fTrust, t => { fTrust = t; app.redraw() }, 'What to learn from'))
  if (!f.ready) return [head, empty('Not enough to go on', f.why)]
  const notes = [`Learned from ${f.learned_from.length} full month(s), ${f.learned_from[0]} to ${f.learned_from.at(-1)}.`, f.unconfirmed_share && `${Math.round(f.unconfirmed_share * 100)}% of those items aren't confirmed.`, f.estimated_accounts.length && `Starting balance isn't fully confirmed for ${f.estimated_accounts.join(', ')}.`, f.missing_accounts.length && `${f.missing_accounts.join(', ')} left out: no balance.`].filter(Boolean).join(' ')
  const name = m => m.partial ? `rest of ${m.month}` : m.month
  return [head, h('p', { class: 'sub' }, notes), f.prices && inflationLine(app, f.prices),
    f.opening != null ? h('section', {}, h('h2', {}, 'Cash after cards, month by month'), chart(f, cur)) : h('p', {}, 'Add a balance to an account to see where your cash is heading.'),
    h('section', {}, h('div', { class: 'head' }, h('h2', {}, 'Each month'), seg([[false, 'As bills fall'], [true, 'Evened out']], fEven, v => { fEven = v; app.redraw() }, 'Bills that come less often')), table(['Month', '>Repeating', fEven ? '>Less often, evened out' : '>Less often', '>Everything else', '>Expected net', '>In a bad month', '>In a good month', '>Balance'], f.months.map(m => h('tr', {}, h('td', {}, name(m), !fEven && (m.bills || []).map(b => h('div', { class: 'sub small' }, `${b.due.slice(8)} ${b.name.slice(0, 28)}`))), [m.fixed, fEven ? m.even : m.seldom, m.usual, fEven ? m.expected_even : m.expected, fEven ? m.low_even : m.low, fEven ? m.high_even : m.high, m.balance].map(v => h('td', { class: 'r' }, v ? amt(v, cur, 'guess') : '–'))))),
      h('p', { class: 'sub' }, f.seldom?.length ? `Bills that come less often than monthly cost ${plain(Math.abs(f.seldom_per_month), cur)} a month when evened out. ${fEven ? 'Each month carries that part here' : 'Here each one is in the month it falls'}; the balance always counts them on their day. ` : 'No bills that come less often than monthly are known. ', h('button', { class: 'link', onclick: () => app.go('ahead') }, 'See them in Coming up'), '. A bad or good month is your worst or best whole month so far, without them.')),
    h('section', {}, h('h2', {}, 'Repeating'), f.recurring.length ? table(['Who', 'How often', 'Next', '>Amount', '>Seen'], f.recurring.map(r => h('tr', {}, h('td', {}, r.merchant), h('td', {}, r.cadence), h('td', {}, r.next), h('td', { class: 'r' }, amt(r.amount, cur, r.confirmed ? 'ink' : 'pencil')), h('td', { class: 'r' }, r.seen)))) : h('p', {}, 'Nothing else repeats. What you expect is in ', h('button', { class: 'link', onclick: () => app.go('ahead') }, 'Coming up'), ' and is counted here too.')),
    h('section', {}, h('h2', {}, 'Everything else, per month'), h('p', { class: 'sub' }, 'Bills that come less often are not in here.'), table(['Category', '>Average', '>Worst month', '>Best month'], f.categories.map(c => h('tr', {}, h('td', {}, c.category), [c.expected, c.worst, c.best].map(v => h('td', { class: 'r' }, amt(v, cur, 'guess')))))))]
}
function chart(f, cur) {
  const W = 760, H = 240, L = 84, pts = [{ month: 'now', balance: f.opening, balance_low: f.opening, balance_high: f.opening }, ...f.months]
  const all = [0, ...pts.flatMap(p => [p.balance_low, p.balance_high])], lo = Math.min(...all), hi = Math.max(...all), span = hi - lo || 1
  const x = i => L + i * (W - L - 12) / (pts.length - 1), y = v => 12 + (hi - v) / span * (H - 44), line = k => pts.map((p, i) => `${x(i)} ${y(p[k])}`)
  const short = v => (v / 100).toLocaleString(undefined, { style: 'currency', currency: cur, notation: 'compact' })
  const tip = h('div', { class: 'tip', hidden: true }), cross = svg('line', { y1: 8, y2: H - 28, stroke: 'var(--pencil)', visibility: 'hidden' }), dot = svg('circle', { r: 4.5, fill: 'var(--band)', stroke: 'var(--ground)', 'stroke-width': 2, visibility: 'hidden' })
  const hide = () => { tip.hidden = true; cross.setAttribute('visibility', 'hidden'); dot.setAttribute('visibility', 'hidden') }
  const move = e => {
    const r = pic.getBoundingClientRect(), i = Math.max(0, Math.min(pts.length - 1, Math.round(((e.clientX - r.left) / r.width * W - L) / ((W - L - 12) / (pts.length - 1))))), p = pts[i]
    cross.setAttribute('x1', x(i)); cross.setAttribute('x2', x(i)); dot.setAttribute('cx', x(i)); dot.setAttribute('cy', y(p.balance)); [cross, dot].forEach(n => n.setAttribute('visibility', 'visible'))
    tip.textContent = `${p.month}\nexpected ${plain(p.balance, cur)}\nrange ${plain(p.balance_low, cur)} to ${plain(p.balance_high, cur)}`; tip.hidden = false
    tip.style.left = Math.min(x(i) / W * r.width + 10, r.width - tip.offsetWidth) + 'px'
  }
  const ticks = [...new Set([hi, 0, lo])].filter((v, i, a) => a.every((o, j) => j >= i || Math.abs(y(o) - y(v)) > 16))
  const pic = svg('svg', { viewBox: `0 0 ${W} ${H}`, role: 'img', 'aria-label': 'Expected balance with a best to worst range. The table below has the same figures.', onpointermove: move, onpointerleave: hide },
    ...ticks.flatMap(v => { const t = svg('text', { x: L - 8, y: y(v) + 4, 'text-anchor': 'end' }); t.textContent = short(v); return [svg('line', { x1: L, x2: W - 12, y1: y(v), y2: y(v), stroke: 'var(--rule)' }), t] }),
    svg('path', { d: `M${line('balance_high').join('L')}L${line('balance_low').reverse().join('L')}Z`, fill: 'var(--band)', opacity: .18 }), svg('path', { d: 'M' + line('balance').join('L'), fill: 'none', stroke: 'var(--band)', 'stroke-width': 2 }),
    ...pts.map((p, i) => { const t = svg('text', { x: x(i), y: H - 8, 'text-anchor': i ? i === pts.length - 1 ? 'end' : 'middle' : 'start' }); t.textContent = p.month; return t }), cross, dot)
  return h('div', { class: 'chart' }, pic, tip, h('p', { class: 'sub' }, 'Line: average months, with each known bill on its day. Shaded: as bad or as good as your worst or best months in a row so far.'))
}

let docFilter = ''
const docSel = new Set()

/** Say the same about many documents. Reading again goes one by one, so progress shows. */
function documentsBar(app, every) {
  const ids = [...docSel].filter(i => every.some(s => s.id === i)), n = ids.length
  if (!n) return ''
  const run = async (body, said, each) => {
    let done = 0, failed = []
    try {
      if (each) for (const i of ids) { toast(`Reading ${++done} of ${n}…`); const r = await post('/sources/many', { ids: [i], ...body }); failed.push(...r.failed) }
      else failed = (await post('/sources/many', { ids, ...body })).failed
      docSel.clear(); await app.refresh()
      toast(failed.length ? `${said}, except ${failed.length}: ${failed[0].why}` : said)
    } catch (e) { app.fail(e) }
  }
  const as = pick(app.status.read_as.map(([k, t]) => ({ id: k, name: t })), '', 'It is…'), acc = pick(app.status.accounts, '', 'Account…')
  const [inst, names] = institutionInput(app, '', 'Institution…')
  as.setAttribute('aria-label', 'What these documents are'); acc.setAttribute('aria-label', 'Account for these'); inst.setAttribute('aria-label', 'Institution for these')
  as.onchange = () => as.value && run({ read_as: as.value }, `${n} read again as ${as.selectedOptions[0].text.toLowerCase()}`, true)
  acc.onchange = () => acc.value && run({ account_id: +acc.value }, `Account set on ${n}`)
  inst.onchange = () => inst.value.trim() && run({ institution: inst.value.trim() }, `Institution set on ${n}`)
  return h('div', { class: 'selbar' }, h('b', {}, `${n} selected`), as, acc, names, inst,
    h('button', { onclick: () => run({ trusted: true }, `${n} marked as accurate`) }, 'Mark accurate'),
    h('button', { onclick: () => run({ read_as: 'auto' }, `${n} read again`, true) }, 'Let the app decide again'),
    h('button', { class: 'link', onclick: () => { docSel.clear(); app.redraw() } }, 'Clear'))
}
/** The list of what has to hold before a document counts as read correctly. */
function criteriaPart(c, open) {
  return h('details', { open, class: 'criteria' }, h('summary', {}, 'What counts as “read correctly”'),
    h('p', {}, 'These are checked for every document, again each time you add one. If all that are needed hold, its amounts and dates count as proven and you don’t have to look at them. A category is never part of this.'),
    table(['What has to be so', 'How it’s checked'], c.criteria.map(x => h('tr', {}, h('td', { class: 'ink' }, x.says), h('td', {}, x.how)))),
    table(['Kind of document', 'Needs all of', 'May be unknown, but never wrong'], c.kinds.map(k => h('tr', {}, h('td', { class: 'ink' }, k.name), h('td', {}, k.needs.join('; ')), h('td', { class: 'sub' }, k.also.join('; '))))),
    h('p', { class: 'sub' }, 'What this can’t show: a misread name, or two errors in one statement that cancel out exactly.'))
}

export async function documentsView(app, arg) {
  const [every, rulesOf] = await Promise.all([api('/sources'), api('/criteria')]), old = every.filter(s => s.outdated), count = k => every.filter(s => s.badge === k).length, open = !!arg?.criteria
  if (docFilter && !count(docFilter)) docFilter = ''
  const list = docFilter ? every.filter(s => s.badge === docFilter) : every
  const remove = s => {
    const never = h('input', { type: 'checkbox' })
    ask(`Remove ${s.name}?`, [h('p', {}, (s.kept ? 'Deletes the copy kept here' : 'Forgets this file') + ' and every unconfirmed item that came only from it. This can’t be undone. Your own file isn’t touched.'), h('p', {}, h('label', {}, never, ' Don’t add this file again'))], 'Remove', async () => { await api(`/sources/${s.id}?never_again=${never.checked}`, { method: 'DELETE' }); await app.refresh() })
  }
  return [h('div', { class: 'head' }, h('h1', {}, 'Documents'), every.length > 0 && seg([['', `All ${every.length}`], ['fail', `Something’s wrong ${count('fail')}`], ['review', `Not proven ${count('review')}`], ['pass', `Read correctly ${count('pass')}`]], docFilter, k => { docFilter = k; app.redraw() }, 'Which documents'), h('span', { class: 'grow' }), h('button', { class: 'primary', onclick: app.addFiles }, 'Add files')),
    old.length > 0 && h('p', {}, `${old.length} of these can be read better now, because the app or a reading rule changed. `, h('button', { onclick: () => again(app, old) }, 'Read them again')),
    criteriaPart(rulesOf, open),
    documentsBar(app, every),
    list.length ? table([h('input', { type: 'checkbox', 'aria-label': 'Select all shown', checked: list.every(s => docSel.has(s.id)), onchange: e => { list.forEach(s => e.target.checked ? docSel.add(s.id) : docSel.delete(s.id)); app.redraw() } }), 'Status', 'Name', 'Kind', 'About', 'Institution', 'Account or thing', '>Entries', ''], list.map(s => h('tr', {}, h('td', {}, h('input', { type: 'checkbox', 'aria-label': `Select ${s.name}`, checked: docSel.has(s.id), onchange: e => { e.target.checked ? docSel.add(s.id) : docSel.delete(s.id); app.redraw() } })), h('td', { class: 'nowrap' }, h('button', { class: 'plainbtn', title: 'Open its page', onclick: () => app.go('document', s.id) }, badge(s.badge, s.badge_says))), h('td', {}, h('button', { class: 'link', onclick: () => app.go('document', s.id) }, s.name), !s.kept && h('div', { class: 'sub' }, `Left in place: ${s.at_path || 'not found any more'}`), s.note && h('div', { class: s.status === 'unread' ? 'warn' : 'sub' }, s.note)), h('td', {}, s.kind, s.read_as && h('div', { class: 'sub' }, 'as you said')), h('td', {}, when(s.occurred_at)), h('td', {}, s.institution || ''), h('td', {}, [s.account, s.asset].filter(Boolean).join(', ') || (s.kind === 'statement' && h('button', { class: 'link warn', onclick: () => app.go('document', s.id) }, 'Choose account'))), h('td', { class: 'r' }, s.records), h('td', {}, h('div', { class: 'pair' }, h('button', { onclick: () => again(app, [s]) }, 'Read again'), h('button', { onclick: () => remove(s) }, 'Remove'))))))
      : empty('No documents yet', 'Drop files anywhere on this page. Files you add are copied. To leave files where they are, add their folder in Settings.')]
}

const CARE = [['location', 'Where things happened', 'Off: places in photos, tracks and car logs are not stored from now on.'], ['receipt', 'Receipts', 'Off: purchases without a receipt are not pointed out.'],
  ['account', 'Accounts', 'Off: items without an account are not pointed out.'], ['asset', 'What each purchase was for', 'On: items not tied to your car, house or other thing are pointed out.'],
  ['prices', 'Crypto prices', 'On: about once a day, when you open the app, it gets Coinbase’s public list of prices for all coins. Nothing about you or your coins is sent.']]
export async function settingsView(app) {
  const [folders, ignored] = await Promise.all([api('/folders'), api('/ignored')])
  const set = async (key, on) => { try { await post('/prefs', { [key]: on }); await app.refresh() } catch (e) { app.fail(e) } }
  const look = async f => {
    const sum = { added: 0, matched: 0 }
    try {
      for (let r; !r || r.remaining;) { r = await post(`/folders/${f.id}/look`); sum.added += r.added; sum.matched += r.matched; toast(`Looking… ${sum.added} read, ${r.remaining} to go`) }
      await app.refresh(); toast(sum.added ? `${sum.added} files read, ${sum.matched} matched to items you had` : 'Nothing new in that folder')
    } catch (e) { app.fail(e) }
  }
  const add = () => {
    const f = { path: h('input', { required: true, placeholder: '/home/you/Pictures' }), photos: h('input', { type: 'checkbox' }) }
    ask('Look at a folder in place', [h('p', {}, 'Files stay where they are. The app notes that they exist, reads them and never changes or copies them.'), h('div', { class: 'fields' }, field('Full path', 's-p', f.path)), h('p', {}, h('label', {}, f.photos, ' Also read text in photos, to catch receipts. Slower, a few seconds each.'))], 'Add folder', async () => { await post('/folders', { path: f.path.value.trim(), read_photos: f.photos.checked }); await app.refresh() })
  }
  const change = async (f, on) => { try { await api(`/folders/${f.id}`, { method: 'PATCH', body: { path: f.path, read_photos: on } }); app.redraw() } catch (e) { app.fail(e) } }
  const drop = async (path, said) => { try { await api(path, { method: 'DELETE' }); await app.refresh(); toast(said) } catch (e) { app.fail(e) } }
  return [h('div', { class: 'head' }, h('h1', {}, 'Settings')),
    h('section', {}, h('h2', {}, 'What to keep track of'), table(['', 'What', ''], CARE.map(([k, name, text]) => h('tr', {}, h('td', {}, h('input', { type: 'checkbox', id: `care-${k}`, checked: app.status.prefs[k], onchange: e => set(k, e.target.checked) })), h('td', {}, h('label', { for: `care-${k}` }, name)), h('td', { class: 'sub' }, text))))),
    h('section', {}, h('div', { class: 'head' }, h('h2', {}, 'Folders looked at in place'), h('span', { class: 'grow' }), h('button', { onclick: add }, 'Add a folder')),
      folders.length ? table(['Folder', 'Read text in photos', 'Last looked', ''], folders.map(f => h('tr', {}, h('td', {}, f.path), h('td', {}, h('input', { type: 'checkbox', 'aria-label': `Read text in photos in ${f.path}`, checked: !!f.read_photos, onchange: e => change(f, e.target.checked) })), h('td', {}, f.last_look ? new Date(f.last_look).toLocaleString() : 'Not yet'), h('td', {}, h('div', { class: 'pair' }, h('button', { onclick: () => look(f) }, 'Look now'), h('button', { onclick: () => drop(`/folders/${f.id}`, 'Taken off the list. What was read stays.') }, 'Take off the list')))))) : h('p', {}, 'None yet. The app only looks when you press the button.')),
    h('section', {}, h('h2', {}, 'Don’t add again'), ignored.length ? table(['File', 'Since', ''], ignored.map(i => h('tr', {}, h('td', {}, i.name), h('td', {}, i.at.slice(0, 10)), h('td', {}, h('button', { onclick: () => drop(`/ignored/${i.id}`, 'It can be added again') }, 'Allow again'))))) : h('p', {}, 'Nothing here. Tick “Don’t add this file again” when you remove a document. Only its fingerprint is kept, not the file.'))]
}

export async function notesView() {
  const list = await api('/observations')
  return [h('div', { class: 'head' }, h('h1', {}, 'Notes')), h('p', { class: 'sub' }, 'What you noticed or remember. Notes appear next to related items but never change a figure.'),
    list.length ? table(['Written', 'Note', 'About'], list.map(o => h('tr', {}, h('td', {}, o.created_at.slice(0, 10)), h('td', {}, o.text), h('td', {}, o.merchant || o.about_date || '')))) : empty('No notes yet', 'Type in the bar below and press Enter. If an item is open in Review, the note is attached to it.')]
}

export async function historyView(app) {
  const list = await api('/decisions')
  return [h('div', { class: 'head' }, h('h1', {}, 'Decisions')), list.length ? table(['When', 'What you decided', ''], list.map(d => h('tr', {}, h('td', {}, new Date(d.at).toLocaleString()), h('td', { class: d.undone_at && 'sub' }, d.summary), h('td', {}, d.undone_at ? 'Undone' : h('button', { onclick: () => app.undo(d.id) }, 'Undo')))))
    : empty('No decisions yet', 'Everything you confirm, reject, merge or type is listed here and can be undone.')]
}

export async function searchView(app, term) {
  const d = await api('/search?q=' + encodeURIComponent(term))
  return [h('div', { class: 'head' }, h('h1', {}, `Results for “${term}”`)), !(d.items.length + d.sources.length + d.observations.length) && h('p', {}, 'Nothing matches.'),
    d.items.length > 0 && h('section', {}, h('h2', {}, 'Items'), table(['Date', 'Who', '>Amount'], d.items.map(i => h('tr', { class: 'go', onclick: () => app.go('review', { kind: 'item', id: i.id }) }, h('td', {}, i.date), h('td', {}, h('button', { class: 'link' }, i.merchant)), h('td', { class: 'r' }, amt(i.amount, i.currency, trustOf(i))))))),
    d.sources.length > 0 && h('section', {}, h('h2', {}, 'Documents'), h('ul', {}, d.sources.map(s => h('li', {}, h('a', { href: `/api/sources/${s.id}/file`, target: '_blank' }, s.name))))),
    d.observations.length > 0 && h('section', {}, h('h2', {}, 'Notes'), h('ul', {}, d.observations.map(o => h('li', {}, o.text))))]
}

// One document: what it adds, what it confirms, and whether it adds up, account by account.
export async function documentView(app, id) {
  const d = await api(`/sources/${id}/document`), s = d.source, many = d.sections.length > 1, all = d.sections.flatMap(x => x.items), statement = s.kind === 'statement'
  const books = statement ? await api('/accounts') : []
  const send = async (path, method, body, said) => { try { toast('Working…'); await api(`/sources/${id}${path}`, { method, body }); await app.refresh(); toast(said) } catch (e) { app.fail(e) } }
  const sure = h('input', { type: 'checkbox', id: 'd-t', checked: !!s.trusted, onchange: e => send('', 'PATCH', { trusted: e.target.checked }, e.target.checked ? 'Marked as accurate' : 'No longer marked as accurate') })
  const [inst, names] = institutionInput(app, s.institution, 'Which bank is this from?')
  inst.onchange = () => send('', 'PATCH', { institution: inst.value.trim() }, 'Institution set')
  const accounts = [...app.status.accounts].sort((a, b) => (b.institution === s.institution) - (a.institution === s.institution)).map(a => ({ id: a.id, name: a.institution && !a.name.includes(a.institution) ? `${a.name} (${a.institution})` : a.name }))
  // The balances and checks below already say whether it adds up, so only the rest of the note is shown.
  const note = statement && d.judged && s.status !== 'unread' ? (s.note || '').split(/(?<=\.)\s+(?=[A-Z0-9])/).filter(t => !/add up|closing balance|read the way you marked|no opening and closing|page to see/i.test(t)).join(' ') : s.note
  return [h('div', { class: 'head' }, h('h1', {}, s.name), h('a', { href: `/api/sources/${id}/file`, target: '_blank' }, 'Open original'), h('span', { class: 'grow' }), h('button', { onclick: () => app.go('documents') }, 'All documents')),
    note && h('p', { class: s.status === 'unread' ? 'warn' : 'sub' }, note),
    verdictPart(app, d),
    readingVerdict(app, d.reading),
    all.some(i => i.role === 'copy') && await trackerPart(app),
    d.sections.map(x => accountPart(app, d, x, accounts, books.find(b => b.id === x.account_id), send, many)),
    d.could_follow.length > 0 && h('p', { class: 'offer' }, `${d.could_follow.length} other statement${d.could_follow.length === 1 ? '' : 's'} from ${s.institution} ${d.could_follow.length === 1 ? 'doesn’t' : 'don’t'} add up yet. This one does, so ${d.could_follow.length === 1 ? 'it' : 'they'} can be read the same way. `,
      h('button', { onclick: async () => { const every = await api('/sources'); again(app, every.filter(x => d.could_follow.includes(x.id))) } }, 'Read them like this one')),
    all.length > 0 && h('div', { class: 'head' }, h('button', { onclick: () => app.go('review', { source_id: id, source: s.name }) }, 'Check their categories'), h('button', { onclick: () => { showItemsOf(id); app.go('ledger') } }, 'Edit them together'),
      d.corrections > 0 && h('button', { class: 'link', onclick: () => send('/rows', 'DELETE', null, 'Your corrections were removed') }, `Drop my ${d.corrections} correction(s)`)),
    readingPart(app, d),
    all.length > 0 && h('div', { class: 'fields about' }, statement && [names, field('Institution', 'd-i', inst)], h('label', { for: 'd-t' }, 'Accurate'), h('div', {}, sure, h('small', { class: 'sub' }, ' Take everything in it as true, unless something conflicts'))),
    d.left_out.length > 0 && leftOut(app, d, id)]
}

/** What Mint's categories mean here. */
async function trackerPart(app) {
  const names = await api('/tracker-names'), open = names.filter(t => !t.category), kinds = app.status.categories.map(c => c.name ?? c)
  const row = t => {
    const box = pick(kinds, t.category, 'Not decided'); box.setAttribute('aria-label', `What ${t.name} means`)
    box.onchange = () => app.act(() => api(`/tracker-names/${t.id}`, { method: 'PUT', body: { category: box.value || null } }), `${t.name} set`)
    return h('tr', {}, h('td', {}, t.name), h('td', {}, box), h('td', { class: 'r' }, t.used || ''))
  }
  return h('details', { open: open.length > 0 }, h('summary', { class: open.length ? 'warn' : '' }, open.length ? `${open.length} of Mint’s categories ${open.length === 1 ? 'needs' : 'need'} a place here` : 'What Mint’s categories mean here'),
    h('p', { class: 'sub' }, 'Your own choices and rules go first. Names you made up in Mint come next, then the starter rules, then the names Mint came with.'), table(['In Mint', 'Here', '>Used'], names.map(row)))
}

const byRule = (app, a, text) => a.gone ? h('small', { class: 'sub why' }, `${text} ${a.name}`) : h('button', { class: 'link why', onclick: () => app.go('readrule', { id: a.rule }) }, `${text} “${a.name}”`)

/** Lines that rules kept out, so nothing disappears unseen. */
function leftOut(app, d, id) {
  const cur = d.sections[0]?.currency || app.status.currency
  return h('details', {}, h('summary', {}, `${d.left_out.length} line${d.left_out.length === 1 ? '' : 's'} left out by rules`), table(['Date', 'As written', '>Amount', 'Why', ''], d.left_out.map(a => h('tr', {}, h('td', { class: 'nowrap' }, a.date), h('td', {}, a.text), h('td', { class: 'r' }, plain(a.amount, cur)), h('td', {}, byRule(app, a, 'Rule')),
    h('td', {}, h('button', { onclick: () => putBack(app, id, a, -a.amount) }, 'It is a transaction'))))))
}
function putBack(app, id, a, amount) {
  const f = { date: h('input', { type: 'date', required: true, value: a.date }), who: h('input', { required: true, value: a.text }), amount: h('input', { required: true, inputmode: 'decimal', value: fromCents(amount) }) }
  ask('Count this line', [h('div', { class: 'fields' }, field('Date', 'r-d', f.date), field('Who', 'r-w', f.who), field('Amount', 'r-a', f.amount)), h('p', { class: 'sub' }, 'Minus means money out. This is for this document only; the rule stays as it is.')], 'Count it', async () => {
    const cents = toCents(f.amount.value); if (!cents) throw new Error('Write the amount like -12.50.')
    await post(`/sources/${id}/rows`, { line: a.line, part: 0, date: f.date.value, merchant: f.who.value.trim(), amount: cents }); await app.refresh(); toast('Counted')
  })
}

function accountPart(app, d, x, accounts, now, send, many) {
  const s = d.source, id = s.id, cur = x.currency || app.status.currency, statement = s.kind === 'statement', c = x.check, last = x.stated.at(-1), debt = ['credit', 'loan'].includes(x.account_type)
  const acct = pick([...accounts, { id: 'new', name: `Add ${x.new_name ? `“${x.new_name}”` : 'a new account'}…` }], x.account_id, 'Choose an account'), name = x.label || s.name
  const place = account => send('', 'PATCH', { account_id: +account, ...(x.key && { section: x.key }) }, 'Account set. Matches and balances were worked out again.')
  acct.onchange = () => {
    if (acct.value !== 'new') return acct.value && place(acct.value)
    acct.value = x.account_id ?? ''
    const last4 = x.label?.match(/\b(\d{4})\b/)?.[1] || (x.investing && x.label?.match(/(\d{3})$/)?.[1])
    accountForm(app, { name: x.new_name || '', institution: s.institution, last4, type: x.investing ? 'investment' : /saving/i.test(x.label) ? 'savings' : /credit/i.test(x.label) ? 'credit' : /loan/i.test(x.label) ? 'loan' : 'checking' }, place)
  }
  const balances = () => {
    const show = b => b ? fromCents(debt ? -b.amount : b.amount) : '', two = x.stated.length > 1, first = x.stated[0]
    const f = { od: h('input', { type: 'date', value: two ? first.as_of : '' }), o: h('input', { inputmode: 'decimal', value: two ? show(first) : '' }), cd: h('input', { type: 'date', required: true, value: last?.as_of || s.occurred_at?.slice(0, 10) || '' }), c: h('input', { inputmode: 'decimal', required: true, value: show(last) }) }
    ask(`Balances for ${name}`, [h('p', {}, `Copy them from the statement${debt ? ', as amounts owed' : ''}. The opening date is the day before the statement starts.`), h('div', { class: 'fields' }, field('Opening date', 'b-od', f.od), field('Opening', 'b-o', f.o), field('Closing date', 'b-cd', f.cd), field('Closing', 'b-c', f.c))], 'Save balances', async () => {
      const o = f.o.value.trim() ? toCents(f.o.value) : undefined, e = toCents(f.c.value), sign = debt ? -1 : 1
      if (e == null || o === null) throw new Error('Write the balances like 1234.50.')
      await api(`/sources/${id}/balances`, { method: 'PUT', body: { section: x.key, closing_date: f.cd.value, closing: e * sign, ...(o !== undefined && { opening: o * sign, opening_date: f.od.value || null }) } }); await app.refresh()
    })
  }
  const crop = (row, big) => row.line == null ? null : d.pictures && row.page !== undefined ? h('img', { class: big ? 'crop big' : 'crop', loading: 'lazy', alt: row.written || 'The row as printed', src: row.box ? partOf(id, row.page || 1, row.box) : `/api/sources/${id}/crop?line=${row.line}${row.page ? `&page=${row.page}` : ''}`, onerror: e => e.target.replaceWith(h('code', {}, row.written || 'Not found on the page')) }) : h('code', {}, row.written)
  const fix = (row, title, action) => {
    const f = { date: h('input', { type: 'date', required: true, value: row.date || last?.as_of || '' }), who: h('input', { required: true, value: row.merchant || '' }), amount: h('input', { required: true, inputmode: 'decimal', value: row.amount == null ? '' : fromCents(row.amount) }), skip: h('input', { type: 'checkbox' }) }
    ask(title, [row.written ? h('div', { class: 'cropbox' }, crop(row, true)) : row.text && h('pre', {}, row.text), h('div', { class: 'fields' }, field('Date', 'r-d', f.date), field('Who', 'r-w', f.who), field('Amount', 'r-a', f.amount)), h('p', { class: 'sub' }, 'Minus means money out. This changes only how the document is read, and is remembered if it is read again.'), row.line != null && [h('p', {}, h('label', {}, f.skip, ' This isn’t a real transaction, leave it out')), h('p', {}, h('button', { type: 'button', class: 'link', onclick: () => { $('#dialog').close(); app.go('readrule', { source_id: id, line: row.line }) } }, 'Make a rule for lines like this'))]], action, async () => {
      const amount = toCents(f.amount.value); if (!f.skip.checked && !amount) throw new Error('Write the amount like -12.50.')
      await post(`/sources/${id}/rows`, f.skip.checked ? { line: row.line, part: row.part || 0, skip: true } : { line: row.line ?? null, part: row.part || 0, from_line: row.from_line ?? null, section: x.key, date: f.date.value, merchant: f.who.value.trim(), amount }); await app.refresh(); toast('Corrected')
    })
  }
  const clue = k => k.kind === 'extra' ? h('li', {}, `${k.merchant} on ${k.date}, ${plain(k.amount, cur)}, may not be a transaction: without it, the statement adds up. `, h('button', { onclick: () => send('/rows', 'POST', { line: k.line, part: k.part || 0, skip: true }, 'Left out') }, 'Leave it out'), ' ', h('button', { onclick: () => app.go('readrule', { source_id: id, line: k.line }) }, 'Make a rule for lines like this')) : k.kind === 'ruled' ? h('li', {}, `${k.merchant}, ${plain(Math.abs(k.amount), cur)}, was left out by the rule “${k.name}” and has exactly that amount. `, h('button', { onclick: () => putBack(app, id, { ...k, text: k.merchant }, k.amount) }, 'It is a transaction')) : k.kind === 'turn' ? h('li', {}, `${k.merchant} on ${k.date} may have gone the other way. `, h('button', { onclick: () => send('/rows', 'POST', { line: k.line, part: k.part || 0, date: k.date, merchant: k.merchant, amount: k.amount }, 'Turned around') }, `Make it ${plain(k.amount, cur)}`))
    : k.kind === 'add' ? h('li', {}, `${k.merchant}, ${plain(k.amount, cur)} on ${k.date}. ${k.text}. `, h('button', { onclick: () => fix(k, 'Add this row', 'Add row') }, 'Add it'))
    : h('li', {}, `${k.amount ? 'This line has exactly that amount and wasn’t read as a row' : 'Line with a date and an amount that wasn’t read'}: `, h('span', { class: 'ink' }, k.text), ' ', h('button', { onclick: () => fix({ from_line: k.line, amount: k.amount, text: k.text, merchant: '' }, 'Add this row', 'Add row') }, 'Add it'))
  const status = i => {
    if (i.status === 'rejected') return h('span', { class: 'sub' }, 'Rejected')
    if (i.held_for) return h('button', { class: 'link warn', onclick: () => app.go('review', { tab: 'look' }) }, 'Maybe a duplicate')
    const good = i.status === 'confirmed'
    return h('button', { class: `pass ${good ? 'good' : i.accepted ? 'fine' : ''}`, 'aria-pressed': String(good), title: good ? 'You marked this as good. Click to take it back' : i.accepted ? `${i.accepted}. Click to mark it good yourself` : 'Click to mark as good',
      onclick: () => app.act(() => good ? post(`/items/${i.id}/reopen`) : post('/confirm', { ids: [i.id] }), good ? 'No longer marked as good' : `${i.doc_merchant} is good`) }, good ? '✓ Good' : i.accepted ? '✓ Amount proven' : i.unsure && !i.also ? 'In or out? Check' : 'Not confirmed')
  }
  const moved = test => x.items.reduce((n, i) => test(i.doc_amount) ? n + i.doc_amount : n, 0)
  /** One stated balance, and whether the statement next to this one says the same. */
  const end = (title, b, by, side) => {
    const link = by && h('button', { class: 'link', onclick: () => app.go('document', by.source_id) }, by.name), says = side === 'before' ? 'closed' : 'opened'
    return h('div', { class: 'end' }, h('h2', {}, title), h('b', { class: 'sum' }, b ? (debt ? `${plain(Math.abs(b.amount), cur)}${b.amount < 0 ? ' owed' : ''}` : plain(b.amount, cur)) : 'Not found'), b && h('small', { class: 'sub' }, `on ${b.as_of}`),
      !b || !x.account_id ? '' : !by && side === 'after' && x.closed_on ? h('p', { class: 'goodtext' }, `✓ The account closed on ${x.closed_on}, so none comes after`) : !by ? h('p', { class: 'sub' }, `No statement ${side === 'before' ? 'before' : 'after'} this one yet`)
        : by.agrees ? h('p', { class: 'goodtext' }, `✓ ${side === 'before' ? 'Previous' : 'Next'} statement agrees: `, link)
          : by.agrees === false ? h('p', { class: 'warn' }, '✗ ', link, ` ${says} with ${plain(by.amount, cur)} on ${by.as_of}`)
            : h('p', { class: 'sub' }, `? Nearest is `, link, `, which ${says} on ${by.as_of}. One in between may be missing.`))
  }
  const copies = x.items.some(i => i.role === 'copy'), both = x.items.filter(i => i.also), only = x.items.length - both.length, files = [...new Set(both.map(i => i.also))]
  return h('section', { class: many ? 'part' : '' }, many && h('h2', { class: 'partname' }, x.label),
    (statement || x.account_id) && h('div', { class: 'fields' }, field('Account', `d-a${x.key || ''}`, acct), x.expected ? [h('span'), h('small', { class: 'sub' }, 'Expected from the document. ', h('button', { onclick: () => place(x.account_id) }, 'That’s right'))] : '',
      statement && x.account_id && [h('span'), h('div', {}, d.identified.filter(a => a.key === x.key || a.key === null).map(a => byRule(app, a, 'Recognized by the rule')), !d.identified.some(a => a.key === x.key) && h('button', { class: 'link why', onclick: () => app.go('readrule', { source_id: id, section: x.key }) }, 'Recognize this account by a rule'))]),
    x.investing && !x.stated.length && !x.account_id && h('p', { class: 'warn' }, 'Choose an account, or add one, so this can be shown under Investments.'),
    statement && !copies && (!x.investing || x.stated.length > 0) && [h('div', { class: 'ends' },
        end('Opening balance', x.stated.length > 1 && x.stated[0], x.beside.before, 'before'),
        !x.investing && h('div', { class: 'end' }, h('h2', {}, 'In between'), h('b', { class: 'sum' }, c ? plain(c.rows, cur) : plain(moved(() => true), cur)), h('small', { class: 'sub' }, `${plain(moved(a => a > 0), cur)} in, ${plain(Math.abs(moved(a => a < 0)), cur)} out, ${x.items.length} row${x.items.length === 1 ? '' : 's'}`),
          c && h('p', { class: c.off ? 'warn' : 'goodtext' }, c.off ? `✗ Off by ${plain(Math.abs(c.off), cur)}` : '✓ Leads exactly to the closing balance')),
        end('Closing balance', last, x.beside.after, 'after')),
      x.closing && h('div', { class: 'offer' }, h('p', {}, `Did ${x.account} close? `, h('span', { class: 'sub' }, `It looks so: ${x.closing.why.join('; ')}.`)), h('div', { class: 'head' }, closingButtons(app, x.closing))),
      h('p', { class: 'sub' }, h('button', { class: 'link', onclick: balances }, x.stated.length ? 'Correct the balances' : 'Type in the balances'),
        now?.estimate != null && [`. ${now.name} now: `, amt(now.estimate, cur, { confirmed: 'ink', unconfirmed: 'pencil', estimate: 'guess' }[now.trust]), ` (${plain(now.anchor.amount, cur)} on ${now.anchor.as_of}${now.since_count ? `, plus ${now.since_count} later item(s)` : ''})`]),
      c?.off ? h('div', {}, h('h2', {}, 'What could explain it'), x.clues.length ? h('ul', {}, x.clues.map(clue)) : h('p', {}, 'No single row explains it. Compare the rows below with the printed ones, and check that every page is about this account.')) : '',
      !x.account_id && h('p', { class: 'warn' }, 'Choose an account, so these balances can be used.')],
    x.investing?.holdings.length > 0 && [h('h2', {}, `Held on ${x.investing.holdings[0].as_of}`), holdingsTable(x.investing.holdings)],
    x.investing?.trades.length > 0 && [h('h2', {}, 'What happened in it'), tradesTable(x.investing.trades), h('p', { class: 'sub' }, 'Shown under Investments. None of it counts as spending or income.')],
    copies && h('p', { class: 'sub' }, 'Where a statement has the same row, this adds only its category. Where no statement reaches, it adds the row itself.'),
    x.items.length > 0 && [h('div', { class: 'head' }, h('h2', {}, statement ? 'Transactions' : 'What it adds and confirms'), statement && h('button', { onclick: () => fix({}, 'Add a row that was missed', 'Add row') }, 'Add a missed row')),
      h('p', {}, [both.length && `${both.length} confirm items also in ${files.length > 3 ? 'other documents' : files.join(', ')}.`, only && `${only} ${only === 1 ? 'is' : 'are'} only in this document.`].filter(Boolean).join(' ')),
      table(['Date', 'As written', 'Also in', 'Category', 'Status', '>Amount', ...(many ? ['Account'] : []), 'In the document'], x.items.map(i => {
        const part = many && pick(d.sections.map(y => ({ id: y.key, name: y.account || y.label })), x.key)
        if (part) { part.setAttribute('aria-label', `Account for ${i.doc_merchant}`); part.onchange = () => send('/rows', 'POST', { line: i.line, part: i.part || 0, section: part.value }, 'Moved to the other account') }
        return h('tr', {}, h('td', { class: 'nowrap' }, i.doc_date), h('td', {}, h('button', { class: 'link', onclick: () => app.go('review', { kind: 'item', id: i.id }) }, i.doc_merchant), i.way_by && byRule(app, i.way_by, i.way_by.does === 'in' ? 'Money in, by the rule' : 'Money out, by the rule')), h('td', {}, i.also || h('span', { class: 'sub' }, 'Only here')),
          h('td', {}, categoryBox(app, i.category, ['user', 'rule'].includes(i.category_by), name => app.act(() => post('/bulk', { ids: [i.id], set: { category: name } }), `${i.doc_merchant} set to ${name}`)), i.category_by !== 'user' && whyLine(app, i.why)),
          h('td', {}, status(i)), h('td', { class: 'r' }, amt(i.doc_amount, i.currency, i.accepted || i.status === 'confirmed' ? 'ink' : 'pencil')), many && h('td', { class: 'acct' }, i.added ? '' : part),
          h('td', { class: 'print' }, i.line != null && !i.added && statement ? h('button', { class: 'cropbtn', title: 'Click to correct this row', onclick: () => fix({ line: i.line, page: i.page, part: i.part, written: i.written, date: i.doc_date, merchant: i.doc_merchant, amount: i.doc_amount }, 'Correct this row', 'Save') }, crop(i)) : i.added ? h('span', { class: 'sub' }, 'Added by you. ', h('button', { class: 'link', onclick: () => send(`/rows?added=${i.added}`, 'DELETE', null, 'Row removed') }, 'Remove it')) : crop(i)))
      }))],
    x.elsewhere.length > 0 && [h('h2', { class: 'warn' }, `In the account after ${x.check.from} and up to ${x.check.to}, but not on this document`), table(['Date', 'Who', '>Amount'], x.elsewhere.map(i => h('tr', { class: 'go', onclick: () => app.go('review', { kind: 'item', id: i.id }) }, h('td', {}, i.posted), h('td', {}, h('button', { class: 'link' }, i.merchant)), h('td', { class: 'r' }, amt(i.amount, i.currency, trustOf(i))))))])
}

export async function categoriesView(app) {
  const form = c => {
    const groups = app.status.categories.filter(x => !x.parent).map(x => x.name)
    const f = { name: h('input', { required: true, value: c?.name || '' }), parent: pick(groups, c?.parent || '', 'Its own group'), kind: pick(Object.entries(KINDS).map(([id, name]) => ({ id, name })), c?.kind || 'expense'), need: pick(Object.entries(NEEDS).filter(([k]) => k).map(([id, name]) => ({ id, name })), c?.need || '', 'Doesn’t apply'),
      access: pick(Object.entries(app.status.access).filter(([k]) => !['now', 'owed'].includes(k)).map(([id, name]) => ({ id, name })), c?.access || '', 'Isn’t put aside') }
    if (c) f.parent.disabled = true
    ask(c ? `Change ${c.name}` : 'Add a category', [h('div', { class: 'fields' }, field('Name', 'c-n', f.name), field('Group', 'c-g', f.parent), field('Counts as', 'c-k', f.kind), field('How necessary', 'c-w', f.need), field('Money put aside', 'c-a', f.access)), h('p', { class: 'sub' }, '“Money put aside” is for money that leaves for a place that isn’t an account here: how soon could you use it again? Where it stands adds it up.')], c ? 'Save' : 'Add category', async () => {
      await api(c ? `/categories/${c.id}` : '/categories', { method: c ? 'PATCH' : 'POST', body: { name: f.name.value.trim(), parent: f.parent.value || null, kind: f.kind.value, need: f.need.value, access: f.access.value || null } }); await app.refresh()
    })
  }
  return [h('div', { class: 'head' }, h('h1', {}, 'Categories'), h('span', { class: 'grow' }), h('button', { onclick: () => form() }, 'Add a category')), h('p', { class: 'sub' }, 'Dimmed ones haven’t been used yet. They can still be chosen everywhere.'),
    h('div', { class: 'cats' }, [...groupsOf(app.status.categories)].map(([name, list]) => h('section', {}, h('h2', { class: list.some(c => c.used) ? '' : 'idle' }, name, ' ', list[0].kind && kindTag(list[0].kind)), h('ul', { class: 'plain' }, list.map(c => h('li', { class: c.used ? '' : 'idle' }, c.id ? h('button', { class: 'link', onclick: () => form(c) }, c.parent ? c.name : `${c.name} (general)`) : c.name, h('span', { class: 'sub' }, [c.used && ` ${c.used}`, c.need && ` ${NEEDS[c.need]}`].filter(Boolean).join(', '))))))))]
}
