// What the money is for, pile by pile, what could be moved, and what may cost money one day.
import { lines } from './chart.js'
import { api, ask, field, fromCents, h, pick, plain, post, toCents, toast, today } from './lib.js'
import { asideAt, asideFor, extraAt, home, wornIn } from './future.js'
import { aim, kept } from './nest.js'

const table = (heads, rows) => h('div', { class: 'scroll' }, h('table', {}, h('thead', {}, h('tr', {}, heads.map(x => h('th', { class: x.startsWith('>') && 'r' }, x.replace('>', ''))))), h('tbody', {}, rows)))
const r = (...x) => h('td', { class: 'r' }, ...x), sub = (...x) => h('div', { class: 'sub small' }, ...x)
const monthIn = n => { const [y, m] = today().split('-').map(Number), t = y * 12 + m - 1 + n; return `${Math.floor(t / 12)}-${String(t % 12 + 1).padStart(2, '0')}` }
const LIKELY = [['plan', 'Planned'], ['maybe', 'Maybe'], ['no', 'Not for me']]
let years = 10

export async function pilesView(app) {
  const [d, ret] = await Promise.all([api('/piles'), api('/retirement')]), cur = app.status.currency, money = v => plain(Math.round(v / 100) * 100, cur).replace(/[.,]00$/, ''), things = d.ahead.things, now = d.ahead.now
  const head = h('div', { class: 'head' }, h('h1', {}, 'Piles'), h('span', { class: 'grow' }), h('button', { onclick: () => app.go('retire') }, 'Retirement'), h('button', { onclick: () => app.go('standing') }, 'Where it stands'))
  if (!d.accounts.length) return [head, h('p', {}, 'No accounts are here yet. Add a statement, or an account with its balance, and the piles fill themselves.')]
  const pile = Object.fromEntries(d.piles.map(p => [p.key, p])), names = Object.fromEntries(d.piles.map(p => [p.key, p.name]))
  const q = ret.need ? kept(ret) : null, a = q && aim(q)
  return [head, h('p', {}, 'Every account belongs to one pile. Each pile has an amount it is meant to hold; what lies above that could earn more somewhere else. No money moves here, these are labels.'),
    pilesPart(), movesPart(), aheadPart(), costPart(),
    h('p', { class: 'sub' }, 'This is arithmetic from your own settings, not advice. Typical prices are averages for the whole country, looked up on 2026-12-28; your own figures replace them. Everything is in today’s money.')]

  function monthsForm(title, text, value, path) {
    const f = h('input', { required: true, inputmode: 'decimal', value })
    ask(title, [h('p', {}, text), h('div', { class: 'fields' }, field('Months', 'p-m', f))], 'Save', async () => { const n = Number(f.value); if (!(f.value.trim() && n >= 0 && n <= 24)) throw new Error('Write a number from 0 to 24.'); await post(path, { months: n }); await app.refresh(); toast('Saved') })
  }

  function pilesPart() {
    const meant = { everyday: () => h('button', { class: 'link', onclick: () => monthsForm('How much everyday money to keep', 'In months of everything you spend.', d.everyday_months, '/piles/everyday') }, `${d.everyday_months} month${d.everyday_months === 1 ? '' : 's'} of spending`),
      emergency: () => h('button', { class: 'link', onclick: () => monthsForm('How large the emergency fund should be', 'In months of necessary spending. Three to six is usual.', d.buffer_months, '/standing/buffer') }, `${d.buffer_months} months of necessary spending`),
      short: () => 'what you plan to buy within five years', invest: () => 'no set amount', retire: () => a ? a.done ? 'your minimum is enough from here' : `${money(a.enough)} makes your minimum enough, ${money(a.stopAt(0))} means nothing more has to go in` : h('button', { class: 'link', onclick: () => app.go('retire') }, 'Set a plan under Retirement') }
    const total = d.piles.reduce((s, p) => s + p.have, 0)
    const line = x => h('tr', {}, h('td', { class: 'within' }, x.name, x.goal && x.id && sub(`set aside for ${x.goal}`), !x.insured && sub('a stablecoin: not insured the way a bank account is')), r(plain(x.amount, cur)), h('td', {}), h('td', {}), r(x.rate != null ? `${x.rate}%` : ''),
      h('td', {}, x.id && !x.goal && pileOf(x)))
    const pileOf = x => { const s = pick(d.piles.map(p => ({ id: p.key, name: p.name })), d.piles.find(p => p.accounts.includes(x)).key); s.setAttribute('aria-label', `Pile of ${x.name}`); s.onchange = () => app.act(() => post('/piles/account', { account_id: x.id, pile: s.value }), `${x.name} belongs to ${names[s.value]} now`); return s }
    return h('section', {}, table(['Pile', '>In it', '>Meant to hold', '>Over or short', '>Earned, a year', 'Belongs to'], [...d.piles.flatMap(p => { const off = p.want == null ? null : p.have - p.want; return [h('tr', { class: 'tier' }, h('td', {}, p.name, sub(meant[p.key]())), r(plain(p.have, cur), sub(total > 0 ? `${Math.round(p.have * 100 / total)}% of all` : '')), r(p.want == null ? '–' : money(p.want)), r(off == null ? '–' : h('span', { class: off < -99 ? 'warn' : 'goodtext' }, off < -99 ? `${money(-off)} short` : `${money(off)} over`)), r(p.rate != null ? `${p.rate}%` : ''), h('td', {})), ...p.accounts.map(line), p.key === 'everyday' && d.owed > 0 && h('tr', {}, h('td', { class: 'within' }, 'Owed on cards'), r(plain(-d.owed, cur)), h('td', {}), h('td', {}), h('td', {}), h('td', {}))].filter(Boolean) }),
      h('tr', { class: 'total' }, h('td', {}, 'Together'), r(plain(total, cur)), h('td', {}), h('td', {}), h('td', {}), h('td', {}))]),
      h('p', { class: 'sub' }, 'Earned is the interest that arrived over the last 12 months, beside the average balance. ', d.crypto ? `Coins, about ${money(d.crypto)}, are in no pile. ` : '', d.unknown.length ? `Without a balance, so not counted: ${d.unknown.join(', ')}.` : ''))
  }

  function movesPart() {
    if (!d.ready) return h('section', {}, h('h2', {}, 'What could move'), h('p', {}, 'Living costs aren’t known yet. They need at least one full month of items.'))
    const g = d.growth ?? 7, inv = d.moves.filter(m => m.to === 'invest' || m.to === 'retire'), sum = inv.reduce((s, m) => s + m.amount, 0), gain = inv.reduce((s, m) => s + m.amount * (g - (pile[m.from].rate || 0)) / 100, 0)
    const why = m => m.to === 'retire' ? `into an IRA for ${m.year}: what its limit still takes${m.year > Number(today().slice(0, 4)) ? ', from January on' : ''}` : m.to === 'invest' ? 'no other pile needs it' : `${names[m.to]} is short of what it should hold`
    const late = things.filter(f => f.likely === 'plan' && f.amount && (f.in == null || f.in > 60))
    return h('section', {}, h('h2', {}, 'What could move'),
      d.moves.length ? table(['From', 'To', '>Amount', 'Why'], d.moves.map(m => h('tr', {}, h('td', {}, names[m.from]), h('td', {}, names[m.to]), r(money(m.amount)), h('td', {}, why(m))))) : h('p', {}, 'Nothing lies idle: no pile holds more than it is meant to.'),
      sum > 0 && h('p', {}, h('b', { class: 'ink' }, `${money(sum)} could earn more. `), `At the ${g}% a year your retirement plan assumes, instead of what it earns now, that is about ${money(gain)} more in an average year. Investments can also fall by a third or more and take years to come back, so this fits only money you won’t need for five years or longer.`),
      sum > 0 && !things.some(f => f.likely !== 'no') && h('p', { class: 'warn' }, 'Nothing you may want to buy is written down yet, so all of this looks free. Go through What’s ahead below first.'),
      late.length > 0 && h('p', {}, `Further off, or without a date: ${late.map(f => `${f.name}, ${money(f.amount)}`).join('; ')}. That isn’t held back above.`),
      Object.entries(d.missing).map(([k, v]) => h('p', {}, h('b', { class: 'ink' }, `${names[k]} is still ${money(v)} short `), 'after these moves.')),
      sum > 0 && h('p', { class: 'sub' }, 'A workplace plan takes money only from pay. To get more into it, raise the share held back from your pay and live on what is idle here. How much an IRA takes also depends on what you earned and, for a Roth, on your income.'),
      d.slow.length > 0 && h('p', {}, h('b', { class: 'ink' }, 'Between your own savings: '), d.slow.map(x => `${x.name} earned ${x.rate}% while ${d.best.name} earned ${d.best.rate}%. Its ${money(x.amount)} would bring about ${money(x.more)} more a year there.`).join(' ')),
      d.loans.some(l => l.owed) && h('p', {}, h('b', { class: 'ink' }, 'Or pay off a loan: '), `${d.loans.map(l => `${l.name}, ${money(l.owed)}${l.rate != null ? ` at ${l.rate}%` : ''}`).join('; ')}. Paying one off earns its rate for certain.`))
  }

  function aheadPart() {
    const on = things.filter(f => f.likely !== 'no'), off = things.filter(f => f.likely === 'no'), said = new Set(things.map(f => f.kind)), open = Object.entries(d.ahead.kinds).filter(([k]) => !said.has(k)), pay = f => asideFor(f)
    const planned = on.filter(f => f.likely === 'plan')
    return h('section', {}, h('div', { class: 'head' }, h('h2', {}, 'What’s ahead'), h('span', { class: 'grow' }), h('button', { onclick: () => form({ kind: 'other', name: '', likely: 'plan' }) }, 'Add something else')),
      on.length > 0 && [table(['What', 'When', '>Costs', '>Set aside', '>To put aside a month', '>Then costs a month', ''], on.map(f => h('tr', { class: f.likely === 'maybe' && 'idle' }, h('td', {}, h('button', { class: 'link', onclick: () => form(f) }, f.name), sub(LIKELY.find(x => x[0] === f.likely)[1])), h('td', { class: 'nowrap' }, f.by || 'no date'), r(f.amount ? money(f.amount) : '–'), r(f.amount ? h('button', { class: 'link', onclick: () => aside(f) }, f.set_aside ? money(f.set_aside) : 'Set aside') : ''), r(!f.amount ? '' : pay(f) == null ? 'needs a date' : pay(f) ? money(pay(f)) : 'all there'), r(f.monthly ? money(f.monthly) : '–', f.monthly > 0 && f.takes.some(c => now[c] > 0) && sub(`${money(f.takes.reduce((s, c) => s + Math.max(now[c] || 0, 0), 0))} for that now`)),
        h('td', {}, h('button', { class: 'link', onclick: () => app.act(() => api(`/future/${f.id}`, { method: 'DELETE' }), `Took away ${f.name}`) }, 'Remove'))))),
        planned.length > 0 && h('p', {}, h('b', { class: 'ink' }, `${money(asideAt(planned, 0))} a month `), `puts aside what you plan in time, counted from now.${d.living['12'] ? ` Free now: ${money(d.living['12'].free)} a month.` : ''}`)],
      open.length > 0 && [h('h3', {}, 'Have you thought of these?'), h('p', { class: 'sub' }, 'Costs that often come and that nothing here shows yet. Say which are yours; each starts from a typical price.'),
        table(['What', '>Typically'], open.map(([k, x]) => { const f = first(k); return h('tr', {}, h('td', {}, h('b', { class: 'ink' }, x.name), sub(x.says), h('div', { class: 'head' }, k === 'business' ? h('button', { onclick: () => form(f) }, 'Try it out') : [h('button', { onclick: () => form({ ...f, likely: 'plan' }) }, 'Plan it'), h('button', { onclick: () => form({ ...f, likely: 'maybe' }) }, 'Maybe')], h('button', { class: 'link', onclick: () => app.act(() => post('/future', { kind: k, name: x.name, likely: 'no' }), `${x.name}: not for you`) }, 'Not for me'))), h('td', { class: 'r nowrap' }, f.amount ? money(f.amount) : '', f.monthly > 0 && sub(`${money(f.monthly)} a month`), x.takes.length > 0 && sub(`now ${money(x.takes.reduce((s, c) => s + Math.max(now[c] || 0, 0), 0))} a month`))) }))],
      off.length > 0 && h('p', { class: 'sub' }, 'Not for you: ', off.map((f, i) => [i ? ', ' : '', h('button', { class: 'link', onclick: () => form({ ...first(f.kind), ...f, likely: 'maybe', amount: f.amount || first(f.kind).amount, monthly: f.monthly || first(f.kind).monthly }) }, f.name)])))
  }

  /** A kind with its typical figures, not kept yet. */
  function first(kind) {
    const x = d.ahead.kinds[kind] || { name: '', amount: 0, monthly: 0 }, f = { kind, name: x.name, amount: x.amount, monthly: x.monthly, takes: x.takes || [], set_aside: 0, data: {} }
    if (kind === 'home') { f.data = { price: 40940000, down: 20, rate: 7.2, years: 30, tax: 1.5, upkeep: 1 }; const w = home(f.data); f.amount = w.amount; f.monthly = w.monthly }
    return f
  }

  function form(f) {
    if (f.kind === 'business') return app.go('projects', f.id ? { idea: f.id } : { fresh: true })
    const box = (v, more = {}) => h('input', { value: v ?? '', inputmode: 'decimal', ...more }), cents = (b, what) => { if (!b.value.trim()) return 0; const n = toCents(b.value); if (n == null || n < 0) throw new Error(`Write ${what} as an amount.`); return n }, num = (b, what) => { const n = Number(b.value.replace(/[%,\s]/g, '')); if (!b.value.trim() || !Number.isFinite(n) || n < 0) throw new Error(`Write ${what} as a number.`); return n }
    const kind = d.ahead.kinds[f.kind], w = { name: h('input', { value: f.name, required: true, maxlength: 80 }), likely: pick(LIKELY.map(([id, name]) => ({ id, name })), f.likely), amount: box(f.amount ? fromCents(f.amount) : ''), monthly: box(f.monthly ? fromCents(f.monthly) : ''), by: h('input', { type: 'month', value: f.by || '', placeholder: '2030-06', pattern: '\\d{4}-\\d{2}' }), until: h('input', { type: 'month', value: f.until || '', placeholder: 'blank: goes on', pattern: '\\d{4}-\\d{2}' }) }
    let more = null, data = () => f.data || {}
    const says = h('p', { class: 'sub' })
    if (f.kind === 'home') {
      const x = f.data?.price ? f.data : first('home').data, b = { price: box(fromCents(x.price)), down: box(x.down), rate: box(x.rate), years: box(x.years), tax: box(x.tax), upkeep: box(x.upkeep) }
      data = () => ({ price: cents(b.price, 'the price'), down: num(b.down, 'the down payment'), rate: num(b.rate, 'the rate'), years: num(b.years, 'the years'), tax: num(b.tax, 'tax and insurance'), upkeep: num(b.upkeep, 'the upkeep') })
      const work = () => { try { const v = home(data()); w.amount.value = fromCents(v.amount); w.monthly.value = fromCents(v.monthly); says.textContent = `${money(v.amount)} to buy it, with 3% for closing costs. Then ${money(v.monthly)} a month: ${money(v.loan)} for the loan, ${money(v.rest)} for tax and insurance, ${money(v.care)} for upkeep.${data().down < 20 ? ' Below 20% down, lenders usually add mortgage insurance, which isn’t in this.' : ''}` } catch (e) { says.textContent = e.message } }
      Object.values(b).forEach(e => { e.oninput = work }); if (!f.id) work()
      more = h('fieldset', {}, h('legend', {}, 'Work it out from the price'), h('div', { class: 'fields' }, field('Price', 'f-p', b.price), field('Down, %', 'f-d', b.down), field('Loan rate, %', 'f-r', b.rate), field('Loan years', 'f-y', b.years), field('Tax and insurance, % a year', 'f-t', b.tax), field('Upkeep, % a year', 'f-u', b.upkeep)), says)
    }
    if (f.kind === 'car') {
      const c = d.cars[0], x = f.data || {}, old = c?.since ? (new Date(today()) - new Date(c.since)) / 31557600000 : null, unit = c?.unit === 'km' ? 'km' : 'miles'
      const b = { miles: box(x.miles ?? c?.last?.far), a_year: box(x.a_year ?? c?.a_year, { placeholder: old ? `blank: since ${c.since}` : '' }), last: box(x.last ?? (unit === 'km' ? 320000 : 200000)) }
      data = () => { const v = { last: num(b.last, 'the distance it should last') }; if (b.miles.value.trim()) v.miles = num(b.miles, 'the distance so far'); if (b.a_year.value.trim()) v.a_year = num(b.a_year, 'the distance a year'); else if (v.miles && old > .5) v.a_year = Math.round(v.miles / old); return v }
      const work = set => { try { const v = data(), n = v.miles != null && v.a_year ? wornIn(v) : null; if (n == null) { says.textContent = `Write what ${c ? c.name : 'your car'} has gone so far, and the month to replace it is worked out.`; return } if (set || !f.by) w.by.value = monthIn(n); says.textContent = `At ${Math.round(v.a_year).toLocaleString()} ${unit} a year it reaches ${v.last.toLocaleString()} in about ${(n / 12).toFixed(1)} years, ${monthIn(n)}. Start looking at repair costs a year or two before.` } catch (e) { says.textContent = e.message } }
      Object.values(b).forEach(e => { e.oninput = () => work(true) }); work(false)
      more = h('fieldset', {}, h('legend', {}, `When ${c ? `the ${c.name}` : 'your car'} is worn out`), h('div', { class: 'fields' }, field(`Gone so far, ${unit}`, 'f-m', b.miles), field(`A year, ${unit}`, 'f-a', b.a_year), field(`Should last, ${unit}`, 'f-l', b.last)), says, h('p', { class: 'sub' }, '200,000 miles is a common guess. About one Toyota in five is expected to reach 250,000, against one in twenty of all cars (iSeeCars, 2026).'))
    }
    if (f.kind === 'school') {
      const b = box(f.data?.raise ? fromCents(f.data.raise) : '')
      data = () => b.value.trim() ? { raise: cents(b, 'the raise') } : {}
      const work = () => { try { const up = data().raise, cost = cents(w.amount, 'the cost'); says.textContent = up && cost ? `Earned back ${(cost / up).toFixed(1)} years after it ends, before tax, and without pay lost while studying.` : 'Write what it could add to your yearly pay to see how long it takes to earn back.' } catch (e) { says.textContent = e.message } }
      b.oninput = w.amount.oninput = work; work()
      more = h('fieldset', {}, h('legend', {}, 'Is it worth it'), h('div', { class: 'fields' }, field('Could add to your pay, a year', 'f-g', b)), says)
    }
    if (f.kind === 'child') w.by.onchange = () => { if (/^\d{4}-\d{2}$/.test(w.by.value) && !w.until.value) w.until.value = `${Number(w.by.value.slice(0, 4)) + 18}${w.by.value.slice(4)}` }
    ask(f.id ? `Change ${f.name}` : f.name || 'Something that will cost money', [kind && h('p', { class: 'sub' }, kind.says), more, h('div', { class: 'fields' }, field('What', 'f-n', w.name), field('How likely', 'f-k', w.likely), field('When', 'f-b', w.by), field('Costs once', 'f-o', w.amount), field('Then costs a month, in all', 'f-e', w.monthly), field('Until', 'f-i', w.until)), h('p', { class: 'sub' }, 'In today’s money. A monthly cost takes the place of what the same thing costs you now. Without a date it is listed, but it isn’t in any projection.')], 'Save', async () => {
      const what = { kind: f.kind, name: w.name.value.trim(), likely: w.likely.value, amount: cents(w.amount, 'the cost'), monthly: cents(w.monthly, 'the monthly cost'), by: w.by.value || null, until: w.until.value || null, data: data() }
      await (f.id ? api(`/future/${f.id}`, { method: 'PUT', body: what }) : post('/future', what)); await app.refresh(); toast('Saved')
    })
  }

  function aside(f) {
    const b = h('input', { value: f.set_aside ? fromCents(f.set_aside) : '', inputmode: 'decimal', required: true }), where = pick([{ id: '', name: 'Not said' }, ...d.accounts], String(f.goal?.account_id || ''))
    ask(`Set aside for ${f.name}`, [h('p', {}, 'A label on money you already have. Nothing moves between accounts. It also shows under Plan, Saving for.'), h('div', { class: 'fields' }, field('Set aside so far', 'f-s', b), field('Kept in', 'f-w', where))], 'Save', async () => { const n = toCents(b.value); if (n == null || n < 0) throw new Error('Write an amount.'); await post(`/future/${f.id}/aside`, { set_aside: n, account_id: Number(where.value) || null }); await app.refresh(); toast('Saved') })
  }

  function costPart() {
    const c = d.living['12']
    if (!c) return null
    const dated = things.filter(f => f.in != null), plan = dated.filter(f => f.likely === 'plan'), both = dated.filter(f => f.likely !== 'no'), left = (list, m) => c.free - extraAt(list, now, m) - asideAt(list, m), maybe = both.length > plan.length
    const stops = [...new Set([0, ...both.flatMap(f => [f.in, f.left == null ? null : f.left + 1])])].filter(m => m != null && m <= 600).sort((x, y) => x - y), points = Array.from({ length: years * 12 + 1 }, (_, m) => ({ label: monthIn(m), now: c.free, plan: left(plan, m), both: left(both, m) }))
    const series = [['now', 'As now', 'var(--line-now)', '5 4'], plan.length && ['plan', 'With what you plan', 'var(--line-plan)', null, true], maybe && ['both', 'With the maybes too', 'var(--line-least)', '2 3', true]].filter(Boolean)
    return h('section', {}, h('h2', {}, 'What life would cost'), h('p', {}, `Living costs you ${money(c.spending)} a month now, ${money(c.necessary)} of it necessary, and ${money(c.free)} is left over, on average over ${c.months.length} full months.`),
      both.length ? [h('div', { class: 'head' }, h('div', { class: 'seg', role: 'group', 'aria-label': 'How far ahead' }, [5, 10, 20, 30].map(n => h('button', { 'aria-pressed': String(years === n), onclick: () => { years = n; app.redraw() } }, `${n} years`)))),
        lines(points, series, cur, 'Left over each month, in today’s money'), table(['From', '>Living costs a month', '>To put aside', '>Left over', ...(maybe ? ['>With the maybes'] : [])], stops.map(m => { const x = left(plan, m), y = left(both, m); return h('tr', {}, h('td', {}, m ? monthIn(m) : 'Now', sub(both.filter(f => f.in === m).map(f => f.name).join(', '))), r(money(c.spending + extraAt(plan, now, m))), r(money(asideAt(plan, m))), r(h('span', { class: x < 0 && 'warn' }, money(x))), maybe && r(h('span', { class: y < 0 && 'warn' }, money(y)))) })),
        h('p', { class: 'sub' }, 'Left over is what arrives in your accounts, less living costs and what has to be put aside. Pay is taken to rise as fast as prices. What you save for retirement from these accounts comes out of this too. Retirement can pay for the plans first, and does unless you untick it there.')]
        : h('p', { class: 'sub' }, 'Give something under What’s ahead a date, and this shows what would be left over each month from then on.'))
  }
}
