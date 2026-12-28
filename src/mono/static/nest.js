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
  let w = v, out = spend / 12, gone = null
  const end = Math.max(1200 - p.old, left)
  for (let m = left; m < end; m++) {
    w = w * (1 + later) - out; out *= dear
    if (w <= 0) { gone = m + 1; w = 0 }
    if ((m + 1 - left) % 12 === 0 || gone) path.push({ months: m + 1, worth: Math.max(w, 0) / dear ** (m + 1) })
    if (gone) break
  }
  return { left, rate: r * 1200, goal: goal / dear ** left, goal_then: goal, rising, even, reaches, path, put, free, gone, spend: spend / 12 / dear ** left, share: p.income ? p.saving * 1200 / p.income : null, needShare: p.income && rising != null ? rising * 1200 / p.income : null }
}
