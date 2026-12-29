// Arithmetic for what may cost money one day. All amounts in cents of today's money; months count from now.

/** What a loan costs a month. rate: percent a year. */
export const payment = (loan, rate, years) => { const r = rate / 1200, n = years * 12; return n < 1 ? 0 : r ? loan * r / (1 - (1 + r) ** -n) : loan / n }

/** A home's price turned into what it takes to buy it and what it costs a month. Closing costs are put at 3% of the price. */
export function home({ price, down, rate, years, tax, upkeep }) {
  const loan = payment(price * (1 - down / 100), rate, years), rest = price * tax / 1200, care = price * upkeep / 1200
  return { amount: Math.round(price * (down + 3) / 100), monthly: Math.round(loan + rest + care), loan: Math.round(loan), rest: Math.round(rest), care: Math.round(care) }
}

/** Months until a car has gone its last mile, from what it has gone, how far it goes a year and how far it should go. Null when that can't be said. */
export const wornIn = ({ miles, a_year, last }) => a_year > 0 && last > 0 && miles >= 0 ? Math.max(Math.round((last - miles) / a_year * 12), 0) : null

/** What living costs more in month m, by everything that has begun by then. What the same things cost now is taken off once, however many replace it. */
export function extraAt(things, now, m) {
  const on = things.filter(f => f.monthly && f.in != null && f.in <= m && (f.left == null || m <= f.left))
  return on.reduce((s, f) => s + f.monthly, 0) - [...new Set(on.flatMap(f => f.takes))].reduce((s, c) => s + Math.max(now[c] || 0, 0), 0)
}

/** What to put aside a month for one thing until it comes. Null without a date. */
export const asideFor = f => { const short = Math.max(f.amount - f.set_aside, 0); return !short ? 0 : f.in == null ? null : short / Math.max(f.in, 1) }

/** What to put aside in month m for all of them. */
export const asideAt = (things, m) => things.reduce((s, f) => s + (f.in != null && m < Math.max(f.in, 1) ? asideFor(f) : 0), 0)
