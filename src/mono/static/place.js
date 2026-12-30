// Where purchases were made, what photos say about where you were, and how the sources of locations compare.
import { $, amt, api, ask, distance, empty, field, h, pick, plain, post, r, seg, sub, svg, table, toast, when } from './lib.js'

const TABS = [['purchases', 'Purchases'], ['photos', 'Photos'], ['sources', 'Sources'], ['tracks', 'Tracks']]
let s = { tab: 'purchases' }

export async function placesView(app, arg) {
  if (arg) s = typeof arg === 'string' ? { tab: arg } : { tab: 'purchases', ...arg }
  if (!TABS.some(([k]) => k === s.tab)) s = { tab: 'purchases' }
  const go = more => { s = { ...s, ...more }; for (const k in s) if (s[k] === '' || s[k] == null) delete s[k]; app.here(s); app.redraw(true) }
  const head = h('div', { class: 'head' }, h('h1', {}, 'Places'), seg(TABS, s.tab, tab => { s = { tab }; app.here(s); app.redraw(true) }, 'What to look at'))
  return [head, ...await { purchases, photos, sources, tracks }[s.tab](app, go)]
}

const clock = (t, day) => new Date(t * 1000).toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit' }), on = t => { const d = new Date(t * 1000); return new Date(d - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10) }
export const position = p => `${p.lat.toFixed(5)}, ${p.lon.toFixed(5)}`
const far = m => m < 300 ? `${Math.round(m * 3.281 / 10) * 10} ft` : distance(m)
/** How sure a place is: a figure that is proven looks like one, anything else is fainter. */
const TONE = { said: 'ink', seen: 'ink', usual: 'pencil', maybe: 'guess', city: 'pencil', against: 'warn' }
const spotName = i => i.place || i.address || (i.lat != null ? position(i) : null)

// Purchases
async function purchases(app, go) {
  const d = await api('/where?' + new URLSearchParams(Object.fromEntries(['how', 'sure', 'year', 'place', 'q'].filter(k => s[k]).map(k => [k, s[k]])))), cur = app.status.currency
  const year = pick(d.years, s.year, 'All years'), how = pick(['there', 'online', 'auto', 'unknown'].map(k => ({ id: k, name: `${d.words.how[k]} (${d.counts[k] || 0})` })), s.how, 'Every way of paying'), sure = pick(['said', 'seen', 'usual', 'maybe', 'city', 'against', 'none'].filter(k => d.sure[k]).map(k => ({ id: k, name: `${d.words.sure[k]} (${d.sure[k]})` })), s.sure, 'However sure')
  const find = h('input', { type: 'search', value: s.q || '', placeholder: 'Shop, place or category', 'aria-label': 'Find' })
  year.setAttribute('aria-label', 'Year'); how.setAttribute('aria-label', 'How it was paid'); sure.setAttribute('aria-label', 'How sure the place is')
  year.onchange = () => go({ year: year.value, place: '' }); how.onchange = () => go({ how: how.value, sure: '', place: '' }); sure.onchange = () => go({ sure: sure.value, how: sure.value ? 'there' : s.how, place: '' }); find.onchange = () => go({ q: find.value.trim(), place: '' })
  const there = d.counts.there || 0, exact = (d.sure.said || 0) + (d.sure.seen || 0) + (d.sure.usual || 0)
  if (!d.years.length) return [empty('No purchases yet', 'Add bank or card statements, and each payment is put where it was made as far as anything here can tell.')]
  return [
    h('p', {}, `Worked out from what the bank writes, your receipts${d.sources.length ? `, ${d.sources.join(', ').replace('Your phone', 'your phone')}` : ''} and photos. ${there ? `${exact} of ${there} in-person purchases have an exact place, ${d.sure.city || 0} only a city.` : ''} Nothing is looked up online.`),
    d.sure.against > 0 && s.sure !== 'against' && h('p', { class: 'needs' }, `${d.sure.against} in-person purchase${d.sure.against > 1 ? 's were' : ' was'} made where you weren’t. `, h('button', { class: 'link', onclick: () => go({ sure: 'against', how: 'there' }) }, 'Look at them')),
    h('section', {}, table(['How', '>Payments', '>Spent'], ['there', 'online', 'auto', 'unknown'].filter(k => d.counts[k]).map(k => h('tr', {}, h('td', {}, h('button', { class: 'link', onclick: () => go({ how: k, sure: '', place: '' }) }, d.words.how[k])), r(d.counts[k]), r(plain(d.sums[k], cur)))))),
    d.places.length > 0 && !s.place && h('section', {}, h('h2', {}, 'Where you spend'), table(['Place', '>Purchases', '>Spent', 'Last'], d.places.slice(0, s.more ? 60 : 12).map(p => h('tr', {}, h('td', {}, h('button', { class: 'link', onclick: () => go({ place: p.key, how: 'there', sure: '' }) }, p.at ? p.shops[0] : p.city || p.shops[0]), sub(p.at ? [p.city, p.shops.length > 1 && `also ${p.shops.slice(1).join(', ')}`].filter(Boolean).join(', ') : `Only the city is known: ${p.shops.join(', ')}`)), r(p.count), r(plain(p.spent, cur)), h('td', { class: 'nowrap' }, p.last)))),
      d.places.length > 12 && !s.more && h('button', { onclick: () => { s.more = true; app.redraw(true) } }, `Show all ${d.places.length}`)),
    h('section', {}, h('div', { class: 'head' }, h('h2', {}, s.place ? 'Purchases at this place' : `Purchases (${d.found})`), s.place && h('button', { onclick: () => go({ place: '' }) }, 'All places')), h('div', { class: 'pair where' }, how, sure, year, find),
      d.items.length ? table(['On', 'Paid to', '>Amount', 'Where', ''], d.items.map(i => h('tr', {}, h('td', { class: 'nowrap' }, i.date), h('td', {}, h('button', { class: 'link', onclick: () => app.go('review', { kind: 'item', id: i.id }) }, i.title), sub(i.category)), r(amt(i.amount, cur, 'ink')), h('td', { class: 'spot' }, whereCell(i, d.words)), h('td', {}, h('button', { onclick: () => placeForm(app, i.id) }, 'Change'))))) : h('p', { class: 'sub' }, 'None like that.'),
      d.found > d.items.length && h('p', { class: 'sub' }, `The latest ${d.items.length} of ${d.found}. Choose a year or a place to see others.`))]
}
function whereCell(i, words) {
  if (i.how !== 'there') return [h('span', { class: i.how ? 'pencil' : 'guess' }, words.how[i.how || 'unknown']), sub(i.how_why)]
  return [h('span', { class: TONE[i.sure] || 'guess' }, spotName(i) || words.sure[i.sure || 'none']), i.start && h('span', { class: 'sub' }, ` ${on(i.start) === i.date ? '' : on(i.start) + ' '}${clock(i.start)}${i.stop - i.start > 60 ? ` to ${clock(i.stop)}` : ''}`), sub(i.why || i.how_why)]
}

/** The part of an item's own page that says where it was paid. */
export function wherePart(app, id) {
  const box = h('div')                                     // filled in when it is worked out, so the page doesn't wait for it
  whereParts(app, id).then(x => x && box.append(x)).catch(() => {})
  return box
}
async function whereParts(app, id) {
  const i = await api(`/where/item/${id}`)
  if (i.how === 'none' && !i.by) return null
  const line = (name, ...what) => h('p', {}, h('b', { class: 'ink' }, name + ': '), what)
  return h('section', {}, h('h2', {}, 'Where'), line('Paid', i.words.how[i.how || 'unknown'], h('span', { class: 'sub' }, `. ${i.how_why}.`)),
    i.how === 'there' && line('Place', h('span', { class: TONE[i.sure] || 'guess' }, spotName(i) || 'not known'), i.city && i.city !== i.place && `, ${i.city}`, i.why && h('span', { class: 'sub' }, `. ${i.why}.`), i.beside && h('span', { class: 'sub' }, ` ${far(i.beside.metres)} ${i.beside.way} of ${i.beside.name}.`), i.lat != null && [' ', h('a', { href: `geo:${i.lat},${i.lon}`, title: 'Opens your own map app, which may ask its maker for the map' }, 'Open in a map app')]),
    i.start && line('You were there', `${on(i.start)}, ${clock(i.start)}${i.stop - i.start > 60 ? ` to ${clock(i.stop)}` : ''}`, h('span', { class: 'sub' }, ` by ${i.app === 'Your phone' ? 'your phone' : i.app}`), ' ', h('button', { class: 'link', onclick: () => app.go('time', { tab: 'day', day: on(i.start) }) }, 'See that day')),
    i.photos.length > 0 && h('div', { class: 'photos' }, i.photos.map(p => picture(p))), h('button', { onclick: () => placeForm(app, id) }, i.by === 'app' ? 'Correct this' : 'Change what you said'))
}

async function placeForm(app, id) {
  try {
    const i = await api(`/where/item/${id}`), how = pick(['there', 'online', 'auto', 'none'].map(k => ({ id: k, name: i.words.how[k] })), i.how || 'there'), all = h('input', { type: 'checkbox', checked: i.alike > 1 && i.by !== 'you' }), name = h('input', { maxlength: 80, value: i.place || '' }), at = h('input', { value: i.sure && i.lat != null ? position(i) : '', placeholder: 'Leave empty if only the kind is known' })
    const stops = i.stops.filter(x => x.lat != null).map((x, n) => ({ id: n + 1, name: `${on(x.start)} ${clock(x.start)}, ${x.name || position(x)} (${x.app})`, ...{ x } })), from = pick(stops, '', 'Choose a stop'), box = h('div', { class: 'fields' }, stops.length > 0 && field('A stop around that day', 'pl-s', from), field('Position', 'pl-p', at), field('Name', 'pl-n', name))
    from.onchange = () => { const x = stops[+from.value - 1]?.x; if (x) { at.value = position(x); name.value = x.name || '' } }
    how.onchange = () => { box.hidden = how.value !== 'there' }; box.hidden = how.value !== 'there'
    ask(i.title, [h('p', { class: 'sub' }, `${i.date}, ${plain(i.amount, app.status.currency)}. ${i.how_why}.`), h('div', { class: 'fields' }, field('How it was paid', 'pl-h', how)), box, i.alike > 1 && h('p', {}, h('label', {}, all, ` For all ${i.alike} payments to this shop, and later ones`)), i.by !== 'app' && h('p', {}, h('button', { type: 'button', class: 'link', onclick: () => { $('#dialog').close(); app.act(() => post('/where', { ids: [id], how: null, shop: i.by === 'shop' }), 'Worked out again', null, { kind: 'item', id }) } }, 'Take back what I said'))], 'Save', async () => {
      const p = how.value === 'there' && at.value.trim() ? at.value.split(',').map(Number) : null
      if (p && (p.length !== 2 || p.some(n => !Number.isFinite(n)))) throw new Error('Write the position as latitude, longitude.')
      await post('/where', { ids: [id], how: how.value, lat: p?.[0] ?? null, lon: p?.[1] ?? null, name: how.value === 'there' ? name.value : '', shop: all.checked && i.alike > 1 }); await app.refresh(); toast('Saved')
    })
  } catch (e) { app.fail(e) }
}

// Photos
const GOOD = { yes: 'goodtext', confirmed: 'goodtext', likely: 'pencil', open: 'guess', elsewhere: 'warn', flawed: 'warn', no: 'warn' }
const src = p => p.id > 0 ? `/api/photos/${p.id}/picture` : `/api/sources/${-p.id}/file`
const picture = (p, ...more) => h('figure', {}, h('a', { href: src(p) + (p.id > 0 ? '?big=true' : ''), target: '_blank' }, h('img', { src: src(p), loading: 'lazy', alt: `Photo from ${when(p.taken)}` })), h('figcaption', { class: 'small' }, when(p.taken), more))
async function photos(app, go) {
  const d = await api('/photos?' + new URLSearchParams({ ...(s.state && { state: s.state }), ...(s.camera != null && { camera: s.camera }), start: s.start || 0 })), path = h('input', { placeholder: '/home/me/Pictures', 'aria-label': 'Folder of photos' }), good = d.usable.reduce((n, k) => n + (d.counts[k] || 0), 0)
  const look = async id => {
    const button = $('#look-now'); let read = 0, placed = 0
    try { for (let x; !x || x.left;) { x = await post(`/photos/folders/${id}/look`); read += x.read; placed += x.placed; if (x.left) toast(`${read.toLocaleString()} photos looked at, ${placed.toLocaleString()} with a position`); if (button && !button.isConnected) return } app.redraw(); toast(read ? `Done: ${read.toLocaleString()} looked at, ${placed.toLocaleString()} with a position` : 'Nothing new in there') } catch (e) { app.fail(e); app.redraw() }
  }
  const add = async e => { e.preventDefault(); try { const { id } = await post('/photos/folders', { path: path.value.trim() }); await app.redraw(); look(id) } catch (x) { app.fail(x) } }
  const say = (ids, said) => app.act(() => post('/photos/said', { ids, said }), said == null ? 'Worked out again' : 'Saved', null, true), whose = (c, mine) => app.act(() => post('/photos/camera', { name: c.name, mine }), 'Saved', null, true)
  return [h('p', {}, 'Photos stay where they are. Only the time, position and camera written in each file are read, and nothing is copied. A position counts only when it holds up against your other sources.'),
    !d.on && h('p', { class: 'warn' }, 'Reading where photos were taken is switched off in Settings.'),
    h('section', {}, h('h2', {}, 'Folders'), d.folders.length > 0 && table(['Folder', '>Files', '>With a position', 'Looked through', ''], d.folders.map(f => h('tr', {}, h('td', {}, f.path, f.broken > 0 && sub(`${f.broken} couldn’t be opened`)), r(f.files.toLocaleString()), r(f.photos.toLocaleString(), f.placed > f.photos && sub(`${(f.placed - f.photos).toLocaleString()} copies left out`)), h('td', {}, f.read_at ? f.read_at.slice(0, 10) : 'Not to the end yet'),
        h('td', {}, h('div', { class: 'pair' }, h('button', { id: 'look-now', onclick: () => look(f.id) }, f.read_at ? 'Look for new ones' : 'Go on'), h('button', { class: 'link', onclick: () => ask('Forget this folder?', [h('p', {}, `The ${f.photos.toLocaleString()} positions read from it are taken out, with what you said about them. The photos themselves aren’t touched.`)], 'Forget it', async () => { await api(`/photos/folders/${f.id}`, { method: 'DELETE' }); await app.redraw() }) }, 'Forget')))))),
      h('form', { class: 'pair where', onsubmit: add }, path, h('button', { class: d.folders.length ? '' : 'primary' }, 'Look through a folder')), h('p', { class: 'sub' }, 'Folders inside it are included. A very large library takes a few minutes the first time and seconds after that.')),
    d.total > 0 && h('section', {}, h('h2', {}, 'Whose camera'), h('p', { class: 'sub' }, 'A camera whose photos keep matching where you were is taken as yours. When it isn’t clear, one answer settles all of its photos.'), table(['Camera', '>Photos', 'From', '>Match', '>Don’t match', 'Yours?'], d.cameras.slice(0, s.cams ? 40 : 10).map(c => h('tr', {}, h('td', {}, h('button', { class: 'link', onclick: () => go({ camera: c.name, start: '', state: '' }) }, c.name || 'No camera named')), r(c.photos.toLocaleString()), h('td', { class: 'nowrap' }, c.first ? `${c.first.slice(0, 7)} to ${c.last.slice(0, 7)}` : ''), r(c.agree.toLocaleString()), r(c.against.toLocaleString()),
        h('td', {}, c.name && h('div', { class: 'pair' }, h('button', { 'aria-pressed': String(c.said === 1), onclick: () => whose(c, c.said === 1 ? null : true) }, 'Mine'), h('button', { 'aria-pressed': String(c.said === 0), onclick: () => whose(c, c.said === 0 ? null : false) }, 'Not mine')), c.said == null && sub(c.mine == null ? 'Not clear' : c.mine ? 'Seems yours' : 'Seems someone else’s'))))), d.cameras.length > 10 && !s.cams && h('button', { onclick: () => { s.cams = 1; app.redraw(true) } }, 'More cameras')),
    d.total > 0 && h('section', {}, h('div', { class: 'head' }, h('h2', {}, s.camera != null ? `Photos: ${s.camera || 'no camera named'}` : 'Photos'), s.camera != null && h('button', { onclick: () => go({ camera: null, start: '' }) }, 'All cameras')), h('p', {}, `${good.toLocaleString()} of ${Object.values(d.counts).reduce((a, b) => a + b, 0).toLocaleString()} count as places you were.`),
      seg([['', 'All'], ...Object.keys(d.states).filter(k => d.counts[k]).map(k => [k, `${d.states[k]} (${d.counts[k].toLocaleString()})`])], s.state || '', state => go({ state, start: '' }), 'What was found'),
      h('div', { class: 'photos' }, d.photos.map(p => picture(p, h('div', { class: GOOD[p.state] }, d.states[p.state]), sub(p.why), sub([p.camera, p.folder.split('/').slice(-2).join('/')].filter(Boolean).join(', ')), p.id > 0 && h('div', { class: 'pair' }, p.said == null ? [h('button', { onclick: () => say([p.id], true) }, 'I was there'), h('button', { onclick: () => say([p.id], false) }, 'I wasn’t')] : h('button', { onclick: () => say([p.id], null) }, 'Take back'))))),
      h('div', { class: 'pair' }, (s.start || 0) > 0 && h('button', { onclick: () => go({ start: Math.max(0, s.start - 24) || '' }) }, 'Newer'), (s.start || 0) + 24 < d.found && h('button', { onclick: () => go({ start: (s.start || 0) + 24 }) }, 'Older'), d.found > 24 && h('span', { class: 'sub' }, `${(s.start || 0) + 1} to ${Math.min(d.found, (s.start || 0) + 24)} of ${d.found.toLocaleString()}`)))]
}

// How the sources compare
async function sources(app) {
  const d = await api('/sources-of-place')
  if (!d.sources.length) return [empty('Nothing knows where you were yet', 'Connect a phone or read an export under Time, or look through a folder of photos here.')]
  return [h('p', {}, 'Each source is kept apart, so they can check each other.'),
    h('section', {}, h('h2', {}, 'What knows where you were'), table(['Source', 'From', '>Stops', '>With a position', '>Position lent'], d.sources.map(x => h('tr', {}, h('td', {}, x.name), h('td', { class: 'nowrap' }, x.first ? `${x.first} to ${x.last}` : ''), r(x.stays.toLocaleString()), r(x.placed.toLocaleString()), r(x.lent ? x.lent.toLocaleString() : '–')))), h('p', { class: 'sub' }, 'Life Cycle keeps only names. Where others nearly always had you at one place under a name, that place is lent to it. A lent position can support a photo but never speaks against one.')),
    d.pairs.length > 0 && h('section', {}, h('h2', {}, 'Do they agree?'), table(['Two sources', '>Times both knew', '>Same place', '>Usually apart'], d.pairs.map(p => h('tr', {}, h('td', {}, `${p.a} and ${p.b}`), r(p.times.toLocaleString()), r(`${Math.round(p.near / p.times * 100)}%`), r(far(p.middle))))), h('p', { class: 'sub' }, `The same place means within ${far(d.near)}. Photos of cameras that aren’t yours are left out.`))]
}

// Tracks and car logs
async function tracks() {
  const d = await api('/places')
  return [h('p', { class: 'sub' }, 'Tracks and car logs that carry a location. No map service is contacted, so your locations stay on this machine.'),
    d.trips.length ? table(['When', 'What', '>Distance', 'Route'], d.trips.map(t => h('tr', {}, h('td', {}, when(t.started_at)), h('td', {}, t.asset || t.source_name), r(h('span', { class: t.status === 'confirmed' ? 'ink' : 'pencil' }, distance(t.distance_m))), h('td', {}, path(t.path)))))
      : empty('No tracks yet', 'Add a GPX track or an OBD2 log with GPS.')]
}
function path(points) {
  if (points.length < 2) return ''
  const la = points.map(p => p[0]), lo = points.map(p => p[1]), k = Math.cos(la[0] * Math.PI / 180), x0 = Math.min(...lo), y1 = Math.max(...la)
  const w = Math.max((Math.max(...lo) - x0) * k, 1e-6), t = Math.max(y1 - Math.min(...la), 1e-6), z = 100 / Math.max(w, t)
  return svg('svg', { class: 'path', viewBox: `-8 -8 ${w * z + 16} ${t * z + 16}`, role: 'img', 'aria-label': 'Shape of the route' }, svg('path', { d: 'M' + points.map(p => `${((p[1] - x0) * k * z).toFixed(1)} ${((y1 - p[0]) * z).toFixed(1)}`).join('L') }))
}
