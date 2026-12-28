// Saving steps: well-known guides, filled in from what is here.
import { api, ask, field, fromCents, h, pick, plain, post, toCents } from './lib.js'

const state = { guide: 'moneyguy' }
const SIGN = { done: ['✓', 'Done', 'yes'], part: ['◐', 'Under way', 'half'], not: ['○', 'Still to do', 'no'], ask: ['?', 'Can’t tell yet', 'unsure'], skip: ['–', 'Not counted', 'unsure'] }
const PLACES = { standing: 'Where it stands', accounts: 'Accounts', investments: 'Investments', retire: 'Retirement' }
const table = (heads, rows) => h('div', { class: 'scroll' }, h('table', {}, h('thead', {}, h('tr', {}, heads.map(x => h('th', { class: x.startsWith('>') && 'r' }, x.replace('>', ''))))), h('tbody', {}, rows)))

export async function stepsView(app) {
  const d = await api('/steps'), cur = app.status.currency, money = v => plain(v, cur).replace(/[.,]00$/, ''), g = d.guides.find(x => x.key === state.guide) || d.guides[0]
  const shown = (key, v) => { const q = d.asks[key]; return q.kind === 'money' ? money(Number(v)) : q.kind === 'percent' ? `${v}%` : q.options.find(o => o[0] === v)?.[1] ?? v }
  const answer = key => {
    const q = d.asks[key], old = d.answers[key], box = q.kind === 'choice' ? pick(q.options.map(([id, name]) => ({ id, name })), old, 'Not said') : h('input', { inputmode: 'decimal', value: old == null ? '' : q.kind === 'money' ? fromCents(+old) : old, placeholder: q.kind === 'money' ? '1000.00' : '3' })
    ask('What the records can’t tell', [h('p', {}, q.ask, '.'), q.help && h('p', { class: 'sub' }, q.help), h('div', { class: 'fields' }, field(q.kind === 'percent' ? 'Percent' : q.kind === 'money' ? 'Amount' : 'Answer', 'st-a', box)), h('p', { class: 'sub' }, 'Leave it empty to take the answer back.')], 'Save', async () => {
      const text = box.value.replace('%', '').trim(), value = !text ? null : q.kind === 'money' ? toCents(text) : text
      if (text && value == null) throw new Error('Write an amount like 1000.00.')
      await post('/steps/answer', { key, value: value == null ? null : String(value) }); await app.refresh()
    })
  }
  const one = (s, n) => {
    const [sign, says, tone] = SIGN[s.state], share = s.target ? Math.max(0, Math.min(1, (s.have || 0) / s.target)) : null, fill = h('i'); if (share != null) fill.style.width = `${share * 100}%`
    return h('li', { class: `stepcard ${tone} ${g.at === n ? 'here' : ''}` }, h('span', { class: 'sign', 'aria-hidden': 'true' }, sign), h('div', {},
      h('p', {}, h('b', { class: 'ink' }, `${g.ordered ? `${n + 1}. ` : ''}${s.title}`), ' ', h('span', { class: 'sub' }, says), g.at === n && h('span', { class: 'badge review' }, 'You are here')),
      share != null && g.key !== 'fidelity' && h('div', { class: 'planbar', role: 'img', 'aria-label': `${Math.round(share * 100)}% of ${money(s.target)}` }, fill), h('p', {}, s.says),
      h('div', { class: 'rowacts small' }, s.ask.map(k => h('button', { class: 'link', onclick: () => answer(k) }, d.answers[k] == null ? `Say: ${d.asks[k].ask.replace(/^The /, '').replace(/^[WU]/, x => x.toLowerCase())}` : `You said ${shown(k, d.answers[k])}. Change`)), s.go && h('button', { class: 'link', onclick: () => app.go(s.go) }, `See ${PLACES[s.go]}`))))
  }
  const done = x => `${x.steps.filter(s => s.state === 'done').length} of ${x.steps.filter(s => s.state !== 'skip').length} done`
  return [h('div', { class: 'head' }, h('h1', {}, 'Saving steps'), h('div', { class: 'seg', role: 'group', 'aria-label': 'Whose steps' }, d.guides.map(x => h('button', { 'aria-pressed': String(x === g), onclick: () => { state.guide = x.key; app.redraw() } }, x.name)))),
    h('p', {}, h('b', { class: 'ink' }, g.what), `, ${done(g)}. Filled in from your accounts, statements and transactions, and again whenever they change. `, h('a', { href: g.url, target: '_blank', rel: 'noopener noreferrer' }, 'Read the guide itself')),
    d.missing.length > 0 && h('p', { class: 'sub' }, `No balance is known for ${d.missing.join(', ')}, so nothing there is counted.`),
    h('ol', { class: 'stepcards' }, g.steps.map(one)),
    h('section', {}, h('h2', {}, 'How much for emergencies'), d.need ? h('p', {}, `Necessary spending is ${money(d.need)} a month, from ${d.months.at(-1)} to ${d.months[0]}. Within reach after the cards are paid: `, h('b', { class: 'ink' }, money(d.cash)), `, or ${(d.cash / d.need).toFixed(1)} months.`) : h('p', {}, 'Living costs aren’t known yet. They need at least a full month of transactions.'),
      table(['Who says so', 'How much', '>That is', '>Months of yours', ''], d.sizes.map(s => h('tr', {}, h('td', {}, s.who), h('td', {}, s.says), h('td', { class: 'r' }, money(s.amount)), h('td', { class: 'r' }, s.months ?? ''), h('td', { class: s.there ? 'goodtext' : 'warn' }, s.there ? '✓ there' : `${money(s.amount - d.cash)} to go`)))),
      d.seldom > 0 && h('p', { class: 'sub' }, `Apart from that, bills that come less than monthly take ${money(d.seldom)} a month to be ready for, ${money(d.seldom * 12)} a year.`)),
    h('p', { class: 'sub' }, 'The steps are these guides’ general rules, compared with your figures. They are not advice, and they don’t agree with each other everywhere. Limits and rules were looked up on 2026-12-27.')]
}
