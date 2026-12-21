// One item at a time, mostly to give each a category. The keyboard is enough.
import { amt, api, groupsOf, h, kindTag, NEEDS, pick, post, trustOf, whyLine } from './lib.js'

const state = { show: 'category', source_id: null, id: null, also: true, confirm: false, skipped: new Set() }
let keys = null
export const sortKey = e => keys?.(e)

export async function sortView(app, arg) {
  if (arg?.source_id) { Object.assign(state, { source_id: arg.source_id, show: 'all', id: null }); state.skipped.clear(); arg.source_id = null }
  const q = new URLSearchParams({ show: state.show, ...(state.source_id && { source_id: state.source_id }) })
  const [list, sources] = await Promise.all([api('/sort?' + q), api('/sources')])
  const set = patch => { Object.assign(state, patch); app.redraw() }
  const from = pick(sources.filter(s => s.records).map(s => ({ id: s.id, name: s.name })), state.source_id, 'Any document')
  from.setAttribute('aria-label', 'From document'); from.onchange = () => { state.skipped.clear(); set({ source_id: from.value || null, id: null }) }
  const head = h('div', { class: 'head' }, h('h1', {}, 'One by one'), h('div', { class: 'seg', role: 'group', 'aria-label': 'What to go through' }, [['category', 'Needs a category'], ['unconfirmed', 'Not confirmed'], ['all', 'Everything']].map(([k, t]) =>
    h('button', { 'aria-pressed': String(k === state.show), onclick: () => { state.skipped.clear(); set({ show: k, id: null }) } }, t))), from)
  keys = null
  if (!list.length) return [head, h('div', { class: 'empty' }, h('h1', {}, 'All done'), h('p', {}, state.show === 'category' ? 'Every item here has a category you chose.' : 'Nothing here to go through.'), h('button', { onclick: () => app.go('ledger') }, 'Open the ledger'))]

  let at = list.findIndex(i => i.id === state.id)
  if (at < 0) at = Math.max(0, list.findIndex(i => !state.skipped.has(i.id)))
  const i = list[at], b = await api(`/items/${i.id}`)
  state.id = i.id
  const alike = list.filter(x => x.key === i.key && x.id !== i.id && x.basis.category !== 'user')
  const to = n => { const x = list[(at + n + list.length) % list.length]; if (n > 0) state.skipped.add(i.id); set({ id: x.id }) }
  let also = i.general ? false : state.also         // a name like "Mobile deposit" covers unrelated items, so it starts unticked
  const choose = name => {
    const ids = [i.id, ...(also ? alike.map(x => x.id) : [])], next = [...list.slice(at + 1), ...list.slice(0, at)].find(x => !ids.includes(x.id))
    app.act(() => post('/bulk', { ids, set: { category: name }, confirm: state.confirm }), ids.length > 1 ? `${ids.length} set to ${name}` : `${i.merchant} set to ${name}`, () => { state.id = next?.id ?? null })
  }
  const box = h('input', { type: 'search', placeholder: 'Type to narrow down, Enter to choose', 'aria-label': 'Find a category' }), results = h('div', { class: 'cats pickcats' })
  let mark = 0, flat = []
  const draw = () => {
    const word = box.value.trim().toLowerCase(), cats = app.status.categories, hit = c => !word || c.name.toLowerCase().includes(word) || (c.parent || '').toLowerCase().includes(word)
    const rank = c => c.name.toLowerCase().startsWith(word) ? 0 : c.name.toLowerCase().includes(word) ? 1 : 2
    const button = c => { const el = h('button', { class: `cat ${c.used ? '' : 'idle'}`, onclick: () => choose(c.name), title: [c.kind_says, NEEDS[c.need]].filter(Boolean).join(', ') }, c.parent ? c.name : `${c.name} (general)`); flat.push({ el, c }); return el }
    flat = []
    if (word) results.replaceChildren(h('section', {}, cats.filter(hit).sort((x, y) => rank(x) - rank(y)).map(c => [button(c), ' '])), flat.length ? '' : h('p', {}, 'No category like that. Add one under Categories.'))
    else {
      const likely = cats.find(c => c.name === i.category)
      results.replaceChildren(likely ? h('section', { class: 'likely' }, h('h2', {}, i.basis.category === 'user' ? 'Now' : 'Suggested', ' ', kindTag(likely.kind)), button(likely)) : '',
        ...[...groupsOf(cats)].map(([name, l]) => h('section', {}, h('h2', { class: l.some(c => c.used) ? '' : 'idle' }, name, ' ', l[0].kind && kindTag(l[0].kind)), l.map(c => [button(c), ' ']))))
    }
    mark = 0; light()
  }
  const light = () => flat.forEach((f, n) => f.el.classList.toggle('on', n === mark && (box.value.trim() || i.category !== 'Uncategorised')))
  box.oninput = draw
  box.onkeydown = e => {
    if (e.key === 'Enter') { e.preventDefault(); if (flat[mark] && (box.value.trim() || i.category !== 'Uncategorised')) choose(flat[mark].c.name) }
    else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); mark = (mark + (e.key === 'ArrowDown' ? 1 : -1) + flat.length) % flat.length; light(); flat[mark]?.el.scrollIntoView({ block: 'nearest' }) }
    else if (e.key === 'Escape') { box.value = ''; draw() }
    else if (e.key === 'PageDown') { e.preventDefault(); to(1) } else if (e.key === 'PageUp') { e.preventDefault(); to(-1) }
  }
  keys = e => { if (e.key.length === 1 && !e.ctrlKey && !e.metaKey && !e.altKey && e.key !== '/') box.focus(); else if (e.key === 'PageDown') { e.preventDefault(); to(1) } else if (e.key === 'PageUp') { e.preventDefault(); to(-1) } }
  draw()
  const tick = (key, text) => h('p', {}, h('label', {}, h('input', { type: 'checkbox', checked: state[key], onchange: e => { state[key] = e.target.checked } }), ' ' + text))
  const byRule = i.basis.category === 'user' ? null : h('p', { class: 'sub' }, i.category === 'Uncategorised' ? 'No category suggested.' : [`Suggested: ${i.category}. `, whyLine(app, i.why, i.key?.slice(0, -1))])
  const status = i.status === 'confirmed' ? 'You confirmed it.' : i.accepted ? `Taken as true. ${i.accepted}.` : 'Not confirmed: only one source so far, or something conflicts.'
  setTimeout(() => { if (document.contains(box) && matchMedia('(pointer: fine)').matches) box.focus() }, 0)
  return [head, h('p', { class: 'sub' }, `${at + 1} of ${list.length}`), h('div', { class: 'sorter' },
    h('div', {}, h('h1', {}, i.merchant), h('p', { class: 'big' }, amt(i.amount, i.currency, trustOf({ ...i, true: !!i.accepted })), ' ', kindTag(b.item.kind)), h('p', {}, i.date, i.account ? `, ${i.account}` : h('span', { class: 'warn' }, ', no account')), h('p', { class: 'sub' }, status), byRule,
      b.evidence.filter(e => e.link_status !== 'rejected').map(e => h('div', { class: 'doc' }, h('header', {}, h('b', {}, e.role === 'typed' ? 'Typed by you' : e.source_name), e.role !== 'typed' && h('a', { href: `/api/sources/${e.source_id}/file`, target: '_blank' }, 'Open original')), e.excerpt.length > 0 && h('pre', {}, e.excerpt.map(l => l.hit ? h('span', { class: 'hit' }, l.text) : l.text + '\n')))),
      b.history.length > 0 && h('p', { class: 'sub' }, `Before: ${b.history.slice(0, 4).map(x => `${x.date} ${x.category}`).join('; ')}`),
      alike.length > 0 && (i.general ? h('p', {}, h('label', {}, h('input', { type: 'checkbox', checked: false, onchange: e => { also = e.target.checked } }), ` Do the same for ${alike.length} more named “${i.merchant}”`),
        h('div', { class: 'sub' }, 'Unticked: this name says how money moved, not who it was from, so they may not belong together.'))
        : h('p', {}, h('label', {}, h('input', { type: 'checkbox', checked: state.also, onchange: e => { also = state.also = e.target.checked } }), ` Do the same for ${alike.length} more from this shop`))), i.status !== 'confirmed' && !i.accepted && tick('confirm', 'Also confirm that it happened'),
      h('div', { class: 'acts' }, h('button', { onclick: () => to(-1) }, 'Back'), h('button', { onclick: () => to(1) }, 'Skip'), h('button', { onclick: () => app.go('review', { kind: 'item', id: i.id }) }, 'Edit everything else'), h('span', { class: 'sub' }, h('kbd', {}, 'PgUp'), ' ', h('kbd', {}, 'PgDn'), ' move'))),
    h('div', {}, box, results))]
}
