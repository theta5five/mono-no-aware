// Cars: loan, fuel, upkeep and cost per mile, with photos to read from. Projects: brewing and the like, with batches.
import { lines } from './chart.js'
import { ideaPart } from './idea.js'
import { amt, api, ask, field, fromCents, groupsOf, h, pick, plain, post, table, toCents, today } from './lib.js'

const input = (value, more = {}) => h('input', { value: value ?? '', ...more })
const number = (text, what) => { const n = Number(String(text).replace(/,/g, '')); if (!(n > 0)) throw new Error(`Write ${what} as a number.`); return n }
const item = (app, i, text) => h('button', { class: 'link', onclick: () => app.go('review', { kind: 'item', id: i }) }, text)
const drop = (app, path, said) => h('button', { class: 'link small', onclick: () => app.act(() => api(path, { method: 'DELETE' }), said) }, 'Take away')
const cents = v => (v / 100).toLocaleString(undefined, { minimumFractionDigits: 3, maximumFractionDigits: 3 })

// Cars

export function carsPart(app, d) {
  return d.cars.map(c => carPart(app, d, c))
}

function carPart(app, d, c) {
  const cur = app.status.currency, u = c.distance_unit, set = c.takes.length || c.loans.length, money = v => v ? plain(v, cur) : '–'
  const head = h('div', { class: 'head' }, h('h2', {}, c.name), h('span', { class: 'grow' }), h('button', { onclick: () => setUp(app, d, c) }, 'What belongs to it'), h('button', { onclick: () => fillForm(app, c) }, 'Add a fill-up'), h('button', { onclick: () => seenForm(app, c) }, 'Add an odometer reading'))
  if (!set && !c.count) return h('section', {}, head, h('div', { class: 'needs' }, h('p', {}, 'Say which categories and which loan belong to this car. Then its costs come together here, without changing any payment.'), h('button', { class: 'primary', onclick: () => setUp(app, d, c) }, 'Set it up')))
  const p = c.per, total = c.groups.reduce((s, g) => s + c.sums[g], 0)
  return h('section', {}, head,
    h('div', { class: 'sum' }, h('span', {}, 'In all ', plain(total, cur)), p && h('span', {}, `${plain(p.running, cur)} per ${u} to run`), c.use && h('span', {}, `${c.use} ${u} per gallon`), c.price && h('span', {}, `$${cents(c.price)} per gallon on average`), p && h('span', {}, `About ${p.a_year.toLocaleString()} ${u} a year`)),
    !p && h('p', { class: 'sub' }, `Two odometer readings some time apart give the cost per ${u}.`),
    table(['', '>In all', ...(p ? [`>Per ${u}`] : []), ...c.years.map(y => '>' + y.year)], [...c.groups.map(g => h('tr', {}, h('td', {}, g), h('td', { class: 'r' }, plain(c.sums[g], cur)), p && h('td', { class: 'r' }, p.groups[g] ? plain(p.groups[g], cur) : '–'), c.years.map(y => h('td', { class: 'r' }, money(y.groups[g]))))),
      h('tr', { class: 'total' }, h('td', {}, 'Together'), h('td', { class: 'r' }, plain(total, cur)), p && h('td', { class: 'r' }, plain(p.all, cur)), c.years.map(y => h('td', { class: 'r' }, plain(y.total, cur)))),
      p && h('tr', { class: 'sub' }, h('td', {}, u === 'mi' ? 'Miles' : 'Kilometres'), h('td', { class: 'r' }, p.distance.toLocaleString()), h('td', {}), c.years.map(y => h('td', { class: 'r' }, y.distance ? y.distance.toLocaleString() : '–')))]),
    c.alone.count > 0 && h('p', { class: 'sub' }, `${c.alone.count} fill-up${c.alone.count === 1 ? '' : 's'} (${plain(c.alone.amount, cur)}) have no payment here yet. They count as fuel, and stop counting apart once the payment is found.`),
    c.unsplit > 0 && h('p', { class: 'sub' }, `${plain(c.unsplit, cur)} went to a loan whose statements aren’t here, so how much of it was interest isn’t known. Adding its statements to an account of their own splits it.`),
    p && h('p', { class: 'sub' }, `Per ${u} covers ${p.from} to ${p.to}, with bills for several months counted for the days they pay for. “To run” leaves out loan principal: that part bought the car.`),
    c.loans.map(l => loanPart(app, l)), photosPart(app, d, c),
    c.fills.length > 0 && h('details', { open: c.fills.length < 13 }, h('summary', {}, `Fill-ups (${c.fills.length})`), table(['On', '>Gallons', '>Per gallon', '>Cost', `>${u} per gallon`, 'Payment', ''], c.fills.map(f => h('tr', {}, h('td', { class: 'nowrap' }, f.at), h('td', { class: 'r' }, f.gallons.toFixed(3)), h('td', { class: 'r' }, f.price ? `$${cents(f.price)}` : ''), h('td', { class: 'r' }, f.amount ? plain(f.amount, cur) : ''), h('td', { class: 'r' }, f.use ?? (f.whole ? '' : 'not full')),
      h('td', {}, f.item ? item(app, f.item.id, `${f.item.date} ${f.item.merchant.slice(0, 26)}`) : h('span', { class: 'warn' }, 'No payment found')), h('td', {}, f.source_id && h('button', { class: 'link small', onclick: () => app.go('document', f.source_id) }, f.source_kind === 'photo' ? 'Photo' : 'Receipt'), f.dash_id && f.dash_id !== f.source_id && [' ', h('button', { class: 'link small', onclick: () => app.go('document', f.dash_id) }, 'Dash')], ' ', drop(app, `/fills/${f.id}`, 'Fill-up taken away')))))),
    c.readings.length > 0 && h('details', {}, h('summary', {}, `Odometer (${c.readings.length})`), table(['On', `>${u}`, ''], c.readings.map(r => h('tr', {}, h('td', {}, r.at), h('td', { class: 'r' }, r.value.toLocaleString()), h('td', {}, r.source_id && h('button', { class: 'link small', onclick: () => app.go('document', r.source_id) }, 'Photo'), ' ', r.by === 'reading' ? drop(app, `/readings/${r.id}`, 'Reading taken away') : h('span', { class: 'sub small' }, 'from a fill-up')))))))
}

function loanPart(app, l) {
  const cur = app.status.currency, t = l.total
  if (!l.payments.length) return h('p', { class: 'sub' }, `${l.name}: no payments yet.`)
  let paid = 0, interest = 0
  const points = l.payments.map(p => ({ label: p.date.slice(0, 7), owed: p.owed ?? null, paid: paid += p.principal, interest: interest += p.interest }))
  return h('section', {}, h('div', { class: 'head' }, h('h3', {}, l.name), h('span', { class: 'grow' }), !l.closed_on && h('button', { onclick: () => app.go('loan', l.id) }, 'Pay it off sooner')), h('div', { class: 'sum' }, h('span', {}, 'Principal ', plain(t.principal, cur)), h('span', {}, 'Interest ', plain(t.interest, cur)), t.other > 0 && h('span', {}, 'Insurance and fees ', plain(t.other, cur)), l.rate && h('span', {}, `About ${l.rate}% a year`), l.closed_on ? h('span', { class: 'goodtext' }, `Paid off ${l.closed_on}`) : l.last && h('span', {}, 'Still owed ', plain(-l.last.amount, cur))),
    l.agrees === true && h('p', { class: 'goodtext' }, `✓ Every payment and charge from ${l.first.as_of} to ${l.last.as_of} leads exactly to the balance on the statement.`), l.agrees === false && h('p', { class: 'warn' }, 'The payments here don’t lead to the last balance, so something is missing.'),
    l.first && h('p', { class: 'sub' }, `The first statement here is from ${l.first.as_of}, when ${plain(-l.first.amount, cur)} was owed. ${l.before ? '' : 'What was paid before that isn’t known. If those payments share a word, write it under “What belongs to it”.'}`),
    l.before && beforePart(app, l.before, cur),
    lines(points, [['owed', 'Still owed', 'var(--band)'], ['paid', 'Principal paid so far', 'var(--good)', true]], cur, `What was owed on ${l.name} after each payment`),
    h('details', {}, h('summary', {}, `Every payment (${l.payments.length})`), table(['On', '>Paid', '>Principal', '>Interest', '>Insurance and fees', '>Still owed'], l.payments.map(p => h('tr', {}, h('td', {}, item(app, p.id, p.date)), [p.paid, p.principal, p.interest, p.other, p.owed].map(v => h('td', { class: 'r' }, v == null ? '' : plain(v, cur))))).reverse())))
}

function beforePart(app, b, cur) {
  const t = b.total, about = v => amt(v, cur, 'guess')
  return h('div', { class: 'needs' }, h('p', {}, `Before that, ${b.payments.length} payments since ${b.payments[0].date}, ${b.on ? 'followed from the day the money was lent' : 'worked out backwards'} at the same interest rate: principal `, about(t.principal), ', interest ', about(t.interest), t.other > 0 && [', insurance and fees ', about(t.other)], ...(b.on ? [`. ${plain(b.opened, cur)} was lent on ${b.on}.`] : ['. About ', about(b.opened), ' was owed before the first of them.'])),
    b.off != null && h('p', { class: Math.abs(b.off) * 500 <= b.opened ? 'goodtext' : 'warn' }, `This arrives ${b.off === 0 ? 'exactly at' : `within ${plain(Math.abs(b.off), cur)} of`} what the first statement says was owed.`),
    h('p', { class: 'sub' }, b.on ? 'The payments are recorded; the interest is worked out. The older statements replace it as soon as they are added.' : 'An estimate. The older statements replace it as soon as they are added.', b.assumed > 0 && ` ${b.assumed} of these payments aren’t in your bank’s statements here and are assumed.`),
    h('details', {}, h('summary', {}, 'Every one of them'), table(['On', '>Paid', '>Principal', '>Interest', '>Insurance and fees', '>Still owed'], b.payments.map(p => h('tr', {}, h('td', {}, p.id ? item(app, p.id, p.date) : [p.date, h('div', { class: 'sub small' }, 'assumed')]), [p.paid, p.principal, p.interest, p.other, p.owed].map((v, n) => h('td', { class: 'r' }, n ? about(v) : plain(v, cur))))).reverse())))
}

function photosPart(app, d, c) {
  if (!d.photos.length) return h('p', { class: 'sub' }, 'Photos of the odometer and of gas receipts can come from your Immich albums, set up in Settings, or be added like any document. They wait here until you read the number from them. ', h('button', { class: 'link', onclick: () => app.go('add') }, 'Add photos'))
  return h('section', {}, h('h3', {}, `Photos to read (${d.photos.length})`), h('p', { class: 'sub' }, 'The photo’s own date is used. Numbers found in it are filled in for you to check.'), h('div', { class: 'photos' }, d.photos.slice(0, 24).map(s => h('figure', {}, h('button', { class: 'plainbtn', title: 'Open it', onclick: () => app.go('document', s.id) }, h('img', { src: `/api/sources/${s.id}/file`, alt: s.name, loading: 'lazy' })), h('figcaption', {}, s.at, !s.dated && h('span', { class: 'warn' }, ' (day it was added)')),
    h('div', { class: 'pair' }, h('button', { class: s.guess === 'odometer' ? 'primary' : '', onclick: () => seenForm(app, c, s) }, 'Odometer'), h('button', { class: s.guess === 'fuel' ? 'primary' : '', onclick: () => fillForm(app, c, s) }, 'Fuel'), h('button', { class: 'link small', onclick: () => app.act(() => post('/findings/dismiss', { key: `carphoto:${s.id}` }), 'Not about a car') }, 'Neither'))))))
}

const look = s => s && h('img', { class: 'look', src: `/api/sources/${s.id}/file`, alt: s.name })

function setUp(app, d, c) {
  const start = c.takes.length || c.loans.length ? c.takes : d.starters, boxes = new Map(), name = input(c.name, { required: true, maxlength: 80 }), since = input(c.since, { type: 'date' })
  const wanted = ['Getting around', 'Debt payments', 'Insurance', 'Taxes', 'Travel']
  const groups = [...groupsOf(app.status.categories)].filter(([g, list]) => wanted.includes(g) || list.some(x => start.includes(x.name)))
  const box = (n, on) => { const b = h('input', { type: 'checkbox', checked: on }); boxes.set(n, b); return h('label', { class: 'tick' }, b, ' ', n) }
  const loans = d.loans.map(l => { const b = h('input', { type: 'checkbox', checked: l.asset_id === c.id || (!l.asset_id && !c.takes.length && /auto|car|vehicle/i.test(l.name)) }); return [l, b, input(l.earlier, { maxlength: 200, placeholder: 'words in older payments', 'aria-label': `Words in older payments to ${l.name}` })] })
  ask(`What belongs to ${c.name}`, [h('div', { class: 'fields' }, field('Name', 'c-n', name), field('Since', 'c-s', since)), h('p', { class: 'sub' }, 'Payments in these categories count for this car without saying so on each one. Another car or trip can still be set under “For” on a payment. Leave “Since” empty to count everything.'),
    groups.map(([g, list]) => h('fieldset', {}, h('legend', {}, g), list.map(x => box(x.name, start.includes(x.name))))), loans.length > 0 && h('fieldset', {}, h('legend', {}, 'Its loans'), loans.map(([l, b, w]) => h('div', {}, h('label', { class: 'tick' }, b, ' ', l.name), w)), h('p', { class: 'sub' }, 'Payments from before a loan’s first statement here can be found by words your bank wrote, such as “car loan payoff”. Their interest is then estimated.'))], 'Save', async () => {
    await api(`/cars/${c.id}`, { method: 'PUT', body: { name: name.value, since: since.value || null, takes: [...boxes].filter(([, b]) => b.checked).map(([n]) => n), loans: loans.filter(([, b]) => b.checked).map(([l]) => l.id), earlier: Object.fromEntries(loans.map(([l,, w]) => [l.id, w.value])) } }); await app.refresh() })
}

function seenForm(app, c, s) {
  const at = input(s?.at || today(), { type: 'date', required: true, max: today() }), v = input(s?.odometer, { inputmode: 'numeric', required: true })
  ask(`Odometer of ${c.name}`, [look(s), h('div', { class: 'fields' }, field('Date', 's-a', at), field(`Reading (${c.distance_unit})`, 's-v', v)), s?.odometer && h('p', { class: 'sub' }, 'The number was read by the app. Check it against the photo.')], 'Save', async () => { await post(`/cars/${c.id}/readings`, { at: at.value, value: number(v.value, 'the reading'), source_id: s?.id ?? null }); await app.refresh() })
}

function fillForm(app, c, s) {
  const f = { at: input(s?.at || today(), { type: 'date', required: true, max: today() }), g: input(s?.gallons, { inputmode: 'decimal', required: true }), a: input(s?.amount ? fromCents(s.amount) : '', { inputmode: 'decimal' }), o: input('', { inputmode: 'numeric', placeholder: 'if you know it' }), w: h('input', { type: 'checkbox', checked: true }), i: pick([], '', 'Found by amount and date') }
  const near = async () => {
    const a = f.a.value.trim() ? toCents(f.a.value) : null, list = f.at.value ? await api(`/payments-near?day=${f.at.value}${a ? `&amount=${a}` : ''}`).catch(() => []) : []
    f.i.replaceChildren(h('option', { value: '' }, 'Found by amount and date'), ...list.map(x => h('option', { value: x.id, selected: a && x.amount === -a && x === list[0] }, `${x.date} ${x.merchant.slice(0, 30)} ${plain(-x.amount, app.status.currency)}`)))
  }
  f.at.onchange = f.a.onchange = near
  ask(`Fill-up for ${c.name}`, [look(s), h('div', { class: 'fields' }, field('Date', 'f-a', f.at), field('Gallons', 'f-g', f.g), field('Paid', 'f-p', f.a), field('Payment', 'f-i', f.i), field(`Odometer (${c.distance_unit})`, 'f-o', f.o)), h('p', {}, h('label', {}, f.w, ' Filled to the top')), h('p', { class: 'sub' }, `With the odometer and a full tank each time, the ${c.distance_unit} per gallon can be worked out.`)], 'Save', async () => {
    await post(`/cars/${c.id}/fills`, { at: f.at.value, gallons: number(f.g.value, 'the gallons'), amount: f.a.value.trim() ? toCents(f.a.value) : null, whole: f.w.checked, odometer: f.o.value.trim() ? number(f.o.value, 'the odometer') : null, item_id: +f.i.value || null, source_id: s?.id ?? null }); await app.refresh() })
  near()
}

// Projects

export async function projectsView(app, arg) {
  const list = await api('/projects')
  const edit = p => { const f = { n: input(p?.name, { required: true, maxlength: 60, placeholder: 'Brewing' }), w: input(p?.words, { maxlength: 300, placeholder: 'brew, homebrew, malt, hops' }), u: input(p?.unit || 'bottle', { required: true, maxlength: 20 }) }
    ask(p ? `Change ${p.name}` : 'New project', [h('p', {}, 'Brings payments from any category together for one purpose. Their categories stay as they are.'), h('div', { class: 'fields' }, field('Name', 'p-n', f.n), field('Shops or words', 'p-w', f.w), field('A batch makes', 'p-u', f.u)), h('p', { class: 'sub' }, 'Payments with one of these words are proposed. Nothing joins until you say so.')], 'Save', async () => { const body = { name: f.n.value, words: f.w.value, unit: f.u.value }; await (p ? api(`/projects/${p.id}`, { method: 'PUT', body }) : post('/projects', body)); await app.refresh() }) }
  return [h('div', { class: 'head' }, h('h1', {}, 'Projects'), h('span', { class: 'grow' }), h('button', { class: 'primary', onclick: () => edit() }, 'New project')),
    ideaPart(app, arg), list.length ? list.map(p => projectPart(app, p, edit)) : h('section', {}, h('h2', {}, 'No projects yet'), h('p', {}, 'A project shows what something you do costs, such as brewing: equipment apart from ingredients, and what one bottle of a batch came to.'))]
}

function projectPart(app, p, edit) {
  const cur = app.status.currency, parts = Object.entries(p.parts), one = p.unit, money = v => v ? plain(v, cur) : '–'
  const put = (ids, part, line_id = null) => app.act(() => post(`/projects/${p.id}/items`, { item_ids: ids, part, line_id }), `${p.parts[part]} for ${p.name}`)
  const choose = (now, on) => { const s = pick(parts.map(([id, name]) => ({ id, name })), now); s.setAttribute('aria-label', 'What it was'); if (on) s.onchange = () => on(s.value); return s }
  return h('section', {}, h('div', { class: 'head' }, h('h2', {}, p.name), h('span', { class: 'grow' }), h('button', { onclick: () => batchForm(app, p) }, 'Log a batch'), h('button', { onclick: () => edit(p) }, 'Change')),
    h('div', { class: 'sum' }, h('span', {}, 'In all ', plain(p.total, cur)), parts.filter(([k]) => p.sums[k]).map(([k, name]) => h('span', {}, name, ' ', plain(p.sums[k], cur))), p.unused > 0 && h('span', {}, 'Not in a batch yet ', plain(p.unused, cur)), p.each != null && h('span', {}, `${plain(p.each, cur)} per ${one}, ${plain(p.each_all, cur)} with equipment`)),
    p.offers.length > 0 && h('div', { class: 'needs' }, h('h3', {}, `Could belong to it (${p.offers.length})`), table(['On', 'Who', '>Amount', 'What it was', ''], p.offers.slice(0, 40).map(i => { const s = choose(i.part); return h('tr', {}, h('td', { class: 'nowrap' }, i.date), h('td', {}, item(app, i.id, i.merchant.slice(0, 44)), h('div', { class: 'sub small' }, i.category)), h('td', { class: 'r' }, amt(i.amount, cur)), h('td', {}, s), h('td', {}, h('div', { class: 'pair' }, h('button', { onclick: () => put([i.id], s.value) }, 'Add'), h('button', { class: 'link small', onclick: () => app.act(() => post('/findings/dismiss', { key: `project:${p.id}:${i.id}` }), 'Left out') }, 'No')))) }))),
    p.batches.length > 0 && h('section', {}, h('h3', {}, 'Batches'), table(['Batch', 'Made', `>${one[0].toUpperCase() + one.slice(1)}s`, '>Went into it', `>Per ${one}`, '>With equipment', ''], p.batches.map(b => h('tr', {}, h('td', {}, h('button', { class: 'link', onclick: () => batchForm(app, p, b) }, b.name), b.note && h('div', { class: 'sub small' }, b.note.slice(0, 120))), h('td', { class: 'nowrap' }, b.made_on, b.ready_on && h('div', { class: 'sub small' }, `ready ${b.ready_on}`)), h('td', { class: 'r' }, b.units ?? '–'), h('td', { class: 'r' }, money(b.goods), h('div', { class: 'sub small' }, b.uses.map(u => u.name.slice(0, 24)).join(', '))), h('td', { class: 'r' }, b.each != null ? plain(b.each, cur) : '–'), h('td', { class: 'r' }, b.each_all != null ? plain(b.each_all, cur) : '–'),
      h('td', {}, h('div', { class: 'pair' }, h('button', { onclick: () => usesForm(app, p, b) }, 'What went into it'), drop(app, `/batches/${b.id}`, 'Batch taken away')))))), h('p', { class: 'sub' }, `“With equipment” shares everything spent on equipment over all ${p.units.toLocaleString()} ${one}s made so far, so it falls with every batch.`)),
    p.items.length > 0 && h('details', { open: p.items.length < 25 }, h('summary', {}, `What was bought (${p.items.length})`), table(['On', 'What', '>Cost', '>Left for batches', 'What it was', ''], p.items.map(x => h('tr', {}, h('td', { class: 'nowrap' }, x.date), h('td', {}, item(app, x.item_id, x.name.slice(0, 48)), h('div', { class: 'sub small' }, x.category)), h('td', { class: 'r' }, plain(x.cost, cur)), h('td', { class: 'r' }, x.part === 'equipment' ? '' : plain(x.left, cur)), h('td', {}, choose(x.part, part => put([x.item_id], part, x.line_id))), h('td', {}, drop(app, `/project-items/${x.id}`, 'Taken out')))))),
    p.years.length > 1 && h('details', {}, h('summary', {}, 'By year'), table(['Year', ...parts.map(([, n]) => '>' + n), '>Total'], p.years.map(y => h('tr', {}, h('td', {}, y.year), parts.map(([k]) => h('td', { class: 'r' }, money(y[k]))), h('td', { class: 'r' }, plain(y.total, cur)))))),
    !p.items.length && !p.offers.length && h('p', { class: 'sub' }, 'Nothing in it yet. Open a payment and choose “Part of a project”, or change the words above.'))
}

function batchForm(app, p, b) {
  const f = { n: input(b?.name, { required: true, maxlength: 120, placeholder: 'Pale ale no. 3' }), m: input(b?.made_on || today(), { type: 'date', required: true }), r: input(b?.ready_on, { type: 'date' }), u: input(b?.units, { inputmode: 'numeric' }), l: input(b?.litres ? (b.litres / 3.785411784).toFixed(2) : '', { inputmode: 'decimal' }), t: h('textarea', { rows: 4, maxlength: 2000 }, b?.note || '') }
  ask(b ? `Change ${b.name}` : 'Log a batch', h('div', { class: 'fields' }, field('Name', 'b-n', f.n), field('Made on', 'b-m', f.m), field('Ready on', 'b-r', f.r), field(`${p.unit[0].toUpperCase() + p.unit.slice(1)}s`, 'b-u', f.u), field('Gallons', 'b-l', f.l), field('Notes', 'b-t', f.t)), 'Save', async () => {
    const body = { name: f.n.value, made_on: f.m.value, ready_on: f.r.value || null, units: f.u.value.trim() ? Math.round(number(f.u.value, 'how many')) : null, litres: f.l.value.trim() ? number(f.l.value, 'the gallons') * 3.785411784 : null, note: f.t.value }
    await (b ? api(`/batches/${b.id}`, { method: 'PUT', body }) : post(`/projects/${p.id}/batches`, body)); await app.refresh() })
}

function usesForm(app, p, b) {
  const had = Object.fromEntries(b.uses.map(u => [u.project_item_id, u.amount])), can = p.items.filter(x => p.goods.includes(x.part) && (x.left > 0 || had[x.id])), cur = app.status.currency
  const boxes = can.map(x => [x, input(had[x.id] ? fromCents(had[x.id]) : '', { inputmode: 'decimal', class: 'short', 'aria-label': `Used of ${x.name}` })])
  ask(`What went into ${b.name}`, can.length ? [h('p', {}, 'Write how much of each purchase this batch used, in money. Half a sack is half its price.'), table(['Bought', '>Left', '>Used here', ''], boxes.map(([x, box]) => { const left = x.left + (had[x.id] || 0); return h('tr', {}, h('td', {}, x.name.slice(0, 40), h('div', { class: 'sub small' }, x.date)), h('td', { class: 'r' }, plain(left, cur)), h('td', { class: 'r' }, box), h('td', {}, h('button', { type: 'button', class: 'link small', onclick: () => { box.value = fromCents(left) } }, 'All of it'))) }))] : h('p', {}, 'Nothing is left to use. Add ingredients or bottles to the project first.'), 'Save', async () => {
    await api(`/batches/${b.id}/uses`, { method: 'PUT', body: { uses: boxes.filter(([, x]) => x.value.trim()).map(([x, box]) => ({ project_item_id: x.id, amount: Math.abs(toCents(box.value) || 0) })) } }); await app.refresh() })
}

/** On a payment's own page: put it, or one line of its receipt, into a project. */
export async function projectPick(app, item_id, read) {
  const list = await api('/projects')
  if (!list.length) { app.go('projects'); return }
  const parts = Object.entries(list[0].parts).map(([id, name]) => ({ id, name })), p = pick(list.map(x => ({ id: x.id, name: x.name })), list[0].id), part = pick(parts, 'ingredients'), line = pick(read.filter(l => l.id).map(l => ({ id: l.id, name: `${l.description.slice(0, 40)} ${plain(Math.abs(l.amount), app.status.currency)}` })), '', 'All of it')
  ask('Part of a project', h('div', { class: 'fields' }, field('Project', 'j-p', p), field('What it was', 'j-w', part), read.length > 0 && field('Which part', 'j-l', line)), 'Add', async () => { await post(`/projects/${p.value}/items`, { item_ids: [item_id], part: part.value, line_id: +line.value || null }); await app.refresh() })
}
