// Regular payments and paychecks: the list with what is proposed, and the editor with every payday it finds.
import { amt, api, categorySelect, field, fromCents, h, pick, plain, post, toast, toCents, today, trustOf } from './lib.js'

const EVERY = [['weekly', 'Every week'], ['2weeks', 'Every 2 weeks'], ['twice', 'Twice a month'], ['monthly', 'Every month'], ['quarterly', 'Every 3 months'], ['halfyear', 'Every 6 months'], ['yearly', 'Every year']].map(([id, name]) => ({ id, name }))
const DAYS = Array.from({ length: 31 }, (_, n) => ({ id: String(n + 1), name: n === 30 ? 'Last day' : `Day ${n + 1}` }))
const HOW = { usual: ['goodtext', 'As usual'], stub: ['goodtext', 'Proven by a stub'], yes: ['goodtext', 'You said so'], unusual: ['warn', 'Not the usual amount'], waiting: ['sub', 'Not here yet'], missing: ['warn', 'Nothing found'] }
const SAID = { yes: 'Regular', bonus: 'Bonus', correction: 'Correction' }
const table = (heads, rows) => h('div', { class: 'scroll' }, h('table', {}, h('thead', {}, h('tr', {}, heads.map(x => h('th', { class: x.startsWith('>') && 'r' }, x.replace('>', ''))))), h('tbody', {}, rows)))
const tag = (state, text) => h('span', { class: `badge ${state}` }, text)

export async function regularTab(app, tabs) {
  const d = await api('/regular'), edit = arg => app.go('regular', arg)
  const enable = (r, patch, said) => app.act(() => api(`/regular/${r.rule_id}`, { method: 'PUT', body: { ...bodyOf(r), ...patch } }), said)
  return [h('div', { class: 'head' }, h('h1', {}, 'Rules'), tabs, h('span', { class: 'grow' }), h('button', { class: 'primary', onclick: () => edit({ fresh: true }) }, 'New regular rule')),
    h('p', { class: 'sub' }, 'For one payment or paycheck that keeps coming back. A rule finds one transaction for each day it is due, and never counts a second one along by itself. What is due next also shows under Coming up.'),
    d.proposals.map(p => h('article', { class: 'needs proposal' }, h('div', { class: 'head' }, h('h2', {}, `Proposed: ${p.name}`), tag('review', 'Not in use yet')), h('p', {}, p.says, '. Category: ', h('b', { class: 'ink' }, p.category), '.'),
      h('p', { class: 'sub' }, `Found in your own records${p.account ? `, in ${p.account}` : ''}: ${p.count.came} of ${p.count.due} paydays since ${p.first} have a deposit. ${p.count.ask} deposits would need a word from you.`),
      h('div', { class: 'row' }, h('button', { class: 'primary', onclick: () => edit({ draft: p }) }, 'Look it over'), h('button', { onclick: () => app.act(() => post('/findings/dismiss', { key: p.key }), 'Won’t be proposed again') }, 'No, thanks')))),
    d.rules.map(r => h('article', { class: `rule two-col ${r.enabled ? '' : 'idle'}` }, h('div', {}, h('h2', {}, h('button', { class: 'link', onclick: () => edit({ id: r.rule_id }) }, r.name), r.employer && h('span', { class: 'sub' }, ` from ${r.employer}`)), h('p', {}, r.says, '. Category: ', h('b', { class: 'ink' }, r.category), '.'),
      h('div', { class: 'head counts' }, tag('pass', `${r.count.came} of ${r.count.due} came`), r.count.proven > 0 && tag('pass', `${r.count.proven} proven by stubs`), r.count.ask > 0 && h('button', { class: 'plainbtn', onclick: () => edit({ id: r.rule_id }) }, tag('review', `${r.count.ask} to look at`)), r.count.missing > 0 && tag('fail', `${r.count.missing} not found`), r.enabled && r.next && h('span', { class: 'sub' }, `Next: ${r.next}`))),
      h('div', { class: 'ruleacts' }, h('label', {}, h('input', { type: 'checkbox', checked: !!r.enabled, onchange: e => enable(r, { enabled: e.target.checked }, e.target.checked ? 'Rule on' : 'Rule off') }), ' On'),
        h('label', { title: 'On: a usual one counts as checked. Unusual ones are always asked about' }, h('input', { type: 'checkbox', checked: !!r.decides, onchange: e => enable(r, { decides: e.target.checked }, e.target.checked ? 'It settles the usual ones' : 'You are asked again') }), ' Settle usual ones'),
        h('button', { onclick: () => edit({ id: r.rule_id }) }, 'Open'), h('button', { onclick: () => app.act(() => api(`/regular/${r.rule_id}`, { method: 'DELETE' }), `Deleted ${r.name}`) }, 'Delete')))),
    !d.rules.length && !d.proposals.length && h('div', { class: 'empty' }, h('h1', {}, 'No regular rules yet'), h('p', {}, 'Pay that comes twice a month is proposed here once your files show about eight months of it. You can add any other one yourself.')),
    d.employers.map(p => h('section', {}, h('h2', {}, p.name), h('p', { class: 'sub' }, `Through ${p.rules.join(', ')}`), table(['Year', '>Paychecks', '>Proven by stubs', '>Bonuses', '>Corrections', '>Paid in all'], p.years.map(y => h('tr', {}, h('td', {}, y.year), h('td', { class: 'r' }, y.pay), h('td', { class: 'r' }, y.proven || '–'),
      h('td', { class: 'r' }, y.bonus ? plain(y.bonus, app.status.currency) : '–'), h('td', { class: 'r' }, y.correction ? plain(y.correction, app.status.currency) : '–'), h('td', { class: 'r' }, plain(y.total, app.status.currency)))))))]
}

const bodyOf = r => ({ ...Object.fromEntries(['name', 'words', 'amount', 'low', 'high', 'every', 'days', 'shift', 'early', 'late', 'first', 'until', 'category', 'account_id', 'employer'].map(k => [k, r[k] ?? null])), decides: !!r.decides, learns: !!r.learns, enabled: r.enabled !== 0 })

let draft = null                // kept while the editor is open, so an answer doesn't lose edits
export async function regularView(app, arg) {
  if (arg?.id || arg?.draft || arg?.fresh) {
    draft = arg.id ? (await api(`/regular/${arg.id}`)).rule : arg.draft ? { ...arg.draft } : { name: '', words: '', low: null, high: null, every: 'monthly', shift: null, early: 4, late: 10, first: today(), category: '', decides: 0, enabled: 1 }
    delete arg.id; delete arg.draft; delete arg.fresh
    draft.base = { ...draft }
  } else if (draft?.rule_id) {
    // Something was changed or undone while the editor is open: take that over, and keep what isn't saved yet.
    const now = (await api(`/regular/${draft.rule_id}`)).rule
    for (const k in now) if (JSON.stringify(now[k]) !== JSON.stringify(draft.base?.[k])) draft[k] = now[k]
    draft.base = now
  }
  if (!draft) return [h('p', {}, 'That rule is gone.')]
  const id = draft.rule_id, people = (await api('/regular')).employers.map(p => p.name), abs = v => v == null ? '' : fromCents(Math.abs(v)), money = v => h('input', { class: 'short', inputmode: 'decimal', required: true, value: abs(v) })
  const lowest = draft.low == null ? null : Math.min(Math.abs(draft.low), Math.abs(draft.high)), highest = draft.high == null ? null : Math.max(Math.abs(draft.low), Math.abs(draft.high)), [a, b] = (draft.days || '15,31').split(',')
  const f = { name: h('input', { required: true, maxlength: 120, value: draft.name, placeholder: 'Paycheck' }), way: pick([{ id: 'in', name: 'Money in' }, { id: 'out', name: 'Money out' }], (draft.low ?? 1) < 0 ? 'out' : 'in'), words: h('input', { required: true, maxlength: 300, value: draft.words, placeholder: 'mobile deposit' }),
    low: money(lowest), high: money(highest), every: pick(EVERY, draft.every), a: pick(DAYS, a), b: pick(DAYS, b), shift: pick([{ id: 'before', name: 'The workday before' }, { id: 'after', name: 'The workday after' }], draft.shift || '', 'The same day'),
    early: h('input', { type: 'number', class: 'short', min: 0, max: 15, value: draft.early }), late: h('input', { type: 'number', class: 'short', min: 0, max: 31, value: draft.late }), first: h('input', { type: 'date', required: true, value: draft.first }), until: h('input', { type: 'date', value: draft.until || '' }),
    account: pick(app.status.accounts, draft.account_id, 'Any account'), category: categorySelect(app, draft.category || '', 'Choose'), employer: h('input', { list: 'employers', maxlength: 120, value: draft.employer || '', placeholder: 'As it is printed on your paycheck stub' }), decides: h('input', { type: 'checkbox', checked: !!draft.decides }), learns: h('input', { type: 'checkbox', checked: !!draft.learns }) }
  const problem = h('p', { class: 'warn', role: 'alert' }), side = h('div', { class: 'preview' }), pair = h('div', { class: 'pair' }, f.a, 'and', f.b)
  const read = () => {
    const sign = f.way.value === 'out' ? -1 : 1, l = toCents(f.low.value), x = toCents(f.high.value)
    if (!f.words.value.trim() || !l || !x) return null
    const ends = [sign * Math.abs(l), sign * Math.abs(x)].sort((p, q) => p - q)
    return { name: f.name.value.trim() || 'Regular', words: f.words.value, low: ends[0], high: ends[1], amount: draft.amount >= ends[0] && draft.amount <= ends[1] ? draft.amount : null, every: f.every.value, days: f.every.value === 'twice' ? `${f.a.value},${f.b.value}` : null, shift: f.shift.value || null, early: +f.early.value, late: +f.late.value,
      first: f.first.value, until: f.until.value || null, category: f.category.value || 'Income', account_id: +f.account.value || null, employer: f.employer.value.trim() || null, decides: f.decides.checked, learns: f.learns.checked, enabled: draft.enabled !== 0 }
  }
  const say = (ids, said, words, due = null) => app.act(() => post(`/regular/${id}/answer`, { ids, said, due }), words)
  let paydays = []
  const link = i => h('button', { class: 'link', onclick: () => app.go('review', { kind: 'item', id: i.id }) }, i.date)
  const forDay = i => { const near = nearDays(paydays, i.date); return near.length > 0 && dayPick(near, `Payday for the one on ${i.date}`, due => say([i.id], 'yes', `It’s for ${due}`, due)) }
  const acts = (i, due, far) => id ? h('div', { class: 'pair' }, !far && h('button', { onclick: () => say([i.id], 'yes', 'It’s the regular one') }, 'Regular'), draft.low > 0 && !due && forDay(i), draft.low > 0 && h('button', { onclick: () => say([i.id], 'bonus', 'A bonus') }, 'Bonus'), draft.low > 0 && h('button', { onclick: () => say([i.id], 'correction', 'A correction') }, 'Correction'), h('button', { onclick: () => say([i.id], 'no', 'Not part of this') }, 'Neither')) : null
  const stub = s => s && h('button', { class: `link small ${s.agrees ? 'goodtext' : 'warn'}`, onclick: () => app.go('document', s.source_id) }, s.agrees ? `✓ ${s.name}` : `${s.name} says ${plain(s.net, draft.currency)}`)
  let every = false, turn = 0, timer
  const show = async () => {
    const body = read(), mine = ++turn
    pair.hidden = f.every.value !== 'twice'; problem.textContent = ''
    if (!body) return side.replaceChildren(h('p', { class: 'sub' }, 'Fill in the words and the usual amounts to see what it finds.'))
    let d
    if (body) Object.assign(draft, body, { category: f.category.value })
    try { d = await api(`/regular/preview${id ? `?rule_id=${id}` : ''}`, { method: 'POST', body }) } catch (e) { problem.textContent = e.message; return }
    if (mine !== turn) return
    paydays = d.dues.map(x => ({ due: x.due, taken: x.item?.date }))
    const odd = d.dues.filter(x => x.how === 'unusual'), look = d.dues.filter(x => ['unusual', 'missing'].includes(x.how)), list = every ? d.dues : look.length ? look : d.dues.slice(0, 12), cur = draft.currency || app.status.currency
    side.replaceChildren(...[h('h2', {}, `${d.count.came} of ${d.count.due} came`), h('p', {}, d.says, '.'),
      !id && d.count.ask > 0 && h('p', { class: 'sub' }, `Save the rule first, then you can say what the ${d.count.ask} unusual ones are.`),
      h('div', { class: 'head' }, h('div', { class: 'seg', role: 'group', 'aria-label': 'Which days' }, [[false, look.length ? `To look at ${look.length}` : 'Latest'], [true, `All ${d.dues.length}`]].map(([v, t]) => h('button', { type: 'button', 'aria-pressed': String(every === v), onclick: () => { every = v; show() } }, t))),
        id && odd.length > 1 && h('button', { type: 'button', title: 'They stay part of this rule, whatever the amount', onclick: () => say(odd.map(x => x.item.id), 'yes', `${odd.length} are regular`) }, `All ${odd.length} unusual ones are regular`)),
      table(['Due', 'Came', '>Amount', ''], list.map(x => h('tr', {}, h('td', { class: 'nowrap' }, x.due), h('td', { class: 'nowrap' }, x.item ? link(x.item) : '–', x.days > 0 && h('div', { class: 'sub small' }, `${x.days} day${x.days > 1 ? 's' : ''} later`), x.days < 0 && h('div', { class: 'sub small' }, `${-x.days} day${x.days < -1 ? 's' : ''} early`)),
        h('td', { class: 'r' }, x.item ? amt(x.item.amount, cur, trustOf(x.item)) : '', x.want && x.how === 'unusual' && h('div', { class: 'sub small' }, `usual then: ${plain(x.want, cur)}${x.workdays ? ` for ${x.workdays} workdays` : ''}`)), h('td', {}, h('span', { class: HOW[x.how][0] }, HOW[x.how][1]), h('div', {}, stub(x.stub)), x.how === 'unusual' ? acts(x.item, x.due) : x.how === 'yes' && id && h('button', { class: 'link small', onclick: () => say([x.item.id], null, 'Asked again') }, 'Ask again'))))),
      payOverTime(d.pay, cur),
      d.extras.length > 0 && h('section', {}, h('h3', {}, `More than were due (${d.extras.length})`), h('p', { class: 'sub' }, 'Similar ones beyond the days it was due. They aren’t part of it until you say so.'), table(['Came', '>Amount', ''], d.extras.map(i => h('tr', {}, h('td', { class: 'nowrap' }, link(i)), h('td', { class: 'r' }, amt(i.amount, cur, trustOf(i))), h('td', {}, acts(i)))))),
      d.more.length > 0 && h('section', {}, h('h3', {}, 'What you said about others'), table(['Came', '>Amount', '', ''], d.more.map(i => h('tr', {}, h('td', { class: 'nowrap' }, link(i)), h('td', { class: 'r' }, amt(i.amount, cur, trustOf(i))), h('td', {}, SAID[i.said], i.due && h('div', { class: 'sub small' }, `for ${i.due}`)), h('td', {}, h('button', { class: 'link small', onclick: () => say([i.id], null, 'Asked again') }, 'Ask again')))))),
      d.others?.length > 0 && h('details', { open: d.others.length < 12 }, h('summary', {}, `Other deposits with these words (${d.others.length})`), h('p', { class: 'sub' }, id ? 'Too far from the usual amount to be a paycheck. Say which were bonuses or corrections; the rest can stay as they are.' : 'Too far from the usual amount to be a paycheck. Save the rule first, then you can say which were bonuses or corrections.'),
        table(['Came', '>Amount', ''], d.others.map(i => h('tr', {}, h('td', { class: 'nowrap' }, link(i)), h('td', { class: 'r' }, amt(i.amount, cur, trustOf(i))), h('td', {}, acts(i, null, true)))))),
      d.stubs.length > 0 && h('section', {}, h('h3', {}, 'Stubs without a deposit'), table(['Pay date', '>Net pay', ''], d.stubs.map(s => h('tr', {}, h('td', {}, s.date), h('td', { class: 'r' }, plain(s.net, cur)), h('td', {}, h('button', { class: 'link', onclick: () => app.go('document', s.source_id) }, s.name))))))].filter(Boolean))
  }
  const payOverTime = (p, cur) => p && (p.steps.length > 1 || p.earlier) && h('section', {}, h('h3', {}, 'Pay over time'),
    p.earlier && h('div', { class: 'needs' }, h('p', {}, `${p.earlier.count} earlier deposits, from ${p.earlier.first} to ${p.earlier.last}, look like the same pay at the rates of that time.`), id ? h('button', { type: 'button', class: 'primary', onclick: () => app.act(() => post(`/regular/${id}/earlier`), 'Earlier paychecks are part of it', null, { id }) }, 'Include them') : h('p', { class: 'sub' }, 'Save the rule first, then you can include them.')),
    table(['When', '>Usual', '>Change'], [...(p.earlier ? p.earlier.steps : p.steps)].reverse().flatMap(s => { const n = Object.entries(s.levels); return [h('tr', { class: n.length > 1 && 'joined' }, h('td', {}, `${s.first} to ${s.last}`, h('div', { class: 'sub small' }, `${s.count} paychecks`)), h('td', { class: 'r' }, plain(s.usual, cur)), h('td', { class: 'r' }, s.change == null ? '' : `${s.change > 0 ? '+' : ''}${(s.change * 100).toFixed(1)}%`)),
      n.length > 1 && h('tr', {}, h('td', { colspan: 3, class: 'sub small' }, 'By workdays: ', n.map(([d, v]) => `${d} days ${plain(v, cur)}`).join(', ')))].filter(Boolean) })),
    h('p', { class: 'sub' }, 'Take-home pay, found in the deposits. A step can be a raise, other hours, or a change in taxes or deductions. A paycheck stub tells which.'))
  const changed = () => { clearTimeout(timer); timer = setTimeout(show, 250) }
  const save = async e => {
    e.preventDefault()
    const body = read()
    if (!body) { problem.textContent = 'Write the words and the usual amounts, like 1800.'; return }
    if (!f.category.value) { problem.textContent = 'Choose a category.'; return }
    try {
      const r = await api(id ? `/regular/${id}` : '/regular', { method: id ? 'PUT' : 'POST', body: { ...body, origin: draft.key ? 'pattern' : 'user' } })
      app.status = await api('/status'); toast('Saved'); app.go('regular', { id: id || r.id })
    } catch (x) { problem.textContent = x.message }
  }
  const form = h('form', { onsubmit: save, oninput: changed, onchange: changed }, h('div', { class: 'fields' }, field('Name', 'g-n', f.name), field('Employer or payee', 'g-e', f.employer), field('Direction', 'g-w', f.way), field('The bank writes', 'g-t', f.words), field('Usually from', 'g-l', f.low), field('Usually to', 'g-h', f.high), field('How often', 'g-o', f.every),
    h('span', {}, ''), pair, field('On a weekend', 'g-s', f.shift), field('Days early', 'g-b', f.early), field('Days late', 'g-a', f.late), field('Since', 'g-f', f.first), field('Until', 'g-u', f.until), field('Account', 'g-c', f.account), field('Category', 'g-k', f.category)), h('datalist', { id: 'employers' }, people.map(n => h('option', { value: n }))),
    h('p', {}, h('label', {}, f.decides, ' Settle the usual ones without asking')), h('p', {}, h('label', {}, f.learns, ' Judge each paycheck by its workdays and the pay of its time')), h('p', { class: 'sub' }, 'Another amount than usual is still found if it’s near a payday, but you are asked about it, unless a paycheck stub with exactly that net pay proves it. Separate several words with commas; one is enough.'), problem,
    h('div', { class: 'row' }, h('button', { class: 'primary' }, id ? 'Save' : 'Start using it'), h('button', { type: 'button', onclick: () => app.go('rules', { tab: 'regular' }) }, 'Back to the list')))
  show()
  return [h('div', { class: 'head' }, h('h1', {}, id ? draft.name : draft.key ? `Proposed: ${draft.name}` : 'New regular rule')), h('div', { class: 'ruleedit' }, form, side)]
}

/** Paydays an item on that day could be for, nearest first. A late one can be far behind. */
const off = (a, b) => (Date.parse(a) - Date.parse(b)) / 864e5
const nearDays = (list, day) => list.filter(p => off(day, p.due) >= -40 && off(day, p.due) <= 370).sort((a, b) => Math.abs(off(day, a.due)) - Math.abs(off(day, b.due)))
const dayPick = (list, label, choose, now) => { const s = pick(list.slice(0, 30).map(p => ({ id: p.due, name: `${p.due}${p.taken ? ` (has ${p.taken})` : p.due === now ? '' : ' (none yet)'}` })), now || '', 'For payday…'); s.classList.add('payday'); s.setAttribute('aria-label', label); s.onchange = () => s.value && s.value !== now && choose(s.value); return s }

/** On an item's own page: which payday it was, and a way to say so. */
export const regularPart = (app, r, i) => {
  if (!r) return null
  const say = (said, words, due = null) => app.act(() => post(`/regular/${r.rule_id}/answer`, { ids: [i.id], said, due }), words, null, { kind: 'item', id: i.id }), days = nearDays(r.paydays || [], i.date)
  const on = (said, text, words) => h('button', { 'aria-pressed': String(r.how === said), onclick: () => say(said, words) }, text), fixes = r.how === 'correction'
  const choose = r.income && h('div', { class: 'head paydays' }, days.length > 0 && dayPick(days, 'Which payday this was for', due => say(fixes ? 'correction' : 'yes', `It’s for ${due}`, due), r.due), on('bonus', 'Bonus', 'A bonus'), on('correction', 'Correction', 'A correction'), on('no', 'Not from this', 'Not part of this'), ['yes', 'bonus', 'correction', 'no'].includes(r.how) && h('button', { class: 'link', onclick: () => say(null, 'Worked out again') }, 'Take my answer back'))
  const moved = r.month && h('p', { class: 'sub' }, `It arrived on ${i.date} and counts for ${r.month}, the month it was earned in. Balances keep the day it arrived.`)
  if (['none', 'no'].includes(r.how)) return h('div', {}, h('p', {}, h('b', { class: 'ink' }, 'Regular: '), r.how === 'no' ? 'you said this isn’t from ' : 'not recognized as pay from ', h('button', { class: 'link', onclick: () => app.go('regular', { id: r.rule_id }) }, r.employer || r.rule), '. You can say what it was:'), choose)
  const what = { usual: 'the usual amount', stub: 'proven by a paycheck stub', yes: 'you said so', unusual: 'not the usual amount', bonus: 'a bonus', correction: 'a correction', extra: 'one more than was due' }[r.how]
  return h('div', {}, h('p', {}, h('b', { class: 'ink' }, 'Regular: '), h('button', { class: 'link', onclick: () => app.go('regular', { id: r.rule_id }) }, r.rule), r.employer && ` from ${r.employer}`, r.due && `, due ${r.due}`, `, ${what}. `, r.stub && h('button', { class: `link ${r.stub.agrees ? 'goodtext' : 'warn'}`, onclick: () => app.go('document', r.stub.source_id) }, r.stub.agrees ? `✓ ${r.stub.name}` : `${r.stub.name} says ${plain(r.stub.net, app.status.currency)}`)), moved, choose)
}
