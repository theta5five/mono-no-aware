// What is expected: bills, pay, subscriptions and one-off plans, and where that takes each account.
import { lines } from './chart.js'
import { amt, api, ask, categorySelect, field, fromCents, h, pick, plain, post, toCents, today, toast } from './lib.js'

const table = (heads, rows) => h('div', { class: 'scroll' }, h('table', {}, h('thead', {}, h('tr', {}, heads.map(x => h('th', { class: x.startsWith('>') && 'r' }, x.replace('>', ''))))), h('tbody', {}, rows)))
const STATE = { coming: ['', ''], late: ['warn', 'Not seen, and your files cover those days'], 'no data': ['sub', 'Can’t tell yet: no file covers those days'], skipped: ['sub', 'Skipped'] }
let reach = 60

export function expectForm(app, e = {}, every) {
  const out = (e.amount ?? -1) < 0, rough = e.low != null
  const f = { name: h('input', { required: true, value: e.name || '', placeholder: 'As the bank writes it, such as City Water', maxlength: 120 }), way: pick([{ id: 'out', name: 'Money out' }, { id: 'in', name: 'Money in' }], out ? 'out' : 'in'), amount: h('input', { required: true, inputmode: 'decimal', value: e.amount ? fromCents(Math.abs(e.amount)) : '' }),
    low: h('input', { inputmode: 'decimal', placeholder: 'lowest', value: rough ? fromCents(Math.min(Math.abs(e.low), Math.abs(e.high))) : '' }), high: h('input', { inputmode: 'decimal', placeholder: 'highest', value: rough ? fromCents(Math.max(Math.abs(e.low), Math.abs(e.high))) : '' }),
    every: pick(Object.entries(every).filter(([k]) => k !== 'twice').map(([id, name]) => ({ id, name: name[0].toUpperCase() + name.slice(1) })), e.every || 'monthly'), first: h('input', { type: 'date', required: true, value: e.first || today() }), until: h('input', { type: 'date', value: e.until || '' }),
    category: categorySelect(app, e.category && e.category !== 'Uncategorised' ? e.category : '', 'Not set'), account: pick(app.status.accounts, e.account_id, 'Any, or not sure yet'), spread: h('input', { type: 'checkbox', checked: e.spread !== 0 }) }
  ask(e.id ? `Change ${e.name}` : 'Expect something', [h('p', {}, 'This never counts as having happened. When the real one arrives, the two are put side by side. Under Who, a short name such as Geico is recognized on any card if you leave the account open.'), h('div', { class: 'fields' }, field('Who', 'e-n', f.name), field('Direction', 'e-w', f.way), field('Amount', 'e-a', f.amount), [h('label', { for: 'e-l' }, 'If it varies'), h('div', { class: 'pair' }, Object.assign(f.low, { id: 'e-l' }), Object.assign(f.high, { id: 'e-h', ariaLabel: 'Highest amount' }))],
    field('How often', 'e-e', f.every), field('First date', 'e-f', f.first), field('Until', 'e-u', f.until), field('Account', 'e-c', f.account), field('Category', 'e-k', f.category)), h('p', {}, h('label', {}, f.spread, ' If it comes less often than monthly, count an equal part of it every month in averages, plans and forecasts'))], e.id ? 'Save' : 'Expect it', async () => {
    const sign = f.way.value === 'out' ? -1 : 1, a = toCents(f.amount.value), l = f.low.value.trim() ? toCents(f.low.value) : null, x = f.high.value.trim() ? toCents(f.high.value) : null
    if (!a) throw new Error('Write the amount like 45.00.')
    const ends = l != null && x != null ? [sign * Math.abs(l), sign * Math.abs(x)].sort((p, q) => p - q) : [l == null ? null : sign * Math.abs(l), x == null ? null : sign * Math.abs(x)]
    const body = { name: f.name.value.trim(), amount: sign * Math.abs(a), low: ends[0], high: ends[1], every: f.every.value, first: f.first.value, until: f.until.value || null, category: f.category.value || null, account_id: +f.account.value || null, spread: f.spread.checked, origin: e.key ? 'pattern' : 'user' }
    await (e.id ? api(`/expectations/${e.id}`, { method: 'PUT', body }) : post('/expectations', body)); await app.refresh(); toast('Saved')
  })
}

/** Bills that come every few months or once a year: the day each falls, and the part every month carries. */
function rareBills(app, r, every, byId) {
  if (!r) return null
  const cur = app.status.currency, from = { expected: 'you expect it', said: 'from how long you said it pays for', seen: 'guessed from your records' }
  const add = h('button', { onclick: () => expectForm(app, { every: 'yearly' }, every) }, 'Add one'), title = h('div', { class: 'head' }, h('h2', {}, 'Bills that don’t come every month'), h('span', { class: 'grow' }), add)
  if (!r.bills.length) return h('section', {}, title, h('p', { class: 'sub' }, 'Yearly, half-yearly and quarterly bills, such as insurance or a registration. Add one here, or open one you paid and say how long it pays for. Each month then carries a part, instead of one month carrying it all.'))
  const open = b => b.source === 'expected' ? expectForm(app, byId[b.expectation_id], every) : app.go('review', { kind: 'item', id: b.last.id })
  const expect = b => expectForm(app, { key: b.key, name: b.name, amount: b.amount, every: EVEN[b.months], first: b.last.date, category: b.category, account_id: b.account_id }, every)
  return h('section', {}, title, h('div', { class: 'sum' }, h('span', {}, 'Evened out ', amt(r.per_month, cur, 'guess'), ' a month'), h('span', {}, amt(r.per_year, cur, 'guess'), ' a year'), h('span', {}, 'Would be set aside by now ', amt(r.put_by, cur, 'guess'))),
    h('p', { class: 'sub' }, 'Averages, plans and the usual range count the monthly part. The calendar and your cash balance count the whole bill on its day.'),
    table(['Who', 'How often', 'Next', '>Amount', '>A month', '>By now', ''], r.bills.map(b => h('tr', {}, h('td', {}, h('button', { class: 'link', onclick: () => open(b) }, b.name), h('div', { class: 'sub small' }, [b.category, from[b.source]].join(', '))), h('td', {}, b.says), h('td', { class: 'nowrap' }, b.source === 'expected' ? b.next : `about ${b.next}`, b.late && h('div', { class: 'warn small' }, 'Not seen yet')),
      h('td', { class: 'r' }, amt(b.amount, cur, 'guess'), b.last && h('div', { class: 'sub small' }, `last ${b.last.date}`, b.returned > 0 && `, ${plain(b.returned, cur)} came back`)), h('td', { class: 'r' }, b.spread ? amt(b.per_month, cur, 'guess') : h('span', { class: 'sub' }, 'not shared')), h('td', { class: 'r' }, b.spread ? plain(b.put_by, cur) : ''),
      h('td', {}, b.source !== 'expected' && EVEN[b.months] in every && h('button', { onclick: () => expect(b) }, 'Expect it'), b.source === 'seen' && h('button', { class: 'link small', onclick: () => app.act(() => post('/findings/dismiss', { key: b.key }), 'It counts as an ordinary payment') }, 'Doesn’t repeat'))))),
    h('details', { open: true }, h('summary', {}, 'The next 12 months'), table(['Month', 'What falls', '>That month', '>Left in the pot'], r.months.map(m => h('tr', { class: m.bills.length ? '' : 'idle' }, h('td', { class: 'nowrap' }, m.partial ? `rest of ${m.month}` : m.month), h('td', {}, m.bills.map(x => h('div', {}, h('span', { class: 'sub' }, x.due.slice(8), ' '), x.name, ' ', plain(Math.abs(x.amount), cur)))), h('td', { class: 'r' }, m.total ? amt(m.total, cur, 'guess') : '–'), h('td', { class: 'r' }, plain(m.pot, cur))))),
      h('p', { class: 'sub' }, `The pot is what you would have if you kept ${plain(Math.abs(r.per_month), cur)} a month for these from their last payment on. It isn’t in any balance.`)))
}
const EVEN = { 2: '2months', 3: 'quarterly', 6: 'halfyear', 12: 'yearly', 24: '2years', 36: '3years' }

/** From one payment: how often it comes again. */
export async function expectAgain(app, i) {
  const { every } = await api('/expectations')
  expectForm(app, { name: i.merchant, amount: i.amount, every: EVEN[i.covers] in every ? EVEN[i.covers] : 'yearly', first: i.date, category: i.category, account_id: i.account_id }, every)
}

export async function aheadView(app) {
  const [d, a, r] = await Promise.all([api('/expectations'), api(`/ahead?days=${reach}`), api('/rare').catch(() => null)]), cur = app.status.currency
  const by = Object.fromEntries(d.expectations.map(e => [e.id, e])), form = e => e?.rule_id ? app.go('regular', { id: e.rule_id }) : expectForm(app, e, d.every)
  const skip = (x, yes) => app.act(() => post(`/expectations/${x.id}/skip`, { due: x.due, skip: yes }), yes ? `Skipped for ${x.due}` : 'Expected again')
  const live = d.expectations.filter(e => !e.ended), ended = d.expectations.filter(e => e.ended), regular = live.filter(e => e.every !== 'once' && e.kind !== 'transfer' && e.amount < 0)
  const head = h('div', { class: 'head' }, h('h1', {}, 'Coming up'), h('span', { class: 'grow' }), h('button', { class: 'primary', onclick: () => form() }, 'Expect something'))
  const planned = app.status.proposed.map(p => h('p', { class: 'needs' }, h('b', { class: 'ink' }, `A rule is proposed: ${p.name}. `), `${p.says}. `, h('button', { class: 'link', onclick: () => app.go('rules', { tab: 'regular' }) }, 'Look it over')))
  const offers = d.suggestions.length > 0 && h('section', {}, h('h2', {}, `These seem to repeat (${d.suggestions.length})`), h('p', { class: 'sub' }, 'Found in your own records. Nothing is expected until you say so.'), table(['Who', 'How often', '>Amount', '>Seen', 'Next', ''], d.suggestions.map(s => h('tr', {}, h('td', {}, s.name, h('div', { class: 'sub' }, [s.account, s.category !== 'Uncategorised' && s.category].filter(Boolean).join(', '))), h('td', {}, d.every[s.every]),
    h('td', { class: 'r' }, amt(s.amount, s.currency, 'guess'), !s.steady && h('div', { class: 'sub' }, `${plain(Math.abs(s.high), s.currency)} to ${plain(Math.abs(s.low), s.currency)}`)), h('td', { class: 'r' }, s.seen), h('td', { class: 'nowrap' }, s.next), h('td', {}, h('div', { class: 'pair' }, h('button', { onclick: () => form(s) }, 'Expect it'), h('button', { onclick: () => app.act(() => post('/findings/dismiss', { key: s.key }), 'Won’t be suggested again') }, 'No')))))))
  if (!d.expectations.length) return [head, ...planned, offers, rareBills(app, r, d.every, by), h('div', { class: 'empty' }, h('h1', {}, 'Nothing expected yet'), h('p', {}, 'Add bills, pay days and one-off plans to see what each account will hold day by day. Once a charge has repeated three times in your files, it is suggested here.'))]
  const sum = k => regular.reduce((s, e) => s + (e.currency === cur ? e.year : 0), 0) / k
  return [head, ...planned, offers,
    rareBills(app, r, d.every, by),
    d.coming.length > 0 && h('section', {}, h('h2', {}, 'The next weeks'), table(['Due', 'Who', 'Account', '>Amount', '', ''], d.coming.map(x => h('tr', {}, h('td', { class: 'nowrap' }, x.due), h('td', {}, h('button', { class: 'link', onclick: () => form(by[x.id]) }, x.name)), h('td', {}, x.account || h('span', { class: 'sub' }, 'Not set')), h('td', { class: 'r' }, amt(x.amount, by[x.id].currency, 'guess'), x.worked && h('div', { class: 'sub small' }, 'from your hours')), h('td', { class: STATE[x.state][0] }, STATE[x.state][1]),
      h('td', {}, x.state === 'skipped' ? h('button', { class: 'link', onclick: () => skip(x, false) }, 'Expect it after all') : h('button', { class: 'link', onclick: () => skip(x, true) }, 'Not this time')))))),
    a.points.length > 0 && h('section', {}, h('div', { class: 'head' }, h('h2', {}, 'Day by day'), h('div', { class: 'seg', role: 'group', 'aria-label': 'How far ahead' }, [[30, '30 days'], [60, '60 days'], [180, '6 months'], [365, 'A year']].map(([n, t]) => h('button', { 'aria-pressed': String(reach === n), onclick: () => { reach = n; app.redraw() } }, t)))),
      lines(a.points.map(p => ({ label: p.day.slice(5), known: p.known, usual: p.usual })), [['known', 'Only what is expected', 'var(--band)', false, true], ...(a.learning ? [['usual', 'With usual other spending and income', 'var(--guess)', true]] : [])], cur, 'All cash accounts minus cards, day by day'),
      h('p', { class: 'sub' }, [a.learning && `Usual other spending and income comes to about ${plain(a.usual_per_day, cur)} a day, going by your past months.`, a.missing.length && `${a.missing.join(', ')} left out: no balance.`, a.no_account && `${a.no_account} coming payment(s) have no account, so they count only in the total.`].filter(Boolean).join(' ')),
      table(['Account', '>Now', '>Lowest', 'On', '>At the end', ''], a.accounts.map(x => h('tr', {}, h('td', {}, x.name), h('td', { class: 'r' }, amt(x.now, cur, { confirmed: 'ink', estimate: 'guess' }[x.trust] || 'pencil')), h('td', { class: `r ${x.lowest < 0 ? 'warn' : ''}` }, plain(x.lowest, cur)), h('td', { class: 'nowrap' }, x.lowest_on), h('td', { class: 'r' }, amt(x.end, cur, 'guess')),
        h('td', {}, x.steps.length > 0 && h('details', {}, h('summary', { class: 'sub' }, `${x.steps.length} step${x.steps.length > 1 ? 's' : ''}`), h('table', {}, h('tbody', {}, x.steps.map(s => h('tr', {}, h('td', {}, s.due), h('td', {}, s.name), h('td', { class: 'r' }, plain(s.amount, cur)), h('td', { class: `r ${s.balance < 0 ? 'warn' : ''}` }, plain(s.balance, cur)))))))))))),
    h('section', {}, h('h2', {}, 'Everything you expect'), h('div', { class: 'sum' }, h('span', {}, 'Regular costs ', amt(Math.round(sum(12)), cur, 'guess'), ' a month, ', amt(Math.round(sum(1)), cur, 'guess'), ' a year')),
      table(['Who', 'How often', '>Amount', '>A year', 'Last time', 'How close', ''], [...live, ...ended].map(e => h('tr', { class: e.ended ? 'idle' : '' }, h('td', {}, h('button', { class: 'link', onclick: () => form(e) }, e.name), h('div', { class: 'sub' }, [e.account, e.category].filter(Boolean).join(', '))), h('td', {}, e.says, e.ended && h('div', { class: 'sub' }, 'Ended')), h('td', { class: 'r' }, amt(e.amount, e.currency, 'guess')), h('td', { class: 'r' }, e.every === 'once' ? '' : plain(e.year, e.currency)),
        h('td', {}, e.last ? [h('button', { class: 'link', onclick: () => app.go('review', { kind: 'item', id: e.last.id }) }, e.last.date), ' ', plain(Math.abs(e.last.amount), e.currency), e.change !== 0 && h('div', { class: Math.abs(e.last.amount) > Math.abs(e.last.amount - e.change) && e.amount < 0 ? 'warn' : 'sub' }, `${Math.abs(e.last.amount) > Math.abs(e.last.amount - e.change) ? 'Up' : 'Down'} ${plain(Math.abs(e.change), e.currency)} from the time before`)] : h('span', { class: 'sub' }, 'Not seen yet')),
        h('td', { class: 'sub' }, e.well ? `Off by ${plain(e.well.amount_off, e.currency)} and ${e.well.days_off} day${e.well.days_off === 1 ? '' : 's'}, over ${e.well.met}${e.well.late ? `; ${e.well.late} never came` : ''}` : 'Nothing to compare yet'),
        h('td', {}, h('button', { onclick: () => app.act(() => api(`/expectations/${e.id}`, { method: 'DELETE' }), `No longer expecting ${e.name}`) }, 'Remove')))))) ]
}
