// Adding files, one after another, so each shows how it went and one bad file can't stop the rest.
// The queue lives here, not on the page: you can look around the app while it works.
import { badge } from './rules.js'
import { accountForm } from './views.js'
import { api, field, h, institutionInput, pick, post, toast } from './lib.js'

const READS = /\.(csv|tsv|ofx|qfx|qbo|pdf|jpe?g|png|heic|heif|webp|tiff?|gpx|json|txt)$/i
const q = { files: [], institution: '', asset: '', running: false, stop: false, skipped: 0 }
const left = () => q.files.filter(f => f.state === 'waiting')
export const uploading = () => q.running ? `${q.files.filter(f => ['done', 'failed'].includes(f.state)).length + 1} of ${q.files.length}` : ''
addEventListener('beforeunload', e => { if (q.running) e.preventDefault() })

/** Put files on the list. From a folder, only kinds the app can read; picked by hand, anything. */
export function addToQueue(app, files, fromFolder) {
  const all = [...files], fit = fromFolder ? all.filter(f => READS.test(f.name) && !f.name.startsWith('.')) : all
  if (!q.running && !left().length) { q.files = q.files.filter(f => f.state === 'failed'); q.skipped = 0; q.institution = ''; q.asset = '' }
  q.skipped += all.length - fit.length
  const same = f => q.files.some(o => o.state === 'waiting' && o.file.name === f.name && o.file.size === f.size && o.file.lastModified === f.lastModified)
  q.files.push(...fit.filter(f => !same(f)).map(file => ({ file, state: 'waiting', institution: null })))
  if (!fit.length && all.length) toast('Nothing in that folder can be read.')
  app.go('add')
}

/** Files from a drop, looking inside any folders. */
export async function dropped(transfer) {
  const entries = [...transfer.items].map(i => i.webkitGetAsEntry?.()).filter(Boolean), plain = [...transfer.files]      // both must be read before any await
  if (!entries.some(e => e.isDirectory)) return [plain, false]
  const found = [], open = async e => {
    if (e.isFile) return found.push(await new Promise((ok, no) => e.file(ok, no)))
    const reader = e.createReader()
    for (let part; (part = await new Promise((ok, no) => reader.readEntries(ok, no))).length;) for (const x of part) await open(x)      // given in portions
  }
  for (const e of entries) await open(e)
  return [found, true]
}

async function start(app) {
  if (q.running) return
  q.running = true; q.stop = false
  try {
    for (let f; !q.stop && (f = left()[0]);) {
      f.state = 'reading'; app.progress()
      const form = new FormData(), bank = (f.institution ?? q.institution).trim()
      f.institution = bank || null      // kept, so a second try uses the same one
      form.append('files', f.file)
      if (bank) form.append('institution', bank)
      if (q.asset) form.append('asset_id', q.asset)
      try { f.result = (await api('/sources', { method: 'POST', form }))[0]; f.state = f.result.error ? 'failed' : 'done' } catch (e) { f.result = { error: e.message }; f.state = 'failed' }
    }
  } finally { q.running = false }
  await app.refresh()
  const bad = q.files.filter(f => f.state === 'failed').length
  toast(q.stop ? 'Stopped. The rest are still on the list.' : bad ? `Done, but ${bad} couldn't be added` : 'All files added')
}

const unread = f => f.state === 'done' && !f.result.duplicate && f.result.status === 'unread'
const says = r => r.error || (r.ignored ? 'On your “don’t add again” list' : r.duplicate ? 'You already had this one' : [r.new && `${r.new} new`, r.matched && `${r.matched} matched to items you had`, r.trips && `${r.trips} trip(s)`].filter(Boolean).join(', ') || (r.status === 'read' ? 'Kept, nothing to extract' : 'Kept, but it couldn’t be read'))
const look = f => f.state === 'waiting' ? badge('none', 'Waiting') : f.state === 'reading' ? badge('review', 'Reading…') : f.state === 'failed' ? badge('fail', 'Failed') : unread(f) ? badge('fail', 'Can’t read it') : f.result.duplicate ? badge('none', 'Already here') : f.result.needs.length ? badge('review', 'Needs account') : badge('pass', 'Added')

export async function addView(app) {
  const waiting = left(), over = !q.running && !waiting.length && q.files.length > 0, done = q.files.filter(f => f.state === 'done')
  const buttons = [h('button', { onclick: app.addFiles }, q.files.length ? 'Add more files' : 'Choose files'), h('button', { onclick: app.addFolder }, 'Choose a folder')]
  if (!q.files.length) return [h('div', { class: 'empty' }, h('h1', {}, 'Add files'), h('p', {}, 'Choose as many as you like, or drop files or whole folders anywhere on this page. Copies are kept here; your own files aren’t touched.'), h('div', { class: 'head' }, buttons))]
  const [bank] = institutionInput(app, q.institution, 'Work it out from each file'), asset = pick(app.status.assets, q.asset, 'Nothing in particular')
  bank.onchange = () => { q.institution = bank.value; app.redraw() }; asset.onchange = () => { q.asset = asset.value }
  const finished = q.files.length - waiting.length - (q.running ? 1 : 0), bar = h('i')
  bar.style.width = `${finished / q.files.length * 100}%`
  return [h('div', { class: 'head' }, h('h1', {}, q.running ? `Reading ${finished + 1} of ${q.files.length}` : over ? 'Added' : `Add ${waiting.length} file${waiting.length === 1 ? '' : 's'}`), h('span', { class: 'grow' }), buttons,
      q.running ? h('button', { onclick: () => { q.stop = true; toast('Stopping after this file') } }, 'Stop') : over ? [h('button', { onclick: () => { q.files = []; q.skipped = 0; app.redraw() } }, 'Clear list'), h('button', { class: 'primary', onclick: () => app.go('review') }, 'Review now')] : h('button', { class: 'primary', onclick: () => start(app) }, `Add ${waiting.length === 1 ? 'it' : `all ${waiting.length}`}`)),
    finished > 0 && h('div', { class: 'meter wide-meter', role: 'progressbar', 'aria-valuenow': finished, 'aria-valuemax': q.files.length, 'aria-label': 'Files read' }, bar),
    over && h('p', {}, [`${done.filter(f => !f.result.duplicate && !unread(f)).length} added`, done.some(unread) && `${done.filter(unread).length} kept but not readable`, done.some(f => f.result.duplicate) && `${done.filter(f => f.result.duplicate).length} you already had`, q.files.some(f => f.state === 'failed') && `${q.files.filter(f => f.state === 'failed').length} failed`].filter(Boolean).join(', ') + '.'),
    q.skipped > 0 && h('p', { class: 'sub' }, `${q.skipped} file(s) in the folder were skipped, because the app can’t read that kind.`),
    waiting.length > 0 && !q.running && h('div', { class: 'fields' }, field('Institution', 'u-i', bank), app.status.assets.length ? field('For', 'u-f', asset) : ''),
    waiting.length > 1 && !q.running && h('p', { class: 'sub' }, 'The institution is for all files that don’t have their own below. To give several files another one, tick them (Shift-click for a range) and set it on any of them. Nothing counts until it is confirmed or proven, and files you already have aren’t added twice.'),
    groups(app), !q.running && q.files.some(f => f.state === 'failed') && h('p', {}, h('button', { onclick: () => { q.files.forEach(f => { if (f.state === 'failed') { f.state = 'waiting'; f.result = null } }); start(app) } }, 'Try the failed ones again')),
    h('div', { class: 'scroll' }, h('table', {}, h('thead', {}, h('tr', {}, ['Status', 'File', 'Institution', 'What happened', ''].map(t => h('th', {}, t)))), h('tbody', {}, q.files.map(f => {
      const r = f.result, open = r?.source_id && (() => app.go('document', r.source_id))
      let own = r?.institution || ''
      if (f.state === 'waiting' && !q.running) { [own] = institutionInput(app, f.institution ?? '', q.institution || 'Work it out'); own.id = `u-${q.files.indexOf(f)}`; own.setAttribute('aria-label', `Institution for ${f.file.name}`); own.onchange = () => { const v = own.value.trim() || null; (f.tick ? q.files.filter(x => x.tick && x.state === 'waiting') : [f]).forEach(x => { x.institution = v }); if (f.tick) { q.files.forEach(x => { x.tick = false }); app.redraw() } } }
      const tick = f.state === 'waiting' && !q.running && q.files.length > 1 && h('input', { type: 'checkbox', 'aria-label': `Tick ${f.file.name}`, checked: !!f.tick, onclick: e => { const k = q.files.indexOf(f), from = q.files.findIndex(x => x.last); if (e.shiftKey && from >= 0) { for (let n = Math.min(k, from); n <= Math.max(k, from); n++) q.files[n].tick = e.target.checked; setTimeout(() => app.redraw()) } else f.tick = e.target.checked; q.files.forEach(x => { x.last = x === f }) } })
      return h('tr', {}, h('td', { class: 'nowrap' }, tick, tick && ' ', look(f)), h('td', {}, open ? h('button', { class: 'link', onclick: open }, f.file.name) : f.file.name), h('td', {}, own), h('td', {}, r && says(r), r?.note && !r.duplicate && h('div', { class: 'sub' }, r.note)),
        h('td', {}, f.state === 'waiting' && h('button', { class: 'link', 'aria-label': `Take ${f.file.name} off the list`, onclick: () => { q.files.splice(q.files.indexOf(f), 1); app.redraw() } }, 'Take off')))
    }))))]
}

/** Files that seem to be about the same account, so it is chosen once. */
function groups(app) {
  if (q.running) return null
  const found = new Map()
  for (const f of q.files) for (const n of f.result?.needs || []) { const k = [f.result.institution || '', n.label, n.last4 || ''].join('|'); found.has(k) || found.set(k, { ...n, institution: f.result.institution, parts: [] }); found.get(k).parts.push({ source_id: f.result.source_id, section: n.key, name: f.file.name, f, n }) }
  if (!found.size) return null
  return h('section', { class: 'needs' }, h('h2', {}, 'Which accounts are these?'), [...found.values()].map(g => {
    const ticks = g.parts.map(p => h('input', { type: 'checkbox', checked: true, 'aria-label': p.name })), title = [g.institution, g.label].filter(Boolean).join(' ')
    const acct = pick([...app.status.accounts.map(a => ({ id: a.id, name: a.institution && !a.name.includes(a.institution) ? `${a.name} (${a.institution})` : a.name })), { id: 'new', name: `Add “${g.label}”…` }], '', 'Choose an account')
    acct.setAttribute('aria-label', `Account for ${title}`)
    const put = async account => {
      const parts = g.parts.filter((_, k) => ticks[k].checked)
      if (!parts.length) return toast('Tick at least one file.')
      toast('Working…')
      const r = await post('/sources/accounts', { account_id: +account, documents: parts.map(({ source_id, section }) => ({ source_id, section })) })
      for (const f of q.files) if (f.result?.source_id) f.result.needs = r.needs[f.result.source_id] ?? f.result.needs      // others may have followed
      await app.refresh(); toast(`${parts.length} file${parts.length > 1 ? 's' : ''} placed`)
    }
    acct.onchange = async () => {
      if (!acct.value) return
      if (acct.value !== 'new') return put(acct.value).catch(app.fail)
      acct.value = ''
      accountForm(app, { name: g.label, institution: g.institution, last4: g.last4, type: g.type || 'checking' }, put)
    }
    return h('div', { class: 'need' }, h('div', { class: 'head' }, h('b', { class: 'ink' }, title), h('span', { class: 'sub' }, `${g.parts.length} file${g.parts.length > 1 ? 's' : ''}`), acct),
      g.parts.length > 1 && h('details', {}, h('summary', { class: 'sub' }, 'Which files'), g.parts.map((p, k) => h('div', {}, h('label', {}, ticks[k], ' ', p.name)))))
  }))
}
