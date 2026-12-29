// Whether something you start would pay: the money it takes, the hours, and the pay it costs you. All amounts in cents of today's money, a month unless said otherwise.
const WEEKS = 52 / 12, SELF = .9235 * .153           // self-employment tax: 15.3% of 92.35% of the profit

/**
 * p: {start, resale (percent of it you get back at the end), ramp (months until sales are as planned), price and cost (of one sale), sales (a month), fixed,
 *     each (hours for one sale), other (hours a week beside those), off (hours a week taken from normal work), wage (an hour before tax), match (percent of pay the employer adds),
 *     mine (what an hour of your free time is worth to you), tax (percent of the next dollar, federal and state), years, want (percent a year the money should bring), inflation}
 */
export function month(p, share = 1) {
  const sold = p.sales * share, hours = sold * p.each + p.other * WEEKS, off = Math.min(p.off * WEEKS, hours), income = sold * p.price, costs = sold * p.cost + p.fixed, profit = income - costs, self = Math.max(profit, 0) * SELF
  const tax = self + (Math.max(profit, 0) - self / 2) * p.tax / 100, keep = 1 - p.tax / 100 - .0765, lost = off * p.wage * (keep + p.match / 100), time = (hours - off) * p.mine
  return { sold, hours, off, income, costs, profit, tax, lost, net: profit - tax - lost, time, hourly: hours ? (profit - tax) / hours : null, job: p.wage * keep }
}

/** Money in and out: today, then at the end of each month, in the money of that month. timed: your free hours cost what they are worth to you. */
export function flows(p, timed = false) {
  const n = Math.max(Math.round(p.years * 12), 1), dear = (1 + p.inflation / 100) ** (1 / 12), out = [-p.start]
  for (let m = 1; m <= n; m++) {
    const x = month(p, p.ramp > 0 ? Math.min((m - 1) / p.ramp, 1) : 1)
    out.push((x.net - (timed ? x.time : 0) + (m === n ? p.start * p.resale / 100 : 0)) * dear ** m)
  }
  return out
}

/** What the flows are worth today when money brings `rate` percent a year elsewhere. */
export const worth = (list, rate) => {
  const g = (1 + rate / 100) ** (1 / 12)
  return list.reduce((s, v, m) => s + v / g ** m, 0)
}

/** The yearly return on the money put in, in percent. Null: it never all comes back. NaN: nothing was put in. Infinity: over 1,000 a year. */
export function yearly(list) {
  if (!list.some(v => v < 0)) return NaN
  if (list.reduce((s, v) => s + v, 0) < 0) return null
  if (worth(list, 1000) > 0) return Infinity
  let low = 0, high = 1000
  for (let i = 0; i < 60; i++) {
    const mid = (low + high) / 2
    if (worth(list, mid) > 0) low = mid
    else high = mid
  }
  return (low + high) / 2
}

/** The smallest number from 0 to top for which good() holds, when more is only ever better. Null when it never does. */
function least(good, top) {
  if (!good(top)) return null
  let low = 0, high = top
  for (let i = 0; i < 60; i++) {
    const mid = (low + high) / 2
    if (good(mid)) high = mid
    else low = mid
  }
  return high
}

/** Each bar to clear, with the sales, the income a month and the price that just clear it. */
export function bars(p) {
  const tests = { costs: q => month(q).profit >= 0, even: q => month(q).net >= 0, money: q => worth(flows(q), q.want) >= 0, time: q => worth(flows(q, true), q.want) >= 0 }
  return Object.entries(tests).map(([key, ok]) => {
    const sales = least(x => ok({ ...p, sales: x }), Math.max(p.sales, 1) * 100), price = p.sales > 0 ? least(x => ok({ ...p, price: x }), Math.max(p.price, 100) * 100) : null
    return { key, met: ok(p), sales, income: sales == null ? null : sales * p.price, price }
  })
}

/** All the answers at once. sums: what it has brought in all after each month, in today's money. */
export function venture(p) {
  const list = flows(p), timed = flows(p, true), dear = (1 + p.inflation / 100) ** (1 / 12), sums = []
  let sum = 0
  list.forEach((v, m) => { sum += v / dear ** m; sums.push(sum) })
  const last = sums.findLastIndex(v => v < 0), back = last === sums.length - 1 ? null : last + 1
  // The most worth paying to begin: what the months after it are worth today, when part of it comes back at the end
  const g = (1 + p.want / 100) ** (1 / 12), n = list.length - 1, returned = p.resale / 100 * (dear / g) ** n
  const room = l => returned >= 1 ? null : Math.max((worth([0, ...l.slice(1)], p.want) - p.start * returned) / (1 - returned), 0)
  return { usual: month(p), sums, back, deepest: Math.max(-Math.min(...sums), 0), rate: yearly(list), rateTimed: yearly(timed), most: room(list), mostTimed: room(timed), bars: bars(p) }
}
