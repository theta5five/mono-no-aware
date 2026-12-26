// Investments: what each account holds, what went in, and what the market did. Apart from spending and income.
import { lines } from './chart.js'
import { amt, api, h, plain } from './lib.js'

const table = (heads, rows) => h('div', { class: 'scroll' }, h('table', {}, h('thead', {}, h('tr', {}, heads.map(x => h('th', { class: x.startsWith('>') && 'r' }, x.replace('>', ''))))), h('tbody', {}, rows)))
const count = q => q == null ? '' : Number(q).toLocaleString(undefined, { maximumFractionDigits: 4 })
const price = p => p == null ? '' : `$${Number(p).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 4 })}`
const cash = v => v == null ? '' : plain(v)
const some = v => v ? plain(v) : ''
let shown = 40

/** What an account held on a day, as a table. */
export const holdingsTable = list => table(['What', '>Quantity', '>Price', '>Worth', '>Cost', '>Gain'], list.map(p => h('tr', {},
  h('td', {}, p.symbol !== 'CASH' && h('b', { class: 'ink' }, p.symbol), h('div', { class: 'sub' }, p.name)),
  h('td', { class: 'r' }, count(p.quantity)), h('td', { class: 'r' }, price(p.price)),
  h('td', { class: 'r' }, plain(p.value), p.share != null && h('div', { class: 'sub' }, `${p.share}%`)),
  h('td', { class: 'r' }, p.symbol === 'CASH' ? '' : p.cost == null ? h('span', { class: 'sub' }, 'not stated') : plain(p.cost)),
  h('td', { class: 'r' }, p.symbol === 'CASH' || p.cost == null ? '' : amt(p.value - p.cost, 'USD', 'guess')))))

/** What happened inside an account, as a table. */
export const tradesTable = (list, means) => table(['Date', 'What', 'In', '>Quantity', '>Price', '>Amount'], list.map(t => h('tr', {},
  h('td', { class: 'nowrap' }, t.day), h('td', {}, t.action, means && h('div', { class: t.means === 'other' ? 'warn' : 'sub' }, means[t.means])),
  h('td', {}, t.symbol && h('b', { class: 'ink' }, t.symbol), h('div', { class: 'sub' }, t.name)),
  h('td', { class: 'r' }, count(t.quantity)), h('td', { class: 'r' }, price(t.price)), h('td', { class: 'r' }, cash(t.amount), t.fee ? h('div', { class: 'sub' }, `fee ${plain(t.fee)}`) : ''))))

function yearsPart(a) {
  return [h('h3', {}, 'Year by year'), table(['Year', '>At the start', '>Put in', '>Taken out', '>Moved in or out', '>Dividends and interest', '>Fees', '>The market', '>At the end'], a.years.map(y => h('tr', {},
    h('td', {}, y.year), h('td', { class: 'r' }, cash(y.opening)), h('td', { class: 'r' }, some(y.in)), h('td', { class: 'r' }, some(y.out)), h('td', { class: 'r' }, some(y.moved)),
    h('td', { class: 'r' }, some(y.income)), h('td', { class: 'r' }, some(y.fees)),
    h('td', { class: 'r' }, y.market != null ? amt(y.market, 'USD', 'ink') : h('span', { class: 'sub' }, y.closing == null ? 'no statements' : 'needs every statement')),
    h('td', { class: 'r' }, cash(y.closing), y.until && !y.until.endsWith('12-31') && h('div', { class: 'sub' }, `on ${y.until}`))))),
  a.gaps.length > 0 && h('p', { class: 'sub' }, `Not covered by a statement: ${a.gaps.slice(-4).map(g => `${g.from} to ${g.to}`).join(', ')}${a.gaps.length > 4 ? `, and ${a.gaps.length - 4} earlier` : ''}.`)]
}

export async function investmentsView(app) {
  const d = await api('/investments'), known = d.accounts.filter(a => !a.closed_on && a.value != null)
  const head = h('div', { class: 'head' }, h('h1', {}, 'Investments'), h('span', { class: 'grow' }), h('button', { onclick: app.addFiles }, 'Add files'))
  const how = h('details', { open: !known.length }, h('summary', {}, 'How to bring in a Schwab account'), h('ol', {},
    h('li', {}, h('b', {}, 'Statements (PDF), all of them. '), 'Each gives the value, what you held and what happened, and is checked against its own totals.'),
    h('li', {}, h('b', {}, 'Positions (CSV), when you want today’s value. '), 'Open Positions with this one account chosen, then Export.'),
    h('li', {}, h('b', {}, 'History (CSV), for the time since the last statement. '), 'What a statement already lists isn’t counted twice.')))
  const wait = d.waiting.length > 0 && h('p', { class: 'warn' }, 'No account chosen yet for ', d.waiting.map((w, n) => [n > 0 && ', ', h('button', { class: 'link', onclick: () => app.go('document', w.id) }, w.label ? `${w.label} in ${w.name}` : w.name)]), '.')
  if (!d.accounts.length) return [head, wait, h('p', {}, 'No investment accounts yet. They stay apart from your spending and income: only what an account is worth counts, in Accounts and Where it stands.'), how]
  return [head, wait, known.length > 0 && h('div', { class: 'sum' }, h('span', {}, 'Worth ', amt(known.reduce((s, a) => s + a.value, 0), 'USD', 'pencil'))),
    d.accounts.map(a => h('section', {}, h('h2', {}, a.name, a.institution && !a.name.includes(a.institution) && h('small', { class: 'sub' }, ` ${a.institution}`)),
      h('p', { class: 'sub' }, a.closed_on ? `Closed on ${a.closed_on}. ` : '', a.value != null ? [`Worth ${plain(a.value)} on ${a.as_of}`, a.cost != null && `, with a cost of ${plain(a.cost)}`, '.'] : 'No statement yet that says what it is worth.'),
      a.unknown.length > 0 && h('p', { class: 'warn' }, `Listed but not counted, because the app doesn’t know these words: ${a.unknown.join(', ')}.`),
      a.values.length > 2 && lines(a.values.map(v => ({ label: v.day, worth: v.amount })), [['worth', 'Worth', 'var(--band)']], 'USD', `What ${a.name} was worth`),
      a.holdings.length > 0 && [h('h3', {}, `Held on ${a.holdings[0].as_of}`), holdingsTable(a.holdings)],
      a.years.length > 0 && yearsPart(a),
      a.trades.length > 0 && h('details', {}, h('summary', {}, `${a.trades.length} thing${a.trades.length === 1 ? '' : 's'} that happened in it`), tradesTable(a.trades.slice(0, shown), d.means),
        a.trades.length > shown && h('button', { onclick: () => { shown += 100; app.redraw() } }, 'Show older ones')))), how]
}
