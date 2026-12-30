// Shell: navigation, the prompt bar, uploads, keyboard.
import { $, api, h, post, toast } from './lib.js'
import { rulesView, ruleView } from './rules.js'
import { regularView } from './regular.js'
import { timeView } from './time.js'
import { addToQueue, addView, dropped, uploading } from './upload.js'
import { readRuleView } from './reading.js'
import { cryptoView } from './crypto.js'
import { investmentsView } from './investments.js'
import { aheadView } from './ahead.js'
import { planView } from './plan.js'
import { standingView } from './standing.js'
import { checkKey, checkView } from './check.js'
import { address, place } from './where.js'
import { move, nextUp, openItem } from './review.js'
import { pricesView } from './outlook.js'
import { purchasesView } from './receipts.js'
import { socialView } from './social.js'
import { placesView } from './place.js'
import { stepsView } from './steps.js'
import { retireView } from './retire.js'
import { pilesView } from './piles.js'
import { projectsView } from './things.js'
import { accountsView } from './accounts.js'
import { loanView } from './loan.js'
import { taxesView } from './taxes.js'
import { accountForm, assetForm, assetsView, categoriesView, documentsView, documentView, forecastView, historyView, ledgerView, notesView, searchView, settingsView, stepLevel, typeItem } from './views.js'

const VIEWS = { review: ['Review', checkView], standing: ['Where it stands', standingView], piles: ['Piles', pilesView], ledger: ['Ledger', ledgerView], accounts: ['Accounts', accountsView], plan: ['Plan', planView], ahead: ['Coming up', aheadView],
  forecast: ['Forecast', forecastView], investments: ['Investments', investmentsView], steps: ['Saving steps', stepsView], retire: ['Retirement', retireView], social: ['Social Security', socialView], purchases: ['Purchases', purchasesView], prices: ['Prices and tax', pricesView], crypto: ['Crypto', cryptoView], things: ['Car and house', assetsView], projects: ['Projects', projectsView], time: ['Time', timeView], places: [null, placesView],
  documents: ['Documents', documentsView], document: [null, documentView], loan: [null, loanView], taxes: [null, taxesView], rules: ['Rules', rulesView], rule: [null, ruleView], regular: [null, regularView], readrule: [null, readRuleView], categories: ['Categories', categoriesView], notes: ['Notes', notesView], decisions: ['Decisions', historyView], settings: ['Settings', settingsView], add: [null, addView], search: [null, searchView] }
const UNDER = { loan: 'accounts', taxes: 'prices', document: 'documents', rule: 'rules', regular: 'rules', readrule: 'rules', places: 'time' }       // which entry of the menu a page without one belongs to
let view = 'review', arg = null, turn = 0
const copy = what => { try { return structuredClone(what) } catch { return null } }      // a page may use up what it was given, so history keeps its own
const keepScroll = () => history.replaceState({ ...(history.state || { name: view, what: copy(arg) }), scroll: $('#main').scrollTop }, '')

const app = {
  status: null,
  fail: e => toast(e.message),
  async go(name, what = null) {
    const to = address(name, what), same = to === location.hash || name === view && what == null       // asking for the page that is open is no step
    if (!same) keepScroll()
    view = name; arg = what
    history[same ? 'replaceState' : 'pushState']({ name, what: copy(what) }, '', to)
    await app.redraw(); $('#main').scrollTop = 0
  },
  /** What this page shows now, for its address: called by pages that switch between parts of their own. */
  here(what) { history.replaceState({ ...history.state, name: view, what: copy(what) }, '', address(view, what)) },
  async redraw(settled) {                       // settled: the page has taken what it was given, and now shows something else
    if (settled) arg = null
    const mine = ++turn
    drawNav()
    try {
      const content = await VIEWS[view][1](app, arg)
      if (mine === turn) {
        $('#main').replaceChildren(...content.flat().filter(Boolean))
        document.title = `${$('#main h1')?.textContent || VIEWS[view][0] || 'Records'} · mono no aware`
      }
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
      if (view === 'review') { arg = next; history.replaceState({ name: view, what: copy(arg) }, '', address(view, arg)) }
      await app.refresh()
      toast(said, last && { label: 'Undo', run: () => app.undo(last.id) })
    } catch (e) { app.fail(e) }
  },
  async undo(id) { try { await post(`/decisions/${id}/undo`); if (view === 'review') arg = null; await app.refresh(); toast('Undone') } catch (e) { app.fail(e) } },
  addFiles: () => $('#files').click(),
  addFolder: () => $('#folder').click(),
  progress() { $('#add').textContent = uploading() ? `Adding ${uploading()}` : 'Add files'; if (view === 'add') app.redraw() },
  noteAbout() { const i = view === 'review' && openItem(); $('#about').textContent = i?.name ? `Note on ${i.name}` : 'Note' },
}

function drawNav() {
  $('#owner').textContent = app.status.owner; $('#add').textContent = uploading() ? `Adding ${uploading()}` : 'Add files'
  $('#nav').replaceChildren(...Object.entries(VIEWS).filter(([, v]) => v[0]).map(([k, [label]]) => h('a', { href: '#' + k, 'aria-current': (k === view || k === UNDER[view]) && 'page', onclick: e => { if (e.ctrlKey || e.metaKey || e.shiftKey) return; e.preventDefault(); app.go(k) } }, label, k === 'review' && app.status.new + app.status.look > 0 && h('span', { class: 'n', title: `${app.status.new} new to check, ${app.status.look} need a look` }, app.status.new + app.status.look))))
}

// Uploads
$('#files').onchange = e => { const f = [...e.target.files]; e.target.value = ''; if (f.length) addToQueue(app, f) }
$('#folder').onchange = e => { const f = [...e.target.files]; e.target.value = ''; if (f.length) addToQueue(app, f, true) }
$('#add').onclick = () => app.go('add')
let depth = 0
const hasFiles = e => e.dataTransfer?.types.includes('Files')
addEventListener('dragenter', e => { if (hasFiles(e)) { depth++; $('#drop').hidden = false } })
addEventListener('dragleave', e => { if (hasFiles(e) && --depth <= 0) { depth = 0; $('#drop').hidden = true } })
addEventListener('dragover', e => hasFiles(e) && e.preventDefault())
addEventListener('drop', e => { if (!hasFiles(e)) return; e.preventDefault(); depth = 0; $('#drop').hidden = true; dropped(e.dataTransfer).then(([f, folder]) => f.length && addToQueue(app, f, folder)).catch(app.fail) })

// Prompt bar
const line = $('#line'), menu = $('#commands'); let at = 0
const COMMANDS = [...Object.entries(VIEWS).filter(([, v]) => v[0]).map(([k, [label]]) => ['/' + k, `Go to ${label}`, () => app.go(k)]),
  ['/add', 'Add files', () => app.go('add')], ['/type', 'Type in a purchase or income', () => typeItem(app)], ['/account', 'Add an account', () => accountForm(app)], ['/car', 'Add a car, house or other thing', () => assetForm(app)],
  ['/taxes', 'Sum up a year for taxes', () => app.go('taxes')], ['/find', 'Search everything, as in /find coffee', t => t ? app.go('search', t) : toast('Write what to look for after /find.')]]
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
  if (view === 'ledger' && '[]'.includes(e.key) && stepLevel(e.key === ']' ? 1 : -1)) return app.redraw(true)
  if (view !== 'review' || checkKey(e)) return
  if (e.key === 'j') move(1); else if (e.key === 'k') move(-1); else if ('csx'.includes(e.key)) $(`.open [data-key=${e.key}]:not([disabled])`)?.click()
})

addEventListener('popstate', async e => {
  if ($('#dialog').open) $('#dialog').close()
  const s = e.state;
  [view, arg] = s && VIEWS[s.name] ? [s.name, copy(s.what)] : place(location.hash, Object.keys(VIEWS))
  await app.redraw(); $('#main').scrollTop = s?.scroll || 0
});
[view, arg] = place(location.hash, Object.keys(VIEWS))
app.refresh().then(async () => {
  post('/expectations/record').catch(() => {})      // keeps what is expected now, to compare with later
  if (!app.status.prices_due) return
  try { await post('/crypto/lookup'); app.status.prices_due = false; if (view === 'crypto') app.redraw() } catch { /* offline: the last prices stay */ }
}).catch(app.fail)
