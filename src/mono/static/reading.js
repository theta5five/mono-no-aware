// Rules for reading documents: the list, the editor with a trial on documents already here, and reading again.
import { conditionEditor, gaps, IS, leafOf, pickOf, RANGE, strip, TEXTS } from './conditions.js'
import { openTab } from './rules.js'
import { api, field, h, institutionInput, pick, plain, post, toast } from './lib.js'

const ROW = { row: ['The line', TEXTS, 'text'], heading: ['The heading above it', TEXTS, 'text'], table: ['The table’s title', TEXTS, 'text'], table_kind: ['Kind of table', IS, 'choice'], amount: ['Amount', [...RANGE, ['exact', 'is exactly', 'isn’t exactly']], 'money'], institution: ['Institution', IS, 'choice'], kind: ['Kind of account', IS, 'choice'] }
const DOCUMENT = { page: ['The document', TEXTS, 'text'], part: ['The account’s part', TEXTS, 'text'], file: ['The file name', TEXTS, 'text'] }
const DOES = [['skip', 'it isn’t a transaction'], ['in', 'money comes in'], ['out', 'money goes out'], ['keep', 'read it as usual, whatever later rules say'], ['belongs', 'the document is from this institution or account']]
const list = names => names.length > 3 ? `${names.slice(0, 3).join(', ')} and ${names.length - 3} more` : names.join(', ')

/** Read documents again, one by one. */
export async function again(app, files) {
  let changed = 0, failed = 0
  for (const [n, s] of files.entries()) { toast(`Reading ${s.name} again${files.length > 1 ? ` (${n + 1} of ${files.length})` : ''}…`); try { const r = await post(`/sources/${s.id}/reread`); changed += r.replaced + r.new + r.matched + r.gone } catch (e) { failed++; if (files.length === 1) return app.fail(e) } }
  await app.refresh(); toast([changed ? `${changed} entries changed. Nothing you confirmed was altered.` : 'Read again. No entries changed.', failed && `${failed} couldn’t be read.`].filter(Boolean).join(' '))
}
const concerned = async (app, ids) => { if (!ids.length) return app.refresh(); const all = await api('/sources'); return again(app, all.filter(s => ids.includes(s.id))) }
const run = async (app, action) => { try { const r = await action(); await app.refresh(); await concerned(app, r.again) } catch (e) { app.fail(e) } }

export async function readingView(app, tabs) {
  const every = await api('/reading-rules'), mine = every.filter(r => !r.starter), starters = every.filter(r => r.starter)
  const edit = r => app.go('readrule', { id: r.id }), drop = r => run(app, () => api(`/reading-rules/${r.id}`, { method: 'DELETE' })), act = (r, path, body) => run(app, () => post(`/reading-rules/${r.id}/${path}`, body))
  const on = r => h('input', { type: 'checkbox', 'aria-label': `${r.name} on`, checked: !!r.enabled, onchange: e => act(r, 'enabled', { yes: e.target.checked }) })
  const used = r => r.used ? `Used on ${r.used} ${r.does === 'belongs' ? 'account' : 'line'}${r.used === 1 ? '' : 's'} in ${r.documents} document${r.documents === 1 ? '' : 's'}` : r.does === 'belongs' ? 'No document has needed it yet' : 'Not used so far'
  return [h('div', { class: 'head' }, h('h1', {}, 'Rules'), tabs, h('span', { class: 'grow' }), h('button', { class: 'primary', onclick: () => app.go('readrule', { fresh: true }) }, 'New reading rule')),
    h('p', { class: 'sub' }, 'These help read PDF and text statements: which lines aren’t transactions, which way money went, and whose statement it is. The first one that fits wins. A printed sign or running balance is always believed over a rule.'),
    mine.length ? mine.map((r, n) => h('article', { class: `rule ${r.enabled ? '' : 'idle'}` },
      h('div', { class: 'order' }, h('button', { disabled: n === 0, 'aria-label': `Move ${r.name} up`, onclick: () => act(r, 'move', { by: -1 }) }, '↑'), h('button', { disabled: n === mine.length - 1, 'aria-label': `Move ${r.name} down`, onclick: () => act(r, 'move', { by: 1 }) }, '↓')),
      h('div', {}, h('h2', {}, h('button', { class: 'link', onclick: () => edit(r) }, r.name)), h('p', {}, 'If ', r.words, ', then ', h('b', { class: 'ink' }, r.then), '.'), h('p', { class: 'sub' }, used(r) + '.')),
      h('div', { class: 'ruleacts' }, h('label', {}, on(r), ' On'), h('button', { onclick: () => edit(r) }, 'Edit'), h('button', { onclick: async () => { try { const c = await post(`/reading-rules/${r.id}/duplicate`); toast('Copied. It stays off until you turn it on.'); app.go('readrule', { id: c.id }) } catch (e) { app.fail(e) } } }, 'Duplicate'), h('button', { onclick: () => drop(r) }, 'Delete'))))
      : h('div', { class: 'empty' }, h('h1', {}, 'No reading rules of your own yet'), h('p', {}, 'Start one here. Or open a document, click a line and choose “Make a rule for lines like this”, or choose “Recognize this account by a rule” under its account.')),
    starters.length > 0 && h('section', { class: 'starters' }, h('h2', {}, 'Starter rules'), h('p', { class: 'sub' }, 'These came with the app and are tried after your own. Change, switch off or delete any of them.'),
      h('div', { class: 'scroll' }, h('table', {}, h('thead', {}, h('tr', {}, ['On', 'Name', 'Then', 'Used', ''].map(t => h('th', {}, t)))), h('tbody', {}, starters.map(r => h('tr', { class: r.enabled ? '' : 'idle' }, h('td', {}, on(r)), h('td', {}, h('button', { class: 'link', onclick: () => edit(r) }, r.name)), h('td', {}, r.then), h('td', { class: 'sub' }, r.used ? `${r.used} in ${r.documents} doc${r.documents === 1 ? '' : 's'}` : ''),
        h('td', { class: 'nowrap' }, h('button', { onclick: () => edit(r) }, 'Edit'), ' ', h('button', { onclick: () => drop(r) }, 'Delete'))))))))]
}

let draft = null               // kept while the editor is open
export async function readRuleView(app, arg) {
  if (arg) {
    const bank = id => app.status.institutions.find(i => i.id === id)?.name || ''
    const old = arg.id ? (await api('/reading-rules')).find(r => r.id === arg.id) : arg.source_id ? await post('/reading-rules/draft', { source_id: arg.source_id, line: arg.line ?? null, section: arg.section ?? null }) : arg.fresh ? { name: '', does: 'skip', conditions: { op: 'all', of: [leafOf(ROW)] }, enabled: 1 } : null
    if (old) draft = { ...structuredClone(old), institution: bank(old.institution_id), from: arg.source_id }
    else if (arg.id) draft = null
    for (const k of Object.keys(arg)) delete arg[k]
  }
  if (!draft) return [h('p', {}, 'That rule is gone.')]
  const CHOICES = { institution: app.status.institutions.map(i => [i.id, i.name]), kind: [['checking', 'checking'], ['savings', 'savings'], ['credit', 'credit card'], ['loan', 'loan']], table_kind: app.status.table_kinds }
  const side = h('div', { class: 'preview' }), problem = h('p', { class: 'warn', role: 'alert' }), tree = h('div'), whose = h('div')
  let timer, turn = 0
  const changed = () => { clearTimeout(timer); timer = setTimeout(show, 300) }
  const conditions = () => tree.replaceChildren(conditionEditor(draft.does === 'belongs' ? DOCUMENT : ROW, CHOICES, draft.conditions, changed))
  const does = pickOf(DOES, draft.does, v => {
    if ((v === 'belongs') !== (draft.does === 'belongs')) draft.conditions = { op: 'all', of: [leafOf(v === 'belongs' ? DOCUMENT : ROW)] }
    draft.does = v; conditions(); owner(); changed()
  }, 'What the rule does')
  function owner() {
    if (draft.does !== 'belongs') return whose.replaceChildren()
    const [inst, names] = institutionInput(app, draft.institution, 'Leave as it is'), acct = pick(app.status.accounts, draft.account_id, 'Leave as it is')
    inst.onchange = () => { draft.institution = inst.value.trim(); changed() }; acct.onchange = () => { draft.account_id = +acct.value || null; changed() }
    whose.replaceChildren(h('div', { class: 'fields' }, names, field('Institution', 'q-i', inst), field('Account', 'q-a', acct)), h('p', { class: 'sub' }, 'Documents where you chose the institution or account yourself stay as they are.'))
  }
  const body = () => ({ id: draft.id ?? null, name: draft.name.trim() || 'New rule', does: draft.does, conditions: strip(draft.conditions), institution: draft.institution || null, account_id: draft.does === 'belongs' ? draft.account_id || null : null, enabled: !!draft.enabled })
  async function show() {
    const mine = ++turn, heading = h('h2', {}, 'In documents you already have')
    problem.textContent = ''
    if (gaps(draft.conditions) || (draft.does === 'belongs' && !draft.institution && !draft.account_id)) return side.replaceChildren(heading, h('p', { class: 'sub' }, 'Fill in each part to see what the rule fits.'))
    try {
      const p = await post('/reading-rules/preview', body())
      if (mine !== turn) return
      const cur = app.status.currency, open = m => h('button', { class: 'link', onclick: () => app.go('document', m.source_id) }, m.name)
      side.replaceChildren(heading, h('p', {}, 'If ', p.words, ', then ', h('b', { class: 'ink' }, p.then), '.'),
        p.worse.length ? h('p', { class: 'warn' }, `${p.worse.length} statement${p.worse.length > 1 ? 's' : ''} would stop adding up: ${list(p.worse)}. The rule probably fits too much.`) : '',
        p.better.length ? h('p', { class: 'goodtext' }, `${p.better.length} statement${p.better.length > 1 ? 's' : ''} would add up that ${p.better.length > 1 ? 'don’t' : 'doesn’t'} now: ${list(p.better)}.`) : '',
        p.count ? h('p', { class: 'sub' }, `It fits ${p.count} ${draft.does === 'belongs' ? 'account' : 'line'}${p.count === 1 ? '' : 's'} in ${p.documents} document${p.documents === 1 ? '' : 's'}.`) : h('p', { class: 'sub' }, 'It fits nothing so far. It will still apply to files you add later.'),
        p.matches.length ? h('table', {}, h('tbody', {}, p.matches.map(m => draft.does === 'belongs'
          ? h('tr', {}, h('td', {}, open(m), m.text && h('div', { class: 'sub' }, m.text)), h('td', {}, m.kept ? `Stays ${m.now}, as you chose` : m.now === m.then ? `Already ${m.now}` : `${m.now} becomes ${m.then}`))
          : h('tr', {}, h('td', { class: 'nowrap' }, m.date), h('td', {}, m.text, h('div', { class: 'sub' }, open(m), m.heading && `, under “${m.heading}”`)), h('td', { class: 'r' }, plain(m.amount, cur)))))) : '')
    } catch (e) { if (mine === turn) problem.textContent = e.message }
  }
  const name = h('input', { value: draft.name, placeholder: draft.does === 'belongs' ? 'Everyday account statements' : 'Credit limit line', maxlength: 120 }); name.oninput = () => { draft.name = name.value }
  const back = () => { const from = draft?.from; draft = null; openTab('reading'); return from ? app.go('document', from) : app.go('rules') }
  const save = async () => {
    try {
      if (!draft.name.trim()) throw new Error('Give the rule a name.')
      if (gaps(draft.conditions)) throw new Error('Fill in each condition, or remove it.')
      const { id, ...rest } = body(), r = id ? await api(`/reading-rules/${id}`, { method: 'PUT', body: rest }) : await post('/reading-rules', rest)
      app.status = await api('/status'); await back()
      r.again.length ? await concerned(app, r.again) : toast('Saved')
    } catch (e) { problem.textContent = e.message }
  }
  conditions(); owner(); show()
  return [h('div', { class: 'head' }, h('h1', {}, draft.id ? `${draft.starter ? 'Starter rule' : 'Reading rule'}: ${draft.name}` : 'New reading rule'), h('span', { class: 'grow' }), h('button', { onclick: back }, 'Cancel'), h('button', { class: 'primary', onclick: save }, 'Save rule')), problem,
    h('div', { class: 'ruleedit' }, h('div', {}, h('div', { class: 'fields' }, field('Name', 'q-n', name)), h('section', {}, h('h2', {}, 'If'), tree), h('section', {}, h('h2', {}, 'Then'), does, whose)), side)]
}
