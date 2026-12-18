// The user's own rules for categories: the list, the editor with its live preview, and refining.
import { amt, api, ask, categorySelect, field, fromCents, h, pick, post, toast, toCents } from './lib.js'

const T = [['contains', 'contains', 'doesn’t contain'], ['word', 'has the word', 'doesn’t have the word'], ['is', 'is exactly', 'isn’t exactly'], ['starts', 'starts with', 'doesn’t start with'], ['pattern', 'fits the pattern', 'doesn’t fit the pattern']]
const IS = [['is', 'is', 'is not']], RANGE = [['between', 'is between', 'is not between']]
const FIELDS = {
  who: ['Who', T, 'text'], amount: ['Amount', [...RANGE, ['exact', 'is exactly', 'isn’t exactly']], 'money'], way: ['Money goes', IS, 'choice'], institution: ['Institution', IS, 'choice'], account: ['Account', IS, 'choice'],
  day: ['Day of the month', RANGE, 'days'], weekday: ['Weekday', IS, 'choice'], month: ['Month', IS, 'choice'], date: ['Date', RANGE, 'dates'], bank_category: ['The bank’s own category', IS, 'text'], document: ['Document', IS, 'choice'],
  receipt: ['Receipt', IS, 'choice'], line: ['A receipt line', [['contains', 'contains', 'doesn’t contain']], 'text'], note: ['Your note', [['contains', 'contains', 'doesn’t contain']], 'text'], asset: ['What it’s for', IS, 'choice'],
}
const DAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'], MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December']
const newLeaf = (f = 'who') => ({ field: f, test: FIELDS[f][1][0][0], values: ['money', 'days', 'dates'].includes(FIELDS[f][2]) ? [[null, null]] : [], not: false })
const STATES = { belongs: ['pass', 'Belongs'], matches: ['review', 'Waiting'], unusual: ['fail', 'Unusual amount'], excluded: ['none', 'Doesn’t belong'] }
export const badge = (state, text) => h('span', { class: `badge ${state}` }, { pass: '✓ ', fail: '✗ ', review: '• ', none: '' }[state] + text)

export async function rulesView(app) {
  const every = await api('/rules'), list = every.filter(r => !r.starter), starters = every.filter(r => r.starter)
  const act = (path, body, said) => app.act(() => post(`/rules/${path}`, body), said)
  return [h('div', { class: 'head' }, h('h1', {}, 'Rules'), h('span', { class: 'grow' }), h('button', { class: 'primary', onclick: () => app.go('rule', { fresh: true }) }, 'New rule')),
    h('p', { class: 'sub' }, 'Rules choose categories for you, now and for files you add later. The first one that fits wins. A category you picked yourself is never changed.'),
    list.length ? list.map((r, n) => h('article', { class: `rule ${r.enabled ? '' : 'idle'}` },
      h('div', { class: 'order' }, h('button', { disabled: n === 0, 'aria-label': `Move ${r.name} up`, onclick: () => act(`${r.id}/move`, { by: -1 }, 'Moved up') }, '↑'), h('button', { disabled: n === list.length - 1, 'aria-label': `Move ${r.name} down`, onclick: () => act(`${r.id}/move`, { by: 1 }, 'Moved down') }, '↓')),
      h('div', {}, h('h2', {}, h('button', { class: 'link', onclick: () => app.go('rule', { id: r.id }) }, r.name)), h('p', {}, 'If ', r.words, ', then ', h('b', { class: 'ink' }, r.category), '.'), r.expects && h('p', { class: 'sub' }, r.expects + '.'),
        h('div', { class: 'head counts' }, r.belongs > 0 && badge('pass', `${r.belongs} belong`), r.matches > 0 && badge('review', `${r.matches} waiting`), r.unusual > 0 && badge('fail', `${r.unusual} unusual amount${r.unusual > 1 ? 's' : ''}`), r.excluded > 0 && badge('none', `${r.excluded} left out`), r.shadowed > 0 && h('span', { class: 'sub' }, `${r.shadowed} go to a rule above`), !(r.belongs + r.matches + r.unusual) && h('span', { class: 'sub' }, 'Fits nothing so far'))),
      h('div', { class: 'ruleacts' }, h('label', {}, h('input', { type: 'checkbox', checked: !!r.enabled, onchange: e => act(`${r.id}/enabled`, { yes: e.target.checked }, e.target.checked ? 'Rule on' : 'Rule off') }), ' On'),
        h('button', { onclick: () => app.go('rule', { id: r.id }) }, 'Edit'), h('button', { onclick: () => refine(app, r) }, 'Refine'), h('button', { onclick: async () => { try { const c = await post(`/rules/${r.id}/duplicate`); toast('Copied. It stays off until you turn it on.'); app.go('rule', { id: c.id }) } catch (e) { app.fail(e) } } }, 'Duplicate'),
        h('button', { onclick: () => app.act(() => api(`/rules/${r.id}`, { method: 'DELETE' }), `Deleted ${r.name}`) }, 'Delete'))))
      : h('div', { class: 'empty' }, h('h1', {}, 'No rules yet'), h('p', {}, 'Only the starter rules below are at work. Start your own here, or tick some transactions in the Ledger and choose “Make a rule”. The app then works out conditions that fit those and nothing else.')),
    starterList(app, starters, act)]
}

let showStarters = false, starterWord = ''
function starterList(app, starters, act) {
  if (!starters.length) return null
  const on = starters.filter(r => r.enabled).length, body = h('tbody'), find = h('input', { type: 'search', placeholder: 'Find, such as costco', 'aria-label': 'Find a starter rule', value: starterWord })
  const draw = () => {
    const w = starterWord.trim().toLowerCase()
    body.replaceChildren(...starters.filter(r => !w || `${r.name} ${r.words}`.toLowerCase().includes(w)).sort((a, b) => b.used - a.used || a.position - b.position).map(r => h('tr', { class: r.enabled ? '' : 'idle' },
      h('td', {}, h('input', { type: 'checkbox', 'aria-label': `${r.name} on`, checked: !!r.enabled, onchange: e => act(`${r.id}/enabled`, { yes: e.target.checked }, `${r.name} ${e.target.checked ? 'on' : 'off'}`) })),
      h('td', {}, h('button', { class: 'link', onclick: () => app.go('rule', { id: r.id }) }, r.name), r.category !== r.name && h('div', { class: 'sub' }, `gives ${r.category}`)), h('td', { class: 'sub' }, r.words), h('td', { class: 'r' }, r.used || ''),
      h('td', { class: 'nowrap' }, h('button', { onclick: () => app.go('rule', { id: r.id }) }, 'Edit'), ' ', h('button', { onclick: () => app.act(() => api(`/rules/${r.id}`, { method: 'DELETE' }), `Deleted ${r.name}`) }, 'Delete')))))
  }
  find.oninput = () => { starterWord = find.value; draw() }; draw()
  const box = h('details', { open: showStarters || !!starterWord, ontoggle: () => { showStarters = box.open } }, h('summary', {}, h('b', { class: 'ink' }, 'Starter rules'), ` ${on} of ${starters.length} on, used for ${starters.reduce((n, r) => n + r.used, 0)} transactions now`),
    h('p', { class: 'sub' }, 'These came with the app and only suggest. They are tried after your own rules and after what you chose for a shop before. Change, switch off or delete any of them.'),
    h('div', { class: 'head' }, find, h('button', { onclick: () => act('starters', { yes: on === 0 }, on ? 'All starter rules off' : 'All starter rules on') }, on ? 'Switch all off' : 'Switch all on')),
    h('div', { class: 'scroll' }, h('table', {}, h('thead', {}, h('tr', {}, ['On', 'Category', 'If', 'Used for', ''].map((t, n) => h('th', { class: n === 3 && 'r' }, t)))), body)))
  return h('section', { class: 'starters' }, box)
}

/** Narrow a rule to what the transactions that belong to it have in common, aspect by aspect. */
export async function refine(app, r, done) {
  let o
  try { o = await api(`/rules/${r.id}/refine`) } catch (e) { return app.fail(e) }
  if (!o.options.length) return toast('It is already as narrow as the transactions that belong to it.')
  const ticks = o.options.map(x => h('input', { type: 'checkbox', id: `n-${x.field}` }))
  ask(`Refine ${r.name}`, [h('p', {}, `Based on the ${o.from} transactions you said belong. Tick what to narrow; the rest stays as it is.`),
    h('table', {}, h('tbody', {}, o.options.map((x, n) => h('tr', {}, h('td', {}, ticks[n]), h('td', {}, h('label', { for: `n-${x.field}` }, h('span', { class: 'sub' }, x.now ? `Now: ${x.now}` : `Now: ${x.label} doesn’t matter`), h('br'), x.then)), h('td', { class: 'sub' }, x.drops ? `${x.drops} waiting would drop out` : 'Nothing drops out')))))], 'Narrow it', async () => {
    const fields = o.options.filter((_, n) => ticks[n].checked).map(x => x.field)
    if (!fields.length) throw new Error('Tick at least one.')
    await post(`/rules/${r.id}/refine`, { fields }); await (done ? done() : app.refresh()); toast('Narrowed')
  })
}

let draft = null               // kept while the editor is open, so answering a match doesn't lose edits
export async function ruleView(app, arg) {
  const [all, sources] = await Promise.all([api('/rules'), api('/sources')])
  if (arg) {
    const old = arg.id && all.find(r => r.id === arg.id)
    draft = old ? structuredClone(old) : { name: '', conditions: { op: 'all', of: [newLeaf()] }, expected: { mode: 'any' }, category: '', asset_id: null, decides: 0, enabled: 1, belong: [], exclude: [], ...structuredClone(arg.draft || {}) }
    delete arg.id; delete arg.draft; delete arg.fresh
  }
  if (!draft) return [h('p', {}, 'That rule is gone.')]
  const CHOICES = {
    way: [['out', 'out'], ['in', 'in']], receipt: [['yes', 'attached'], ['no', 'missing']], weekday: DAYS.map((d, n) => [n, d]), month: MONTHS.map((m, n) => [n + 1, m]),
    institution: app.status.institutions.map(i => [i.id, i.name]), account: [...app.status.accounts.map(a => [a.id, a.name]), [0, 'not set']], asset: [...app.status.assets.map(a => [a.id, a.name]), [0, 'nothing in particular']], document: sources.map(s => [s.id, s.name]),
  }
  const tree = h('div'), side = h('div', { class: 'preview' }), problem = h('p', { class: 'warn', role: 'alert' })
  const strip = n => n.op ? { op: n.op, of: n.of.map(strip) } : { field: n.field, test: n.test, values: n.values, not: n.not }
  let timer, turn = 0
  const changed = () => { clearTimeout(timer); timer = setTimeout(show, 250) }
  const redraw = () => { tree.replaceChildren(groupBox(draft.conditions)); changed() }

  // Conditions
  function groupBox(g, remove) {
    return h('div', { class: 'cond group' }, h('div', { class: 'head' }, pickOf([['all', 'All of these are true'], ['any', 'Any of these is true'], ['none', 'None of these is true']], g.op, v => { g.op = v; changed() }, 'How these combine'), remove && h('button', { class: 'link', onclick: remove }, 'Remove group')),
      g.of.map((n, k) => { const drop = () => { g.of.splice(k, 1); redraw() }; return n.op ? groupBox(n, drop) : leafRow(n, drop) }),
      h('div', { class: 'head' }, h('button', { onclick: () => { g.of.push(newLeaf()); redraw() } }, 'Add a condition'), h('button', { onclick: () => { g.of.push({ op: 'any', of: [newLeaf(), newLeaf()] }); redraw() } }, 'Add a group')))
  }
  const pickOf = (options, value, set, label) => { const s = pick(options.map(([id, name]) => ({ id, name })), value); s.setAttribute('aria-label', label); s.onchange = () => set(s.value); return s }
  function leafRow(n, remove) {
    const [, tests, type] = FIELDS[n.field], shown = n.test === 'shop' ? [['shop', 'is the shop', 'isn’t the shop']] : tests
    return h('div', { class: 'cond leaf' }, pickOf(Object.entries(FIELDS).map(([k, v]) => [k, v[0]]), n.field, v => { Object.assign(n, newLeaf(v)); redraw() }, 'What to look at'),
      pickOf(shown.flatMap(([t, yes, no]) => [[t, yes], [`${t}!`, no]]), n.test + (n.not ? '!' : ''), v => { const t = v.replace('!', ''); if ((t === 'between') !== (n.test === 'between')) n.values = t === 'between' ? [[null, null]] : []; n.test = t; n.not = v.endsWith('!'); redraw() }, 'Comparison'),
      h('div', { class: 'vals' }, editor(n, type)), h('button', { class: 'link', 'aria-label': 'Remove condition', onclick: remove }, 'Remove'))
  }
  function editor(n, type) {
    if (type === 'text' || n.test === 'exact') return chips(n, n.test === 'exact')
    if (type === 'choice') return choices(n, CHOICES[n.field])
    const one = (v, k, end) => {
      const money = type === 'money', i = h('input', { type: type === 'dates' ? 'date' : 'text', inputmode: type === 'dates' ? null : 'decimal', class: 'short', 'aria-label': end ? 'Up to' : 'From', placeholder: type === 'days' ? (end ? '31' : '1') : money ? (end ? 'no limit' : '0.00') : '', value: v[end] == null ? '' : money ? fromCents(v[end]) : v[end] })
      i.oninput = () => { const t = i.value.trim(), x = !t ? null : money ? toCents(t) : type === 'days' ? (/^\d+$/.test(t) ? +t : null) : t; v[end] = money && x != null ? Math.abs(x) : x; changed() }
      return i
    }
    return [n.values.map((v, k) => h('span', { class: 'range' }, k ? 'or ' : '', one(v, k, 0), ' to ', one(v, k, 1), n.values.length > 1 && h('button', { class: 'link', 'aria-label': 'Remove range', onclick: () => { n.values.splice(k, 1); redraw() } }, '✕'))), h('button', { class: 'link', onclick: () => { n.values.push([null, null]); redraw() } }, 'or another range')]
  }
  function chips(n, money) {
    const box = h('span', { class: 'chips' }), i = h('input', { class: 'short wide', placeholder: n.values.length ? 'or…' : money ? '12.50' : 'Type and press Enter', 'aria-label': 'Add a value' })
    const add = () => { const t = i.value.trim(); if (!t) return; const v = money ? Math.abs(toCents(t) ?? NaN) : t; if (money && !v) return toast('Write the amount like 12.50.'); if (!n.values.includes(v)) n.values.push(v); i.value = ''; i.placeholder = 'or…'; draw(); changed() }
    i.onkeydown = e => { if (e.key === 'Enter') { e.preventDefault(); add(); i.focus() } else if (e.key === 'Backspace' && !i.value && n.values.length) { n.values.pop(); draw(); i.focus(); changed() } }
    i.onblur = add
    const draw = () => box.replaceChildren(...n.values.map((v, k) => h('span', { class: 'chip' }, money ? fromCents(v) : v, h('button', { 'aria-label': `Remove ${money ? fromCents(v) : v}`, onclick: () => { n.values.splice(k, 1); draw(); changed() } }, '✕'))), i)
    draw(); return box
  }
  function choices(n, options) {
    if (!options.length) return h('span', { class: 'sub' }, 'Nothing to choose from yet')
    if (options.length <= 12) return h('span', { class: 'chips' }, options.map(([v, name]) => { const b = h('button', { class: 'cat', 'aria-pressed': String(n.values.includes(v)), onclick: () => { n.values.includes(v) ? n.values.splice(n.values.indexOf(v), 1) : n.values.push(v); b.setAttribute('aria-pressed', String(n.values.includes(v))); changed() } }, name); return b }))
    const left = options.filter(([v]) => !n.values.includes(v)), s = pick(left.map(([id, name]) => ({ id, name })), '', n.values.length ? 'or…' : 'Choose…')
    s.setAttribute('aria-label', 'Add a value'); s.onchange = () => { n.values.push(left.find(([v]) => String(v) === s.value)[0]); redraw() }
    return h('span', { class: 'chips' }, n.values.map((v, k) => h('span', { class: 'chip' }, options.find(o => o[0] === v)?.[1] ?? 'removed', h('button', { 'aria-label': 'Remove', onclick: () => { n.values.splice(k, 1); redraw() } }, '✕'))), s)
  }

  // Expected amount
  const exp = h('div')
  function expectedBox() {
    const e = draft.expected, set = (k, v) => { e[k] = v; changed() }
    const num = (k, unit, start) => { e[k] ??= start; const i = h('input', { class: 'short', inputmode: 'decimal', value: e[k], 'aria-label': unit }); i.oninput = () => { const v = Number(i.value); if (i.value.trim() && v >= 0) set(k, v) }; return [i, ` ${unit}`] }
    const cents = (k, label, hint) => { const i = h('input', { class: 'short', inputmode: 'decimal', placeholder: hint, 'aria-label': label, value: e[k] == null ? '' : fromCents(e[k]) }); i.oninput = () => set(k, i.value.trim() ? Math.abs(toCents(i.value) ?? 0) : null); return i }
    exp.replaceChildren(pickOf([['any', 'Any amount'], ['fixed', 'A range I set'], ['percent', 'The usual amount, give or take a percentage'], ['spread', 'The range seen so far, plus some of its spread']], e.mode, v => { draft.expected = { mode: v }; expectedBox(); changed() }, 'Expected amount'),
      ...({ any: () => [], fixed: () => [h('p', {}, cents('low', 'From', '0.00'), ' to ', cents('high', 'Up to', 'no limit'))],
        percent: () => [h('p', {}, 'Allow ', num('percent', '% lower or higher', 10))], spread: () => [h('p', {}, 'Allow ', num('times', 'times the spread on each side', 0.5)), h('p', { class: 'sub' }, 'If it has been 40 to 60, the spread is 20. Allowing 0.5 times that gives 30 to 70.')] }[e.mode]()),
      ...(['percent', 'spread'].includes(e.mode) ? [h('p', {}, h('label', {}, h('input', { type: 'checkbox', checked: !!e.follow, onchange: x => set('follow', x.target.checked) }), ' If it rose or fell over the last year, allow the same again next year')), h('p', { class: 'sub' }, 'Learned from the transactions you say belong, looking a year around each date, so it moves as they do.')] : []))
  }

  // What it would do
  const gaps = n => n.op ? n.of.some(gaps) || !n.of.length : !n.values.length || (n.test === 'between' && n.values.some(v => n.field === 'day' ? v[0] == null || v[1] == null : v[0] == null && v[1] == null))
  async function show() {
    const mine = ++turn
    if (gaps(draft.conditions) || (draft.expected.mode === 'fixed' && draft.expected.low == null && draft.expected.high == null)) {
      problem.textContent = ''
      return side.replaceChildren(h('h2', {}, 'What it fits'), h('p', { class: 'sub' }, 'Fill in each condition to see the transactions it fits.'))
    }
    try {
      const p = await post('/rules/preview', { id: draft.id ?? null, conditions: strip(draft.conditions), expected: draft.expected, belong: draft.belong || [], exclude: draft.exclude || [] })
      if (mine !== turn) return
      problem.textContent = ''
      const say = async (ids, belongs) => {
        if (draft.id) { try { await post(`/rules/${draft.id}/members`, { ids, belongs }) } catch (e) { return app.fail(e) } }
        else { draft.belong = draft.belong.filter(i => !ids.includes(i)); draft.exclude = draft.exclude.filter(i => !ids.includes(i)); if (belongs != null) (belongs ? draft.belong : draft.exclude).push(...ids) }
        show()
      }
      const waiting = p.items.filter(i => i.state === 'matches').map(i => i.id), n = p.counts
      side.replaceChildren(h('h2', {}, 'What it fits'), h('p', {}, 'If ', p.words, '.'), p.expects ? h('p', { class: 'sub' }, p.expects + '.') : '',
        h('div', { class: 'head counts' }, Object.entries(STATES).filter(([s]) => n[s]).map(([s, [b, t]]) => badge(b, `${n[s]} ${s === 'belongs' ? 'belong' : t.toLowerCase()}`)), waiting.length > 0 && h('button', { onclick: () => say(waiting, true) }, waiting.length === 1 ? 'It belongs' : `All ${waiting.length} waiting belong`)),
        p.items.length ? h('table', {}, h('tbody', {}, p.items.map(i => h('tr', {}, h('td', { class: 'nowrap' }, i.date), h('td', {}, i.merchant, h('div', { class: 'sub' }, [i.account, i.other_rule && `already taken by “${i.other_rule}”`, i.own_category && i.category !== draft.category && `you chose ${i.category}`].filter(Boolean).join(', '))), h('td', { class: 'r' }, amt(i.amount, i.currency)), h('td', {}, badge(...STATES[i.state])),
          h('td', { class: 'nowrap' }, h('button', { 'aria-pressed': String(i.state === 'belongs'), title: 'Belongs to this rule', 'aria-label': `${i.merchant} belongs`, onclick: () => say([i.id], i.state === 'belongs' ? null : true) }, '✓'), ' ', h('button', { 'aria-pressed': String(i.state === 'excluded'), title: 'Doesn’t belong to this rule', 'aria-label': `${i.merchant} doesn’t belong`, onclick: () => say([i.id], i.state === 'excluded' ? null : false) }, '✗')))))) : h('p', { class: 'sub' }, 'Nothing so far. It will still apply to files you add later.'))
    } catch (e) { if (mine === turn) problem.textContent = e.message }
  }

  const name = h('input', { value: draft.name, placeholder: 'Gym', maxlength: 120 }), cat = categorySelect(app, draft.category || '', 'Choose a category'), what = pick(app.status.assets, draft.asset_id, 'Leave as it is'), sure = h('input', { type: 'checkbox', checked: !!draft.decides })
  name.oninput = () => { draft.name = name.value }; cat.onchange = () => { draft.category = cat.value; changed() }; what.onchange = () => { draft.asset_id = +what.value || null }; sure.onchange = () => { draft.decides = +sure.checked }
  const save = async () => {
    try {
      if (!draft.category) throw new Error('Choose the category this rule gives.')
      const body = { name: draft.name.trim() || draft.category, conditions: strip(draft.conditions), expected: draft.expected, category: draft.category, asset_id: draft.asset_id, decides: !!draft.decides, enabled: !!draft.enabled }
      draft.id ? await api(`/rules/${draft.id}`, { method: 'PUT', body }) : await post('/rules', { ...body, belong: draft.belong, exclude: draft.exclude })
      draft = null; app.status = await api('/status'); await app.go('rules'); toast('Saved. Categories were worked out again.')
    } catch (e) { problem.textContent = e.message }
  }
  redraw(); expectedBox(); show()
  return [h('div', { class: 'head' }, h('h1', {}, draft.id ? `${draft.starter ? 'Starter rule' : 'Rule'}: ${draft.name}` : 'New rule'), h('span', { class: 'grow' }), draft.id && h('button', { onclick: () => refine(app, draft, () => app.go('rule', { id: draft.id })) }, 'Refine'), h('button', { onclick: () => app.go('rules') }, 'Cancel'), h('button', { class: 'primary', onclick: save }, 'Save rule')), problem,
    draft.exclude?.length > 0 && !draft.id && h('p', { class: 'sub' }, `${draft.exclude.length} look exactly like ones you picked, so they were left out one by one.`),
    h('div', { class: 'ruleedit' }, h('div', {}, h('div', { class: 'fields' }, field('Name', 'r-n', name)), h('section', {}, h('h2', {}, 'If'), tree), h('section', {}, h('h2', {}, 'And the amount is'), exp),
      h('section', {}, h('h2', {}, 'Then'), h('div', { class: 'fields' }, field('Category', 'r-c', cat), app.status.assets.length ? field('For', 'r-f', what) : ''), h('p', {}, h('label', {}, sure, ' Count this as my choice, so these don’t show up in One by one')))), side)]
}
