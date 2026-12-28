// Retirement: what to save, answered live. Sliders try things out; nothing is kept until "Keep these".
import { lines } from './chart.js'
import { amt, api, ask, field, fromCents, h, pick, plain, toCents } from './lib.js'
import { nest } from './nest.js'

const table = (heads, rows) => h('div', { class: 'scroll' }, h('table', {}, h('thead', {}, h('tr', {}, heads.map(x => h('th', { class: x.startsWith('>') && 'r' }, x.replace('>', ''))))), h('tbody', {}, rows)))
const input = (value, more = {}) => h('input', { value: value ?? '', ...more })
const r = (...x) => h('td', { class: 'r' }, ...x)
const percent = (box, what) => { const n = Number(box.value.replace('%', '').replace('−', '-')); if (!box.value.trim() || !Number.isFinite(n)) throw new Error(`Write ${what} as a number, such as 3.`); return n }
const body = (p, more) => ({ model: p.model, born: p.born, age: p.age, goal: p.goal, income: p.income, replace_pct: p.replace_pct, takeout: p.takeout, other: p.other, growth: p.growth, inflation: p.inflation, raises: p.raises, unseen: p.unseen, accounts: p.accounts ? p.accounts.split('|').filter(Boolean).map(Number) : [], ...more })
let tried = null                 // what the sliders say, kept while you look at other pages

/** A typed amount that the plan's statements speak against. */
function oddPart(app, d, money) {
  if (!d.odd) return null
  const w = d.workplace, fix = () => app.act(() => api('/retirement', { method: 'PUT', body: body(d.plan, { unseen: 0 }) }), 'The statements’ figure is used now')
  return h('div', { class: 'needs' }, h('p', {}, h('b', { class: 'ink' }, d.odd.yearly ? 'This looks like a year’s amount entered as a month’s. ' : 'Two figures disagree. '), `You typed ${money(d.odd.typed)} a month saved from your pay. The statements of ${w.account} show ${money(w.own + w.employer)} over ${w.months} months: ${money(w.own)} of yours and ${money(w.employer)} from your employer, ${money(w.monthly)} a month.`), h('button', { class: 'primary', onclick: fix }, `Use ${money(w.monthly)} a month, from the statements`))
}

/** Where "you save" comes from, part by part, and what looks wrong in it. */
function savingPart(app, d, money) {
  const w = d.workplace
  const rows = [...d.seen_parts.map(x => [x.category, 'left your bank accounts, a twelfth of the last 12 months', x.monthly]),
    d.unseen > 0 && ['Saved from pay before it arrives', d.unseen_by === 'you' ? 'the monthly amount you typed' : `${money(w.own)} of yours and ${money(w.employer)} from your employer, over ${w.months} months of ${w.account} statements`, d.unseen]].filter(Boolean)
  return h('section', {}, h('h2', {}, 'What you save now'),
    rows.length ? table(['Where', '>A month', '>Of income'], [...rows.map(([a, b, v]) => h('tr', {}, h('td', {}, a, h('div', { class: 'sub small' }, b)), r(money(v)), r(d.income ? `${(v * 1200 / d.income).toFixed(1)}%` : ''))), h('tr', { class: 'total' }, h('td', {}, 'Together'), r(money(d.saving)), r(d.saving_share == null ? '' : `${d.saving_share}%`))]) : h('p', {}, 'Nothing seen yet.'),
    h('p', { class: 'sub' }, `The percentage is this divided by ${d.plan.income ? 'the yearly income you wrote' : 'what came into your accounts'}, ${money(d.income)}. The guides count retirement savings this way, the employer’s part included.`))
}

export async function retireView(app) {
  const d = await api('/retirement'), cur = app.status.currency, p = d.plan, money = v => plain(Math.round(v), cur), round = v => money(Math.round(v / 100) * 100).replace(/[.,]00$/, ''), each = n => n?.rising == null ? 'not possible any more' : n.rising <= 0 ? 'nothing more' : plain(n.rising, cur)
  const head = h('div', { class: 'head' }, h('h1', {}, 'Retirement'), h('span', { class: 'grow' }), h('button', { onclick: () => app.go('steps') }, 'Saving steps'), h('button', { class: p ? '' : 'primary', onclick: () => planForm(app, d) }, p ? 'Change the plan' : 'Start'))
  const accounts = !d.accounts.length ? h('div', { class: 'needs' }, h('p', {}, 'No investment account is here yet, so nothing counts as already saved. Add one with its balance, or its statements under Add files. Each new balance works out the monthly amount again.'), h('button', { onclick: () => app.go('accounts') }, 'Add an account')) : d.value == null ? h('p', { class: 'warn' }, 'The accounts chosen have no balance yet, so nothing counts as already saved.') : null
  if (!p) return [head, h('p', {}, 'How much to save follows from your income, your age and what your accounts are worth. It changes when one of them does. Start from the assumptions of The Money Guy Show or Fidelity, and change any of them.'), accounts, d.seen > 0 && h('p', {}, `About ${money(d.seen)} a month went from your accounts into retirement and investments over the last 12 months.`)]
  if (!d.need) return [head, accounts, h('p', {}, 'No income is known yet. Write what you earn a year under Change the plan.')]
  const m = d.models[p.model], base = { value: d.value || 0, income: d.income, old: d.months_old, since: d.since, begun: Math.round(p.age * 12) - d.months_old - d.months, age: p.age, saving: d.saving, replace_pct: p.replace_pct, takeout: p.takeout, other: p.other, growth: p.growth, inflation: p.inflation, raises: p.raises, goal: p.goal }
  const now = tried && tried.id === p.created_at + d.saving + d.value ? tried : { id: p.created_at + d.saving + d.value, ...base, spread: false }
  tried = now
  const live = h('div'), told = {}, born = d.months_old, year = months => { const [y, mo] = new Date().toISOString().split('-').map(Number), t = y * 12 + mo - 1 + months; return `${Math.floor(t / 12)}-${String(t % 12 + 1).padStart(2, '0')}` }
  const ageAt = months => Math.floor((born + months) / 12)
  const top = Math.max(d.saving * 2, d.income / 12 * .6, (d.need.rising || 0) * 2)
  const sliders = [
    ['age', 'Stop working at', Math.max(Math.ceil(d.age_now) + 1, 40), 75, 1, v => `${v}`],
    ['saving', 'Save each month', 0, Math.ceil(top / 10000) * 10000, 2500, v => `${round(v)}${d.income ? ` (${(v * 1200 / d.income).toFixed(0)}%)` : ''}`],
    ['growth', 'Return a year, before inflation', 2, 12, .1, v => `${Number(v).toFixed(1)}%${now.growth == null ? ', by your age' : ''}`],
    !p.goal && ['replace_pct', 'Spend then, of your last income', 30, 120, 1, v => `${v}%`],
    ['other', 'From elsewhere then, a month, such as Social Security', 0, 400000, 5000, v => v ? round(v) : 'nothing'],
    ['raises', 'Your raises a year', 0, 8, .1, v => `${Number(v).toFixed(1)}%`],
  ].filter(Boolean)
  const shownAt = k => k === 'growth' && now.growth == null ? d.growth : now[k]
  const boxes = sliders.map(([k, label, lo, hi, by, says]) => {
    const box = h('input', { type: 'range', min: lo, max: hi, step: by, id: `s-${k}` }), out = h('output', { for: `s-${k}`, class: 'ink' })
    box.value = shownAt(k)
    told[k] = () => { box.value = shownAt(k); out.textContent = says(shownAt(k)) }
    box.oninput = () => { now[k] = Number(box.value); out.textContent = says(now[k]); draw() }
    out.textContent = says(shownAt(k))
    return h('div', { class: 'slide' }, h('label', { for: `s-${k}` }, label), out, box)
  })
  const spread = h('input', { type: 'checkbox', checked: now.spread, onchange: e => { now.spread = e.target.checked; draw() } })
  const changed = () => Object.keys(base).some(k => now[k] !== base[k])
  const reset = h('button', { onclick: () => { Object.assign(now, base); Object.values(told).forEach(f => f()); draw() } }, 'Back to my plan')
  const keep = h('button', { class: 'primary', onclick: () => app.act(() => api('/retirement', { method: 'PUT', body: body(p, { age: now.age, growth: now.growth, replace_pct: now.replace_pct, other: now.other, raises: now.raises }) }), 'Plan changed', () => { tried = null }) }, 'Keep these')
  const tile = (label, value, says, tone) => h('div', { class: 'end' }, h('h2', {}, label), h('span', { class: `sum ${tone || ''}` }, value), h('p', { class: 'sub small' }, says))
  const guide = pick(Object.entries(d.models).map(([id, x]) => ({ id, name: x.name })), now.guide || (d.models[p.model] ? p.model : 'moneyguy')); guide.setAttribute('aria-label', 'Compare with'); guide.onchange = () => { now.guide = guide.value; draw() }
  const between = (marks, age) => { if (age <= marks[0][0]) return marks[0][1] * age / marks[0][0]; for (let i = 1; i < marks.length; i++) if (age <= marks[i][0]) { const [a, x] = marks[i - 1], [b, y] = marks[i]; return x + (y - x) * (age - a) / (b - a) } return marks.at(-1)[1] }
  function draw() {
    const g = nest(now), was = nest(base), low = nest({ ...now, shift: -2 }), high = nest({ ...now, shift: 1 }), gap = g.rising == null ? null : g.rising - now.saving, at = (n, k) => { const j = n.path.findIndex(x => x.months >= k), b = n.path[j], a = n.path[j - 1]; return !b ? null : b.months === k || !a ? b.worth : a.worth + (b.worth - a.worth) * (k - a.months) / (b.months - a.months) }
    const months = [...new Set([g, ...(now.spread ? [low, high] : [])].flatMap(n => n.path.map(x => x.months)))].sort((a, b) => a - b).filter(k => at(g, k) != null || now.spread)
    const points = months.map(k => ({ label: `Age ${ageAt(k)}, ${year(k)}`, tick: `age ${ageAt(k)}`, now: at(g, k) ?? null, goal: k <= g.left ? g.goal : null, low: at(low, k) ?? null, high: at(high, k) ?? null }))
    const series = [['now', 'Your accounts', 'var(--band)'], ['goal', 'Needed when work ends', 'var(--pencil)', true], ...(now.spread ? [['high', 'Return 1 point higher', 'var(--good)', true], ['low', 'Return 2 points lower', 'var(--ask)', true]] : [])]
    const diff = g.free != null && was.free != null ? g.free - was.free : 0, marks = d.models[guide.value].marks
    reset.disabled = !changed(); keep.disabled = !Object.keys(base).some(k => k !== 'saving' && now[k] !== base[k])
    live.replaceChildren(
      h('div', { class: 'ends' },
        tile('Needed each month', g.rising == null ? 'too late' : g.rising <= 0 ? 'nothing more' : round(g.rising), g.rising > 0 ? `${g.needShare.toFixed(1)}% of income, growing with your raises` : 'What is there grows to the goal by itself'),
        tile(gap > 0 ? 'Short by' : 'Ahead by', gap == null ? '–' : round(Math.abs(gap)), gap > 0 ? 'a month, beside what the slider saves' : 'a month more than needed', gap > 0 ? 'warn' : 'goodtext'),
        tile('Enough at age', g.free == null ? 'not reached' : `${ageAt(g.free)}`, g.free == null ? 'With these figures the goal keeps running ahead' : diff ? `${Math.abs(diff) < 12 ? `${Math.abs(diff)} months` : `${(Math.abs(diff) / 12).toFixed(1)} years`} ${diff < 0 ? 'earlier' : 'later'} than your plan` : `in ${year(g.free).slice(0, 4)}, if you stopped then`),
        tile('Then to spend', round(g.spend), `a month in today’s money${now.other ? `, beside ${round(now.other)} from elsewhere` : ''}. ${g.gone == null ? 'It lasts past age 100' : `It lasts until age ${ageAt(g.gone)}`}`)),
      lines(points, series, cur, 'Worth of the accounts at each age, before and after work ends, in today’s money'),
      h('p', { class: 'sub' }, `At ${now.age} the accounts reach about ${round(g.reaches)} in today’s money; ${round(g.goal)} is needed. ${round(g.put)} of it is what you still put in. After that the line shows spending ${now.takeout}% in the first year and the same buying power from then on. Real years go up and down; the line is only the average that is assumed.`),
      h('div', { class: 'head' }, h('h2', {}, 'Stops on the way'), guide),
      table(['At age', 'In', '>Your accounts', '>The guide', ''], [...new Set([30, 35, 40, 45, 50, 55, 60, 65, now.age])].filter(a => a * 12 > born && a <= now.age).sort((a, b) => a - b).map(a => {
        const k = a * 12 - born, worth = nest({ ...now, age: a }).reaches, want = between(marks, a) * now.income * ((1 + now.raises / 100) / (1 + now.inflation / 100)) ** (k / 12)
        return h('tr', {}, h('td', {}, a), h('td', {}, year(k)), r(round(worth)), r(round(want), h('div', { class: 'sub small' }, `${between(marks, a).toFixed(1)} × income`)), h('td', { class: worth >= want ? 'goodtext' : 'warn' }, worth >= want ? '✓ there' : `${round(want - worth)} below`))
      })))
  }
  draw()
  return [head, accounts, oddPart(app, d, money),
    h('p', {}, 'Move a slider and everything below answers. Nothing is changed until you keep it. What you save each month is only tried out: the plan takes it from your payments.'),
    h('section', { class: 'sliders' }, boxes), h('div', { class: 'head' }, reset, keep, h('label', {}, spread, ' Show a better and a worse market')), live, savingPart(app, d, money),
    h('section', {}, h('h2', {}, 'Your plan'), h('p', {}, `To save each month now: ${each(d.need)}${d.need.share > 0 ? `, ${d.need.share}% of income` : ''}, growing ${p.raises}% a year with your income. The same amount every month until then would be ${d.need.even > 0 ? money(d.need.even) : 'nothing'}.`),
      h('p', {}, p.goal ? `Your own goal is ${money(d.goal)} in today’s money` : `The goal is ${money(d.goal)} in today’s money: ${p.replace_pct}% of your last income${p.other ? `, less ${money(p.other)} a month from elsewhere,` : ''} with ${p.takeout}% used in the first year`, `, by ${d.end.slice(0, 7)} at age ${p.age}. In that year’s money it is about ${money(d.goal_then)}. Without another payment, what is there would be about ${money(d.alone)}.`),
      !p.income && !p.goal && h('p', { class: 'warn' }, `Income is what came into your accounts over the last 12 months, ${money(d.came)}. That is after tax and after anything saved from your pay. The models mean income before tax, so write yours under Change the plan.`),
      h('p', { class: 'sub' }, p.growth == null ? `The return goes by your age, as The Money Guy Show does it: 10% at 20 and 0.1 less for each year, so ${d.growth}% now. It drops a little each birthday, and the amount to save adjusts. That is a hopeful figure: US stocks came to about 10% before inflation from 1928 to 2025, and a mix with bonds to less.` : 'The return is before inflation. US stocks came to about 10% a year from 1928 to 2025, about 7% after inflation; a mix with bonds to less.')),
    h('section', {}, h('h2', {}, 'What the market changed'), d.checks.length ? [table(['Until', '>Worth', '>Put in', '>Was expected', '>Better or worse', '>To save each month then', '>Would have been'], d.checks.map(c => h('tr', {}, h('td', { class: 'nowrap' }, c.day), r(money(c.worth)), r(money(c.put_in)), r(money(c.expected)), r(amt(c.off, cur, 'ink')), r(each(c.need)), r(each(c.would))))), h('p', { class: 'sub' }, 'Was expected: the value before, grown at the assumed return, with what you put in since. When the accounts fall behind, the time left needs a little more each month; when they get ahead, a little less.')] : h('p', { class: 'sub' }, 'From the second balance on, each one is compared here with what the assumed return would have given.')),
    h('p', { class: 'sub' }, `Assumptions: ${m ? `started from ${m.name}, ` : ''}prices +${p.inflation}% a year, income +${p.raises}% a year${''}. This is arithmetic, not advice. It leaves out taxes, fees and contribution limits. `, h('button', { class: 'link', onclick: () => app.act(() => api('/retirement', { method: 'DELETE' }), 'Taken away') }, 'Take it away'))]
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
    await api('/retirement', { method: 'PUT', body: { model: f.model.value, born: f.born.value, age: percent(f.age, 'the age'), income: cents(f.income), unseen: Math.round((cents(f.unseen) || 0) / +per.value), replace_pct: percent(f.replace_pct, 'the share'), takeout: percent(f.takeout, 'the part used'), other: cents(f.other) || 0, growth: f.growth.value.trim() ? percent(f.growth, 'the return') : null, inflation: percent(f.inflation, 'the price rise'), raises: percent(f.raises, 'the raise'), goal: cents(f.goal), accounts: on.length === boxes.length ? [] : on } }); await app.refresh() })
}
