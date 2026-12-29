// The retirement arithmetic, so sliders answer at once. The same formulas as retire.py; a test holds the two together.
export const byAge = age => Math.max(Math.min(10 - .1 * (age - 20), 10), 5.5)
const monthly = percent => (1 + percent / 100) ** (1 / 12) - 1

/** The first payment, raised by `rise` each month, so that value grows to goal. */
export function needed(value, goal, months, rate, rise = 0) {
  if (months < 1) return null
  const grown = (1 + rate) ** months, each = Math.abs(rate - rise) < 1e-12 ? months * grown / (1 + rate) : (grown - (1 + rise) ** months) / (rate - rise)
  return (goal - value * grown) / each
}

/**
 * p: {value, income (a year), old (months since birth), age (at which work ends), saving, replace_pct, takeout, other, growth (null: by age), inflation, raises, goal, since (months since the plan was set), begun (1 when a month has begun but isn't over), shift}
 * All money in cents. What comes back is in today's money unless it says otherwise.
 */
export function nest(p) {
  const left = Math.max(Math.round(p.age * 12) - p.old - (p.begun || 0), 0), shift = p.shift || 0, up = monthly(p.raises), dear = 1 + monthly(p.inflation), since = p.since || 0
  const r = p.growth == null ? byAge(Math.floor(p.old / 12)) / 1200 + shift / 1200 : monthly(p.growth) + shift / 1200
  const later = p.growth == null ? (byAge(p.age) + shift) / 1200 : r
  /** What is needed when work ends after n months, in the money of that day. */
  const goalAt = n => p.goal ? p.goal * dear ** (n + since) : Math.max(p.income * (1 + up) ** n * p.replace_pct / 100 - p.other * 12 * dear ** (n + since), 0) / (p.takeout / 100)
  const goal = goalAt(left), rising = needed(p.value, goal, left, r, up), even = needed(p.value, goal, left, r)
  const path = []
  let v = p.value, pay = p.saving, free = null, put = 0
  for (let m = 0; m <= Math.max(left, 720); m++) {
    if (free == null && v >= goalAt(m)) free = m
    if (m <= left && (m % 12 === 0 || m === left)) path.push({ months: m, worth: v / dear ** m })
    if (m === left) break
    v = v * (1 + r) + pay; if (m < left) put += pay / dear ** m; pay *= 1 + up
  }
  const reaches = v / dear ** left
  if (free == null) for (let m = left, w = v, s = pay; m <= 900; m++) { if (w >= goalAt(m)) { free = m; break } w = w * (1 + r) + s; s *= 1 + up }
  // Afterwards: the same buying power each month, until nothing is left or age 100
  const spend = p.goal ? p.goal * dear ** (left + since) * p.takeout / 100 : goal * p.takeout / 100
  const rest = start => {
    const path = [], end = Math.max(1200 - p.old, left)
    let w = start, out = spend / 12, gone = null
    for (let m = left; m < end; m++) {
      w = w * (1 + later) - out; out *= dear
      if (w <= 0) { gone = m + 1; w = 0 }
      if ((m + 1 - left) % 12 === 0 || gone) path.push({ months: m + 1, worth: Math.max(w, 0) / dear ** (m + 1) })
      if (gone) break
    }
    return { path, gone }
  }
  const { path: tail, gone } = rest(v)
  path.push(...tail)
  return { left, rest, rate: r * 1200, goal: goal / dear ** left, goal_then: goal, rising, even, reaches, path, put, free, gone, spend: spend / 12 / dear ** left, share: p.income ? p.saving * 1200 / p.income : null, needShare: p.income && rising != null ? rising * 1200 / p.income : null }
}

/**
 * What the least each month is made of: [[key, cents a month, yearly rise in percent]]. Limits go up with prices, parts of pay with raises.
 * p: {least: [keys], income, match_pct, work_plan, extra, inflation, raises}, caps: this year's limits.
 */
export function leastParts(p, caps) {
  const has = k => p.least.includes(k), share = p.income * p.match_pct / 1200, cap = caps.plans[p.work_plan] || 0, own = Math.min(share, cap ? cap / 12 : share), out = []
  if (has('ira') && caps.ira) out.push(['ira', caps.ira / 12, p.inflation])
  if (p.work_plan !== 'none') {
    if (has('match')) out.push(['match', share, p.raises])
    if (has('own')) out.push(['own', own, p.raises])
    if (has('rest') && cap) out.push(['rest', cap / 12 - own, p.inflation])
  }
  if (has('family') && caps.family) out.push(['family', caps.family / 12, p.inflation])
  else if (has('hsa') && caps.hsa) out.push(['hsa', caps.hsa / 12, p.inflation])
  if (p.extra) out.push(['extra', p.extra, p.inflation])
  return out
}

/**
 * Save a share of income until the least alone is enough, then only the least.
 * p: as for nest, with parts (see leastParts), rate (percent of income) and ease (the month from which only the least goes in; null: the one the rate leads to).
 * The goal stays where it is, so once ease is fixed, `pay` follows from what the accounts are worth: more after a fall, less after a gain.
 */
export function aim(p) {
  const g = nest(p), left = g.left, r = g.rate / 1200, up = monthly(p.raises), dear = 1 + monthly(p.inflation)
  const parts = p.parts.map(([, a, rise]) => [a, monthly(rise)])
  const leastAt = m => parts.reduce((sum, [a, u]) => sum + a * (1 + u) ** m, 0)
  /** What must be there after m months for the least to do the rest, in the money of that day. */
  const enoughAt = m => { const n = left - m; return (g.goal_then - parts.reduce((sum, [a, u]) => sum + a * (1 + u) ** m * (Math.abs(r - u) < 1e-12 ? n * (1 + r) ** (n - 1) : ((1 + r) ** n - (1 + u) ** n) / (r - u)), 0)) / (1 + r) ** n }
  const usual = p.income * p.rate / 1200
  /** The first month in which the least is enough when `first` a month goes in until then. */
  const reach = first => { let v = p.value; for (let m = 0; m <= left; m++) { if (v >= enoughAt(m)) return m; v = v * (1 + r) + Math.max(first * (1 + up) ** m, leastAt(m)) } return null }
  const byRate = reach(usual), done = left > 0 && p.value >= enoughAt(0)
  const set = p.ease != null && p.ease > 0 ? Math.min(p.ease, left) : null
  // Without a set month, or when it has passed without enough being there, the usual rate goes on until it is
  const ease = done ? 0 : set ?? byRate ?? left
  // When the usual rate still gets there in that very month, it is the usual rate, not a figure a few cents beside it
  const pay = left < 1 ? null : done ? leastAt(0) : set && set !== byRate ? Math.max(needed(p.value, enoughAt(set), set, r, up), leastAt(0)) : Math.max(usual, leastAt(0))
  const run = (from, first) => {
    const path = []
    let v = p.value
    for (let m = 0; m <= left; m++) {
      if (m % 12 === 0 || m === left) path.push({ months: m, worth: v / dear ** m })
      v = v * (1 + r) + (m < from ? Math.max(first * (1 + up) ** m, leastAt(m)) : leastAt(m))
    }
    return { path, reaches: path.at(-1).worth }
  }
  return { left, r, leastAt, enoughAt, stopAt: m => g.goal_then / (1 + r) ** (left - m), done, ease, byRate, byNow: reach(p.saving), usual, pay, least: leastAt(0), enough: enoughAt(0), share: pay != null && p.income ? pay * 1200 / p.income : null, plan: run(ease, pay || 0), only: run(0, 0), late: p.ease != null && p.ease <= 0 && !done }
}

/**
 * What each target takes, and how to get there through pay. Each: {key, total, more (than now), own (of your pay into the workplace plan), ira (more into the IRA), over (fits in neither), from (the month the minimum is enough, or null)}.
 * More goes into the workplace plan up to its limit, then into what is left of the IRA's. now: {own, ira}: what goes into each at present, a month.
 */
export function targets(p, caps, now) {
  const a = aim(p), g = nest(p), cap = (caps.plans[p.work_plan] || 0) / 12, sum = parts => parts.reduce((s, x) => s + x[1], 0)
  const full = sum(leastParts({ ...p, least: ['ira', 'match', 'own', 'rest'], extra: 0 }, caps)), roomOwn = Math.max(cap - now.own, 0), roomIra = Math.max((caps.ira || 0) / 12 - now.ira, 0)
  const one = (key, total) => {
    const more = total - p.saving, up = Math.max(more, 0), own = Math.min(up, roomOwn), ira = Math.min(up - own, roomIra)
    return { key, total, more, own: now.own + own, ira, over: up - own - ira, from: aim({ ...p, saving: total }).byNow }
  }
  const out = [one('now', p.saving)]
  if (g.rising > 0) out.push(one('goal', g.rising))
  out.push(one('rate', a.usual))
  if (a.pay != null && !a.done && Math.abs(a.pay - a.usual) >= 100) out.push(one('plan', a.pay))
  if (full > 0) out.push(one('full', full))
  return out
}

/**
 * One pace of saving, walked month by month, and the two points on it: `ease`, the first month from which the minimum alone reaches the goal, and `stop`, the first
 * from which nothing more has to go in at all. a: from aim(). payAt(m): what goes in at the end of month m, in the money of that month.
 */
export function pace(value, a, inflation, payAt) {
  const dear = 1 + monthly(inflation), worth = [value]
  let ease = null, stop = null
  for (let m = 0; m <= a.left; m++) {
    if (ease == null && worth[m] >= a.enoughAt(m)) ease = m
    if (stop == null && worth[m] >= a.stopAt(m)) stop = m
    if (m < a.left) worth.push(worth[m] * (1 + a.r) + payAt(m))
  }
  /** From month `at` on, three ways: at the same pace, with only the minimum, with nothing. Each is a path in today's money, null before the split. */
  const split = at => {
    const run = pay => { const path = worth.map((v, m) => m < at ? null : v); for (let m = at; m < a.left; m++) path[m + 1] = path[m] * (1 + a.r) + pay(m); return path.map((v, m) => v == null ? null : v / dear ** m) }
    return { before: worth.map((v, m) => m > at ? null : v / dear ** m), on: run(payAt), least: run(a.leastAt), none: run(() => 0) }
  }
  return { ease, stop, reaches: worth[a.left] / dear ** a.left, split }
}

/**
 * What is left over each month if all of it went to retirement: income rises with raises; spending, with the cushion on top, and what is planned rise with prices.
 * p: {income, spending (both what reaches and leaves the bank now, a month), unseen (saved from pay before that), cushion (percent), raises, inflation}, plans: m => cents in today's money.
 */
export function sparing(p, plans = () => 0) {
  const up = 1 + monthly(p.raises), dear = 1 + monthly(p.inflation)
  return m => p.unseen * up ** m + Math.max(p.income * up ** m - (p.spending * (1 + p.cushion / 100) + plans(m)) * dear ** m, 0)
}

/** The least each month is made of, for the plan as it is kept, and all that the arithmetic takes. d: what /retirement sends. */
export function kept(d) {
  const p = d.plan, begun = Math.round(p.age * 12) - d.months_old - d.months
  const q = { ...p, value: d.value || 0, income: d.income, old: d.months_old, begun, since: d.since, saving: d.saving, least: p.least.split('|').filter(Boolean), match_pct: d.match_pct, work_plan: d.work_plan, ease: p.ease_age != null ? Math.round(p.ease_age * 12) - d.months_old - begun : null }
  q.parts = leastParts(q, d.limits)
  return q
}
