// "Would it pay?" on the Projects page: try out a business, with its costs, its hours and the pay it costs you, before putting money into it.
import { lines } from './chart.js'
import { api, h, pick, plain, post, slider, toast, today } from './lib.js'
import { asideAt, extraAt } from './future.js'
import { month, venture } from './venture.js'

const table = (heads, rows) => h('div', { class: 'scroll' }, h('table', {}, h('thead', {}, h('tr', {}, heads.map(x => h('th', { class: x.startsWith('>') && 'r' }, x.replace('>', ''))))), h('tbody', {}, rows)))
const r = (...x) => h('td', { class: 'r' }, ...x), sub = (...x) => h('div', { class: 'sub small' }, ...x)
const EXAMPLE = { start: 300000, resale: 30, ramp: 6, price: 4500, cost: 1500, sales: 30, fixed: 8000, each: .75, other: 3, off: 0, tax: 30, years: 5 }
let open = null                  // the idea being tried, kept while you look at other pages

export function ideaPart(app, arg) {
  const box = h('section', {}, h('h2', {}, 'Would it pay?'), h('p', { class: 'sub' }, 'Working it out…'))
  api('/ventures').then(d => fill(app, box, d, arg)).catch(e => box.replaceChildren(h('h2', {}, 'Would it pay?'), h('p', { class: 'sub' }, e.message === 'Not Found' ? 'This part starts working once the app is started again.' : e.message)))
  return box
}

function fill(app, box, d, arg) {
  const cur = app.status.currency, money = v => plain(Math.round(v / 100) * 100, cur).replace(/[.,]00$/, ''), exact = v => plain(Math.round(v), cur), wage = d.wage || 2500, again = () => fill(app, box, d)
  const begin = f => { open = { id: f?.id, name: f?.name || '', likely: f?.likely || 'maybe', by: f?.by || '', until: f?.until || null, held: f?.likely === 'plan' && f.in != null && f.in <= 60 ? Math.max(f.amount - f.set_aside, 0) : 0, p: { ...EXAMPLE, wage, match: d.match, mine: Math.round(month({ ...EXAMPLE, wage, match: 0, mine: 0 }).job / 100) * 100, want: d.growth, inflation: d.inflation, ...f?.data } }; again() }
  if (arg?.idea) { const f = d.ideas.find(x => x.id === arg.idea); if (f) return begin(f) }
  if (arg?.fresh) return begin()
  const head = h('div', { class: 'head' }, h('h2', {}, 'Would it pay?'), h('span', { class: 'grow' }), !open && h('button', { onclick: () => begin() }, 'Try an idea'))
  const kept = d.ideas.length > 0 && table(['Idea', '>Money it takes', '>Left a month', '>An hour earns', '>Return a year'], d.ideas.map(f => { const v = f.data.years ? venture(f.data) : null; return h('tr', {}, h('td', {}, h('button', { class: 'link', onclick: () => begin(f) }, f.name), sub(f.likely === 'plan' ? 'Planned' : 'Maybe', f.by ? `, ${f.by}` : '')), r(money(f.amount)), r(v ? money(v.usual.net) : '–'), r(v?.usual.hourly != null ? exact(v.usual.hourly) : '–'), r(v ? rate(v.rate) : '–')) }))
  if (!open) return box.replaceChildren(...[head, h('p', { class: 'sub' }, 'A business, a stall, paid work on the side: what it costs, what it must bring in, and what your hours in it earn beside your job.'), kept].filter(Boolean))

  const p = open.p, live = h('div'), more = h('div'), all = {}
  // [key, label, least, most on the slider, step, what may be typed at most, money?, what it means]
  const make = ([key, label, min, max, step, most, cash, words]) => (all[key] = slider({ id: `i-${key}`, label, min, max, step, most, money: cash, words, value: p[key], set: v => { p[key] = v; for (const k in all) all[k].show(p[k]); draw() } })).el
  const parts = [
    ['Money', [['start', 'To begin with, once', 0, 5000000, 10000, 1e10, true, () => 'equipment, licences, a first stock'], ['resale', 'Of that, you’d get back at the end, %', 0, 100, 5, 100], ['fixed', 'Costs every month, whatever you sell', 0, 300000, 1000, 1e9, true, () => 'rent, insurance, software, fees']]],
    ['Sales', [['sales', 'Sales a month', 0, 300, 1, 1e6, false, () => 'bottles, jobs or hours you charge for'], ['price', 'One sale brings', 0, 50000, 100, 1e9, true], ['cost', 'One sale costs you', 0, 50000, 100, 1e9, true, () => 'materials, packaging, card fees, delivery'], ['ramp', 'Months until sales reach that', 0, 36, 1, 120]]],
    ['Your time', [['each', 'Hours for one sale', 0, 20, .25, 1000], ['other', 'Other hours a week', 0, 60, .5, 168, false, () => 'selling, bookkeeping, cleaning'], ['off', 'Hours a week taken from your job', 0, 60, 1, 168, false, v => v ? `about ${money(month({ ...p, off: v }).lost)} a month less after tax${p.match ? ', the employer’s match included' : ''}` : 'none: all of it in your free time'], ['mine', 'What a free hour is worth to you', 0, 20000, 100, 1e8, true, () => 'after tax. 0 if you’d enjoy it anyway']]],
  ]
  const rest = [['years', 'Years you’d give it', 1, 20, 1, 50], ['want', 'Return the money should bring, % a year', 0, 50, .5, 500, false, () => `${d.growth}% is what your retirement plan assumes. A business is riskier, so ask for more`], ['wage', 'Your job pays an hour, before tax', 0, 20000, 100, 1e8, true, () => d.wage_by === 'income' ? 'your yearly income over 2,080 hours, unless you change it' : d.wage_by ? 'from Time, unless you change it' : 'a guess: write your own'], ['tax', 'Income tax on the next dollar, %', 0, 60, 1, 90, false, () => 'federal and state together. 30 is a guess'], ['match', 'Your employer adds, % of pay', 0, 15, .5, 100], ['inflation', 'Prices, % a year', 0, 10, .1, 20]]

  function draw() {
    const v = venture(p), u = v.usual, y = p.years, idle = d.idle + open.held, bar = Object.fromEntries(v.bars.map(b => [b.key, b])), ok = b => h('span', { class: b.met ? 'goodtext' : 'warn' }, b.met ? '✓ Yes' : '✗ No')
    const tile = (label, value, note, tone) => h('div', { class: 'end' }, h('h2', {}, label), h('span', { class: `sum ${tone || ''}` }, value), h('p', { class: 'sub small' }, note))
    const NAME = { costs: ['Covers its own costs', 'what comes in pays for materials and monthly costs'], even: [p.off ? 'Makes up for the pay you give up' : 'Leaves something after tax', p.off ? 'after tax on both' : 'none of your normal pay is given up'], money: [`Brings ${p.want}% a year on the money`, `over ${y} year${y === 1 ? '' : 's'}, the slow start and what you get back included`], time: ['And pays for your free hours', `at ${exact(p.mine)} an hour`] }
    const says = bar.time.met ? 'Yes, by these figures: it pays for the money and for your time.' : bar.money.met ? `It pays for the money, but not for your time. Worth it if you’d enjoy the hours: they earn ${exact(u.hourly || 0)} each, after tax.` : bar.even.met ? `It leaves something each month, but the money would do better at ${p.want}% a year elsewhere.` : bar.costs.met ? 'It covers its own costs, but not the pay you’d give up for it.' : 'No: what comes in doesn’t cover what it costs.'
    const count = n => n == null ? 'no number is enough' : (Math.ceil(n * 10 - 1e-6) / 10).toLocaleString()
    live.replaceChildren(h('p', {}, h('b', { class: bar.time.met ? 'goodtext' : 'ink' }, says)),
      h('div', { class: 'ends' }, tile('Left for you each month', money(u.net), `once sales are as planned: ${money(u.income)} comes in, ${money(u.costs)} goes out, ${money(u.tax)} tax${u.lost ? `, ${money(u.lost)} less pay` : ''}`, u.net < 0 ? 'warn' : ''),
        tile('An hour of it earns', u.hourly == null ? '–' : exact(u.hourly), `after tax, over ${Math.round(u.hours)} hours a month. Your job pays about ${exact(u.job)} after tax`, u.hourly == null ? '' : u.hourly >= u.job ? 'goodtext' : 'warn'),
        tile('Return on the money', rate(v.rate), `a year over ${y} year${y === 1 ? '' : 's'}. With your free hours paid: ${rate(v.rateTimed)}`), tile('All paid back', v.back == null ? 'never' : v.back === 0 ? 'at once' : v.back < 24 ? `${v.back} months` : `${(v.back / 12).toFixed(1)} years`, `within the ${y} year${y === 1 ? '' : 's'} you give it. At its lowest it has taken ${money(v.deepest)}`)),
      h('h3', {}, 'What it would need'), table(['To be worth it', 'Now', '>Sales a month', '>Income a month', p.sales > 0 ? `>Or this price, at ${p.sales.toLocaleString()} sales` : '>Or this price'], v.bars.map(b => h('tr', {}, h('td', {}, NAME[b.key][0], sub(NAME[b.key][1])), h('td', { class: 'nowrap' }, ok(b)), r(count(b.sales)), r(b.income == null ? '–' : money(b.income)), r(b.price == null ? '–' : exact(b.price))))),
      h('p', { class: 'sub' }, 'Each line gives the least that clears it, with everything else as it is. More sales also take more hours.'))
    const free = d.free == null ? null : d.free - extraAt(d.planned, d.now, 0) - asideAt(d.planned, 0), draws = [.5, .75, 1, 1.5, 2].map(s => [s, venture({ ...p, sales: p.sales * s })])
    const grown = m => p.start * (((1 + p.want / 100) / (1 + p.inflation / 100)) ** (m / 12) - 1)
    more.replaceChildren(...[h('h3', {}, 'What you could put in'),
      table(['', '>Amount'], [h('tr', {}, h('td', {}, 'It takes, at its lowest point', sub('the start and the months before it carries itself')), r(money(v.deepest))), h('tr', {}, h('td', {}, 'Lies idle in your piles', sub(d.ready ? 'above everyday money, the emergency fund and what you plan within five years' : 'not known yet: living costs need a full month of items')), r(d.ready ? h('span', { class: idle < v.deepest ? 'warn' : 'goodtext' }, money(idle)) : '–')),
        free != null && h('tr', {}, h('td', {}, 'Free each month', sub('after living costs and putting aside for what you plan. Saving for retirement comes out of it too')), r(money(free))), h('tr', {}, h('td', {}, 'The most worth paying to begin', sub(`for ${p.want}% a year, everything else as it is`)), r(v.most == null ? 'no limit' : money(v.most))), h('tr', {}, h('td', {}, 'The same, with your free hours paid'), r(v.mostTimed == null ? 'no limit' : money(v.mostTimed)))].filter(Boolean)),
      d.ready && idle < v.deepest && h('p', { class: 'warn' }, `That is ${money(v.deepest - idle)} more than lies idle. It would have to come from the emergency fund, from what you plan, or from ${free > 0 ? `about ${Math.ceil((v.deepest - idle) / free)} month${Math.ceil((v.deepest - idle) / free) === 1 ? '' : 's'} of free money` : 'saving first'}.`),
      h('h3', {}, 'If sales turn out differently'), table(['Sales', '>A month', '>Left for you', '>An hour earns', '>Return a year', '>All paid back'], draws.map(([s, x]) => h('tr', { class: s === 1 && 'total' }, h('td', {}, s === 1 ? 'As planned' : `${s * 100}%`), r((Math.round(p.sales * s * 10) / 10).toLocaleString()), r(h('span', { class: x.usual.net < 0 && 'warn' }, money(x.usual.net))), r(x.usual.hourly == null ? '–' : exact(x.usual.hourly)), r(rate(x.rate)), r(x.back == null ? 'never' : `${(x.back / 12).toFixed(1)} years`)))),
      h('h3', {}, 'What it has brought in all'), lines(v.sums.map((x, m) => ({ label: m ? `After ${m} month${m === 1 ? '' : 's'}` : 'At the start', tick: m % 12 ? `${m} mo` : `${m / 12} y`, it: x, else: grown(m) })), [['it', 'The business', 'var(--line-plan)'], ['else', `The starting money at ${p.want}% a year`, 'var(--line-now)', '5 4']], cur, 'What the business has brought in all after each month, beside what the starting money would have earned')].filter(Boolean))
  }

  const name = h('input', { value: open.name, maxlength: 80, placeholder: 'Selling honey', 'aria-label': 'Name of the idea', oninput: () => { open.name = name.value } }), likely = pick([{ id: 'maybe', name: 'Maybe' }, { id: 'plan', name: 'Planned' }], open.likely), by = h('input', { type: 'month', value: open.by, placeholder: `${Number(today().slice(0, 4)) + 1}-06`, pattern: '\\d{4}-\\d{2}', 'aria-label': 'Starts in', onchange: () => { open.by = by.value } })
  likely.setAttribute('aria-label', 'How likely'); likely.onchange = () => { open.likely = likely.value }
  const keep = async () => {
    if (!name.value.trim()) { name.focus(); return toast('Give the idea a name first.') }
    const v = venture(p), what = { kind: 'business', name: name.value.trim(), likely: likely.value, amount: Math.round(v.deepest), monthly: Math.max(Math.round(-v.usual.net), 0), by: by.value || null, until: null, data: p }
    try { await (open.id ? api(`/future/${open.id}`, { method: 'PUT', body: what }) : post('/future', what)); open = null; await app.refresh(); toast('Kept. It is under What’s ahead in Piles too.') } catch (e) { app.fail(e) }
  }
  const close = () => { open = null; again() }, take = () => { const id = open.id; open = null; app.act(() => api(`/future/${id}`, { method: 'DELETE' }), 'Idea taken away') }
  draw()
  box.replaceChildren(...[head, kept, h('div', { class: 'head' }, name, likely, h('label', {}, 'starts ', by), h('button', { class: 'primary', onclick: keep }, 'Keep it'), h('button', { onclick: close }, 'Close'), open.id && h('button', { class: 'link', onclick: take }, 'Take away')),
    !open.id && h('p', { class: 'sub' }, 'The figures below are made up to begin with. Move a slider, or type into the box beside it.'), live,
    ...parts.map(([title, list]) => h('fieldset', {}, h('legend', {}, title), h('div', { class: 'sliders' }, list.map(make)))), h('details', {}, h('summary', {}, 'Assumptions: years, return, your pay, tax'), h('div', { class: 'sliders' }, rest.map(make))), more,
    h('p', { class: 'sub' }, 'In today’s money, with everything rising at the pace of prices. Tax counts 15.3% self-employment tax on most of the profit, then income tax at the rate you give. A loss brings no tax back here, and starting costs aren’t deducted, so the real tax may be lower. Hours lost at your job also lower later Social Security, which isn’t counted. Keeping an idea puts the money it takes under What’s ahead; what it might earn is in no projection until it arrives. Arithmetic, not advice.')].filter(Boolean))
}

const rate = v => v == null ? 'a loss' : Number.isNaN(v) ? 'nothing put in' : v === Infinity ? 'over 1,000%' : `${v.toFixed(v < 10 ? 1 : 0)}%`
