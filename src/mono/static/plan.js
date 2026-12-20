// What you mean to spend, and what you are saving for. Compared with the records, never mixed into them.
import { amt, api, ask, categorySelect, field, fromCents, h, NEEDS, pick, plain, post, toCents, toast } from './lib.js'

const table = (heads, rows) => h('div', { class: 'scroll' }, h('table', {}, h('thead', {}, h('tr', {}, heads.map(x => h('th', { class: x.startsWith('>') && 'r' }, x.replace('>', ''))))), h('tbody', {}, rows)))
let month = null
const step = (m, n) => { const d = new Date(Date.UTC(+m.slice(0, 4), +m.slice(5) - 1 + n, 1)); return d.toISOString().slice(0, 7) }
const bar = (x, cur) => {
  const all = Math.max(x.planned + x.carried, x.spent + x.to_come, 1), part = (v, c) => { const i = h('i', { class: c }); i.style.width = `${Math.max(0, v) / all * 100}%`; return i }
  return h('div', { class: 'planbar', role: 'img', 'aria-label': `${plain(x.spent, cur)} spent and ${plain(x.to_come, cur)} still expected, of ${plain(x.planned + x.carried, cur)}`, title: `${plain(x.sure, cur)} of what is spent is taken as true` }, part(x.spent, x.left < 0 ? 'over' : 'spent'), part(x.to_come, 'tocome'))
}

export async function planView(app) {
  const d = await api('/plan' + (month ? `?month=${month}` : '')), cur = app.status.currency, go = m => { month = m; app.redraw() }
  const setPlan = (category, x = {}) => {
    const f = { amount: h('input', { required: true, inputmode: 'decimal', value: x.planned != null ? fromCents(x.planned) : x.usual ? fromCents(x.usual) : '' }), rolls: h('input', { type: 'checkbox', checked: !!x.rolls }), cat: !category && categorySelect(app, '', 'Choose a category') }
    ask(category ? `Plan for ${category}` : 'Plan a category', [h('p', {}, `From ${d.month} on. Earlier months keep the plan they had.`, x.usual != null ? ` You usually spend ${plain(x.usual, cur)} a month.` : ''), h('div', { class: 'fields' }, f.cat && field('Category', 'p-c', f.cat), field('A month', 'p-a', f.amount)), h('p', {}, h('label', {}, f.rolls, ' Move what is left, or overspent, to the next month'))], 'Save plan', async () => {
      const a = toCents(f.amount.value); if (a == null || a < 0) throw new Error('Write the amount like 400.00.')
      if (f.cat && !f.cat.value) throw new Error('Choose a category.')
      await post('/plan', { category: category || f.cat.value, month: d.month, amount: a, rolls: f.rolls.checked }); await app.refresh(); toast('Saved')
    })
  }
  const stop = x => app.act(() => post('/plan', { category: x.category, month: d.month, amount: null }), `No plan for ${x.category} from ${d.month}`)
  const fill = () => app.act(async () => { for (const u of d.unplanned.filter(u => u.usual >= 100 && u.category !== 'Uncategorised')) await post('/plan', { category: u.category, month: d.month, amount: Math.ceil(u.usual / 500) * 500, rolls: u.seen * 2 <= d.learned_from }) }, 'Planned at what you usually spend. What comes only now and then is carried over.')
  const goal = (g = {}) => {
    const f = { name: h('input', { required: true, value: g.name || '', placeholder: 'New tires', maxlength: 120 }), target: h('input', { required: true, inputmode: 'decimal', value: g.target ? fromCents(g.target) : '' }), aside: h('input', { inputmode: 'decimal', value: g.set_aside ? fromCents(g.set_aside) : '', placeholder: '0.00' }), by: h('input', { type: 'date', value: g.by || '' }), account: pick(app.status.accounts, g.account_id, 'Nowhere in particular'), done: h('input', { type: 'checkbox', checked: !!g.done }) }
    ask(g.id ? `Change ${g.name}` : 'Save for something', [h('p', {}, 'Setting money aside is a label on money you already have. Nothing moves between accounts.'), h('div', { class: 'fields' }, field('What for', 'g-n', f.name), field('How much', 'g-t', f.target), field('Set aside so far', 'g-s', f.aside), field('Kept in', 'g-a', f.account), field('By', 'g-b', f.by)), g.id && h('p', {}, h('label', {}, f.done, ' Done, or no longer saving for it'))], 'Save goal', async () => {
      const t = toCents(f.target.value), s = f.aside.value.trim() ? toCents(f.aside.value) : 0; if (!t || t < 0 || s == null || s < 0) throw new Error('Write amounts like 400.00.')
      const body = { name: f.name.value.trim(), target: t, set_aside: s, by: f.by.value || null, account_id: +f.account.value || null, done: f.done.checked }
      await (g.id ? api(`/goals/${g.id}`, { method: 'PUT', body }) : post('/goals', body)); await app.refresh(); toast('Saved')
    })
  }
  const inGroup = x => x.group && x.group !== x.category && d.lines.some(y => y.category === x.group)
  return [h('div', { class: 'head' }, h('h1', {}, 'Plan'), h('button', { 'aria-label': 'Month before', onclick: () => go(step(d.month, -1)) }, '←'), h('b', { class: 'ink' }, d.month), h('button', { 'aria-label': 'Month after', onclick: () => go(step(d.month, 1)) }, '→'), month && h('button', { class: 'link', onclick: () => go(null) }, 'This month'), h('span', { class: 'grow' }), h('button', { onclick: () => setPlan() }, 'Plan a category'), h('button', { onclick: () => goal() }, 'Save for something')),
    d.lines.length > 0 && h('div', { class: 'sum' }, h('span', {}, 'Planned ', h('b', { class: 'ink' }, plain(d.planned, cur))), h('span', {}, 'Spent ', amt(d.spent, cur)), d.to_come > 0 && h('span', {}, 'Still expected ', amt(d.to_come, cur, 'guess')), d.spent_outside > 0 && h('span', {}, 'Outside the plan ', amt(d.spent_outside, cur)), d.usual_income != null && h('span', {}, 'Usual income ', amt(d.usual_income, cur, 'guess'))),
    d.usual_income != null && d.planned > d.usual_income && h('p', { class: 'warn' }, `The plan is ${plain(d.planned - d.usual_income, cur)} a month more than you usually bring in.`),
    d.lines.length ? h('section', {}, table(['Category', '', '>Planned', '>Spent', '>Still expected', '>Left', '>Usually', ''], d.lines.map(x => h('tr', {}, h('td', { class: inGroup(x) ? 'within' : '' }, h('button', { class: 'link', onclick: () => setPlan(x.category, x) }, x.category), h('div', { class: 'sub' }, inGroup(x) ? `part of ${x.group}` : NEEDS[x.need])), h('td', { class: 'planwide' }, bar(x, cur)),
        h('td', { class: 'r' }, plain(x.planned, cur), x.rolls && x.carried !== 0 && h('div', { class: 'sub' }, `${x.carried > 0 ? '+' : '−'}${plain(Math.abs(x.carried), cur)} carried`)), h('td', { class: 'r' }, amt(x.spent, cur, x.spent === x.sure ? 'ink' : 'pencil')), h('td', { class: 'r' }, x.to_come ? amt(x.to_come, cur, 'guess') : ''), h('td', { class: `r ${x.left < 0 ? 'warn' : 'ink'}` }, x.left < 0 ? `${plain(-x.left, cur)} over` : plain(x.left, cur)), h('td', { class: 'r sub' }, x.usual != null ? plain(x.usual, cur) : ''), h('td', {}, h('button', { class: 'link', onclick: () => stop(x) }, 'Stop'))))))
      : h('div', { class: 'empty' }, h('h1', {}, 'No plan for this month'), h('p', {}, 'Say what you mean to spend, for a category or a whole group. A plan is only compared with your records and never changes them.'), d.unplanned.some(u => u.usual >= 100) && h('p', {}, h('button', { class: 'primary', onclick: fill }, 'Start from what I usually spend'))),
    d.goals.length > 0 && h('section', {}, h('h2', {}, 'Saving for'), table(['What', '>Set aside', '>Needed', 'By', '>A month from now on', 'Kept in', ''], d.goals.map(g => h('tr', { class: g.done ? 'idle' : '' }, h('td', {}, h('button', { class: 'link', onclick: () => goal(g) }, g.name), !!g.done && h('div', { class: 'sub' }, 'Done')), h('td', { class: 'r' }, plain(g.set_aside, cur), h('div', { class: 'sub' }, `${Math.min(100, Math.round(g.set_aside / g.target * 100))}%`)), h('td', { class: 'r' }, plain(g.target, cur)), h('td', { class: 'nowrap' }, g.by || ''), h('td', { class: 'r' }, g.per_month != null && g.short > 0 ? amt(g.per_month, cur, 'guess') : ''),
      h('td', {}, g.account || '', g.over > 0 && h('div', { class: 'warn' }, `${plain(g.over, cur)} more is set aside in this account than it holds`)), h('td', {}, h('button', { class: 'link', onclick: () => app.act(() => api(`/goals/${g.id}`, { method: 'DELETE' }), `Removed ${g.name}`) }, 'Remove')))))),
    d.unplanned.length > 0 && h('section', {}, h('h2', {}, 'Without a plan'), table(['Category', '>Spent', '>Usually a month', ''], d.unplanned.map(u => h('tr', {}, h('td', {}, u.category), h('td', { class: 'r' }, amt(u.spent, cur)), h('td', { class: 'r' }, u.usual != null ? plain(u.usual, cur) : ''), h('td', {}, u.category !== 'Uncategorised' && h('button', { onclick: () => setPlan(u.category, u) }, 'Plan it')))))),
    d.learned_from > 0 && h('p', { class: 'sub' }, `“Usually” is the average of ${d.learned_from} full month(s) before this one.`)]
}
