// Review, Transfers: money that left or arrived and whose other side isn't here, by what is missing.
import { amt, api, h, post, sub, table } from './lib.js'

const PARTS = [
  ['near', 'Likely belong together', 'The same amount in two accounts that no rule paired. Say whether they are one transfer.'],
  ['unmatched', 'Nothing fits, though the records are here', 'The other account is here for these days, without this amount. A row may be missing there, the amount may differ by a fee, or it isn’t a transfer. Open one to change its category.'],
  ['paper', 'A statement is missing', 'The other account is known, but nothing covers these days. They settle themselves once its statement is added.'],
  ['number', 'An account that isn’t here', 'The bank prints its number. Add a statement of it and give the account those last four digits, then the two sides can be found.'],
  ['unknown', 'The other side isn’t known', 'Money to or from someone else isn’t a transfer: open it and choose what it was. For an account that won’t be added, hide it.'],
]
const open = new Set()
const month = m => new Date(`${m}-15`).toLocaleString('en', { month: 'short', year: 'numeric' })
const months = list => list.length > 8 ? `${list.slice(0, 7).map(month).join(', ')} and ${list.length - 7} more` : list.map(month).join(', ')

/** Fills itself in, so the rest of the page doesn't wait for it. */
export function lonePart(app) {
  const box = h('section', { class: 'lone' })
  const draw = async () => {
    const d = await api('/transfers/alone'), left = d.groups.reduce((s, g) => s + g.count, 0)
    if (!d.total) return box.replaceChildren()
    const hide = (g, days) => post('/reminders/later', { key: g.key, days }).then(draw).catch(app.fail)
    const item = i => h('button', { class: 'link', onclick: () => app.go('review', { kind: 'item', id: i.id }) }, i.merchant)
    const line = (g, quiet) => {
      const shown = g.state === 'near' || open.has(g.key), flip = () => { open.has(g.key) ? open.delete(g.key) : open.add(g.key); draw().catch(app.fail) }
      return [h('tr', { class: 'grouped' }, h('td', {}, h('b', { class: 'ink' }, g.name), g.count > 1 && ` × ${g.count}`, sub(g.first === g.last ? g.first : `${g.first} to ${g.last}`), h('div', { class: 'small' }, g.why), g.months.length > 0 && h('div', { class: 'small' }, h('b', {}, 'Months: '), months(g.months)),
          h('div', { class: 'pair' }, g.state !== 'near' && h('button', { class: 'link small', 'aria-expanded': String(shown), onclick: flip }, shown ? 'Hide each' : 'Show each'),
            quiet ? h('button', { class: 'link small', onclick: () => api(`/reminders/${encodeURIComponent(g.key)}`, { method: 'DELETE' }).then(draw).catch(app.fail) }, 'List it again') : h('button', { class: 'link small', title: 'Until another one like it comes', onclick: () => hide(g, null) }, 'Don’t list this'))),
        h('td', { class: 'r' }, g.out > 0 && h('div', {}, amt(-g.out, g.currency, 'ink'), sub('left')), g.in > 0 && g.state !== 'near' && h('div', {}, amt(g.in, g.currency, 'ink'), sub('arrived')))),
      shown && h('tr', { class: 'inside' }, h('td', { colspan: 2 }, table(['Date', 'As written', '>Amount'], g.items.map(i => h('tr', {}, h('td', { class: 'nowrap' }, i.date), h('td', {}, item(i), sub(`${i.account}, ${i.category}`)), h('td', { class: 'r' }, amt(i.amount, i.currency, 'ink'))))),
        g.state === 'near' && !quiet && h('button', { onclick: () => app.act(() => post('/transfers/join', { a: g.items[0].id, b: g.items[1].id }), 'Joined into one transfer') }, 'Yes, one transfer')))].filter(Boolean)
    }
    const parts = PARTS.map(([state, title, says]) => [state, title, says, d.groups.filter(g => g.state === state)]).filter(p => p[3].length)
    box.replaceChildren(...[h('h2', {}, left ? `Without another side (${left.toLocaleString()})` : 'Every transfer has both sides'),
      h('p', { class: 'sub' }, `Of ${d.total.toLocaleString()} transactions that are one side of a transfer, ${d.both.toLocaleString()} have the other side here too. `, d.divided > 0 && `${d.divided} payment${d.divided === 1 ? ' was' : 's were'} divided over several loans. `, d.invested > 0 && `${d.invested} arrived as a deposit in an investment account. `, d.opened > 0 && `${d.opened} opened a loan, or paid off the one it replaced. `, 'Money lent, cash and crypto have one side only, so they aren’t counted here.'),
      ...parts.map(([state, title, says, mine]) => h('details', { open: state === 'near' || open.has(state), ontoggle: e => { e.target.open ? open.add(state) : open.delete(state) } }, h('summary', {}, `${title} (${mine.reduce((s, g) => s + g.count, 0)})`), h('p', { class: 'sub' }, says), table(['Between', '>Amount'], mine.flatMap(g => line(g))))),
      d.quiet.length > 0 && h('details', {}, h('summary', { class: 'sub' }, `Not listed any more (${d.quiet.length})`), table(['Between', '>Amount'], d.quiet.flatMap(g => line(g, true))))].filter(Boolean))
  }
  draw().catch(app.fail)
  return box
}
