// One loan: what paying more each month, or a sum at once, would save.
import { lines } from './chart.js'
import { amt, api, h, plain, r, slider, sub, table } from './lib.js'

/** Month by month until nothing is owed. owed, pay, more, once in cents, rate in percent a year.
 *  Gives {months, interest, path: what is owed after each month} or null when the payment doesn't even cover the interest. */
export function payoff(owed, rate, pay, once = 0) {
  const i = rate / 1200, path = [Math.max(owed - once, 0)]
  let left = path[0], interest = 0
  if (left > 0 && pay <= left * i) return null
  while (left > 0 && path.length <= 1200) {
    const cost = Math.round(left * i)
    interest += cost; left = Math.max(left + cost - pay, 0); path.push(left)
  }
  return left > 0 ? null : { months: path.length - 1, interest, path }
}
export const span = m => [m >= 12 && `${Math.floor(m / 12)} year${m >= 24 ? 's' : ''}`, m % 12 && `${m % 12} month${m % 12 > 1 ? 's' : ''}`].filter(Boolean).join(' and ') || 'no time'
const month = (from, n, long) => { const d = new Date(`${from.slice(0, 7)}-01T00:00`); d.setMonth(d.getMonth() + n); return d.toLocaleDateString('en-US', { month: long ? 'long' : 'short', year: 'numeric' }) }

export async function loanView(app, id) {
  const l = await api(`/loans/${id}`), cur = app.status.currency, money = v => plain(v, cur)
  const head = h('div', { class: 'head' }, h('h1', {}, l.name), h('span', { class: 'grow' }), h('button', { onclick: () => app.go('accounts') }, 'All accounts'))
  if (l.closed_on || l.owed === 0) return [head, h('p', { class: 'goodtext' }, l.closed_on ? `Paid off ${l.closed_on}.` : 'Nothing is owed any more.')]
  if (l.owed == null) return [head, h('p', {}, 'What is still owed isn’t known. Add a statement of this loan, or type the current amount in Accounts.')]
  const now = { pay: l.usual || Math.max(Math.round(l.owed / 60), 1000), rate: l.rate ?? 5, more: 0, once: 0 }, out = h('div', {})
  const draw = () => {
    const as = payoff(l.owed, now.rate, now.pay), sooner = payoff(l.owed, now.rate, now.pay + now.more, now.once), changed = now.more || now.once
    if (!sooner) return out.replaceChildren(h('p', { class: 'warn' }, `${money(now.pay + now.more)} a month doesn’t cover the interest, so the loan would never end.`))
    const longest = Math.max(as?.path.length || 0, sooner.path.length), step = Math.max(1, Math.ceil(longest / 60)), at = [...Array(longest).keys()].filter(m => m % step === 0 || m === longest - 1)
    out.replaceChildren(
      h('p', { class: 'sum' }, h('span', {}, 'Paid off in ', h('b', { class: 'ink' }, sooner.months ? month(l.as_of, sooner.months, true) : 'one go')), as && changed ? h('span', { class: 'goodtext' }, `${span(as.months - sooner.months)} sooner, and ${money(as.interest - sooner.interest)} less interest`) : !as && h('span', {}, 'Without the extra it would never end')),
      lines(at.map(m => ({ label: month(l.as_of, m), as: as ? as.path[m] ?? 0 : null, sooner: sooner.path[m] ?? 0 })), changed ? [['as', 'As you pay now', 'var(--band)'], ['sooner', 'With the extra', 'var(--good)', true]] : [['as', 'Still owed', 'var(--band)']], cur, `What is owed on ${l.name}, month by month`),
      table(['', '>Months left', '>Interest still to pay', '>In all'], [['As you pay now', as], ...(changed ? [['With the extra', sooner]] : [])].map(([t, x]) => h('tr', {}, h('td', {}, t), x ? [r(x.months), r(amt(x.interest, cur, 'guess')), r(amt(l.owed + x.interest, cur, 'guess'))] : h('td', { colspan: 3 }, 'Never ends')))))
  }
  const slide = (id_, label, k, max, step, words, more = {}) => slider({ id: `l-${id_}`, label, min: 0, max, step, value: now[k], money: k !== 'rate', words, set: v => { now[k] = v; draw() }, ...more }).el
  draw()
  return [head, h('p', {}, h('b', { class: 'ink' }, `${money(l.owed)} is owed`), ` as of ${l.as_of}.`), h('div', { class: 'sliders' },
    slide('p', 'You pay each month', 'pay', Math.max(now.pay * 2, 50000), 500, () => l.usual ? `Usually ${money(l.usual)}` : 'No payments here yet, so this is a guess', { most: 1e8 }), slide('r', 'Interest rate, % a year', 'rate', 30, .05, () => l.rate != null ? `About ${l.rate}%, going by what was charged` : 'Not known from the statements yet. Copy it from one', { most: 100 }),
    slide('m', 'Extra each month', 'more', Math.max(now.pay, 50000), 500, v => v ? `${money(now.pay + v)} together` : 'Nothing extra', { most: 1e8 }), slide('o', 'A sum at once', 'once', l.owed, 1000, v => v ? `${money(Math.max(l.owed - v, 0))} left right after` : 'Nothing at once')),
  out, sub('Interest is counted once a month and the rate is taken to stay. Tell the lender that extra money goes to principal, or some of them only move the next due date. Nothing on this page is saved.')]
}
