// Shell: navigation, the prompt bar, uploads, keyboard.
import { $, api, ask, field, h, pick, post, toast } from './lib.js'
import { sortKey, sortView } from './sort.js'
import { move, nextUp, openItem, reviewView } from './review.js'
import { accountForm, accountsView, assetForm, assetsView, categoriesView, documentsView, documentView, forecastView, historyView, ledgerView, notesView, placesView, searchView, settingsView, stepLevel, typeItem } from './views.js'

const VIEWS = { review: ['Review', reviewView], sort: ['One by one', sortView], ledger: ['Ledger', ledgerView], accounts: ['Accounts', accountsView], things: ['Car and house', assetsView], places: ['Places', placesView],
  forecast: ['Forecast', forecastView], documents: ['Documents', documentsView], document: [null, documentView], categories: ['Categories', categoriesView], notes: ['Notes', notesView], decisions: ['Decisions', historyView], settings: ['Settings', settingsView], search: [null, searchView] }
let view = 'review', arg = null, turn = 0

const app = {
  status: null,
  fail: e => toast(e.message),
  async go(name, what = null) {
    view = name; arg = what
    if (VIEWS[name][0]) history.replaceState(null, '', '#' + name)
    await app.redraw(); $('#main').scrollTop = 0
  },
  async redraw() {
    const mine = ++turn
    drawNav()
    try {
      const content = await VIEWS[view][1](app, arg)
      if (mine === turn) $('#main').replaceChildren(...content.flat().filter(Boolean))
    } catch (e) { if (mine === turn) app.fail(e) }
    app.noteAbout()
  },
  async refresh() { app.status = await api('/status'); await app.redraw() },
  /** Run a decision, then move to the next thing. Every one can be undone from the toast. */
  async act(run, said, after, stay) {
    const next = stay || nextUp()
    try {
      await run(); after?.()
      const last = (await api('/decisions'))[0]
      if (view === 'review') arg = next
      await app.refresh()
      toast(said, last && { label: 'Undo', run: () => app.undo(last.id) })
    } catch (e) { app.fail(e) }
  },
  async undo(id) { try { await post(`/decisions/${id}/undo`); arg = null; await app.refresh(); toast('Undone') } catch (e) { app.fail(e) } },
  addFiles: () => $('#files').click(),
  noteAbout() { const i = view === 'review' && openItem(); $('#about').textContent = i?.name ? `Note on ${i.name}` : 'Note' },
}

function drawNav() {
  const hidden = k => k === 'places' && !app.status.prefs.location
  $('#owner').textContent = app.status.owner
  $('#nav').replaceChildren(...Object.entries(VIEWS).filter(([k, v]) => v[0] && !hidden(k)).map(([k, [label]]) => h('button', { 'aria-current': k === view && 'page', onclick: () => app.go(k) }, label, k === 'review' && app.status.waiting > 0 && h('span', { class: 'n', title: 'waiting for you' }, app.status.waiting), k === 'sort' && app.status.to_sort > 0 && h('span', { class: 'n', title: 'need a category' }, app.status.to_sort))))
}

// Uploads
function choose(files) {
  if (!files.length) return
  const account = pick(app.status.accounts, '', 'Work it out from the file'), asset = pick(app.status.assets, '', 'Nothing in particular')
  ask(files.length === 1 ? `Add ${files[0].name}` : `Add ${files.length} files`, [h('p', {}, 'Everything read from these starts unconfirmed. Anything already here is recognised and not added again.'), h('div', { class: 'fields' }, field('Account', 'u-a', account), field('For', 'u-f', asset)), h('p', { class: 'sub' }, 'CSV files and most statements don’t name their account. You can also choose it afterwards.')], 'Add', async () => {
    const form = new FormData(); [...files].forEach(f => form.append('files', f))
    if (account.value) form.append('account_id', account.value)
    if (asset.value) form.append('asset_id', asset.value)
    toast('Reading…')
    const results = await api('/sources', { method: 'POST', form }); arg = null; await app.refresh(); report(results)
  })
}
function accountFor(r) {
  const acct = pick(app.status.accounts, '', 'Which account is it?')
  acct.setAttribute('aria-label', `Account for ${r.name}`)
  acct.onchange = async () => { if (!acct.value) return; try { await api(`/sources/${r.source_id}`, { method: 'PATCH', body: { account_id: +acct.value } }); await app.refresh(); toast(`${r.name} is in the account now`) } catch (e) { app.fail(e) } }
  return h('div', {}, app.status.accounts.length ? acct : h('span', { class: 'warn' }, 'Add an account, then choose it on this document’s page.'))
}
function report(results) {
  const say = r => r.error || r.message || [r.new && `${r.new} new`, r.matched && `${r.matched} matched to items you had`, r.trips && `${r.trips} trip(s)`].filter(Boolean).join(', ') || (r.status === 'read' ? 'Kept, nothing to extract' : '')
  $('#toast').replaceChildren()
  setTimeout(() => ask('Added', h('ul', {}, results.map(r => h('li', {}, h('b', {}, r.name), ': ', say(r), r.note && h('div', { class: 'sub' }, r.note), r.needs_account && accountFor(r)))), 'Review now', () => app.go('review')), 0)
}
$('#files').onchange = e => { choose([...e.target.files]); e.target.value = '' }
$('#add').onclick = app.addFiles
let depth = 0
const hasFiles = e => e.dataTransfer?.types.includes('Files')
addEventListener('dragenter', e => { if (hasFiles(e)) { depth++; $('#drop').hidden = false } })
addEventListener('dragleave', e => { if (hasFiles(e) && --depth <= 0) { depth = 0; $('#drop').hidden = true } })
addEventListener('dragover', e => hasFiles(e) && e.preventDefault())
addEventListener('drop', e => { if (!hasFiles(e)) return; e.preventDefault(); depth = 0; $('#drop').hidden = true; choose([...e.dataTransfer.files]) })

// Prompt bar
const line = $('#line'), menu = $('#commands'); let at = 0
const COMMANDS = [...Object.entries(VIEWS).filter(([, v]) => v[0]).map(([k, [label]]) => ['/' + k, `Go to ${label}`, () => app.go(k)]),
  ['/add', 'Add files', app.addFiles], ['/type', 'Type in a purchase or income', () => typeItem(app)], ['/account', 'Add an account', () => accountForm(app)], ['/car', 'Add a car, house or other thing', () => assetForm(app)],
  ['/find', 'Search everything, as in /find coffee', t => t ? app.go('search', t) : toast('Write what to look for after /find.')]]
const matching = () => { const word = line.value.split(' ')[0].toLowerCase(); return line.value.startsWith('/') ? COMMANDS.filter(c => c[0].startsWith(word)) : [] }
function drawMenu() {
  const list = matching(); at = Math.max(0, Math.min(at, list.length - 1)); menu.hidden = !list.length
  menu.replaceChildren(...list.map((c, i) => h('div', { role: 'option', 'aria-selected': String(i === at), onmousedown: e => { e.preventDefault(); run(c) } }, h('b', {}, c[0]), c[1])))
}
function run(c) {
  const rest = line.value.split(' ').slice(1).join(' ').trim()
  if (c[0] === '/find' && !rest) { line.value = '/find '; return drawMenu() }
  line.value = ''; menu.hidden = true; line.blur(); c[2](rest)
}
line.oninput = () => { at = 0; drawMenu() }
line.onblur = () => { menu.hidden = true }
line.onkeydown = e => {
  if (e.key === 'Escape') { line.value = ''; menu.hidden = true; line.blur() }
  if (!menu.hidden && (e.key === 'ArrowDown' || e.key === 'ArrowUp')) { e.preventDefault(); at += e.key === 'ArrowDown' ? 1 : -1; drawMenu() }
}
$('#prompt').onsubmit = async e => {
  e.preventDefault(); const text = line.value.trim(); if (!text) return
  if (text.startsWith('/')) { const c = matching()[at]; return c ? run(c) : toast(`No command called ${text.split(' ')[0]}.`) }
  const item = view === 'review' && openItem()
  try { await post('/observations', { text, item_id: item?.id || null }); line.value = ''; toast(item?.name ? `Note added to ${item.name}` : 'Note saved'); if (view === 'notes' || item) { if (item) arg = { kind: 'item', id: item.id }; app.redraw() } } catch (x) { app.fail(x) }
}

addEventListener('keydown', e => {
  if ((e.ctrlKey || e.metaKey) && e.key === 'k') { e.preventDefault(); line.value = '/'; line.focus(); at = 0; return drawMenu() }
  if (e.ctrlKey || e.metaKey || e.altKey || $('#dialog').open || /^(INPUT|SELECT|TEXTAREA)$/.test(e.target.tagName)) return
  if (e.key === '/') { e.preventDefault(); line.value = '/'; line.focus(); return drawMenu() }
  if (view === 'ledger' && '[]'.includes(e.key) && stepLevel(e.key === ']' ? 1 : -1)) return app.redraw()
  if (view === 'sort') return sortKey(e)
  if (view !== 'review') return
  if (e.key === 'j') move(1); else if (e.key === 'k') move(-1); else if ('csx'.includes(e.key)) $(`.open [data-key=${e.key}]:not([disabled])`)?.click()
})

view = VIEWS[location.hash.slice(1)]?.[0] ? location.hash.slice(1) : 'review'
app.refresh().catch(app.fail)
