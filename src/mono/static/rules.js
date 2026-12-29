// The user's own rules for categories: the list, the editor with its live preview, and refining.
import { readingView } from './reading.js'
import { regularTab } from './regular.js'
import { conditionEditor, gaps, IS, leafOf, pickOf, RANGE, strip, TEXTS as T } from './conditions.js'
import { amt, api, ask, categorySelect, field, fromCents, h, pick, post, toast, toCents } from './lib.js'

const FIELDS = {
  who: ['Who', T, 'text'], amount: ['Amount', [...RANGE, ['exact', 'is exactly', 'isn’t exactly']], 'money'], way: ['Money goes', IS, 'choice'], institution: ['Institution', IS, 'choice'], account: ['Account', IS, 'choice'],
  day: ['Day of the month', RANGE, 'days'], weekday: ['Weekday', IS, 'choice'], month: ['Month', IS, 'choice'], date: ['Date', RANGE, 'dates'], bank_category: ['The bank’s own category', IS, 'text'], document: ['Document', IS, 'choice'],
  receipt: ['Receipt', IS, 'choice'], line: ['A receipt line', [['contains', 'contains', 'doesn’t contain']], 'text'], note: ['Your note', [['contains', 'contains', 'doesn’t contain']], 'text'], asset: ['What it’s for', IS, 'choice'],
}
const DAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'], MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December']
const newLeaf = f => leafOf(FIELDS, f)
const STATES = { belongs: ['pass', 'Belongs'], matches: ['review', 'Waiting'], unusual: ['fail', 'Unusual amount'], excluded: ['none', 'Doesn’t belong'] }
export const badge = (state, text) => h('span', { class: `badge ${state}` }, { pass: '✓ ', fail: '✗ ', review: '• ', none: '' }[state] + text)

let tab = 'category'
export const openTab = t => { tab = t }
const tabs = app => h('div', { class: 'seg', role: 'group', 'aria-label': 'Which rules' }, [['category', 'Categories'], ['regular', 'Regular'], ['transfers', 'Transfers'], ['shops', 'Remembered names'], ['reading', 'Reading documents']].map(([k, t]) => h('button', { 'aria-pressed': String(k === tab), onclick: () => app.go('rules', { tab: k }) }, t)))
export async function rulesView(app, arg) {
  if (arg?.tab) { tab = arg.tab; shopWord = arg.find || ''; delete arg.tab }
  app.here({ tab, ...(tab === 'shops' && shopWord && { find: shopWord }) })
  if (tab === 'reading') return readingView(app, tabs(app))
  if (tab === 'shops') return shopsView(app, tabs(app))
  if (tab === 'transfers') return transfersView(app)
  if (tab === 'regular') return regularTab(app, tabs(app))
  const every = await api('/rules'), list = every.filter(r => !r.starter), starters = every.filter(r => r.starter)
  const act = (path, body, said) => app.act(() => post(`/rules/${path}`, body), said)
  return [h('div', { class: 'head' }, h('h1', {}, 'Rules'), tabs(app), h('span', { class: 'grow' }), h('button', { class: 'primary', onclick: () => app.go('rule', { fresh: true }) }, 'New rule')),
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

const ACCOUNTS = [['checking', 'A checking account'], ['savings', 'A savings account'], ['cash', 'Cash'], ['credit', 'A credit card'], ['loan', 'A loan'], ['investment', 'An investment account']].map(([id, name]) => ({ id, name }))
/** The rules that pair money leaving one account with money arriving in another, and the category rules for the rest. */
async function transfersView(app) {
  const [list, every] = await Promise.all([api('/transfer-rules'), api('/rules')]), kind = Object.fromEntries(app.status.categories.map(c => [c.name, c.kind])), others = every.filter(r => ['transfer', 'saving'].includes(kind[r.category]) && (!r.starter || r.used || r.enabled))
  const save = (r, patch, said) => app.act(() => api(`/transfer-rules/${r.id}`, { method: 'PUT', body: Object.fromEntries(['name', 'from_type', 'to_type', 'days', 'words', 'category', 'decides', 'enabled'].map(k => [k, k in patch ? patch[k] : ['decides', 'enabled'].includes(k) ? !!r[k] : r[k]])) }), said)
  const form = r => {
    const f = { name: h('input', { required: true, maxlength: 80, value: r?.name || '' }), from: pick(ACCOUNTS, r?.from_type || '', 'Any of my accounts'), to: pick(ACCOUNTS, r?.to_type || '', 'Any other of my accounts'), days: h('input', { type: 'number', min: 0, max: 14, required: true, value: r?.days ?? 5 }), words: h('input', { value: r?.words || '', placeholder: 'transfer, xfer' }),
      cat: pick(app.status.categories.filter(c => ['transfer', 'debt'].includes(c.kind)).map(c => c.name), r?.category || 'Between my accounts') }
    ask(r ? `Change ${r.name}` : 'New transfer rule', [h('p', {}, 'It looks for the same amount leaving one of your accounts and arriving in another.'), h('div', { class: 'fields' }, field('Name', 't-n', f.name), field('Leaves', 't-f', f.from), field('Arrives in', 't-t', f.to), field('Days apart', 't-d', f.days), field('Needs a word', 't-w', f.words), field('Category', 't-c', f.cat)),
      h('p', { class: 'sub' }, 'Words are separated by commas, and one of them has to be in either name. Without words, the amount and days are enough. For a loan, the category can be a debt payment; “Debt payments” goes by the loan’s name, such as Car loan or Mortgage.')], 'Save', async () => {
      const body = { name: f.name.value.trim(), from_type: f.from.value || null, to_type: f.to.value || null, days: +f.days.value, words: f.words.value, category: f.cat.value, decides: !!r?.decides, enabled: r ? !!r.enabled : true }
      await api(r ? `/transfer-rules/${r.id}` : '/transfer-rules', { method: r ? 'PUT' : 'POST', body }); await app.refresh(); toast('Saved. Transfers were looked for again')
    })
  }
  return [h('div', { class: 'head' }, h('h1', {}, 'Rules'), tabs(app), h('span', { class: 'grow' }), h('button', { class: 'primary', onclick: () => form() }, 'New transfer rule')),
    h('p', { class: 'sub' }, 'These find money that only moved between your own accounts. The first one that fits wins. What you already answered stays as it is.'),
    list.map(r => h('article', { class: `rule two-col ${r.enabled ? '' : 'idle'}` }, h('div', {}, h('h2', {}, h('button', { class: 'link', onclick: () => form(r) }, r.name)), h('p', {}, `${r.says}. Category: `, h('b', { class: 'ink' }, r.category), '.'),
      h('div', { class: 'head counts' }, r.yes > 0 && badge('pass', `${r.yes} you agreed with`), r.open > 0 && (r.decides ? badge('pass', `${r.open} settled by it`) : h('button', { class: 'plainbtn', onclick: () => app.go('review', { tab: 'transfers' }) }, badge('review', `${r.open} waiting for you`))), !r.open && !r.yes && h('span', { class: 'sub' }, r.enabled ? 'Has found none' : 'Off'))),
      h('div', { class: 'ruleacts' }, h('label', {}, h('input', { type: 'checkbox', checked: !!r.enabled, onchange: e => save(r, { enabled: e.target.checked }, e.target.checked ? 'Rule on' : 'Rule off') }), ' On'),
        h('label', { title: 'On: what it finds counts as checked. Off: you are asked in Review' }, h('input', { type: 'checkbox', checked: !!r.decides, onchange: e => save(r, { decides: e.target.checked }, e.target.checked ? 'It settles what it finds' : 'You are asked again') }), ' Settle without asking'),
        h('button', { onclick: () => form(r) }, 'Edit'), h('button', { onclick: () => app.act(() => api(`/transfer-rules/${r.id}`, { method: 'DELETE' }), `Deleted ${r.name}`) }, 'Delete')))),
    h('section', {}, h('h2', {}, 'When only one side is here'), h('p', { class: 'sub' }, 'Money to or from a place that isn’t one of your accounts is recognized by its name, with ordinary category rules. These give a category that counts as a transfer or as saving.'),
      h('div', { class: 'scroll' }, h('table', {}, h('thead', {}, h('tr', {}, ['On', 'If', 'Then', 'Used'].map((x, n) => h('th', { class: n === 3 && 'r' }, x)))), h('tbody', {}, others.sort((a, b) => a.starter - b.starter || b.used - a.used).map(r => h('tr', { class: r.enabled ? '' : 'idle' },
        h('td', {}, h('input', { type: 'checkbox', 'aria-label': `${r.name} on`, checked: !!r.enabled, onchange: e => app.act(() => post(`/rules/${r.id}/enabled`, { yes: e.target.checked }), e.target.checked ? 'Rule on' : 'Rule off') })), h('td', {}, r.words), h('td', {}, h('button', { class: 'link', onclick: () => app.go('rule', { id: r.id }) }, r.category)), h('td', { class: 'r' }, r.starter ? r.used : r.belongs + r.matches)))))))]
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
  if (arg && (arg.id || arg.draft || arg.fresh)) {          // a redraw keeps the editor as it is
    const old = arg.id && all.find(r => r.id === arg.id)
    draft = old ? structuredClone(old) : { name: '', conditions: { op: 'all', of: [newLeaf('who')] }, expected: { mode: 'any' }, category: '', asset_id: null, decides: 0, enabled: 1, belong: [], exclude: [], ...structuredClone(arg.draft || {}) }
    delete arg.id; delete arg.draft; delete arg.fresh
  }
  if (!draft) return [h('p', {}, 'That rule is gone.')]
  const CHOICES = {
    way: [['out', 'out'], ['in', 'in']], receipt: [['yes', 'attached'], ['no', 'missing']], weekday: DAYS.map((d, n) => [n, d]), month: MONTHS.map((m, n) => [n + 1, m]),
    institution: app.status.institutions.map(i => [i.id, i.name]), account: [...app.status.accounts.map(a => [a.id, a.name]), [0, 'not set']], asset: [...app.status.assets.map(a => [a.id, a.name]), [0, 'nothing in particular']], document: sources.map(s => [s.id, s.name]),
  }
  const side = h('div', { class: 'preview' }), problem = h('p', { class: 'warn', role: 'alert' })
  let timer, turn = 0
  const changed = () => { clearTimeout(timer); timer = setTimeout(show, 250) }
  const tree = conditionEditor(FIELDS, CHOICES, draft.conditions, changed)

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
      draft = null; tab = 'category'; app.status = await api('/status'); await app.go('rules'); toast('Saved. Categories were worked out again.')
    } catch (e) { problem.textContent = e.message }
  }
  expectedBox(); show()
  return [h('div', { class: 'head' }, h('h1', {}, draft.id ? `${draft.starter ? 'Starter rule' : 'Rule'}: ${draft.name}` : 'New rule'), h('span', { class: 'grow' }), draft.id && h('button', { onclick: () => refine(app, draft, () => app.go('rule', { id: draft.id })) }, 'Refine'), h('button', { onclick: () => app.go('rules') }, 'Cancel'), h('button', { class: 'primary', onclick: save }, 'Save rule')), problem,
    draft.exclude?.length > 0 && !draft.id && h('p', { class: 'sub' }, `${draft.exclude.length} look exactly like ones you picked, so they were left out one by one.`),
    h('div', { class: 'ruleedit' }, h('div', {}, h('div', { class: 'fields' }, field('Name', 'r-n', name)), h('section', {}, h('h2', {}, 'If'), tree), h('section', {}, h('h2', {}, 'And the amount is'), exp),
      h('section', {}, h('h2', {}, 'Then'), h('div', { class: 'fields' }, field('Category', 'r-c', cat), app.status.assets.length ? field('For', 'r-f', what) : ''), h('p', {}, h('label', {}, sure, ' Count this as my choice, so these don’t show up in One by one')))), side)]
}

let shopWord = ''
const SAID = { choices: e => `Your last choice${e.choices > 1 ? ` (you chose ${e.choices} times)` : ''}${e.last ? `, on ${e.last}` : ''}`, yours: () => 'You set it here',
  off: () => 'Not used: you said so', general: () => 'Not used: the name says how money moved, not who it was' }

/** Every name the app uses your earlier choice for. Each can be changed, switched off or turned into a rule. */
async function shopsView(app, tabsEl) {
  const list = await api('/shops'), body = h('tbody'), find = h('input', { type: 'search', placeholder: 'Find, such as deposit', 'aria-label': 'Find a name', value: shopWord })
  const say = (e, change, said) => app.act(() => api('/shops', { method: 'PUT', body: { key: e.key, incoming: e.incoming, ...change } }), said)
  const draw = () => {
    const w = shopWord.trim().toLowerCase()
    body.replaceChildren(...list.filter(e => !w || `${e.key} ${e.example} ${e.category || ''}`.toLowerCase().includes(w)).map(e => {
      const cat = categorySelect(app, e.category || '', e.category ? null : 'Not used')
      cat.setAttribute('aria-label', `Category for ${e.key}`)
      cat.onchange = () => cat.value ? say(e, { category: cat.value }, `${e.example}: ${cat.value} from now on`) : say(e, { category: null }, `Stopped using a category for ${e.example}`)
      const rule = { name: e.example, category: e.category || e.chosen || '', conditions: { op: 'all', of: [{ field: 'who', test: 'shop', values: [e.key], not: false }, { field: 'way', test: 'is', values: [e.incoming ? 'in' : 'out'], not: false }] } }
      return h('tr', { class: e.category ? '' : 'idle' }, h('td', {}, h('b', {}, e.key), e.example.toLowerCase() !== e.key && h('div', { class: 'sub' }, `such as ${e.example}`)), h('td', {}, e.incoming ? 'in' : 'out'),
        h('td', {}, cat), h('td', { class: 'sub' }, SAID[e.state](e)), h('td', { class: 'r' }, e.used || ''),
        h('td', { class: 'nowrap' }, e.state === 'yours' || e.state === 'off' ? h('button', { onclick: () => say(e, { back: true }, `Back to your choices for ${e.example}`) }, e.chosen && !e.general ? 'Use my last choice' : 'Undo this') : '',
          e.category && h('button', { onclick: () => say(e, { category: null }, `Stopped using a category for ${e.example}`) }, 'Don’t use'), ' ',
          h('button', { onclick: () => app.go('rule', { draft: rule }) }, 'Make a rule')))
    }))
  }
  find.oninput = () => { shopWord = find.value; draw() }; draw()
  return [h('div', { class: 'head' }, h('h1', {}, 'Rules'), tabsEl),
    h('p', { class: 'sub' }, 'When you choose a category for one item, the app uses it for others with the same name and direction, unless a rule of yours fits first. ',
      'Here you can see each name it does that for, change the category, stop it, or turn it into a rule with more conditions. ',
      'Names that only say how money moved, such as “Mobile deposit” or “Zelle payment”, aren’t used unless you set a category here, because they cover unrelated items.'),
    h('div', { class: 'head' }, find),
    list.length ? h('div', { class: 'scroll' }, h('table', {}, h('thead', {}, h('tr', {}, ['Name', 'Money', 'Category', 'Based on', 'Used for', ''].map((t, n) => h('th', { class: n === 4 && 'r' }, t)))), body))
      : h('div', { class: 'empty' }, h('h1', {}, 'Nothing remembered yet'), h('p', {}, 'Choose a category for an item and its name shows up here.'))]
}
