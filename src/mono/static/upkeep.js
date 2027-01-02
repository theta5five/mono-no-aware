// Looking after the app: colours, starting by itself, copies and restoring. And the reminders shown in Review.
import { api, ask, field, h, post, r, seg, sub, table, toast } from './lib.js'

// Colours
export const chosen = () => { try { return localStorage.getItem('theme') || 'system' } catch { return 'system' } }
export function setTheme(t) {
  const root = document.documentElement
  if (t === 'system') delete root.dataset.theme; else root.dataset.theme = t
  try { t === 'system' ? localStorage.removeItem('theme') : localStorage.setItem('theme', t) } catch { /* only until the page is closed */ }
}
export const themePart = app => h('section', {}, h('div', { class: 'head' }, h('h2', {}, 'Colours'), seg([['system', 'As the system'], ['light', 'Light'], ['dark', 'Dark']], chosen(), t => { setTheme(t); app.redraw() }, 'Colours')), h('p', { class: 'sub' }, 'Kept in this browser, so a phone can differ from the computer.'))

// Starting
export const startPart = s => h('section', {}, h('h2', {}, 'Starting'), s.on ? h('p', {}, h('b', { class: 'ink' }, 'The app starts with the computer. '), s.here ? 'It was started that way now.' : 'It is running from a terminal at the moment.')
  : s.can ? h('p', {}, s.installed ? 'Set up to start with the computer, but switched off. ' : 'The app has to be started by hand after the computer restarts. ', 'To change that, run in its folder: ', h('code', {}, '.venv/bin/python -m mono service install'))
    : h('p', {}, 'Where the app runs there is no systemd. In Docker, compose.yaml already starts it again by itself.'), h('p', { class: 'sub' }, 'On a phone, open this address and choose Add to Home Screen, and it opens like an app.'))

// Copies
const size = b => b > 1e9 ? `${(b / 1e9).toFixed(1)} GB` : b > 1e6 ? `${Math.round(b / 1e6)} MB` : `${Math.max(1, Math.round(b / 1e3))} KB`
const moment = at => new Date(at).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })
export function backupPart(app, d) {
  const mine = d.copies.filter(c => c.auto), loose = d.copies.filter(c => !c.auto), ticks = new Map(), again = () => app.redraw()
  const set = body => api('/backups', { method: 'PUT', body: { on: d.on, folder: d.own ? d.folder : '', ...body } }).then(again).catch(app.fail)
  const now = async e => { e.target.disabled = true; toast('Making a copy…'); try { await post('/backups'); toast('Copy made'); again() } catch (x) { app.fail(x); e.target.disabled = false } }
  const where = () => { const f = h('input', { value: d.own ? d.folder : '', placeholder: '/media/you/disk/records' }); ask('Where copies go', [h('p', {}, 'Another disk protects you when this one breaks. Leave it empty to keep them beside the records. Copies made so far stay where they are.'), h('div', { class: 'fields' }, field('Folder', 'k-f', f))], 'Use it', async () => { await api('/backups', { method: 'PUT', body: { on: d.on, folder: f.value.trim() } }); again() }) }
  const back = c => ask(`Go back to ${moment(c.at)}?`, [h('p', {}, 'Every record, category and decision becomes what it was then. What you did since is no longer there.'), h('p', {}, 'A copy of how things are now is made first, so you can go forward again the same way.')], 'Go back', async () => {
    const x = await post(`/backups/${encodeURIComponent(c.name)}/restore`); await app.refresh(); toast(`Back to ${moment(c.at)}.${x.files_missing ? ` ${x.files_missing} added files could not be found.` : ''}`) })
  const row = c => h('tr', {}, h('td', { class: 'nowrap' }, moment(c.at), !c.auto && sub(c.name)), r(c.items != null ? c.items.toLocaleString() : ''), r(c.files != null ? c.files.toLocaleString() : ''), r(size(c.size)), h('td', {}, h('button', { onclick: () => back(c) }, 'Go back to it…')))
  const clear = () => { const names = [...ticks].filter(([, b]) => b.checked).map(([n]) => n), sum = loose.filter(c => names.includes(c.name)).reduce((s, c) => s + c.size, 0)
    if (!names.length) return toast('Tick the copies to remove first.')
    ask(`Remove ${names.length} old ${names.length === 1 ? 'copy' : 'copies'}?`, h('p', {}, `This frees ${size(sum)} and can’t be undone.`), 'Remove for good', async () => { await post('/backups/remove', { names }); again(); toast('Removed') }) }
  const tick = c => { const b = h('input', { type: 'checkbox', 'aria-label': `Tick ${c.name}` }); ticks.set(c.name, b); return b }
  return h('section', {}, h('div', { class: 'head' }, h('h2', {}, 'Copies of your records'), h('span', { class: 'grow' }), h('button', { onclick: where }, 'Where they go'), h('button', { class: 'primary', onclick: now }, 'Make one now')),
    d.problem && h('p', { class: 'warn' }, `The last one failed. ${d.problem}`),
    h('p', {}, h('label', {}, h('input', { type: 'checkbox', checked: d.on, onchange: e => set({ on: e.target.checked }) }), ' Make one every day while the app runs')),
    h('p', { class: 'sub' }, 'With every added file, in ', h('code', {}, d.folder), `. The last ${d.keeps.days} days are kept, then one a week for ${d.keeps.weeks} weeks and one a month for a year. ${size(d.free)} is free there.`),
    d.same_disk && h('p', { class: 'warn' }, 'These copies are on the same disk as the records. They undo a mistake, but don’t help when the disk breaks or the computer is lost.'),
    mine.length ? table(['Made', '>Items', '>Files', '>Size', ''], mine.map(row)) : h('p', {}, 'None made yet. The first follows a minute after the app starts.'),
    loose.length > 0 && h('details', {}, h('summary', {}, `Older copies, made before updates and by hand (${loose.length}, ${size(d.loose)})`), h('p', { class: 'sub' }, 'These are never cleared by themselves, and hold no added files.'),
      h('div', { class: 'pair' }, h('button', { onclick: () => loose.forEach((c, n) => { ticks.get(c.name).checked = n > 2 }) }, 'Tick all but the newest three'), h('button', { onclick: clear }, 'Remove the ticked ones…')),
      table(['', 'Made', '>Size', ''], loose.map(c => h('tr', {}, h('td', {}, tick(c)), h('td', {}, moment(c.at), sub(c.name)), r(size(c.size)), h('td', {}, h('button', { onclick: () => back(c) }, 'Go back to it…')))))))
}

// Reminders
const KINDS = { late: 'Didn’t come', backup: 'Backup', old: 'Grown old' }
/** Fills itself in, so the page it is on doesn't wait for it. */
export function reminderPart(app) {
  const box = h('div', { class: 'reminders' })
  const draw = async () => {
    const d = await api('/reminders'), off = (x, days) => post('/reminders/later', { key: x.key, days }).then(draw).catch(app.fail)
    if (!d.now.length && !d.quiet.length) return box.replaceChildren()
    const line = (x, quiet) => h('li', {}, h('b', { class: 'tag' }, KINDS[x.kind]), h('span', {}, h('button', { class: 'link', onclick: () => app.go(...x.go) }, x.text), sub(x.says)),
      quiet ? h('button', { class: 'link small', onclick: () => api(`/reminders/${encodeURIComponent(x.key)}`, { method: 'DELETE' }).then(draw).catch(app.fail) }, 'Show again') : h('span', { class: 'pair' }, h('button', { class: 'link small', onclick: () => off(x, 14) }, 'In two weeks'), h('button', { class: 'link small', onclick: () => off(x, null) }, 'Not this one')))
    box.replaceChildren(h('details', { open: d.now.some(x => x.kind === 'late' || x.kind === 'backup') }, h('summary', {}, d.now.length ? `Worth knowing (${d.now.length})` : 'Nothing new worth knowing'), h('ul', {}, d.now.map(x => line(x))),
      d.quiet.length > 0 && h('details', {}, h('summary', { class: 'sub' }, `Put off (${d.quiet.length})`), h('ul', {}, d.quiet.map(x => line(x, true))))))
  }
  draw().catch(() => {})
  return box
}

/** Statements that should be out by now and aren't here. Fills itself in. */
export function papersPart(app) {
  const box = h('div', { class: 'reminders papers' })
  const draw = async () => {
    const d = (await api('/reminders')).papers, off = (x, days) => post('/reminders/later', { key: x.key, days }).then(draw).catch(app.fail)
    const due = d.now.filter(x => x.kind === 'due'), gaps = d.now.filter(x => x.kind === 'gaps'), never = d.now.filter(x => x.kind === 'never')
    if (!d.now.length && !d.quiet.length) return box.replaceChildren()
    const line = (x, quiet) => h('li', {}, h('b', { class: 'tag' }, x.count === 1 ? '1 statement' : `${x.count} statements`), h('span', {}, h('button', { class: 'link', onclick: () => app.go('accounts', { papers: x.account_ids[0] }) }, x.name), sub(x.says)),
      quiet ? h('button', { class: 'link small', onclick: () => api(`/reminders/${encodeURIComponent(x.key)}`, { method: 'DELETE' }).then(draw).catch(app.fail) }, 'Show again') : x.kind === 'never' ? h('span') : h('span', { class: 'pair' }, h('button', { class: 'link small', onclick: () => off(x, 14) }, 'In two weeks'), h('button', { class: 'link small', onclick: () => off(x, null) }, 'Not this one')))
    box.replaceChildren(...[h('div', { class: 'head' }, h('h2', {}, due.length ? `Statements to add (${due.length})` : 'No new statement to add'), h('span', { class: 'grow' }), due.length + gaps.length > 0 && h('button', { onclick: app.addFiles }, 'Add files')),
      due.length > 0 && h('ul', {}, due.map(x => line(x))),
      gaps.length > 0 && h('details', {}, h('summary', {}, `Gaps between older statements (${gaps.length})`), h('ul', {}, gaps.map(x => line(x)))),
      never.length > 0 && h('details', {}, h('summary', {}, `Probably never made, as the card wasn’t used (${never.reduce((s, x) => s + x.count, 0)})`), h('ul', {}, never.map(x => line(x)))),
      d.quiet.length > 0 && h('details', {}, h('summary', { class: 'sub' }, `Put off (${d.quiet.length})`), h('ul', {}, d.quiet.map(x => line(x, true))))].filter(Boolean))
  }
  draw().catch(() => {})
  return box
}

// Notes, the same everywhere they are shown
export function noteLine(app, o) {
  const change = () => { const t = h('textarea', { rows: 5, required: true, maxlength: 5000, value: o.text }); ask('Change this note', t, 'Save', async () => { if (!t.value.trim()) throw new Error('Write something, or remove the note.'); await api(`/observations/${o.id}`, { method: 'PATCH', body: { text: t.value } }); await app.refresh() }) }
  return h('span', { class: 'pair' }, h('button', { class: 'link small', onclick: change }, 'Change'), h('button', { class: 'link small', onclick: () => app.act(() => api(`/observations/${o.id}`, { method: 'DELETE' }), 'Note removed', null, o.item_id && location.hash.startsWith('#review') ? { kind: 'item', id: o.item_id } : null) }, 'Remove'))
}
