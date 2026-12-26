// Where your money is, now and at each month's end, and how far it goes.
import { lines } from './chart.js'
import { amt, api, ask, field, h, plain, post, toast } from './lib.js'

const table = (heads, rows) => h('div', { class: 'scroll' }, h('table', {}, h('thead', {}, h('tr', {}, heads.map(x => h('th', { class: x.startsWith('>') && 'r' }, x.replace('>', ''))))), h('tbody', {}, rows)))
let span = 12
const row = (label, value, cls, note) => h('tr', {}, h('td', {}, label, note && h('div', { class: 'sub' }, note)), h('td', { class: `r ${cls || ''}` }, value))

export async function standingView(app) {
  const d = await api(`/standing?months=${span}`), cur = app.status.currency, m = d.measures, now = d.sums.at(-1)
  const head = h('div', { class: 'head' }, h('h1', {}, 'Where it stands'), h('span', { class: 'grow' }), h('div', { class: 'seg', role: 'group', 'aria-label': 'How far back' }, [[6, '6 months'], [12, 'A year'], [36, '3 years']].map(([n, t]) => h('button', { 'aria-pressed': String(span === n), onclick: () => { span = n; app.redraw() } }, t))))
  if (!d.accounts.length) return [head, h('div', { class: 'empty' }, h('h1', {}, 'No accounts yet'), h('p', {}, 'Add a statement, or an account with its current amount, to see where your money is.'))]
  const buffer = () => { const f = h('input', { required: true, inputmode: 'decimal', value: m.buffer_months }); ask('How much to keep at hand', [h('p', {}, 'In months of necessary spending. It only affects the figure for spare money.'), h('div', { class: 'fields' }, field('Months', 's-b', f))], 'Save', async () => { const n = Number(f.value); if (!(n >= 0 && n <= 60)) throw new Error('Write a number from 0 to 60.'); await post('/standing/buffer', { months: n }); await app.refresh(); toast('Saved') }) }
  const less = v => plain(v ? -v : 0, cur), tone = s => s.sure ? 'ink' : 'pencil', tiers = Object.entries(d.access).filter(([k]) => d.accounts.some(a => a.access === k))
  const shown = d.days.map((day, i) => i).filter(i => span <= 12 || (d.days.length - 1 - i) % 3 === 0).reverse()
  return [head,
    h('div', { class: 'sum' }, h('span', {}, 'All together ', amt(now.total, cur, tone(now))), d.crypto != null && h('span', {}, 'Crypto, apart ', amt(d.crypto, 'USD', 'guess')), now.missing.length > 0 && h('span', { class: 'warn' }, `Without ${now.missing.join(', ')}: no balance`), d.other_currencies.length > 0 && h('span', { class: 'sub' }, `Accounts in ${d.other_currencies.join(', ')} aren’t included`)),
    h('section', {}, lines(d.sums.map(s => ({ label: s.day.slice(0, 7), total: s.missing.length === d.accounts.length ? null : s.total })), [['total', 'All together', 'var(--band)']], cur, 'Everything together at each month’s end'), d.sums.slice(0, -1).some(s => s.missing.length) && h('p', { class: 'sub' }, 'Some months lack an account, so the line can jump where one starts. The table shows which.')),
    h('section', {}, h('h2', {}, 'How far it goes'), m.ready ? [h('p', { class: 'sub' }, `A month, on average over ${m.months.at(-1)} to ${m.months[0]}.${m.unconfirmed_share ? ` ${Math.round(m.unconfirmed_share * 100)}% of those items aren’t confirmed.` : ''}`),
      h('div', { class: 'two' }, h('table', {}, h('tbody', {}, row('Income', amt(m.each.income, cur, 'guess')), row('Necessary and predictable', less(m.each.fixed)), row('Necessary, varies', less(m.each.variable)), m.each.debt ? row('Debt payments', less(m.each.debt)) : null, row('Optional', less(m.each.choice)), m.each.unsorted ? row('Without a category', less(m.each.unsorted), 'warn', 'Not in “necessary” until you sort it') : null, m.seldom ? row('Of these, bills that come less often', plain(m.seldom, cur), 'sub', 'Evened out: a part each month, whichever month they are paid in') : null, row('Left over', amt(m.free, cur, 'guess'), 'ink'), m.each.saved ? row('Of which moved to savings plans', plain(m.each.saved, cur)) : null)),
        h('table', {}, h('tbody', {}, row('Cash within days', plain(m.liquid, cur)), row('Owed on cards', less(m.owed)), row(h('button', { class: 'link', onclick: buffer }, `Kept at hand: ${m.buffer_months} months of necessary spending`), less(m.keep)), row('Set aside for goals', less(m.set_aside)), row(m.spare >= 0 ? 'Could go elsewhere' : 'Short of that by', amt(Math.abs(m.spare), cur, 'guess'), m.spare < 0 ? 'warn' : 'ink'),
          row('Cash would last', [m.lasts_necessary != null ? `${m.lasts_necessary} months` : 'not known', h('div', { class: 'sub' }, m.lasts_usual != null ? `${m.lasts_usual} at your usual spending` : '')], '', 'Necessary spending only, no income'))))] : h('p', {}, 'This needs at least one full month of items.')),
    asidePart(app, d.aside, cur, d.access),
    h('section', {}, h('h2', {}, 'Month by month'), table(['', ...shown.map(i => '>' + (i === d.days.length - 1 ? 'Now' : d.days[i].slice(0, 7)))], [...tiers.flatMap(([k, name]) => [h('tr', { class: 'tier' }, h('td', {}, name), shown.map(i => h('td', { class: 'r' }, d.accounts.some(a => a.access === k && a.values[i]) ? plain(d.sums[i].tiers[k], cur) : '–'))),
      ...d.accounts.filter(a => a.access === k).map(a => h('tr', {}, h('td', { class: 'within' }, a.name), shown.map(i => h('td', { class: 'r' }, a.values[i] ? amt(a.values[i].amount, cur, a.values[i].sure ? 'ink' : 'pencil') : h('span', { class: 'sub', title: 'No balance or items for that time' }, '–')))))]),
      ...d.things.filter(t => t.values.some(Boolean)).map(t => h('tr', {}, h('td', {}, t.name), shown.map(i => h('td', { class: 'r' }, t.values[i] ? amt(t.values[i].amount, cur, 'guess') : h('span', { class: 'sub' }, '–'))))), h('tr', { class: 'tier' }, h('td', {}, 'All together'), shown.map(i => h('td', { class: 'r' }, amt(d.sums[i].total, cur, tone(d.sums[i])))))]),
      h('p', { class: 'sub' }, 'Worked out from each account’s nearest balance and the items in between. To change which group an account is in, edit it in Accounts. Say what a car or house is worth in Car and house.'))]
}

/** Money that moved out of everyday money, by how soon it could be used again. */
function asidePart(app, a, cur, access) {
  if (!a.levels.length && !a.unknown.count) return null
  const at = a.months.map((_, i) => i).reverse().filter((_, k) => span <= 12 || k < 12), cell = v => h('td', { class: 'r' }, v ? plain(v, cur) : '–'), years = [6, 12].includes(span) ? `these ${a.months.length} months` : '3 years'
  return h('section', {}, h('h2', {}, 'Put aside from everyday money'), h('p', { class: 'sub' }, `What moved out of checking and into savings, investments or retirement, by how soon you could use it again. Minus means it came back. Totals are for ${years}.`),
    table(['', '>Total', ...at.map(i => '>' + a.months[i])], [...a.levels.flatMap(l => [h('tr', { class: 'tier' }, h('td', {}, l.name), h('td', { class: 'r' }, plain(l.total, cur)), at.map(i => cell(l.values[i]))),
      ...l.places.map(p => h('tr', {}, h('td', { class: 'within' }, p.name, p.unchecked > 0 && h('div', { class: 'sub' }, `${p.unchecked} not checked yet`)), h('td', { class: 'r' }, plain(p.total, cur)), at.map(i => cell(p.values[i]))))]),
      a.unknown.count > 0 && h('tr', {}, h('td', { class: 'warn' }, 'Moved, but not known where'), h('td', { class: 'r' }, plain(a.unknown.total, cur)), at.map(i => cell(a.unknown.values[i])))].filter(Boolean)),
    a.unknown.count > 0 && h('p', {}, `${a.unknown.count} transfer${a.unknown.count === 1 ? '' : 's'} left everyday money without arriving in an account here. `, h('button', { class: 'link', onclick: () => app.go('review', { tab: 'older', word: 'Between my accounts' }) }, 'Give them a category'), ', such as Short-term savings or Retirement contribution.'),
    h('p', { class: 'sub' }, 'An account’s level is set in Accounts, and a category’s in Categories.'))
}
