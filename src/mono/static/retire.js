// Retirement: what to save, answered live. Sliders try things out; nothing is kept until "Keep this plan".
import { lines } from './chart.js'
import { amt, api, ask, field, fromCents, h, pick, plain, post, slider, svg, toCents } from './lib.js'
import { asideAt, extraAt } from './future.js'
import { aim, leastParts, nest, pace, sparing, targets } from './nest.js'

const table = (heads, rows) => h('div', { class: 'scroll' }, h('table', {}, h('thead', {}, h('tr', {}, heads.map(x => h('th', { class: x.startsWith('>') && 'r' }, x.replace('>', ''))))), h('tbody', {}, rows)))
const input = (value, more = {}) => h('input', { value: value ?? '', ...more })
const r = (...x) => h('td', { class: 'r' }, ...x)
const percent = (box, what) => { const n = Number(box.value.replace('%', '').replace('−', '-')); if (!box.value.trim() || !Number.isFinite(n)) throw new Error(`Write ${what} as a number, such as 3.`); return n }
export const body = (p, more) => ({ model: p.model, born: p.born, age: p.age, goal: p.goal, income: p.income, replace_pct: p.replace_pct, takeout: p.takeout, other: p.other, growth: p.growth, inflation: p.inflation, raises: p.raises, unseen: p.unseen, accounts: p.accounts ? p.accounts.split('|').filter(Boolean).map(Number) : [], span: p.span, rate: p.rate, least: p.least?.split('|').filter(Boolean), extra: p.extra, match_pct: p.match_pct, work_plan: p.work_plan, ease_age: p.ease_age, skip: p.skip?.split('|').filter(Boolean), ...more })
let tried = null                 // what the sliders say, kept while you look at other pages

/** A typed amount that the plan's statements speak against. */
function oddPart(app, d, money) {
  if (!d.odd) return null
  const w = d.workplace, fix = () => app.act(() => api('/retirement', { method: 'PUT', body: body(d.plan, { unseen: 0 }) }), 'The statements’ figure is used now')
  return h('div', { class: 'needs' }, h('p', {}, h('b', { class: 'ink' }, d.odd.yearly ? 'This looks like a year’s amount entered as a month’s. ' : 'Two figures disagree. '), `You typed ${money(d.odd.typed)} a month saved from your pay. The statements of ${w.account} show ${money(w.own + w.employer)} over ${w.months} months: ${money(w.own)} of yours and ${money(w.employer)} from your employer, ${money(w.monthly)} a month.`), h('button', { class: 'primary', onclick: fix }, `Use ${money(w.monthly)} a month, from the statements`))
}

/** Where "you save" comes from, part by part, and what looks wrong in it. */
function savingPart(app, d, money) {
  const w = d.recent
  const count = (x, on) => app.act(() => api('/retirement', { method: 'PUT', body: body(d.plan, { skip: d.seen_parts.filter(y => y === x ? !on : !y.counts).map(y => y.category) }) }), on ? `${x.category} counts for retirement` : `${x.category} doesn’t count for retirement`)
  const rows = [...d.seen_parts.map(x => [h('label', {}, h('input', { type: 'checkbox', checked: x.counts, onchange: e => count(x, e.target.checked) }), ' ', x.category), `left your everyday accounts, the average of the last ${d.span} months${x.counts ? '' : '. Not counted'}`, x.monthly, !x.counts]),
    d.unseen > 0 && ['Saved from pay before it arrives', d.unseen_by === 'you' ? 'the monthly amount you typed' : `${money(w.own)} of yours and ${money(w.employer)} from your employer, over ${w.months} months of ${w.account} statements`, d.unseen]].filter(Boolean)
  return h('section', {}, h('h2', {}, 'What you save now'),
    rows.length ? table(['Where', '>A month', '>Of income'], [...rows.map(([a, b, v, off]) => h('tr', { class: off && 'idle' }, h('td', {}, a, h('div', { class: 'sub small' }, b)), r(money(v)), r(d.income ? `${(v * 1200 / d.income).toFixed(1)}%` : ''))), h('tr', { class: 'total' }, h('td', {}, 'Together'), r(money(d.saving)), r(d.saving_share == null ? '' : `${d.saving_share}%`))]) : h('p', {}, 'Nothing seen yet.'),
    d.seen_parts.length > 0 && h('p', { class: 'sub' }, 'Untick what isn’t meant for retirement, such as shares bought for something else. What such an account already holds is left out under Change the plan, Accounts that count.'),
    h('p', { class: 'sub' }, `The percentage is this divided by ${d.plan.income ? 'the yearly income you wrote' : 'what came into your accounts'}, ${money(d.income)}. The guides count retirement savings this way, the employer’s part included.`))
}

const LINES = [['plan', 'Your plan', 'var(--line-plan)'], ['now', 'As you save now', 'var(--line-now)'], ['least', 'Only your minimum', 'var(--line-least)'], ['goal', 'Just enough for the goal', 'var(--ink)', '5 4'], ['high', 'Your plan, return 1 point higher', 'var(--line-plan)', '2 3'], ['low', 'Your plan, return 2 points lower', 'var(--line-plan)', '7 3'], ['none', 'Nothing more from today', 'var(--pencil)', '2 3']]
const PARTS = { ira: ['IRA, Roth or traditional, filled up', 'One limit for both together. A Roth IRA takes money after tax, and what comes out later is tax-free.'], match: ['Your employer’s match', 'On top of your own limits, and before tax.'], own: ['The part of your pay that earns the match', 'Usually before tax. An employer who matches adds nothing without it.'],
  rest: ['The rest of your pay up to the plan’s limit', 'Together with the line above, this fills your side of the workplace plan.'], hsa: ['HSA for yourself, filled up', 'Only with a health plan that allows one.'], family: ['HSA for a family, filled up', 'Takes the place of the line above.'], extra: ['Something else each month', 'Such as a brokerage account. It has no limit.'] }

export async function retireView(app) {
  const d = await api('/retirement'), cur = app.status.currency, p = d.plan, money = v => plain(Math.round(v), cur), round = v => money(Math.round(v / 100) * 100).replace(/[.,]00$/, ''), each = n => n?.rising == null ? 'not possible any more' : n.rising <= 0 ? 'nothing more' : plain(n.rising, cur)
  // A page can be newer than the server it talks to, until the app is started again
  d.living ??= {}; d.ahead ??= { things: [], now: {} }; d.spare ??= { cushion: 10, over: 12, room: true }; d.past ??= { points: [], since: [] }
  const head = h('div', { class: 'head' }, h('h1', {}, 'Retirement'), h('span', { class: 'grow' }), h('button', { onclick: () => app.go('steps') }, 'Saving steps'), h('button', { onclick: () => app.go('social') }, 'Social Security'), h('button', { onclick: () => app.go('piles') }, 'Piles'), h('button', { class: p ? '' : 'primary', onclick: () => planForm(app, d) }, p ? 'Change the plan' : 'Start'))
  const accounts = !d.accounts.length ? h('div', { class: 'needs' }, h('p', {}, 'No investment account is here yet, so nothing counts as already saved. Add one with its balance, or its statements under Add files. Each new balance works out the monthly amount again.'), h('button', { onclick: () => app.go('accounts') }, 'Add an account')) : d.value == null ? h('p', { class: 'warn' }, 'The accounts chosen have no balance yet, so nothing counts as already saved.') : null
  if (!p) return [head, h('p', {}, 'How much to save follows from your income, your age and what your accounts are worth. It changes when one of them does. Start from the assumptions of The Money Guy Show or Fidelity, and change any of them.'), accounts, d.seen > 0 && h('p', {}, `About ${money(d.seen)} a month went from your accounts into retirement and investments over the last 12 months.`)]
  if (!d.need) return [head, accounts, h('p', {}, 'No income is known yet. Write what you earn a year under Change the plan.')]
  const m = d.models[p.model], born = d.months_old, begun = Math.round(p.age * 12) - born - d.months, caps = d.limits
  const kept = { age: p.age, saving: d.saving, replace_pct: p.replace_pct, takeout: p.takeout, other: p.other, growth: p.growth, inflation: p.inflation, raises: p.raises, goal: p.goal, rate: p.rate, ease_age: p.ease_age, least: p.least, extra: p.extra, match_pct: d.match_pct, work_plan: d.work_plan, span: p.span }
  const id = p.created_at + d.saving + d.value, now = tried && tried.id === id ? tried : { id, ...kept, tilt: 0, after: false, past: true, ahead: 'all', on: { goal: true, plan: true, now: true, least: true }, unit: 'today', way: 'plan', at: 'stop', cut: null }
  tried = now
  const months = age => Math.round(age * 12) - born - begun, ageAt = n => (born + begun + n) / 12, says = age => { const a = Math.round(age * 12); return a % 12 ? `${Math.floor(a / 12)} and ${a % 12} month${a % 12 === 1 ? '' : 's'}` : `${a / 12}` }
  const brief = age => { const a = Math.round(age * 12); return `${Math.floor(a / 12)}${a % 12 ? ` y ${a % 12} m` : ''}` }
  const year = n => { const [y, mo] = new Date().toISOString().split('-').map(Number), t = y * 12 + mo - 1 + n; return `${Math.floor(t / 12)}-${String(t % 12 + 1).padStart(2, '0')}` }
  /** What the arithmetic takes. The month from which the minimum is enough, unless you fixed one, is where your rate leads from today's real worth. */
  const facts = (from, more) => {
    const q = { ...from, value: Math.round((d.value || 0) * (1 + (from.tilt || 0) / 100)), income: d.income, old: born, begun, since: from.goal === p.goal && from.other === p.other ? d.since : 0, least: from.least.split('|').filter(Boolean), ...more }
    q.parts = leastParts(q, caps)
    q.ease = from.ease_age != null ? months(from.ease_age) : from.tilt ? aim({ ...q, value: d.value || 0, ease: null }).byRate || null : null
    return q
  }
  const live = h('div'), below = h('div'), stops = h('div'), change = h('div'), spareTop = h('div'), spareEnd = h('div'), told = {}, top = Math.max(d.saving * 2, d.income / 12 * .6)
  const sliders = [
    ['rate', 'Save until the minimum is enough', 5, 60, 1, v => `${v}% of income`],
    ['ease_age', 'Only the minimum from age', Math.ceil(d.age_now * 4) / 4, p.age, .25, v => `${brief(v)}${now.ease_age == null ? ', by the rate' : ''}`],
    ['tilt', 'Try: accounts up or down', -60, 60, 5, v => v ? `${v > 0 ? '+' : '−'}${Math.abs(v)}%, ${round((d.value || 0) * (1 + v / 100))}` : 'as they are'],
    ['saving', 'Try: what you put in now', 0, Math.ceil(top / 10000) * 10000, 2500, v => `${round(v)} a month (${(v * 1200 / d.income).toFixed(0)}%)`],
    ['age', 'Stop working at', Math.max(Math.ceil(d.age_now) + 1, 40), 75, 1, v => `${v}`],
    ['growth', 'Return a year, before inflation', 2, 12, .1, v => `${Number(v).toFixed(1)}%${now.growth == null ? ', by your age' : ''}`],
    ['replace_pct', 'Spend then, of your last income', 30, 120, 1, v => now.goal ? 'your own number is used' : `${v}%`],
    ['other', 'From elsewhere then, a month, such as Social Security', 0, 400000, 5000, v => now.goal ? 'your own number is used' : v ? round(v) : 'nothing'],
    ['raises', 'Your raises a year', 0, 8, .1, v => `${Number(v).toFixed(1)}%`],
  ]
  let led = null, settle = null
  const shownAt = k => k === 'growth' && now.growth == null ? d.growth : k === 'ease_age' && now.ease_age == null ? led ?? now.age : now[k]
  const TYPED = { rate: 100, tilt: 500, saving: 1e8, age: 90, growth: 20, replace_pct: 200, other: 1e8, raises: 20 }, CASH = ['saving', 'other']
  const boxes = sliders.map(([k, label, min, max, step, words]) => {
    const x = slider({ id: `s-${k}`, label, min, max, step, words, most: TYPED[k] ?? max, money: CASH.includes(k), value: shownAt(k), set: v => { now[k] = v; if (k === 'age' && now.ease_age > v) now.ease_age = v; draw() } })
    told[k] = () => x.show(shownAt(k), { max: k === 'ease_age' ? now.age : null, off: (k === 'replace_pct' || k === 'other') && !!now.goal })
    return x.el
  })
  const same = (a, b) => Object.keys(kept).every(k => a[k] === b[k])
  const reset = h('button', { onclick: () => { Object.assign(now, kept, { tilt: 0, typed: null }); fill(); draw() } }, 'Back to my plan')
  const keep = h('button', { class: 'primary', onclick: () => {
    const save = k => now[k] === kept[k] ? p[k] : now[k]
    app.act(() => api('/retirement', { method: 'PUT', body: body(p, { age: now.age, growth: now.growth, replace_pct: now.replace_pct, other: now.other, raises: now.raises, goal: now.goal, rate: now.rate, least: now.least.split('|').filter(Boolean), extra: now.extra, span: now.span, match_pct: save('match_pct'), work_plan: save('work_plan'), ease_age: settle }) }), 'Plan kept', () => { tried = null })
  } }, 'Keep this plan')
  const loose = h('button', { onclick: () => { now.ease_age = null; draw() } }, 'Let the rate decide the age')

  // Boxes to type in, and the parts of the minimum
  const typed = (value, label, read, more = {}) => { const box = input(value, { inputmode: 'decimal', 'aria-label': label, ...more }); box.onchange = () => { try { read(box.value.trim()); box.setCustomValidity('') } catch (e) { box.setCustomValidity(e.message); box.reportValidity(); return } draw() }; return box }
  // Your own number, in whichever way you think of it. It is kept in today's money; the other ways are worked out from that.
  const far = () => (1 + now.inflation / 100) ** (Math.max(months(now.age), 0) / 12), UNITS = { today: () => 1, then: far, month: () => now.takeout / 1200 }
  const goalBox = typed('', 'The amount you want at retirement', v => { const n = v ? toCents(v) : null; if (v && !(n > 0)) throw new Error('Write an amount, such as 1500000.'); now.typed = n ? { unit: now.unit, amount: n } : null; now.goal = n ? Math.round(n / UNITS[now.unit]()) : null }, { id: 'r-goal' })
  const unitPick = pick([{ id: 'today', name: 'in today’s money' }, { id: 'then', name: 'in the money of that year' }, { id: 'month', name: 'a month to spend, in today’s money' }], now.unit); unitPick.id = 'r-unit'; unitPick.setAttribute('aria-label', 'What the amount means'); unitPick.onchange = () => { now.unit = unitPick.value; now.typed = null; fill(); draw() }
  const fromIncome = h('button', { onclick: () => { now.goal = now.typed = null; fill(); draw() } }, 'Work it out from my income instead')
  const goalSays = h('div')
  const drawGoal = g => {
    const y = year(g.left).slice(0, 4), f = far(), show = v => round(v)
    goalBox.placeholder = `now ${round(g.goal * UNITS[now.unit]())}`; fromIncome.hidden = !now.goal
    goalSays.replaceChildren(h('p', {}, now.goal ? h('b', { class: 'ink' }, 'Your own number: ') : 'From your income: ', h('b', { class: 'ink' }, `${show(g.goal)} in today’s money`), ` is ${show(g.goal * f)} in the money of ${y}, and gives ${show(g.spend)} a month to spend in today’s money.`),
      h('details', {}, h('summary', {}, `What an amount in ${y} is worth today`), table([`>In the money of ${y}`, '>In today’s money', '>A month to spend, today’s money', '>Nothing more has to go in from'], [100, 150, 200, 300, 400, 500, 750].map(n => { const v = n * 1e6, t = v / f, need = t * dearAt(g) / (1 + g.rate / 1200) ** g.left; return h('tr', {}, r(round(v)), r(round(t)), r(round(t * now.takeout / 1200)), r(`${round(need)} today`)) })),
        h('p', { class: 'sub' }, `With prices up ${now.inflation}% a year for ${(g.left / 12).toFixed(1)} years, something that costs $1 now costs $${f.toFixed(2)} then. The monthly amount uses ${now.takeout}% of the savings in the first year, before tax. The last column is what would already have to be in the accounts today.`)))
  }
  const dearAt = g => (1 + now.inflation / 100) ** (g.left / 12)
  const extraBox = typed('', 'Something else each month', v => { now.extra = v ? Math.abs(toCents(v)) : 0 }, { size: 9 })
  const matchBox = typed('', 'Percent of your pay the employer adds', v => { const n = Number(v.replace('%', '')); if (!Number.isFinite(n) || n < 0 || n > 100) throw new Error('Write a percent, such as 3.'); now.match_pct = n }, { size: 4 })
  const planPick = pick([...Object.entries(d.plans).map(([id, name]) => ({ id, name })), { id: 'none', name: 'No workplace plan' }], now.work_plan); planPick.id = 'r-plan'; planPick.onchange = () => { now.work_plan = planPick.value; draw() }
  const spanPick = pick([...new Set([...Object.keys(d.averages).map(Number)])].sort((a, b) => a - b).map(n => ({ id: String(n), name: `the last ${n} months` })), String(now.span)); spanPick.id = 'r-span'; spanPick.onchange = () => { now.span = Number(spanPick.value); now.saving = d.averages[now.span]; draw() }
  const cells = {}, picks = {}
  const lineOf = k => {
    const [name, note] = PARTS[k], tick = k === 'extra' ? null : h('input', { type: 'checkbox', id: `r-${k}`, onchange: e => { const on = new Set(now.least.split('|').filter(Boolean)); e.target.checked ? on.add(k) : on.delete(k); if (e.target.checked && k === 'hsa') on.delete('family'); if (e.target.checked && k === 'family') on.delete('hsa'); now.least = Object.keys(PARTS).filter(x => on.has(x)).join('|'); draw() } })
    picks[k] = tick; cells[k] = ['month', 'year', 'done', 'next'].map(() => r())
    return h('tr', {}, h('td', {}, tick, tick && ' ', h('label', tick ? { for: `r-${k}` } : {}, name), k === 'match' && h('span', { class: 'nowrap' }, ', ', matchBox, ' % of pay'), k === 'extra' && h('span', {}, ' ', extraBox), h('div', { class: 'sub small' }, note)), ...cells[k])
  }
  const sum = [r(), r()], parts = table(['Goes in', '>A month', `>A year, ${caps.year}`, `>In so far in ${caps.year}`, `>Limit in ${caps.year + 1}`], [...Object.keys(PARTS).map(lineOf), h('tr', { class: 'total' }, h('td', {}, 'Your minimum'), ...sum, r(), r())])
  const fill = () => { goalBox.value = now.typed ? fromCents(now.typed.amount) : now.goal ? fromCents(now.unit === 'today' ? now.goal : Math.round(now.goal * UNITS[now.unit]() / 100) * 100) : ''; unitPick.value = now.unit; extraBox.value = now.extra ? fromCents(now.extra) : ''; matchBox.value = now.match_pct; planPick.value = now.work_plan; spanPick.value = String(now.span) }
  const drawParts = q => {
    const all = Object.fromEntries(leastParts({ ...q, least: ['ira', 'match', 'own', 'rest', 'hsa'] }, caps).map(([k, a]) => [k, a])), on = new Set(q.least), next = d.next_limits, room = q.work_plan === 'none' ? null : v => v.plans[q.work_plan]
    all.family = caps.family ? caps.family / 12 : null; all.extra = now.extra
    const most = { ira: next.ira, rest: room?.(next), hsa: next.hsa, family: next.family }, done = { ira: d.so_far.ira, own: d.so_far.own, hsa: d.so_far.hsa, family: d.so_far.hsa }
    for (const k of Object.keys(PARTS)) {
      if (picks[k]) { picks[k].checked = on.has(k); picks[k].disabled = all[k] == null && !on.has(k) }
      const texts = [all[k] == null ? '–' : round(all[k]), all[k] == null ? '–' : round(all[k] * 12), done[k] == null ? '' : round(done[k]), most[k] ? round(most[k]) : '']
      cells[k].forEach((c, i) => { c.textContent = texts[i] })
    }
    const total = q.parts.reduce((s, x) => s + x[1], 0); sum[0].textContent = round(total); sum[1].textContent = round(total * 12)
  }

  const swatch = ([, , colour, dash]) => svg('svg', { width: 22, height: 8, 'aria-hidden': 'true' }, svg('line', { x1: 0, x2: 22, y1: 4, y2: 4, stroke: colour, 'stroke-width': 2, ...(dash ? { 'stroke-dasharray': dash } : {}) }))
  const toggles = h('div', { class: 'legend' }, LINES.map(l => h('label', {}, h('input', { type: 'checkbox', checked: !!now.on[l[0]], onchange: e => { now.on[l[0]] = e.target.checked; draw() } }), ' ', swatch(l), ' ', l[1])), h('label', {}, h('input', { type: 'checkbox', checked: now.after, onchange: e => { now.after = e.target.checked; draw() } }), ' The years after work, too'))
  const past = d.past.points, hasPast = past.length > 1, PAST = ['past', 'What you had, all accounts', 'var(--ink)'], SOME = ['some', 'What you had, only the accounts known then', 'var(--pencil)', '1 3']
  if (hasPast) toggles.append(h('label', {}, h('input', { type: 'checkbox', checked: now.past, onchange: e => { now.past = e.target.checked; draw() } }), ' ', swatch(PAST), ' What you had, up to today'))
  const range = pick([{ id: 'all', name: 'until work ends' }, { id: '10', name: 'the next 10 years' }, { id: '5', name: 'the next 5 years' }, ...(hasPast ? [{ id: '0', name: 'only up to today' }] : [])], now.ahead); range.id = 'r-ahead'; range.onchange = () => { now.ahead = range.value; draw() }
  /** The months behind today: one line while every account is known, and one for each stretch in which the same ones are. */
  const soFar = () => {
    const from = Date.parse(past.at(-1).day), kinds = [], points = past.map((x, i) => {
      let key = 'past'
      if (x.missing.length) { const who = x.held.join(', '); let n = kinds.findIndex(k => k.who === who); if (n < 0) n = kinds.push({ who }) - 1; key = `some${n}` }
      return { at: (Date.parse(x.day) - from) / 864e5 / 30.4375, day: x.day, key, real: x.real }
    })
    return { points, series: [...kinds.map((k, n) => [`some${n}`, k.who, ...SOME.slice(2)]), ...(points.some(x => x.key === 'past') ? [['past', ...PAST.slice(1)]] : [])], partly: kinds.length > 0 }
  }
  const tile = (label, value, note, tone) => h('div', { class: 'end' }, h('h2', {}, label), h('span', { class: `sum ${tone || ''}` }, value), h('p', { class: 'sub small' }, note))
  const guide = pick(Object.entries(d.models).map(([id, x]) => ({ id, name: x.name })), now.guide || (d.models[p.model] ? p.model : 'moneyguy')); guide.setAttribute('aria-label', 'Compare with'); guide.onchange = () => { now.guide = guide.value; draw() }
  const between = (marks, age) => { if (age <= marks[0][0]) return marks[0][1] * age / marks[0][0]; for (let i = 1; i < marks.length; i++) if (age <= marks[i][0]) { const [a, x] = marks[i - 1], [b, y] = marks[i]; return x + (y - x) * (age - a) / (b - a) } return marks.at(-1)[1] }

  /** Worth after k months, between the points of a path. Money that runs out within a year is drawn down to 0, then the line ends. */
  const near = (path, k) => { const j = path.findIndex(x => x.months >= k), b = path[j], c = path[j - 1], z = path.at(-1); return !b ? z.worth === 0 && k - z.months < 12 ? 0 : null : b.months === k || !c ? b.worth : c.worth + (b.worth - c.worth) * (k - c.months) / (b.months - c.months) }

  /** Answers in one place: how much more, through which account, and until when. */
  function answers(q, a) {
    const w = d.recent, work = now.work_plan !== 'none', name = d.plans[now.work_plan], pay = d.income / 12, off = d.seen_parts.filter(x => !x.counts), apart = off.reduce((s, x) => s + x.monthly, 0)
    const put = { own: w ? w.own / w.months : 0, ira: Math.min(d.seen_parts.filter(x => x.counts && x.category === 'Retirement contribution').reduce((s, x) => s + x.monthly, 0), (caps.ira || 0) / 12) }
    const rows = targets(q, caps, put), at = k => rows.find(x => x.key === k), label = { now: ['As you do now', ''], goal: ['Just enough for the goal', 'the same share of income until work ends'], rate: [`${now.rate}% of income`, 'your usual rate'], plan: ['Your plan', `to ease off at age ${says(ageAt(a.ease))}`], full: ['As much as the limits allow', work ? 'the IRA and your side of the workplace plan, with the match' : 'the IRA'] }
    const when = x => a.done ? 'already' : x.from == null || x.from >= a.left ? 'not before work ends' : `age ${says(ageAt(x.from))}`
    const own = x => x.key === 'now' || x.more < 100 ? [round(put.own), `${(put.own / pay * 100).toFixed(1)}% of pay, as now`] : [round(x.own), `${(x.own / pay * 100).toFixed(1)}% of pay${x.ira >= 100 ? `, and ${round(x.ira)} more into the IRA` : ''}${x.over >= 1000 ? `. ${round(x.over)} fits in neither` : ''}`]
    const need = at('plan') || at('rate'), goal = at('goal'), short = need.more, extra = Math.round(a.pay / 100) - Math.round(a.least / 100)
    const more = x => !x ? 'nothing more' : x.more < 100 ? `nothing more, you are ${round(-x.more)} a month past it` : `${round(x.more)} a month more`
    return h('section', {}, h('h2', {}, 'What to change'),
      table(['To reach', '>All together', '>More than now', ...(work ? [`>Your pay into the ${name}`] : []), '>Minimum enough from'], rows.map(x => h('tr', {}, h('td', {}, label[x.key][0], label[x.key][1] && h('div', { class: 'sub small' }, label[x.key][1])), r(round(x.total)), r(x.key === 'now' ? '' : x.more >= 100 ? round(x.more) : 'nothing'), work && (([v, note]) => r(v, h('div', { class: 'sub small' }, note)))(own(x)), r(when(x))))),
      h('p', {}, h('b', { class: 'ink' }, 'How much more? '), a.done ? 'Nothing: your minimum is enough from here.' : `For ${need.key === 'plan' ? 'your plan' : `${now.rate}%`}, ${more(need)}. For just enough, ${more(goal)}.`),
      apart > 0 && h('p', {}, h('b', { class: 'ink' }, 'From what you invest elsewhere? '), `${round(apart)} a month goes into investments that don’t count here. `, a.done || short < 100 ? 'None of it is needed for this.' : short >= apart ? `${need.key === 'plan' ? 'Your plan' : `${now.rate}%`} takes all of it${short - apart >= 100 ? `, and ${round(short - apart)} from other spending` : ''}.` : `${round(short)} of it would do; ${round(apart - short)} can stay where it goes.`),
      !a.done && d.outside > 0 && h('p', {}, `Your other investment accounts hold ${round(d.outside)}. The retirement accounts are ${round(a.enough - q.value)} short of the point where your minimum is enough.`),
      work && short >= 100 && h('p', { class: 'sub' }, `A workplace plan takes money only from your pay. What you hold elsewhere can’t be moved in; you raise the share held back from pay, and live on what you would have invested. Money put in before tax lowers your take-home pay by less than the amount.`),
      h('p', {}, h('b', { class: 'ink' }, 'When can you stop? '), a.done ? `Now. Anything above ${round(a.least)} a month is free for other things.` : a.ease >= a.left ? 'With these figures, not before work ends.' : `At age ${says(ageAt(a.ease))}, in ${year(a.ease)}, or as soon as the accounts hold enough: ${round(a.enough)} today, a little more each month. From then on about ${round(extra * 100)} a month is free for other things.`))
  }

  /** What you could put in if everything left over went to retirement. Null while living costs aren't known. */
  const spare = d.spare, planned = d.ahead.things.filter(f => f.likely === 'plan')
  const spareAt = () => {
    const c = d.living[String(spare.over)]
    if (!c) return null
    const plans = m => spare.room ? extraAt(planned, d.ahead.now, m) + asideAt(planned, m) : 0
    return { cost: c, payAt: sparing({ income: c.each.income, spending: c.spending, unseen: d.unseen, cushion: spare.cushion, raises: now.raises, inflation: now.inflation }, plans), plans: plans(0) }
  }
  const keepSpare = what => { Object.assign(spare, what); draw(); clearTimeout(waiting); waiting = setTimeout(() => post('/retirement/spare', { cushion: spare.cushion, over: spare.over, room: spare.room }).catch(app.fail), 600) }
  const soon = m => m == null ? 'not before work ends' : m === 0 ? 'now' : `age ${says(ageAt(m))}`
  const later = m => m == null || m === 0 ? '' : `in ${m >= 12 ? `${Math.floor(m / 12)} year${m >= 24 ? 's' : ''}` : ''}${m >= 12 && m % 12 ? ' and ' : ''}${m % 12 ? `${m % 12} month${m % 12 === 1 ? '' : 's'}` : ''}, ${year(m)}`

  /** Living costs, what is left, and what would happen if all of that went to retirement. */
  function drawSpare(all, paces) {
    sparing_.hidden = !all
    if (!all) return spareTop.replaceChildren(h('p', {}, 'This needs at least one full month of items.'))
    const c = all.cost, e = c.each, first = all.payAt(0), x = paces.find(y => y.key === 'spare'), held = Math.round(c.spending * spare.cushion / 100), lack = held + (spare.room ? all.plans : 0) - c.free, line = (a, v, note, tone) => h('tr', tone ? { class: tone } : {}, h('td', {}, a, note && h('div', { class: 'sub small' }, note)), r(v)), less = v => plain(-Math.round(v / 100) * 100, cur).replace(/[.,]00$/, '')
    const cap = targets(facts(now), caps, { own: 0, ira: 0 }).find(y => y.key === 'full')?.total || 0, above = first - cap
    spareTop.replaceChildren(h('div', { class: 'two' }, table(['A month', '>Now'], [line('Arrives in your accounts', round(e.income), `the average of ${c.months.length} full month${c.months.length === 1 ? '' : 's'}, ${c.months.at(-1)} to ${c.months[0]}`), line('Necessary', less(c.necessary), `${round(e.fixed)} predictable, ${round(e.variable)} varies${e.debt ? `, ${round(e.debt)} for debts` : ''}`), line('Optional', less(e.choice)), e.unsorted ? line('Without a category', less(e.unsorted), 'counted as spending until you sort it') : null,
        line('Cost of living', round(c.spending), c.seldom ? `${round(c.seldom)} of it is for bills that come less often, a part each month` : null, 'total'), line('Free each month', round(c.free), e.saved ? `of which ${round(e.saved)} already goes into savings and investments` : null, 'total')]),
      table(['If all of it went to retirement', '>A month'], [line('Free each month', round(c.free)), line(`Kept back, ${spare.cushion}% of spending`, less(held), 'for prices that rise faster and months that cost more'), spare.room && all.plans ? line('What you plan under Piles', less(all.plans)) : null, lack >= 100 ? line('More than there is, so nothing comes from here', round(lack), null, 'warn') : null, d.unseen ? line('Saved from pay before it arrives', round(d.unseen), 'yours and your employer’s') : null, line('Could go to retirement', round(first), d.income ? `${(first * 1200 / d.income).toFixed(0)}% of income; ${round(d.saving)} does now` : null, 'total')])))
    spareEnd.replaceChildren(...[h('p', {}, h('b', { class: 'ink' }, 'With all of it in retirement '), x.ease === 0 ? 'your minimum is enough already' : x.ease == null ? 'the minimum isn’t enough before work ends' : `you could drop to your minimum at ${soon(x.ease)}, ${later(x.ease)}`, x.stop === 0 ? ', and you could stop now.' : x.stop == null ? '. Stopping altogether isn’t possible before work ends.' : `, and stop altogether at ${soon(x.stop)}, ${later(x.stop)}.`, ` Going on until ${now.age} would come to ${round(x.reaches)} in today’s money.`),
      cap > 0 && above >= 1000 && h('p', { class: 'sub' }, `Your IRA and workplace plan take about ${round(cap)} a month between them, the employer’s part included. The other ${round(above)} would go into an ordinary investment account, where dividends and gains are taxed, so it grows a little less than shown. Money put in before tax lowers take-home pay by less than the amount.`),
      h('p', { class: 'sub' }, `Income is taken to rise ${now.raises}% a year, and spending with the part kept back ${now.inflation}%, with prices.`)].filter(Boolean))
  }
  const cushion = slider({ id: 'r-cushion', label: 'Keep back, % of spending', min: 0, max: 50, most: 100, step: 1, value: spare.cushion, set: v => keepSpare({ cushion: v }) })
  const overPick = pick([3, 6, 12].map(n => ({ id: String(n), name: `the last ${n} full months` })), String(spare.over)); overPick.id = 'r-over'; overPick.onchange = () => keepSpare({ over: Number(overPick.value) })
  const sparing_ = h('div', { class: 'sliders' }, cushion.el, h('div', { class: 'slide' }, h('label', { for: 'r-over' }, 'Living costs are the average of'), h('span'), overPick),
    h('p', {}, h('label', {}, h('input', { type: 'checkbox', checked: spare.room, onchange: e => keepSpare({ room: e.target.checked }) }), ' Pay for what I plan first'), h('div', { class: 'sub small' }, planned.length ? `${planned.map(f => f.name).join(', ')}. ` : 'Nothing is planned yet. ', h('button', { class: 'link', onclick: () => app.go('piles') }, 'What’s ahead, under Piles'))))

  /** Where each pace could ease off or stop, and what the three ways from there come to. */
  function stopPart(paces, a, g) {
    const chosen = paces.find(x => x.key === now.way) || paces[0], end = xs => round(xs.at(-1)), least = a.leastAt(0)
    const cutOf = x => now.at === 'age' ? Math.min(Math.max(months(now.cut ?? Math.ceil(d.age_now) + 5), 0), a.left) : now.at === 'ease' ? x.ease : x.stop
    const at = cutOf(chosen), parts = at == null ? null : chosen.split(at), WAY = { on: ['Going on at the same pace', 'var(--line-plan)'], least: ['Only your minimum from there', 'var(--line-least)', '7 3'], none: ['Nothing more from there', 'var(--line-now)', '2 3'], before: ['Until then', 'var(--ink)'] }
    const points = parts && parts.before.map((_, m) => ({ label: `Age ${says(ageAt(m))}, ${year(m)}`, tick: `age ${Math.floor(ageAt(m))}`, before: parts.before[m], on: parts.on[m], least: parts.least[m], none: parts.none[m] }))
    const need = round(a.stopAt(0)), seg = (label, list, value, set) => h('div', { class: 'seg', role: 'group', 'aria-label': label }, list.map(([k, t]) => h('button', { 'aria-pressed': String(k === value), onclick: () => { set(k); draw() } }, t)))
    const cut = slider({ id: 'r-cut', label: 'Split at age', min: Math.ceil(d.age_now), max: now.age, step: 1, value: Math.min(now.cut ?? Math.ceil(d.age_now) + 5, now.age), late: true, set: v => { now.cut = v; draw() } })
    return h('section', {}, h('h2', {}, 'When you could ease off, or stop'),
      h('p', {}, `Two points matter. Once the accounts hold ${round(a.enough)}, your minimum of ${round(least)} a month does the rest. Once they hold ${need}, growth alone does, and nothing more has to go in. They hold ${round(d.value * (1 + now.tilt / 100))} now. Both amounts rise a little every month, as fewer years are left to grow.${now.work_plan !== 'none' && now.match_pct > 0 ? ' Stopping altogether would also give up your employer’s match.' : ''}`),
      table(['If you put in', '>A month now', '>Drop to the minimum at', '>Stop altogether at', `>Then going on until ${now.age}`, '>Then only the minimum', '>Then nothing'], paces.map(x => { const c = cutOf(x), t = c == null ? null : x.split(c); return h('tr', { class: x === chosen && 'total' }, h('td', {}, x.name, h('div', { class: 'sub small' }, x.note)), r(round(x.first)), ...[x.ease, x.stop].map(m => h('td', { class: 'r nowrap' }, m == null ? 'not before' : m === 0 ? 'now' : brief(ageAt(m)), h('div', { class: 'sub small' }, m == null ? 'work ends' : m === 0 ? '' : year(m)))), ...(t ? [r(end(t.on)), r(end(t.least)), r(end(t.none))] : [r(round(x.reaches)), r('–'), r('–')])) })),
      h('p', { class: 'sub' }, `The last three columns are what is there at ${now.age}, in today’s money, when the paths split ${now.at === 'age' ? 'at the age chosen below' : now.at === 'ease' ? 'where the minimum is enough' : 'where you could stop altogether'}. The retirement number is ${round(g.goal)}.`),
      h('div', { class: 'head' }, seg('Pace', paces.map(x => [x.key, x.name]), chosen.key, k => { now.way = k })),
      h('div', { class: 'head' }, h('span', {}, 'Split where '), seg('Split', [['stop', 'you could stop'], ['ease', 'the minimum is enough'], ['age', 'I choose']], now.at, k => { now.at = k }), now.at === 'age' && cut.el),
      parts ? [lines(points, Object.entries(WAY).filter(([k]) => k !== 'before' || at > 0).map(([k, [n, c, dash]]) => [k, n, c, dash]), cur, `Worth of the accounts, in today’s money, split at ${soon(at)}`),
        h('p', {}, `Split at ${soon(at)}${at ? `, ${later(at)}` : ''}: going on comes to ${end(parts.on)}, only the minimum to ${end(parts.least)}, and nothing more to ${end(parts.none)}. Going on instead of stopping adds ${round(parts.on.at(-1) - parts.none.at(-1))}.`)]
        : h('p', { class: 'sub' }, `At this pace that point doesn’t come before work ends, so there is nothing to split. Choose an age to see the three ways.`))
  }
  let waiting

  /** What the line behind today rests on, and its figures. */
  let pastOpen = false
  function pastPart() {
    const lack = d.past.since, whole = past.find(x => !x.missing.length), ends = past.filter((x, i) => i === 0 || i === past.length - 1 || x.day.slice(5, 7) === '12' || x === whole), all = ends.reduce((o, x) => { const b = o.at(-1); o.push({ ...x, more: b && b.x.held.join() === x.held.join() ? x.amount - b.x.amount : null, x }); return o }, [])
    return h('div', {}, lack.length > 0 && h('div', { class: 'needs' }, h('p', {}, h('b', { class: 'ink' }, whole ? `All accounts together are known only from ${whole.day}. ` : 'Not every account is known on any day yet. '), `Before that the dotted line leaves out ${lack.map(x => x.from ? `${x.name}, whose first balance is of ${x.from}` : `${x.name}, which has no balance at all`).join('; ')}.`),
      h('p', { class: 'sub' }, 'A statement fills it in, or an old amount with its date under Accounts, “Type current amount”. One a year is enough: a straight line is drawn between two.'), h('button', { onclick: () => app.go('accounts') }, 'Accounts')),
      h('details', { open: pastOpen, ontoggle: e => { pastOpen = e.target.open } }, h('summary', {}, 'What you had, year by year'), table(['On', '>Worth then', '>In today’s money', '>More than the row above', 'Left out'], all.map(x => h('tr', {}, h('td', { class: 'nowrap' }, x.day), r(round(x.amount)), r(round(x.real)), r(x.more == null ? '–' : round(x.more)), h('td', { class: 'sub small' }, x.missing.join(', '))))),
        h('p', { class: 'sub' }, 'From balances only, turned into today’s money with consumer prices. The difference holds both what you put in and what the market did.')))
  }
  function draw() {
    // A number typed in that year's money, or as a month's spending, follows the assumptions it was turned into today's money with
    if (now.typed && now.typed.unit !== 'today') now.goal = Math.round(now.typed.amount / UNITS[now.typed.unit]())
    const q = facts(now), g = nest(q), a = aim(q), dear = (1 + now.inflation / 100) ** (g.left / 12), full = (run, n) => now.after ? [...run.path, ...n.rest(run.reaches * dear).path] : run.path
    led = ageAt(a.done ? 0 : a.ease); if (now.ease_age != null && now.ease_age * 12 - born <= 0) led = now.ease_age
    Object.values(told).forEach(f => f()); drawParts(q)
    const paths = { goal: nest({ ...q, saving: g.rising ?? 0 }).path.filter(x => x.months <= g.left), plan: full(a.plan, g), now: now.after ? g.path : g.path.filter(x => x.months <= g.left), least: full(a.only, g) }
    if (now.on.none) paths.none = nest({ ...q, saving: 0 }).path.filter(x => now.after || x.months <= g.left)
    const up = (1 + now.raises / 100) ** (1 / 12), all = spareAt(), course = (key, name, note, payAt) => ({ key, name, note, first: payAt(0), ...pace(q.value, a, now.inflation, payAt) })
    const paces = [course('plan', 'Your rate', `${now.rate}% of income`, m => Math.max(a.usual * up ** m, a.leastAt(m))), course('now', 'As you save now', `average of ${now.span} months`, m => now.saving * up ** m), all && course('spare', 'All you can spare', `after ${spare.cushion}% kept back`, all.payAt)].filter(Boolean)
    // A better or worse market meets the same payments, so only the return differs
    const market = s => { const n = nest({ ...q, shift: s }), r = n.rate / 1200, step = 1 + r, up = (1 + now.raises / 100) ** (1 / 12), cheap = (1 + now.inflation / 100) ** (1 / 12); let v = q.value; const path = []; for (let k = 0; k <= g.left; k++) { if (k % 12 === 0 || k === g.left) path.push({ months: k, worth: v / cheap ** k }); v = v * step + (k < a.ease ? Math.max(a.pay * up ** k, a.leastAt(k)) : a.leastAt(k)) } return full({ path, reaches: path.at(-1).worth }, n) }
    if (now.on.high) paths.high = market(1)
    if (now.on.low) paths.low = market(-2)
    const shown = LINES.filter(([k]) => now.on[k])
    const spots = [...new Set(shown.flatMap(([k]) => paths[k].map(x => x.months)))].filter(k => k % 12 === 0 && k <= g.left || (k - g.left) % 12 === 0 && k >= g.left).sort((x, y) => x - y)
    const reach = now.ahead === 'all' ? Infinity : now.ahead * 12, history = now.past && hasPast ? soFar() : null, age = k => `age ${Math.floor(ageAt(k) + 1e-9)}`
    const points = spots.filter(k => k <= reach).map(k => ({ at: k, label: `Age ${Math.floor(ageAt(k))}, ${year(k)}`, tick: history && k === 0 ? 'today' : age(k), mark: !!history && k === 0, ...Object.fromEntries(shown.map(([n]) => [n, near(paths[n], k)])) }))
    if (history) {
      const back = history.points.slice(0, -1).map(x => ({ at: x.at, label: x.day, tick: age(x.at), [x.key]: x.real })), end = history.points.at(-1)
      if (!points.length) points.push({ at: 0, label: 'Today', tick: 'today', mark: true })
      points[0][end.key] = end.real; points[0].label = `Today. The last balance is of ${end.day}`; points.unshift(...back)
    }
    const drawn = [...(history ? history.series : []), ...(points.some(x => x.at > 0) || !history ? shown.map(([k, name, colour, dash]) => [k, name, colour, dash]) : [])]
    const short = a.pay == null ? null : a.pay - now.saving, bare = !q.parts.length
    // The age is only fixed when there is one: not while the minimum is enough already, nor when the rate never gets there
    settle = a.done || (now.ease_age == null && a.byRate == null) ? now.ease_age : Math.round(led * 1000) / 1000
    reset.disabled = same(now, kept) && !now.tilt; keep.disabled = Object.keys(kept).every(k => k === 'saving' || now[k] === kept[k]) && settle === p.ease_age
    loose.hidden = now.ease_age == null
    const until = a.done ? 'Your minimum alone reaches the goal from here' : `${a.pay - a.least > 100 ? `in all: your minimum of ${round(a.least)} and ${round((Math.round(a.pay / 100) - Math.round(a.least / 100)) * 100)} more. ` : ''}${a.share.toFixed(1)}% of income, ${a.ease >= a.left ? 'until work ends' : `until age ${says(ageAt(a.ease))}. Then ${bare ? 'nothing' : 'only your minimum'}`}`
    const rule = a.done ? `The accounts hold more than the ${round(a.enough)} that is enough for your minimum to do the rest. You can put in less from now on; if they fall below that, the amount here goes up again.`
      : a.late ? `The age you set for easing off has passed, but the accounts hold less than the ${round(a.enough)} needed for that. So ${now.rate}% goes on ${a.byRate == null ? 'until work ends' : `until age ${says(ageAt(a.byRate))}`}.`
      : a.byRate == null && now.ease_age == null ? `Saving ${now.rate}% doesn’t make the minimum enough before work ends. ${g.rising == null ? '' : `Reaching the goal takes ${g.needShare.toFixed(1)}% all the way.`}`
      : now.ease_age == null && !now.tilt ? `Saving ${now.rate}% makes your minimum enough at age ${says(ageAt(a.ease))}. Keep the plan to hold on to that age. From then on a fall raises what to put in each month, and a gain lowers it.`
      : `To ease off at age ${says(ageAt(a.ease))}, put in ${round(a.pay)} a month: ${Math.abs(a.pay - a.usual) < 500 ? `your usual ${now.rate}%` : a.pay > a.usual ? `${round(a.pay - a.usual)} more than your usual ${now.rate}%` : `${round(a.usual - a.pay)} less than your usual ${now.rate}%`}.${a.byRate === a.ease ? '' : a.byRate == null ? ` With ${now.rate}% the minimum isn’t enough before work ends.` : ` With ${now.rate}% you would ease off at age ${says(ageAt(a.byRate))} instead.`}`
    live.replaceChildren(...[
      h('div', { class: 'ends' },
        tile('Put in each month now', a.pay == null ? 'too late' : round(a.pay), a.pay == null ? 'Work ends this month' : until),
        tile('You put in now', round(now.saving), `${now.saving === d.averages[now.span] ? `a month in all, average of ${now.span} months. ` : 'a month, tried out. '}${short == null ? '' : Math.abs(short) < 100 ? 'Just right' : short > 0 ? `${round(short)} less than the plan` : `${round(-short)} more than the plan`}`, short > 100 ? 'warn' : 'goodtext'),
        tile('Your minimum', round(a.least), a.done ? 'a month. It is enough already' : `a month. Enough once the accounts hold ${round(a.enough)}; they hold ${round(q.value)}`),
        tile('Enough to stop altogether', round(a.stopAt(0)), `in the accounts today; they hold ${round(q.value)}, ${Math.floor(q.value * 100 / a.stopAt(0))}% of it. At your rate that comes at ${soon(paces[0].stop)}`),
        tile('Retirement number', round(g.goal), `in today’s money, at age ${now.age}. ${round(g.spend)} a month to spend${now.other && !now.goal ? `, beside ${round(now.other)} from elsewhere` : ''}`)),
      h('p', {}, rule), toggles, h('p', {}, h('label', { for: 'r-ahead' }, 'Look ahead '), range), history?.partly && h('div', { class: 'legend' }, h('span', {}, swatch(SOME), ' ', SOME[1])),
      drawn.length ? lines(points, drawn, cur, 'Worth of the accounts at each age, in today’s money', false) : h('p', { class: 'sub' }, 'Tick a line to draw it.'),
      h('p', { class: 'sub' }, `In today’s money. At ${now.age}: your plan ${round(a.plan.reaches)}, as you save now ${round(g.reaches)}, only the minimum ${round(a.only.reaches)}. As you save now, the minimum would be enough ${a.byNow == null ? 'at no age before work ends' : `from age ${says(ageAt(a.byNow))}`}. Real years go up and down; the lines are only the average that is assumed.`), history && pastPart()].filter(Boolean))
    stops.replaceChildren(stopPart(paces, a, g)); change.replaceChildren(answers(q, a)); drawSpare(all, paces); drawGoal(g)
    const marks = d.models[guide.value].marks, ages = [...new Set([30, 35, 40, 45, 50, 55, 60, 65, 70, now.age])].filter(x => x * 12 > born && x <= now.age).sort((x, y) => x - y)
    const put = d.history.map(x => ({ label: x.month, avg: x[now.span], pay: a.pay, least: a.least }))
    below.replaceChildren(
      h('h2', {}, 'What you put in, month by month'),
      lines(put, [['avg', `Average of the ${now.span} months before`, 'var(--line-now)'], ['pay', 'To put in now', 'var(--line-plan)', '5 4'], ['least', 'Your minimum now', 'var(--line-least)', '5 4']], cur, 'What went in each month on average over the last three years, beside what to put in now'),
      h('p', { class: 'sub' }, `The dashed lines are today’s amounts, drawn back for comparison.${d.unseen_by === 'you' ? ' The amount you typed as saved from pay counts in every month.' : ''}`),
      h('div', { class: 'head' }, h('h2', {}, 'Stops on the way'), guide),
      table(['At age', 'In', '>Just enough', '>Your plan', '>As you save now', '>Only the minimum', '>The guide'], ages.map(x => {
        const k = months(x), want = between(marks, x) * d.income * ((1 + now.raises / 100) / (1 + now.inflation / 100)) ** (k / 12)
        return h('tr', {}, h('td', {}, x), h('td', {}, year(k)), ...['goal', 'plan', 'now', 'least'].map(n => r(round(near(paths[n], k)))), r(round(want), h('div', { class: 'sub small' }, `${between(marks, x).toFixed(1)} × income`)))
      })))
  }
  fill(); draw()
  const roth = caps.roth, small = text => h('p', { class: 'sub' }, text)
  return [head, accounts, oddPart(app, d, money),
    h('section', {}, h('h2', {}, 'What you want at retirement'), h('p', {}, 'Write the amount you want, or leave it to your income. Nothing is changed until you keep the plan.'), h('div', { class: 'head' }, h('label', { for: 'r-goal' }, 'I want '), goalBox, unitPick, fromIncome), goalSays), live, h('div', { class: 'head' }, keep, reset, loose),
    h('p', { class: 'sub' }, 'Move or tick anything below and the figures above answer. Nothing is changed until you keep it. The two marked “Try” are never kept.'),
    h('section', { class: 'sliders' }, h('div', { class: 'slide' }, h('label', { for: 'r-span' }, 'What you put in now is the average of'), h('span'), spanPick), ...boxes),
    stops, h('section', {}, h('h2', {}, 'What living costs, and what is left'), spareTop, sparing_, spareEnd), change,
    h('section', {}, h('h2', {}, 'Your minimum'), h('p', {}, 'Tick what always goes in, whatever the market does.'), h('p', {}, h('label', { for: 'r-plan' }, 'Workplace plan: '), planPick), parts,
      small(`Three limits stand apart, and you may fill all of them: the IRA’s, the workplace plan’s and the HSA’s. A SIMPLE IRA is a workplace plan, so it doesn’t use up the limit for Roth and traditional IRAs. The employer’s match counts toward none of them. Limits come from the IRS${born >= 588 ? ', with what is added from age 50' : ''}, and are taken to rise with prices.`),
      roth && small(`A Roth IRA also depends on income: in ${caps.year} what you may put in shrinks from ${round(roth[0])} for one person and from ${round(roth[2])} for a married couple filing together, and ends at ${round(roth[1])} and ${round(roth[3])}.`),
      small('The amounts are counted as they go in. Money before tax is taxed when it comes out, so the same balance buys less than in a Roth IRA.')),
    below, savingPart(app, d, money),
    h('section', {}, h('h2', {}, 'The goal'), h('p', {}, `With the same share of income all the way to ${p.age}, and never easing off, it takes ${each(d.need)} a month now${d.need.share > 0 ? `, ${d.need.share}% of income` : ''}, growing ${p.raises}% a year. The same amount every month would be ${d.need.even > 0 ? money(d.need.even) : 'nothing'}.`),
      h('p', {}, p.goal ? `Your own goal is ${money(d.goal)} in today’s money` : `The goal is ${money(d.goal)} in today’s money: ${p.replace_pct}% of your last income${p.other ? `, less ${money(p.other)} a month from elsewhere,` : ''} with ${p.takeout}% used in the first year`, `, by ${d.end.slice(0, 7)} at age ${p.age}. In that year’s money it is about ${money(d.goal_then)}. Without another payment, what is there would be about ${money(d.alone)}.`),
      !p.income && !p.goal && h('p', { class: 'warn' }, `Income is what came into your accounts over the last 12 months, ${money(d.came)}. That is after tax and after anything saved from your pay. The models mean income before tax, so write yours under Change the plan.`),
      h('p', { class: 'sub' }, p.growth == null ? `The return goes by your age, as The Money Guy Show does it: 10% at 20 and 0.1 less for each year, so ${d.growth}% now. It drops a little each birthday, and the amount to save adjusts. That is a hopeful figure: US stocks came to about 10% before inflation from 1928 to 2025, and a mix with bonds to less.` : 'The return is before inflation. US stocks came to about 10% a year from 1928 to 2025, about 7% after inflation; a mix with bonds to less.')),
    h('section', {}, h('h2', {}, 'What the market changed'), d.checks.length ? [table(['Until', '>Worth', '>Put in', '>Was expected', '>Better or worse', '>To save each month then', '>Would have been'], d.checks.map(c => h('tr', {}, h('td', { class: 'nowrap' }, c.day), r(money(c.worth)), r(money(c.put_in)), r(money(c.expected)), r(amt(c.off, cur, 'ink')), r(each(c.need)), r(each(c.would))))), h('p', { class: 'sub' }, 'Was expected: the value before, grown at the assumed return, with what you put in since. When the accounts fall behind, the time left needs a little more each month; when they get ahead, a little less.')] : h('p', { class: 'sub' }, 'From the second balance on, each one is compared here with what the assumed return would have given.')),
    h('p', { class: 'sub' }, `Assumptions: ${m ? `started from ${m.name}, ` : ''}prices +${p.inflation}% a year, income +${p.raises}% a year${''}. This is arithmetic, not advice. It leaves out taxes and fees. `, h('button', { class: 'link', onclick: () => app.act(() => api('/retirement', { method: 'DELETE' }), 'Taken away') }, 'Take it away'))]
}

function planForm(app, d) {
  const p = d.plan, M = d.models, chosen = new Set((p?.accounts || '').split('|').filter(Boolean).map(Number)), box = (v, more = {}) => input(v, { inputmode: 'decimal', ...more }), cash = v => v ? fromCents(v) : ''
  const from = p || { model: 'moneyguy', ...M.moneyguy }
  const f = { model: pick([...Object.entries(M).map(([id, m]) => ({ id, name: m.name })), { id: 'own', name: 'My own' }], from.model), born: input(p?.born, { type: 'month', required: true, placeholder: '1990-05', pattern: '\\d{4}-\\d{2}' }), age: box(from.age, { required: true }), income: box(cash(p?.income), { placeholder: d.came ? `blank: ${plain(d.came)} that came in` : '' }), unseen: box(cash(p?.unseen), { placeholder: d.workplace ? `blank: ${plain(d.workplace.monthly)} a month, from the statements` : '' }),
    replace_pct: box(from.replace_pct, { required: true }), takeout: box(from.takeout, { required: true }), other: box(cash(p?.other)), growth: box(from.growth, { placeholder: 'blank: by age, 10% at 20, 5.5% at 65' }), inflation: box(from.inflation, { required: true }), raises: box(from.raises, { required: true }), goal: box(cash(p?.goal), { placeholder: 'blank: from income' }) }
  const per = pick([{ id: '1', name: 'a month' }, { id: '12', name: 'a year' }], '1'); per.setAttribute('aria-label', 'Is that a month or a year')
  f.model.onchange = () => { const m = M[f.model.value]; if (m) for (const k of ['age', 'replace_pct', 'takeout', 'growth', 'inflation', 'raises']) f[k].value = m[k] ?? '' }
  const boxes = d.accounts.map(a => [a, h('input', { type: 'checkbox', checked: !chosen.size || chosen.has(a.id) })]), cents = x => x.value.trim() ? toCents(x.value) : null
  ask('What to save for retirement', [h('div', { class: 'fields' }, field('Start from', 'e-m', f.model), field('Born', 'e-b', f.born), field('Stop working at', 'e-a', f.age), field('Income a year, before tax', 'e-y', f.income), field('Saved from pay before it arrives, with the employer’s part', 'e-u', f.unseen), h('span'), per),
    h('details', { open: from.model === 'own' }, h('summary', {}, 'Assumptions'), h('div', { class: 'fields' }, field('Share of last income needed, %', 'e-r', f.replace_pct), field('Used in the first year, %', 'e-t', f.takeout), field('From elsewhere then, a month, such as Social Security', 'e-o', f.other), field('Return before inflation, % a year', 'e-g', f.growth), field('Prices, % a year', 'e-i', f.inflation), field('Your income, % a year', 'e-w', f.raises), field('Or a goal of your own, in today’s money', 'e-x', f.goal)),
      h('p', { class: 'sub' }, 'The Money Guy Show: 80% of income, 4% used a year, prices and pay +3%. Fidelity: 45% from savings, the rest from Social Security; it doesn’t publish its return, so 6.2% is the one that fits its published savings rates.')),
    boxes.length > 1 && h('fieldset', {}, h('legend', {}, 'Accounts that count'), boxes.map(([a, b]) => h('label', { class: 'tick' }, b, ' ', a.name)))], 'Save', async () => {
    const on = boxes.filter(([, b]) => b.checked).map(([a]) => a.id)
    await api('/retirement', { method: 'PUT', body: body(p || {}, { model: f.model.value, born: f.born.value, age: percent(f.age, 'the age'), income: cents(f.income), unseen: Math.round((cents(f.unseen) || 0) / +per.value), replace_pct: percent(f.replace_pct, 'the share'), takeout: percent(f.takeout, 'the part used'), other: cents(f.other) || 0, growth: f.growth.value.trim() ? percent(f.growth, 'the return') : null, inflation: percent(f.inflation, 'the price rise'), raises: percent(f.raises, 'the raise'), goal: cents(f.goal), accounts: on.length === boxes.length ? [] : on }) }); await app.refresh() })
}
