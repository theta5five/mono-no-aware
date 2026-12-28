// Social Security: what it might pay a month, by the age it starts, and whether the retirement plan counts it.
import { api, ask, fromCents, h, plain, post, toCents, toast } from './lib.js'
import { body } from './retire.js'

const r = (...x) => h('td', { class: 'r' }, ...x)
const table = (heads, rows) => h('div', { class: 'scroll' }, h('table', {}, h('thead', {}, h('tr', {}, heads.map(x => h('th', { class: x.startsWith('>') && 'r' }, x.replace('>', ''))))), h('tbody', {}, rows)))

export async function socialView(app) {
  const d = await api('/social'), cur = app.status.currency, money = v => plain(Math.round(v / 100) * 100, cur).replace(/[.,]00$/, ''), p = d.plan
  const head = h('div', { class: 'head' }, h('h1', {}, 'Social Security'), h('span', { class: 'grow' }), h('button', { onclick: () => app.go('retire') }, 'Retirement'))
  if (d.need) return [head, h('p', {}, d.need === 'plan' ? 'The estimate needs the month you were born and what you earn. Both go into the retirement plan.' : 'No income is known yet. Write what you earn a year into the retirement plan.'), h('button', { class: 'primary', onclick: () => app.go('retire') }, 'To the retirement plan')]
  if (!d.ages.length) return [head, h('p', {}, 'You are past 70, so there is nothing left to estimate.')]
  let claim = Math.max(d.claim, d.ages[0].age), share = d.share
  const live = h('div'), change = (what, said) => app.act(() => post('/social/choice', what), said)
  const slide = (id, label, lo, hi, by, value, words, set, keep) => {
    const box = h('input', { type: 'range', id, min: lo, max: hi, step: by, value }), out = h('output', { for: id, class: 'ink' }, words(value))
    box.value = value
    box.oninput = () => { set(Number(box.value)); out.textContent = words(Number(box.value)); draw() }
    box.onchange = () => keep(Number(box.value))
    return h('div', { class: 'slide' }, h('label', { for: id }, label), out, box)
  }
  const tile = (label, value, note) => h('div', { class: 'end' }, h('h2', {}, label), h('span', { class: 'sum' }, value), h('p', { class: 'sub small' }, note))
  const span = months => months % 12 ? `${Math.floor(months / 12)} and ${months % 12} months` : `${months / 12}`

  function draw() {
    const a = d.ages.find(x => x.age === claim), count = Math.round(a.monthly * share / 100 / 100) * 100, of = v => `${(v * 1200 / d.income).toFixed(0)}%`, thin = p.replace_pct < 60, gap = Math.max(claim - p.age, 0)
    const put = more => app.act(() => api('/retirement', { method: 'PUT', body: body(p, more) }), 'The plan counts it now')
    const counted = p.goal ? h('p', {}, `Your plan has a retirement number of its own, ${money(p.goal)}, so nothing from elsewhere is taken off. Leave that number blank on the Retirement page to count Social Security.`)
      : p.other === count && count ? h('p', { class: 'goodtext' }, `✓ Your plan counts ${money(count)} a month from elsewhere.`)
        : !count ? h('p', {}, a.credits < 40 ? 'Nothing to count: it takes about ten years of work, and fewer are here.' : 'Nothing to count.')
          : thin ? [h('p', {}, `Your plan asks your savings for only ${p.replace_pct}% of your last income, because it already leaves the rest to Social Security. Adding this estimate on top would count it twice. It comes to ${of(count)} of today’s income, so ${(p.replace_pct + count * 1200 / d.income).toFixed(0)}% together.`), h('button', { onclick: () => put({ other: count, replace_pct: 80 }) }, `Plan for 80% in all instead, and count ${money(count)} of it from here`)]
            : [h('p', {}, `Your plan counts ${p.other ? money(p.other) : 'nothing'} a month from elsewhere, and wants ${p.replace_pct}% of your last income in all.`), h('button', { class: 'primary', onclick: () => put({ other: count }) }, `Count ${money(count)} a month in the plan`)]
    live.replaceChildren(h('div', { class: 'ends' },
      tile(`From age ${claim}`, a.credits < 40 ? 'nothing' : money(a.monthly), a.credits < 40 ? `a month: ${a.credits} of the 40 credits needed` : `a month in today’s money, ${of(a.monthly)} of what you earn now`),
      tile('Full amount', money(Math.floor(a.full / 100) * 100), `a month at your full age, ${span(d.full_age)}, with the same work. Starting at ${claim} pays ${a.part}% of it`),
      tile('Your average', money(a.average), `a month over your 35 best years, at today’s pay level${d.worked < 35 ? `. ${35 - d.worked} of them are empty and count as 0` : ''}`)),
    h('section', {}, h('h2', {}, 'In your retirement plan'), counted, gap > 0 && count > 0 && !p.goal && h('p', { class: 'warn' }, `The plan counts it from the day work ends, at ${p.age}. Starting at ${claim} leaves about ${money(count * gap * 12)} that your savings would have to cover until then, which isn’t in the goal.`)),
    h('section', {}, h('h2', {}, 'When to start'), table(['From age', '>A month', '>Of the full amount', '>In all by 80', '>By 85', '>By 90'], d.ages.map(x => h('tr', { class: x.age === claim && 'total' }, h('td', {}, `${x.age}`), r(money(x.monthly)), r(`${x.part}%`), ...['80', '85', '90'].map(k => r(money(x.by[k])))))), h('p', { class: 'sub' }, `In today’s money. Work goes on until ${p.age}, or until it starts if that is sooner. Waiting pays more a month for fewer years; who comes out ahead depends on how long you live.`)))
  }

  const paste = () => {
    const box = h('textarea', { rows: 12, style: 'width:100%', 'aria-label': 'Years and amounts', placeholder: '2019  $41,200\n2020  $43,900' })
    let left = []
    ask('Your earnings record', [h('p', {}, 'Sign in at ssa.gov/myaccount yourself, open your Social Security Statement, and copy the table of taxed Social Security earnings. A line for each year: the year, then the amount.'), box], 'Save', async () => { const x = await post('/social/earnings', { text: box.value }); left = x.left; await app.refresh(); toast(`${x.count} years written${left.length ? `. Not understood: ${left.length} lines, such as “${left[0].slice(0, 60)}”` : ''}`) })
  }
  const one = y => {
    const box = h('input', { value: y.by === 'you' ? fromCents(y.amount) : '', inputmode: 'decimal', 'aria-label': `Earned in ${y.year}`, placeholder: 'blank: not known' })
    ask(`Earned in ${y.year}`, [h('p', {}, 'Pay before tax. Write 0 for a year without work.'), box], 'Save', async () => { await post('/social/earnings', { years: { [y.year]: box.value.trim() ? toCents(box.value) : null } }); await app.refresh() })
  }
  const begun = h('input', { value: d.begun, inputmode: 'numeric', size: 5, id: 'so-begun', onchange: e => { const n = Number(e.target.value); if (Number.isInteger(n) && n > 1949 && n < 2101) change({ begun: n }, 'First year of work changed'); else { e.target.setCustomValidity('Write a year, such as 2010.'); e.target.reportValidity() } }, oninput: e => e.target.setCustomValidity('') })
  const guesses = d.years.filter(y => y.by === 'guess').length, HOW = { you: 'you wrote it', income: 'the income in your plan', guess: 'a guess' }
  draw()
  return [head, h('p', {}, 'What Social Security might pay you each month when you stop working, by the formula in the law. ', guesses ? h('b', { class: 'ink' }, `${guesses} of your past years are guesses, so this is rough until you add your earnings record.`) : ''),
    live, h('section', { class: 'sliders' },
      slide('so-claim', 'Start at age', d.ages[0].age, 70, 1, claim, v => `${v}`, v => { claim = v }, v => change({ claim: v }, `Social Security from ${v}`)),
      slide('so-share', 'Count on this much of it', 0, 100, 1, share, v => `${v}%`, v => { share = v }, v => change({ share: v }, `Counting on ${v}%`))),
    h('p', { class: 'sub' }, `In 2026 the trustees expected the retirement fund’s reserves to end in ${d.short.year}, and income to cover ${d.short.percent}% of what is promised from then on, unless the law changes. Lower the second slider to plan for that.`),
    h('section', {}, h('div', { class: 'head' }, h('h2', {}, 'What you earned'), h('span', { class: 'grow' }), h('button', { class: guesses ? 'primary' : '', onclick: paste }, 'Paste your earnings record')),
      h('p', {}, h('label', { for: 'so-begun' }, 'First year of work: '), begun, h('span', { class: 'sub' }, d.begun_by ? '' : ' taken as the year you turned 22')),
      h('details', { open: guesses < d.years.length }, h('summary', {}, `${d.years.length} years so far`), table(['Year', '>Earned', '>At today’s pay level', 'From', ''], d.years.map(y => h('tr', { class: y.by === 'guess' && 'idle' }, h('td', {}, y.year), r(money(y.amount)), r(money(y.raised)), h('td', {}, y.by === 'stubs' ? `${y.count} paycheck stubs` : HOW[y.by]), h('td', {}, h('button', { class: 'link', 'aria-label': `Change ${y.year}`, onclick: () => one(y) }, 'Change'))))),
        h('p', { class: 'sub' }, 'A guess is as far above or below the average pay in the country as your nearest known year. Paycheck stubs fill in a year when they run from January to December.'))),
    h('p', { class: 'sub' }, `How it is worked out: each year up to the yearly cap is raised to today’s pay level, the 35 best are averaged, and the ${d.formula} formula pays 90%, 32% and 15% of the slices of that average. Work is taken to go on at today’s pay until ${p.age}. Average wages are taken to rise only as fast as prices; if they rise faster, it pays more. Left out: tax, Medicare premiums, a spouse’s benefit, and pay cut back for working while drawing it early. The estimate on your statement at ssa.gov is the one to trust over this.`)]
}
