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

/** Each tax year's IRA contributions beside the limit, and what proves them. */
function limitsPart(app, c) {
  if (!c?.years.length) return null
  const names = { '01': 'January', '02': 'February', '03': 'March', '04': 'April', '05': 'May', '06': 'June', '07': 'July', '08': 'August', '09': 'September', 10: 'October', 11: 'November', 12: 'December' }
  const open = (id, text) => h('button', { class: 'link', onclick: () => app.go('document', id) }, text)
  const proof = y => [h('div', {}, `${y.count} payment${y.count === 1 ? '' : 's'}, ${y.seen < y.count ? y.seen : y.count > 1 ? 'all' : ''} seen leaving the bank`),
    y.printed && h('div', { class: y.printed.agrees ? 'sub' : 'warn' }, y.printed.agrees ? 'Same total on ' : `${plain(Math.abs(y.printed.off))} ${y.printed.off > 0 ? 'more' : 'less'} than on `, open(y.printed.source_id, `the statement of ${y.printed.as_of}`)),
    y.missing.length > 0 && h('div', { class: 'warn' }, `None in ${y.missing.map(m => names[m.slice(5)]).join(', ')}`)]
  const says = y => {
    const next = y.coming, out = []
    if (y.crossed) out.push(`${y.year} is ${plain(y.over)} over. The payment of ${plain(y.crossed.amount)} on ${y.crossed.day} crossed the limit; before it the total was ${plain(y.crossed.before)}. ${y.crossed.out_since ? `${plain(y.crossed.out_since)} was taken out since.` : 'The statements show nothing taken out since.'}`)
    if (y.early) out.push(`${y.early.count} payment${y.early.count === 1 ? '' : 's'} (${plain(y.early.amount)}) came before April 15, ${y.year}, when ${y.year - 1} still had ${plain(y.early.unused)} free, and counted for ${y.year}.`)
    if (y.carried > 0) out.push(`${plain(y.carried)} from before was still over when ${y.year} began. ${y.left ? `${plain(y.left)} of it doesn’t fit under this year’s limit so far.` : 'It fits under this year’s limit so far.'}`)
    if (next && (y.carried > 0 || next.over > 0)) out.push(`With ${next.count === 1 ? 'one more usual payment' : `${next.count} more usual payments`} of ${plain(next.each)}, ${next.over ? `${plain(next.over)} would be over at the end of ${y.year}` : `nothing would be over at the end of ${y.year}`}${next.over && !next.without ? '; without, nothing would be' : ''}.`)
    return out
  }
  const said = [...c.years].reverse().flatMap(says)
  return h('section', {}, h('h2', {}, 'IRA contributions and the yearly limit'),
    said.map(t => h('p', {}, t)),
    table(['Tax year', '>Put in', '>Limit', '>Left', 'What proves it'], c.years.map(y => h('tr', {}, h('td', {}, y.year), h('td', { class: 'r' }, plain(y.total)), h('td', { class: 'r' }, y.limit ? plain(y.limit) : h('span', { class: 'sub' }, 'not known')),
      h('td', { class: 'r' }, !y.limit ? '' : y.over ? h('span', { class: 'warn' }, `${plain(y.over)} over`) : plain(y.unused)), h('td', {}, y.count ? proof(y) : 'Nothing put in')))),
    h('p', { class: 'sub' }, `Counts ${c.accounts.map(a => a.name).join(' and ')} together. Workplace plans such as a SIMPLE IRA have their own limits. What is over is taxed ${c.tax}% for each year it stays in. A Roth IRA also has an income limit, which isn’t checked here. Not tax advice: `,
      h('a', { href: 'https://www.irs.gov/retirement-plans/plan-participant-employee/retirement-topics-ira-contribution-limits', target: '_blank', rel: 'noreferrer' }, 'the IRS on these limits'), '.'))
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
    limitsPart(app, d.contributions),
    d.accounts.map(a => h('section', {}, h('h2', {}, a.name, a.institution && !a.name.includes(a.institution) && h('small', { class: 'sub' }, ` ${a.institution}`)),
      h('p', { class: 'sub' }, a.closed_on ? `Closed on ${a.closed_on}. ` : '', a.value != null ? [`Worth ${plain(a.value)} on ${a.as_of}`, a.cost != null && `, with a cost of ${plain(a.cost)}`, '.'] : 'No statement yet that says what it is worth.'),
      a.unknown.length > 0 && h('details', {}, h('summary', { class: 'warn' }, `${a.unknown.length} kind${a.unknown.length === 1 ? '' : 's'} of row listed but not counted`), h('p', { class: 'sub' }, 'The app can’t tell from their words whether money went in, came out or was moved. They change nothing above.'), h('ul', {}, a.unknown.slice(0, 40).map(u => h('li', {}, u)))),
      a.values.length > 2 && lines(a.values.map(v => ({ label: v.day, worth: v.amount })), [['worth', 'Worth', 'var(--band)']], 'USD', `What ${a.name} was worth`),
      a.holdings.length > 0 && [h('h3', {}, `Held on ${a.holdings[0].as_of}`), holdingsTable(a.holdings)],
      a.years.length > 0 && yearsPart(a),
      a.trades.length > 0 && h('details', {}, h('summary', {}, `${a.trades.length} thing${a.trades.length === 1 ? '' : 's'} that happened in it`), tradesTable(a.trades.slice(0, shown), d.means),
        a.trades.length > shown && h('button', { onclick: () => { shown += 100; app.redraw() } }, 'Show older ones')))), how]
}
