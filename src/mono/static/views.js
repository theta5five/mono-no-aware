// Every screen except the review desk.
import { amt, api, ask, categorySelect, distance, field, fromCents, groupsOf, h, kindTag, KINDS, NEEDS, pick, plain, post, svg, toCents, today, toast, trustOf, when } from './lib.js'

export const showItemsOf = source_id => Object.assign(state, { level: 'item', source_id, account_id: null, find: null, start: null, end: null, category: null, trust: 'all', sel: new Set() })
const LEVELS = [['month', 'Months'], ['category', 'Categories'], ['item', 'Purchases'], ['line', 'Receipt lines']]
const state = { level: 'month', trust: 'all', start: null, end: null, category: null, currency: null, sel: new Set(), source_id: null, account_id: null, find: null }
const groupTrust = r => r.rough ? 'guess' : r.unconfirmed_count ? 'pencil' : 'ink'
const table = (heads, rows) => h('div', { class: 'scroll' }, h('table', {}, h('thead', {}, h('tr', {}, heads.map(x => typeof x === 'string' ? h('th', { class: x.startsWith('>') && 'r' }, x.replace('>', '')) : h('th', {}, x)))), h('tbody', {}, rows)))
const seg = (options, value, set, label) => h('div', { class: 'seg', role: 'group', 'aria-label': label }, options.map(([k, t]) => h('button', { 'aria-pressed': String(k === value), onclick: () => set(k) }, t)))
const empty = (title, text, ...more) => h('div', { class: 'empty' }, h('h1', {}, title), h('p', {}, text), ...more)

export const stepLevel = n => { const at = LEVELS.findIndex(l => l[0] === state.level) + n; if (LEVELS[at]) { state.level = LEVELS[at][0]; state.category = null; return true } }

export async function ledgerView(app) {
  const set = patch => { Object.assign(state, patch); app.redraw() }
  const params = new URLSearchParams(Object.entries({ level: state.level, trust: state.trust, start: state.start, end: state.end, currency: state.currency, source_id: state.source_id, account_id: state.account_id, find: state.find }).filter(([, v]) => v != null && v !== ''))
  const [d, sources] = await Promise.all([api('/ledger?' + params), api('/sources')]), cur = d.currency, rows = state.category ? d.rows.filter(r => r.category === state.category) : d.rows, s = d.summary
  const open = r => app.go('review', { kind: 'item', id: r.item_id ?? r.id })
  const body = {
    month: () => table(['Month', '>Income', '>Spent', '>Saved', '>Left over', 'Taken as true'], rows.map(r => h('tr', { class: 'go', onclick: () => set({ level: 'category', start: r.month + '-01', end: lastDay(r.month) }) },
      h('td', {}, h('button', { class: 'link' }, r.month)), h('td', { class: 'r' }, amt(r.in, cur, groupTrust(r))), h('td', { class: 'r' }, amt(r.out, cur, groupTrust(r))), h('td', { class: 'r' }, amt(r.saved, cur, groupTrust(r))), h('td', { class: 'r' }, amt(r.total, cur, groupTrust(r))), h('td', {}, meter(r))))),
    category: () => table(['Category', 'Group', 'Kind', '>Total', '>Lines', 'Taken as true'], rows.map(r => h('tr', { class: 'go', onclick: () => set({ level: 'line', category: r.category }) },
      h('td', {}, h('button', { class: 'link' }, r.category)), h('td', { class: 'sub' }, r.group === r.category ? '' : r.group), h('td', {}, kindTag(r.kind), r.need && h('span', { class: 'sub' }, ' ' + NEEDS[r.need])), h('td', { class: 'r' }, amt(r.total, cur, groupTrust(r))), h('td', { class: 'r' }, r.count), h('td', {}, meter(r))))),
    item: () => table([h('input', { type: 'checkbox', 'aria-label': 'Select all shown', checked: rows.length > 0 && rows.every(r => state.sel.has(r.id)), onchange: e => { rows.forEach(r => e.target.checked ? state.sel.add(r.id) : state.sel.delete(r.id)); app.redraw() } }), 'Date', 'Who', 'Category', 'Kind', 'Account', '>Documents', '>Amount'], rows.map(r => h('tr', { class: 'go', onclick: () => open(r) },
      h('td', { onclick: e => e.stopPropagation() }, h('input', { type: 'checkbox', class: 'tick', 'aria-label': `Select ${r.merchant}`, checked: state.sel.has(r.id), onchange: e => { e.target.checked ? state.sel.add(r.id) : state.sel.delete(r.id); drawBar() } })),
      h('td', {}, r.date), h('td', {}, h('button', { class: 'link' }, r.merchant)), h('td', { class: r.sorted ? '' : 'sub', title: r.sorted ? '' : 'Suggested, not checked by you' }, r.category), h('td', {}, kindTag(r.kind)), h('td', {}, r.account || ''), h('td', { class: 'r' }, r.documents), h('td', { class: 'r' }, amt(r.amount, cur, trustOf(r)))))),
    line: () => table(['Date', 'What', 'Where', 'Category', '>Amount'], rows.map(r => h('tr', { class: 'go', onclick: () => open(r) },
      h('td', {}, r.date), h('td', { class: r.id ? '' : 'sub' }, (r.quantity ? `${r.quantity} × ` : '') + r.description), h('td', {}, h('button', { class: 'link' }, r.merchant)), h('td', {}, r.category), h('td', { class: 'r' }, amt(r.amount, cur, trustOf(r)))))),
  }
  state.sel = new Set(state.level === 'item' ? rows.filter(r => state.sel.has(r.id)).map(r => r.id) : [])
  const bar = h('div', { class: 'selbar', hidden: true }), drawBar = () => {
    const ids = [...state.sel], n = ids.length, send = (body, said) => app.act(() => post('/bulk', { ids, ...body }), said, () => state.sel.clear())
    bar.hidden = !n
    const cat = categorySelect(app, '', 'Set category…'), acc = pick(app.status.accounts, '', 'Set account…'), what = pick(app.status.assets, '', 'Set what it’s for…')
    cat.setAttribute('aria-label', 'Set category'); acc.setAttribute('aria-label', 'Set account'); what.setAttribute('aria-label', 'Set what it’s for')
    cat.onchange = () => cat.value && send({ set: { category: cat.value } }, `${n} set to ${cat.value}`)
    acc.onchange = () => acc.value && send({ set: { account_id: +acc.value } }, `Account set on ${n}`)
    what.onchange = () => what.value && send({ set: { asset_id: +what.value } }, `Set on ${n}`)
    bar.replaceChildren(h('b', {}, `${n} selected`), cat, acc, app.status.assets.length ? what : '', h('button', { onclick: () => send({ confirm: true }, `Confirmed ${n}`) }, 'Confirm'),
      rows.filter(r => state.sel.has(r.id)).every(r => r.status === 'confirmed') ? h('button', { onclick: () => shareItems(app) }, 'Share') : '', h('button', { class: 'link', onclick: () => { state.sel.clear(); app.redraw() } }, 'Clear'))
  }
  drawBar()
  const from = pick(sources.map(x => ({ id: x.id, name: x.name })), state.source_id, 'Any document'), acct = pick([{ id: 0, name: 'No account' }, ...app.status.accounts], state.account_id, 'Any account'), find = h('input', { type: 'search', placeholder: 'Find by name', value: state.find || '', 'aria-label': 'Find by name' })
  from.setAttribute('aria-label', 'From document'); acct.setAttribute('aria-label', 'In account')
  from.onchange = () => set({ source_id: from.value || null, level: 'item' }); acct.onchange = () => set({ account_id: acct.value === '' ? null : acct.value }); find.onchange = () => set({ find: find.value.trim() || null, level: 'item' })
  return [h('div', { class: 'head' }, h('h1', {}, 'Ledger'), seg(LEVELS, state.level, level => set({ level, category: null }), 'Level of detail'),
      h('span', { class: 'grow' }), seg([['all', 'Everything'], ['confirmed', 'True only']], state.trust, trust => set({ trust }), 'Which items'), h('button', { onclick: () => typeItem(app) }, 'Type one in')),
    h('div', { class: 'head' }, h('label', {}, 'From ', h('input', { type: 'date', value: state.start || '', onchange: e => set({ start: e.target.value }) })), h('label', {}, 'to ', h('input', { type: 'date', value: state.end || '', onchange: e => set({ end: e.target.value }) })),
      from, acct, find, (state.start || state.end || state.category || state.source_id || state.account_id != null || state.find) && h('button', { class: 'link', onclick: () => set({ start: null, end: null, category: null, source_id: null, account_id: null, find: null }) }, 'Clear filters'), state.category && h('span', {}, `Only ${state.category}`),
      (d.other_currencies.length || state.currency) && pickCurrency(d, set)),
    h('div', { class: 'sum' }, h('span', {}, 'Out ', amt(s.out, cur, groupTrust(s))), h('span', {}, 'In ', amt(s.in, cur, groupTrust(s))), h('span', { class: 'sub' }, `${s.count - s.unconfirmed_count} of ${s.count} taken as true`),
      d.held > 0 && h('button', { class: 'link warn', onclick: () => app.go('review') }, `${d.held} possible duplicate${d.held > 1 ? 's' : ''} left out`)),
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
export function accountForm(app, a) {
  const f = { name: h('input', { value: a?.name || '', required: true }), type: pick(TYPES, a?.type || 'checking'), currency: h('input', { value: a?.currency || app.status.currency, maxlength: 3 }) }
  ask(a ? `Edit ${a.name}` : 'Add an account', h('div', { class: 'fields' }, field('Name', 'a-n', f.name), field('Type', 'a-t', f.type), field('Currency', 'a-c', f.currency)), a ? 'Save' : 'Add account', async () => {
    await api(a ? `/accounts/${a.id}` : '/accounts', { method: a ? 'PATCH' : 'POST', body: { name: f.name.value.trim(), type: f.type.value, currency: f.currency.value.toUpperCase() } }); await app.refresh()
  })
}
export async function accountsView(app) {
  const list = await api('/accounts'), by = {}
  list.filter(a => a.estimate != null).forEach(a => (by[a.currency] ??= []).push(a))
  const why = a => !a.anchor ? 'No balance yet. Add a statement or type the current amount.' :
    (a.anchor.basis === 'manual' ? `You typed ${plain(a.anchor.amount, a.currency)} for ${a.anchor.as_of}` : `${a.anchor.source_name} says ${plain(a.anchor.amount, a.currency)} on ${a.anchor.as_of}${a.anchor.status === 'confirmed' ? ', confirmed' : ', not confirmed'}`) +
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
    list.length ? table(['Account', '>Now', 'Based on', 'Last activity', ''], list.map(a => h('tr', {}, h('td', {}, h('button', { class: 'link', onclick: () => accountForm(app, a) }, a.name)), h('td', { class: 'r' }, amt(a.estimate, a.currency, cls[a.trust])), h('td', {}, why(a), chainOf(a)), h('td', {}, a.last_activity || ''), h('td', {}, h('button', { onclick: () => typeIn(a) }, 'Type current amount')))))
      : empty('No accounts yet', 'OFX and QFX files create their account for you. For CSV files, add the account first and choose it when you upload.')]
}

function chainOf(a) {
  if (!a.chain.length) return ''
  const broken = a.chain.filter(s => s.state === 'gap').length, good = a.chain.filter(s => s.state === 'proven').length
  const says = { proven: () => 'Adds up', agrees: () => 'Agrees with what you typed', gap: s => `Off by ${plain(Math.abs(s.gap), a.currency)}`, estimate: s => `Differs from the typed amount by ${plain(Math.abs(s.gap), a.currency)}` }
  return h('details', {}, h('summary', { class: broken ? 'warn' : 'sub' }, broken ? `${broken} of ${a.chain.length} stretch(es) don't add up` : good ? 'Balances add up' : 'Checked against typed amounts'),
    table(['From', 'To', '>Items', '>Expected', '>Stated', ''], a.chain.map(s => h('tr', {}, h('td', {}, s.from.as_of), h('td', {}, s.to.as_of), h('td', { class: 'r' }, s.count), h('td', { class: 'r' }, plain(s.expected, a.currency)), h('td', { class: 'r' }, plain(s.to.amount, a.currency)), h('td', { class: s.state === 'gap' && 'warn' }, says[s.state](s))))))
}

export function assetForm(app) {
  const f = { kind: pick([{ id: 'car', name: 'Car' }, { id: 'house', name: 'House' }, { id: 'other', name: 'Something else' }], 'car'), name: h('input', { required: true, placeholder: 'Civic' }), unit: pick([{ id: 'mi', name: 'Miles' }, { id: 'km', name: 'Kilometres' }], 'mi') }
  ask('Track costs for', h('div', { class: 'fields' }, field('Kind', 's-k', f.kind), field('Name', 's-n', f.name), field('Distance', 's-u', f.unit)), 'Add', async () => { await post('/assets', { kind: f.kind.value, name: f.name.value.trim(), distance_unit: f.unit.value }); await app.refresh() })
}
export async function assetsView(app) {
  const list = await api('/assets'), cur = app.status.currency
  const odo = a => { const f = { at: h('input', { type: 'date', value: today() }), value: h('input', { inputmode: 'decimal', required: true }) }; ask(`Odometer for ${a.name}`, h('div', { class: 'fields' }, field('Date', 'o-d', f.at), field(`Reading (${a.distance_unit})`, 'o-v', f.value)), 'Add reading', async () => { await post(`/assets/${a.id}/odometer`, { at: f.at.value, value: Number(f.value.value.replace(/,/g, '')) }); await app.refresh() }) }
  const ahead = await Promise.all(list.map(a => api(`/forecast?months=3&asset_id=${a.id}`)))
  return [h('div', { class: 'head' }, h('h1', {}, 'Car, house and other'), h('span', { class: 'grow' }), h('button', { onclick: () => assetForm(app) }, 'Add one')),
    list.length ? list.map((a, n) => h('section', {}, h('div', { class: 'head' }, h('h2', {}, a.name), h('span', {}, 'Spent ', amt(a.summary.out, cur, groupTrust(a.summary))),
        a.cost_per_distance && h('span', {}, `${plain(a.cost_per_distance.cents, cur)} per ${a.distance_unit} over ${a.cost_per_distance.distance.toLocaleString()} ${a.distance_unit}${a.cost_per_distance.confirmed ? '' : ', not all confirmed'}`),
        ahead[n].ready && h('span', {}, 'Next full month ', amt(-ahead[n].months[1].expected, cur, 'guess')), h('span', { class: 'grow' }), a.kind === 'car' && h('button', { onclick: () => odo(a) }, 'Add odometer reading')),
      a.categories.length ? table(['Category', '>Total', '>Items', 'Confirmed'], a.categories.map(c => h('tr', {}, h('td', {}, c.category), h('td', { class: 'r' }, amt(c.total, cur, groupTrust(c))), h('td', { class: 'r' }, c.count), h('td', {}, meter(c))))) : h('p', {}, `No costs yet. In Review, set “For” to ${a.name} on anything that belongs to it.`),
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
export async function forecastView(app) {
  const f = await api(`/forecast?months=6&trust=${fTrust}`), cur = app.status.currency
  const head = h('div', { class: 'head' }, h('h1', {}, 'Forecast'), seg([['all', 'Learn from everything'], ['confirmed', 'Confirmed only']], fTrust, t => { fTrust = t; app.redraw() }, 'What to learn from'))
  if (!f.ready) return [head, empty('Not enough to go on', f.why)]
  const notes = [`Learned from ${f.learned_from.length} full month(s), ${f.learned_from[0]} to ${f.learned_from.at(-1)}.`, f.unconfirmed_share && `${Math.round(f.unconfirmed_share * 100)}% of those items aren't confirmed.`, f.estimated_accounts.length && `Starting balance isn't fully confirmed for ${f.estimated_accounts.join(', ')}.`, f.missing_accounts.length && `${f.missing_accounts.join(', ')} left out: no balance.`].filter(Boolean).join(' ')
  const name = m => m.partial ? `rest of ${m.month}` : m.month
  return [head, h('p', { class: 'sub' }, notes),
    f.opening != null ? h('section', {}, h('h2', {}, 'Cash after cards, month by month'), chart(f, cur)) : h('p', {}, 'Add a balance to an account to see where your cash is heading.'),
    h('section', {}, h('h2', {}, 'Each month'), table(['Month', '>Repeating', '>Expected net', '>Worst seen', '>Best seen', '>Balance'], f.months.map(m => h('tr', {}, h('td', {}, name(m)), [m.fixed, m.expected, m.low, m.high, m.balance].map(v => h('td', { class: 'r' }, amt(v, cur, 'guess'))))))),
    h('section', {}, h('h2', {}, 'Repeating'), f.recurring.length ? table(['Who', 'How often', 'Next', '>Amount', '>Seen'], f.recurring.map(r => h('tr', {}, h('td', {}, r.merchant), h('td', {}, r.cadence), h('td', {}, r.next), h('td', { class: 'r' }, amt(r.amount, cur, r.confirmed ? 'ink' : 'pencil')), h('td', { class: 'r' }, r.seen)))) : h('p', {}, 'Nothing has repeated three times on a steady schedule yet.')),
    h('section', {}, h('h2', {}, 'Everything else, per month'), table(['Category', '>Average', '>Worst month', '>Best month'], f.categories.map(c => h('tr', {}, h('td', {}, c.category), [c.expected, c.worst, c.best].map(v => h('td', { class: 'r' }, amt(v, cur, 'guess')))))))]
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
  return h('div', { class: 'chart' }, pic, tip, h('p', { class: 'sub' }, 'Line: average month. Shaded: if every month were your best or worst so far.'))
}

export async function documentsView(app) {
  const list = await api('/sources'), old = list.filter(s => s.outdated)
  const remove = s => {
    const never = h('input', { type: 'checkbox' })
    ask(`Remove ${s.name}?`, [h('p', {}, (s.kept ? 'Deletes the copy kept here' : 'Forgets this file') + ' and every unconfirmed item that came only from it. This can’t be undone. Your own file isn’t touched.'), h('p', {}, h('label', {}, never, ' Don’t add this file again'))], 'Remove', async () => { await api(`/sources/${s.id}?never_again=${never.checked}`, { method: 'DELETE' }); await app.refresh() })
  }
  const again = async files => {
    let changed = 0, failed = 0
    for (const s of files) { toast(`Reading ${s.name} again…`); try { const r = await post(`/sources/${s.id}/reread`); changed += r.replaced + r.new + r.matched + r.gone } catch (e) { failed++; if (files.length === 1) return app.fail(e) } }
    await app.refresh(); toast([changed ? `${changed} entries changed. Nothing you confirmed was altered.` : 'Read again. Nothing changed.', failed && `${failed} couldn’t be read.`].filter(Boolean).join(' '))
  }
  return [h('div', { class: 'head' }, h('h1', {}, 'Documents'), h('span', { class: 'grow' }), h('button', { class: 'primary', onclick: app.addFiles }, 'Add files')),
    old.length > 0 && h('p', {}, `The app can now read more from ${old.length} of these. `, h('button', { onclick: () => again(old) }, 'Read them again')),
    list.length ? table(['Name', 'Kind', 'About', 'Account or thing', '>Entries', ''], list.map(s => h('tr', {}, h('td', {}, h('button', { class: 'link', onclick: () => app.go('document', s.id) }, s.name), !s.kept && h('div', { class: 'sub' }, `Left in place: ${s.at_path || 'not found any more'}`), s.note && h('div', { class: s.status === 'unread' ? 'warn' : 'sub' }, s.note)), h('td', {}, s.kind), h('td', {}, when(s.occurred_at)), h('td', {}, [s.account, s.asset].filter(Boolean).join(', ') || (s.kind === 'statement' && h('button', { class: 'link warn', onclick: () => app.go('document', s.id) }, 'Choose account'))), h('td', { class: 'r' }, s.records), h('td', {}, h('div', { class: 'pair' }, h('button', { onclick: () => again([s]) }, 'Read again'), h('button', { onclick: () => remove(s) }, 'Remove'))))))
      : empty('No documents yet', 'Drop files anywhere on this page. Files you add are copied. To leave files where they are, add their folder in Settings.')]
}

const CARE = [['location', 'Where things happened', 'Off: places in photos, tracks and car logs are not stored from now on.'], ['receipt', 'Receipts', 'Off: purchases without a receipt are not pointed out.'],
  ['account', 'Accounts', 'Off: items without an account are not pointed out.'], ['asset', 'What each purchase was for', 'On: items not tied to your car, house or other thing are pointed out.']]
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

// One document: what it adds, what it confirms, and whether it adds up.
export async function documentView(app, id) {
  const d = await api(`/sources/${id}/document`), s = d.source, cur = s.currency || app.status.currency, now = s.account_id && (await api('/accounts')).find(a => a.id === s.account_id)
  const acct = pick(app.status.accounts, s.account_id, 'Choose an account'), sure = h('input', { type: 'checkbox', id: 'd-t', checked: !!s.trusted })
  const change = async (body, said) => { try { toast('Working…'); await api(`/sources/${id}`, { method: 'PATCH', body }); await app.refresh(); toast(said) } catch (e) { app.fail(e) } }
  acct.onchange = () => acct.value && change({ account_id: +acct.value }, 'Account set. Matches and balances were worked out again.')
  sure.onchange = () => change({ trusted: sure.checked }, sure.checked ? 'Marked as accurate' : 'No longer marked as accurate')
  const both = d.items.filter(i => i.also), only = d.items.length - both.length, names = [...new Set(both.flatMap(i => i.also.split(',')))]
  const debt = ['credit', 'loan'].includes(s.account_type), c = d.check, first = d.stated[0], last = d.stated.at(-1)
  const balances = () => {
    const show = b => b ? fromCents(debt ? -b.amount : b.amount) : '', two = d.stated.length > 1
    const f = { od: h('input', { type: 'date', value: two ? first.as_of : '' }), o: h('input', { inputmode: 'decimal', value: two ? show(first) : '' }), cd: h('input', { type: 'date', required: true, value: last?.as_of || s.occurred_at?.slice(0, 10) || '' }), c: h('input', { inputmode: 'decimal', required: true, value: show(last) }) }
    ask('Balances on this statement', [h('p', {}, `Copy them from the statement${debt ? ', as amounts owed' : ''}. The opening date is the day before the statement starts.`), h('div', { class: 'fields' }, field('Opening date', 'b-od', f.od), field('Opening', 'b-o', f.o), field('Closing date', 'b-cd', f.cd), field('Closing', 'b-c', f.c))], 'Save balances', async () => {
      const o = f.o.value.trim() ? toCents(f.o.value) : undefined, e = toCents(f.c.value), sign = debt ? -1 : 1
      if (e == null || o === null) throw new Error('Write the balances like 1234.50.')
      await api(`/sources/${id}/balances`, { method: 'PUT', body: { closing_date: f.cd.value, closing: e * sign, ...(o !== undefined && { opening: o * sign, opening_date: f.od.value || null }) } }); await app.refresh()
    })
  }
  const fix = (row, title, action) => {
    const f = { date: h('input', { type: 'date', required: true, value: row.date || last?.as_of || '' }), who: h('input', { required: true, value: row.merchant || '' }), amount: h('input', { required: true, inputmode: 'decimal', value: row.amount == null ? '' : fromCents(row.amount) }), skip: h('input', { type: 'checkbox' }) }
    ask(title, [row.text && h('pre', {}, row.text), h('div', { class: 'fields' }, field('Date', 'r-d', f.date), field('Who', 'r-w', f.who), field('Amount', 'r-a', f.amount)), h('p', { class: 'sub' }, 'Minus means money out. This changes only how the document is read, and is remembered if it is read again.'), row.line != null && h('p', {}, h('label', {}, f.skip, ' This isn’t a real transaction, leave it out'))], action, async () => {
      const amount = toCents(f.amount.value); if (!f.skip.checked && !amount) throw new Error('Write the amount like -12.50.')
      await post(`/sources/${id}/rows`, f.skip.checked ? { line: row.line, part: row.part || 0, skip: true } : { line: row.line ?? null, part: row.part || 0, from_line: row.from_line ?? null, date: f.date.value, merchant: f.who.value.trim(), amount }); await app.refresh(); toast('Corrected')
    })
  }
  const turn = async i => { try { await post(`/sources/${id}/rows`, { line: i.line, part: i.part || 0, date: i.date, merchant: i.merchant, amount: i.amount }); await app.refresh(); toast('Turned around') } catch (e) { app.fail(e) } }
  const clue = k => k.kind === 'turn' ? h('li', {}, `${k.merchant} on ${k.date} may have gone the other way. `, h('button', { onclick: () => turn(k) }, `Make it ${plain(k.amount, cur)}`))
    : k.kind === 'add' ? h('li', {}, `${k.merchant}, ${plain(k.amount, cur)} on ${k.date}. ${k.text}. `, h('button', { onclick: () => fix(k, 'Add this row', 'Add row') }, 'Add it'))
    : h('li', {}, `${k.amount ? 'This line has exactly that amount and wasn’t read as a row' : 'Line with a date and an amount that wasn’t read'}: `, h('span', { class: 'ink' }, k.text), ' ', h('button', { onclick: () => fix({ from_line: k.line, amount: k.amount, text: k.text, merchant: '' }, 'Add this row', 'Add row') }, 'Add it'))
  const say = i => i.status === 'confirmed' ? 'You confirmed it' : i.status === 'rejected' ? 'Rejected' : i.held_for ? 'Maybe a duplicate' : i.accepted ? 'Taken as true' : 'Not confirmed'
  return [h('div', { class: 'head' }, h('h1', {}, s.name), h('a', { href: `/api/sources/${id}/file`, target: '_blank' }, 'Open original'), h('span', { class: 'grow' }), h('button', { onclick: () => app.go('documents') }, 'All documents')),
    s.note && h('p', { class: s.status === 'unread' ? 'warn' : 'sub' }, s.note),
    d.items.length > 0 && h('div', { class: 'fields' }, field('Account', 'd-a', acct), h('label', { for: 'd-t' }, 'Accurate'), h('div', {}, sure, h('small', { class: 'sub' }, ' Take everything in it as true, unless something conflicts'))),
    s.kind === 'statement' && h('section', {}, h('div', { class: 'head' }, h('h2', {}, 'Does it add up?'), h('button', { onclick: balances }, d.stated.length ? 'Correct the balances' : 'Type in the balances')),
      c ? table(['', '>Amount'], [[`Opening, end of ${c.from}`, c.opening], [`${d.items.length} rows`, c.rows], [`Closing on ${c.to}`, c.closing]].map(([t, v]) => h('tr', {}, h('td', {}, t), h('td', { class: 'r' }, plain(v, cur))))) : h('p', {}, last ? `It states ${plain(last.amount, cur)} on ${last.as_of}, but no opening balance, so the rows can’t be checked.` : 'No balances were found in it.'),
      c && h('p', { class: c.off ? 'warn' : 'ink' }, c.off ? `The rows miss the closing balance by ${plain(Math.abs(c.off), cur)}. ` : 'The rows lead exactly from the opening to the closing balance.'),
      c?.off ? h('div', {}, h('h2', {}, 'What could explain it'), d.clues.length ? h('ul', {}, d.clues.map(clue)) : h('p', {}, 'No single row explains it. Compare the rows below with the original and correct any that differ.')) : '',
      now?.estimate != null && h('p', {}, `${now.name} now: `, amt(now.estimate, cur, { confirmed: 'ink', unconfirmed: 'pencil', estimate: 'guess' }[now.trust]), ` (${plain(now.anchor.amount, cur)} on ${now.anchor.as_of}${now.since_count ? `, plus ${now.since_count} later item(s)` : ''})`),
      !s.account_id && h('p', { class: 'warn' }, 'Choose an account above, so these balances can be used.')),
    d.items.length > 0 && h('section', {}, h('div', { class: 'head' }, h('h2', {}, 'What it adds and confirms'), h('button', { onclick: () => app.go('sort', { source_id: id }) }, 'Go through them one by one'), h('button', { onclick: () => { showItemsOf(id); app.go('ledger') } }, 'Edit them together'), s.kind === 'statement' && h('button', { onclick: () => fix({}, 'Add a row that was missed', 'Add row') }, 'Add a missed row'), d.corrections > 0 && h('button', { class: 'link', onclick: async () => { try { await api(`/sources/${id}/rows`, { method: 'DELETE' }); await app.refresh(); toast('Your corrections were removed') } catch (e) { app.fail(e) } } }, `Drop my ${d.corrections} correction(s)`)),
      h('p', {}, [both.length && `${both.length} confirm items also in ${names.join(', ')}.`, only && `${only} ${only === 1 ? 'is' : 'are'} only in this document.`].filter(Boolean).join(' ')),
      table(['Date', 'As written', 'Also in', 'Category', 'Status', '>Amount', ''], d.items.map(i => h('tr', { class: 'go', onclick: () => app.go('review', { kind: 'item', id: i.id }) }, h('td', {}, i.doc_date), h('td', {}, h('button', { class: 'link' }, i.doc_merchant)), h('td', {}, i.also || h('span', { class: 'sub' }, 'Only here')), h('td', {}, i.category), h('td', {}, i.unsure && !i.also ? h('span', { class: 'warn' }, 'Money in or out? Check it') : say(i)), h('td', { class: 'r' }, amt(i.doc_amount, i.currency, i.accepted || i.status === 'confirmed' ? 'ink' : 'pencil')), h('td', { onclick: e => e.stopPropagation() }, s.kind === 'statement' && i.line != null && !i.added && h('button', { class: 'link', onclick: () => fix({ line: i.line, part: i.part, date: i.doc_date, merchant: i.doc_merchant, amount: i.doc_amount }, 'Correct this row', 'Save') }, 'Correct')))))),
    d.elsewhere.length > 0 && h('section', {}, h('h2', { class: 'warn' }, 'In the account for these dates, but not on this document'), table(['Date', 'Who', '>Amount'], d.elsewhere.map(i => h('tr', { class: 'go', onclick: () => app.go('review', { kind: 'item', id: i.id }) }, h('td', {}, i.posted), h('td', {}, h('button', { class: 'link' }, i.merchant)), h('td', { class: 'r' }, amt(i.amount, i.currency, trustOf(i))))))),
    s.mime === 'application/pdf' && h('details', {}, h('summary', { class: 'sub' }, 'Show the document here'), h('iframe', { class: 'sheet', src: `/api/sources/${id}/file`, title: s.name, loading: 'lazy' }))]
}

export async function categoriesView(app) {
  const form = c => {
    const groups = app.status.categories.filter(x => !x.parent).map(x => x.name)
    const f = { name: h('input', { required: true, value: c?.name || '' }), parent: pick(groups, c?.parent || '', 'Its own group'), kind: pick(Object.entries(KINDS).map(([id, name]) => ({ id, name })), c?.kind || 'expense'), need: pick(Object.entries(NEEDS).filter(([k]) => k).map(([id, name]) => ({ id, name })), c?.need || '', 'Doesn’t apply') }
    if (c) f.parent.disabled = true
    ask(c ? `Change ${c.name}` : 'Add a category', h('div', { class: 'fields' }, field('Name', 'c-n', f.name), field('Group', 'c-g', f.parent), field('Counts as', 'c-k', f.kind), field('How necessary', 'c-w', f.need)), c ? 'Save' : 'Add category', async () => {
      await api(c ? `/categories/${c.id}` : '/categories', { method: c ? 'PATCH' : 'POST', body: { name: f.name.value.trim(), parent: f.parent.value || null, kind: f.kind.value, need: f.need.value } }); await app.refresh()
    })
  }
  return [h('div', { class: 'head' }, h('h1', {}, 'Categories'), h('span', { class: 'grow' }), h('button', { onclick: () => form() }, 'Add a category')), h('p', { class: 'sub' }, 'Dimmed ones haven’t been used yet. They can still be chosen everywhere.'),
    h('div', { class: 'cats' }, [...groupsOf(app.status.categories)].map(([name, list]) => h('section', {}, h('h2', { class: list.some(c => c.used) ? '' : 'idle' }, name, ' ', list[0].kind && kindTag(list[0].kind)), h('ul', { class: 'plain' }, list.map(c => h('li', { class: c.used ? '' : 'idle' }, c.id ? h('button', { class: 'link', onclick: () => form(c) }, c.parent ? c.name : `${c.name} (general)`) : c.name, h('span', { class: 'sub' }, [c.used && ` ${c.used}`, c.need && ` ${NEEDS[c.need]}`].filter(Boolean).join(', '))))))))]
}
