// What can be done to several ticked items at once. Used by the ledger and by Review.
import { categorySelect, h, pick, post } from './lib.js'

/** ids: the ticked items. clear: empties the selection. extra: more controls for this screen. */
export function selectionBar(app, ids, clear, extra = []) {
  const n = ids.length, send = (body, said, then) => app.act(() => post('/bulk', { ids, ...body }), said, () => { clear(); then?.() })
  const cat = categorySelect(app, '', 'Set category…'), acc = pick(app.status.accounts, '', 'Set account…')
  const keep = h('input', { type: 'checkbox', id: 'sel-keep' })
  cat.setAttribute('aria-label', 'Set category'); acc.setAttribute('aria-label', 'Set account')
  const draft = async category => { try { const d = await post('/rules/draft', { ids }); app.go('rule', { draft: category ? { ...d, category } : d }) } catch (e) { app.fail(e) } }
  cat.onchange = () => {
    if (!cat.value) return
    const name = cat.value
    if (keep.checked) app.act(() => post('/bulk', { ids, set: { category: name } }), `${n} set to ${name}. Now save the rule for new ones.`, () => { clear(); draft(name) })
    else send({ set: { category: name } }, `${n} set to ${name}`)
  }
  acc.onchange = () => acc.value && send({ set: { account_id: +acc.value } }, `Account set on ${n}`)
  return h('div', { class: 'selbar' }, h('b', {}, `${n} selected`), cat,
    h('label', { class: 'sub', title: 'After setting the category, open a rule drafted from these, so items that come later get it too' }, keep, ' and for new ones (a rule)'),
    acc, ...extra, h('button', { onclick: () => draft() }, 'Make a rule'), h('button', { onclick: () => send({ confirm: true }, `Confirmed ${n}`) }, 'Confirm they happened'),
    h('button', { class: 'link', onclick: () => { clear(); app.redraw() } }, 'Clear'))
}
