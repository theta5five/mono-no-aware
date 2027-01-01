// Accounts: what each holds, arranged so that what belongs together stands together, and when each one lived.
import { amt, api, ask, empty, field, fromCents, h, pick, plain, post, table, toCents, today } from './lib.js'
import { coverageOf } from './coverage.js'
import { accountForm, chainOf, closeForm } from './views.js'

const KINDS = [['Everyday', ['checking', 'cash']], ['Savings', ['savings']], ['Investments and retirement', ['investment']], ['Cards', ['credit']], ['Loans', ['loan']]]
const ORDERS = [{ id: 'kind', name: 'What they are for' }, { id: 'institution', name: 'Institution' }, { id: 'amount', name: 'Largest first' }, { id: 'recent', name: 'Last activity' }]
const cls = { confirmed: 'ink', unconfirmed: 'pencil', estimate: 'guess' }
const month = d => new Date(`${d}T12:00`).toLocaleDateString(undefined, { month: 'short', year: 'numeric' })
let order = 'kind'
const folded = new Set(), unfolded = new Set()

/** Answers to "did it go on there?". m: {account_id, name, to, to_name, on, key} */
export const movedButtons = (app, m) => [
  h('button', { class: 'primary', onclick: () => app.act(() => api(`/accounts/${m.account_id}/moved`, { method: 'PUT', body: { to: m.to, on: m.on } }), `${m.name} now stands with ${m.to_name}`) }, 'Yes, link them'),
  h('button', { onclick: () => app.act(() => post('/findings/dismiss', { key: m.key }), 'Not linked') }, 'No')]

function linkForm(app, a, every) {
  const to = pick(every.filter(b => b.id !== a.id).map(b => ({ id: b.id, name: b.name })), a.moved_to, 'Nowhere')
  ask(`Where ${a.name} went on`, [h('p', {}, 'For a loan refinanced or an account moved to another firm. The two then stand together, here and in the statements. Nothing in them changes.'),
    h('div', { class: 'fields' }, field('Went on in', 'm-t', to))], 'Save', async () => { await api(`/accounts/${a.id}/moved`, { method: 'PUT', body: { to: to.value ? Number(to.value) : null, on: a.closed_on || a.last } }); await app.refresh() })
}

function typeIn(app, a) {
  const debt = ['credit', 'loan'].includes(a.type), f = { amount: h('input', { required: true, inputmode: 'decimal', value: a.estimate == null ? '' : fromCents(debt ? -a.estimate : a.estimate) }), as_of: h('input', { type: 'date', value: today(), max: today() }), note: h('input') }
  ask(`Current amount in ${a.name}`, [h('p', {}, 'Used for estimates only. It never creates a transaction, and a newer statement takes over by itself.'), h('div', { class: 'fields' }, field(debt ? 'Amount owed' : 'Amount', 'b-a', f.amount), field('As of', 'b-d', f.as_of), field('Note', 'b-n', f.note))], 'Use this amount', async () => {
    const c = toCents(f.amount.value); if (c == null) throw new Error('Write the amount like 1234.50.')
    await post(`/accounts/${a.id}/estimate`, { amount: debt ? -c : c, as_of: f.as_of.value, note: f.note.value || null }); app.redraw()
  })
}

const why = a => !a.anchor ? 'No balance yet. Add a statement or type the current amount.' :
  (a.anchor.basis === 'manual' ? `You typed ${plain(a.anchor.amount, a.currency)} for ${a.anchor.as_of}` : `${a.anchor.source_name} says ${plain(a.anchor.amount, a.currency)} on ${a.anchor.as_of}${a.anchor.status === 'confirmed' ? ', confirmed' : a.trust === 'confirmed' ? '' : ', not confirmed'}`) +
  (a.since_count ? `, plus ${a.since_count} item(s) since then (${plain(a.since_amount, a.currency)})` : '')

/** One bar for the time something is known of an account, on the same scale for all. */
function life(a, from, to) {
  if (!a.first) return h('span', { class: 'sub' }, 'Nothing in it yet')
  const at = d => Math.min(Math.max((new Date(d) - from) / (to - from) * 100, 0), 100), end = a.closed_on || (a.open === false ? a.last : null)
  const bar = h('i', { class: a.closed_on ? 'shut' : '' }), said = `${month(a.first)} to ${a.closed_on ? `${month(a.closed_on)}, closed` : month(a.last)}`
  bar.style.left = `${at(a.first)}%`; bar.style.width = `${Math.max(at(end || a.last) - at(a.first), 1)}%`
  return h('div', { class: 'life', title: said }, h('div', { class: 'track', 'aria-hidden': 'true' }, bar), h('div', { class: 'sub' }, said))
}

export async function accountsView(app, arg) {
  const [every, cover, moves] = await Promise.all([api('/accounts'), api('/coverage'), api('/accounts/moves')])
  const head = h('div', { class: 'head' }, h('h1', {}, 'Accounts'), h('span', { class: 'grow' }), h('button', { onclick: () => accountForm(app) }, 'Add an account'))
  if (!every.length) return [head, empty('No accounts yet', 'OFX and QFX files create their account for you. For other files, add the account here, then choose it on the document’s page.')]
  const by = Object.fromEntries(every.map(a => [a.id, a])), papers = Object.fromEntries(cover.accounts.map(a => [a.id, a])), sums = {}
  every.filter(a => !a.closed_on && a.estimate != null).forEach(a => (sums[a.currency] ??= []).push(a))
  const from = new Date(Math.min(...every.filter(a => a.first).map(a => new Date(a.first)), Date.now() - 864e5)), to = new Date()

  // Those that stand together: the open ones first, each followed by what it took over from
  const sets = Object.values(every.reduce((m, a) => { (m[a.set] ??= []).push(a); return m }, {})).map(all => {
    const out = [], add = (a, deep) => { if (out.some(x => x.a.id === a.id)) return; out.push({ a, deep }); all.filter(b => b.moved_to === a.id).sort((x, y) => (y.last || '').localeCompare(x.last || '')).forEach(b => add(b, deep + 1)) }
    const heads = all.filter(a => !a.moved_to || !all.some(b => b.id === a.moved_to)).sort((x, y) => !!x.closed_on - !!y.closed_on || x.name.localeCompare(y.name))
    heads.forEach(a => add(a, 0))
    const lead = out[0]?.a || all[0], open = all.filter(a => !a.closed_on)
    return { key: String(lead.set), rows: out, lead, heads, open, name: heads.length > 1 ? (all.find(a => a.family)?.family || lead.name) : null, worth: open.reduce((s, a) => s + (a.estimate || 0), 0),
      recent: all.reduce((s, a) => a.last > s ? a.last : s, ''), first: all.reduce((s, a) => a.first && a.first < s ? a.first : s, '9999'), oneMoney: new Set(all.map(a => a.currency)).size === 1 }
  })

  const row = ({ a, deep }, inside) => {
    const p = papers[a.id], docs = p && [p.statements && `${p.statements} statement${p.statements === 1 ? '' : 's'}`, p.exports.length && `${p.exports.length} export${p.exports.length === 1 ? '' : 's'}`, p.missing.length && `${p.missing.length} missing`].filter(Boolean).join(', ')
    const next = a.moved_to && by[a.moved_to], block = cover.together.find(t => t.ids.includes(a.id))
    const chain = chainOf(a)
    return [h('tr', { class: `${a.closed_on ? 'shutrow' : ''} ${chain ? 'joined' : ''}` }, h('td', { class: inside + deep ? 'inset' : '' }, deep > 0 && h('span', { class: 'sub' }, 'Before: '), h('button', { class: 'link', onclick: () => accountForm(app, a) }, a.name), a.last4 && h('span', { class: 'sub' }, ` …${a.last4}`),
      h('div', { class: 'sub' }, [a.institution, next && !deep && `went on in ${next.name}`].filter(Boolean).join(', ')),
      docs && h('div', { class: 'sub' }, h('button', { class: 'link', onclick: () => { const el = document.getElementById(block ? `papers-set-${block.ids[0]}` : `papers-${a.id}`); el?.scrollIntoView({ block: 'start' }) } }, docs))),
    h('td', {}, life(a, from, to)),
    h('td', { class: 'r' }, a.closed_on ? h('span', { class: 'sub' }, 'closed') : amt(a.estimate, a.currency, cls[a.trust])),
    h('td', { class: 'based' }, a.closed_on ? a.held ? h('div', { class: 'warn' }, `The app still counts ${plain(Math.abs(a.held), a.currency)} in it from before`) : '' : why(a)),
    h('td', {}, h('details', { class: 'more' }, h('summary', { 'aria-label': `Change ${a.name}` }, 'Change'), h('div', { class: 'rowacts' }, !a.closed_on && h('button', { onclick: () => typeIn(app, a) }, 'Type current amount'), a.anchor?.basis === 'manual' && h('button', { onclick: () => app.act(() => api(`/balances/${a.anchor.id}`, { method: 'DELETE' }), `Took back the amount typed for ${a.name}`) }, 'Take back what you typed'), a.type === 'loan' && !a.closed_on && h('button', { onclick: () => app.go('loan', a.id) }, 'Pay it off sooner'),
      h('button', { onclick: () => closeForm(app, a) }, a.closed_on ? 'Change the day' : 'Close…'), a.closed_on && h('button', { onclick: () => app.act(() => api(`/accounts/${a.id}/closed`, { method: 'DELETE' }), `${a.name} is open again`) }, 'Open again'), h('button', { onclick: () => linkForm(app, a, every) }, 'Went on in…'))))),
    chain && h('tr', {}, h('td', { colspan: 5, class: inside + deep ? 'inset' : '' }, chain)),
    ...moves.filter(m => m.account_id === a.id).map(m => h('tr', { class: 'askrow' }, h('td', { colspan: 5 }, h('div', { class: 'offer' }, h('p', {}, `Did ${a.name} go on in ${m.to_name}? `, h('span', { class: 'sub' }, `${m.why.join('; ').replace(/^./, c => c.toUpperCase())}.`)), h('div', { class: 'rowacts' }, movedButtons(app, m))))))].filter(Boolean)
  }
  const block = s => {
    if (!s.name) return s.rows.flatMap(r => row(r, 0))
    const many = s.rows.length > 4, shown = many ? unfolded.has(s.key) : !folded.has(s.key), shut = s.rows.length - s.open.length
    const flip = () => { const set = many ? unfolded : folded; set.has(s.key) ? set.delete(s.key) : set.add(s.key); app.redraw() }
    return [h('tr', { class: 'setrow' }, h('td', {}, h('button', { class: 'link', 'aria-expanded': String(shown), onclick: flip }, `${shown ? '▾' : '▸'} ${s.name}`), h('div', { class: 'sub' }, `${s.rows.length} accounts together${shut ? `, ${shut} closed` : ''}`)),
      h('td', {}, life({ first: s.first === '9999' ? null : s.first, last: s.recent, closed_on: s.open.length ? null : s.rows.map(r => r.a.closed_on).sort().at(-1) }, from, to)),
      h('td', { class: 'r' }, s.oneMoney && s.open.some(a => a.estimate != null) ? amt(s.worth, s.lead.currency, s.open.some(a => a.trust !== 'confirmed') ? 'pencil' : 'ink') : ''), h('td', {}, s.open.some(a => a.estimate == null) && s.open.some(a => a.estimate != null) ? h('span', { class: 'sub' }, 'Some have no balance yet') : ''), h('td', {})), ...(shown ? s.rows.flatMap(r => row(r, 1)) : [])]
  }
  const heads = ['Account', `Known, ${from.getFullYear()} to ${to.getFullYear()}`, '>Now', 'Based on', '']
  const sorts = { kind: (x, y) => x.lead.name.localeCompare(y.lead.name), institution: (x, y) => (x.lead.institution || '~').localeCompare(y.lead.institution || '~') || x.lead.name.localeCompare(y.lead.name), amount: (x, y) => Math.abs(y.worth) - Math.abs(x.worth), recent: (x, y) => y.recent.localeCompare(x.recent) }
  const part = (title, some) => {
    if (!some.length) return null
    const open = some.filter(s => s.open.length).sort(sorts[order]), shut = some.filter(s => !s.open.length).sort((x, y) => y.recent.localeCompare(x.recent)), money = [...new Set(open.flatMap(s => s.open.map(a => a.currency)))]
    return h('section', { class: 'accpart' }, title && h('h2', {}, title, ' ', money.map(c => { const l = open.flatMap(s => s.open).filter(a => a.currency === c && a.estimate != null); return l.length ? h('small', {}, amt(l.reduce((s, a) => s + a.estimate, 0), c, l.some(a => a.trust === 'estimate') ? 'guess' : l.some(a => a.trust !== 'confirmed') ? 'pencil' : 'ink'), ' ') : '' })),
      open.length > 0 && table(heads, open.flatMap(block)),
      shut.length > 0 && h('details', { class: 'closed' }, h('summary', {}, `Closed, with nothing after them (${shut.flatMap(s => s.rows).length})`), table(heads, shut.flatMap(block))))
  }
  const kind = s => KINDS.findIndex(([, types]) => types.includes(s.lead.type)), chooser = pick(ORDERS, order)
  chooser.addEventListener('change', () => { order = chooser.value; app.redraw() })
  const place = sets.toSorted((x, y) => (order === 'kind' ? kind(x) - kind(y) : 0) || !x.open.length - !y.open.length || sorts[order](x, y)).flatMap(s => s.rows.map(r => r.a.id))
  const wanted = arg?.papers
  if (wanted) delete arg.papers                       // once, not at every redraw
  if (wanted) setTimeout(() => {                      // from a statement that is missing: to this account's boxes
    const el = document.getElementById(`papers-${wanted}`), folded = el?.closest('details')
    if (folded) folded.open = true
    el?.scrollIntoView({ block: 'start' })
  }, 50)
  return [head,
    h('div', { class: 'sum' }, Object.entries(sums).map(([c, l]) => h('span', {}, 'All together ', amt(l.reduce((s, a) => s + a.estimate, 0), c, l.some(a => a.trust === 'estimate') ? 'guess' : l.some(a => a.trust !== 'confirmed') ? 'pencil' : 'ink'))), h('span', { class: 'grow' }), h('label', {}, 'Arrange by ', chooser)),
    order === 'kind' ? KINDS.map(([title], n) => part(title, sets.filter(s => kind(s) === n))) : part(null, sets),
    coverageOf(app, cover, every, place)].flat().filter(Boolean)
}
