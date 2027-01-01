// Photos from Immich albums: what each stop shows, the reasons for and against, and taking it in. And the connection, in Settings.
import { api, ask, categorySelect, field, fromCents, h, pick, plain, post, sub, table, toast, toCents, today } from './lib.js'

const SHOWS = { receipt: 'Receipt', pump: 'Gas pump', before: 'Pump, earlier', dash: 'Odometer', again: 'The same again', unclear: 'Not clear' }
const STATE = { good: ['goodtext', 'Everything agrees'], look: ['sub', 'Look it over'], against: ['warn', 'Something doesn’t fit'] }
const WHAT = { fuel: 'Fill-up', receipt: 'Receipt', dash: 'Odometer', unclear: 'A photo nothing was read from' }
const picture = (id, big) => `/api/albums/photos/${id}/picture${big ? '?big=true' : ''}`
const input = (value, more = {}) => h('input', { value: value ?? '', ...more })
const number = (text, what) => { const n = Number(String(text).replace(/,/g, '')); if (!(n > 0)) throw new Error(`Write ${what} as a number.`); return n }

/** Asks Immich what is new and reads it, a few seconds at a time. */
async function lookNow(app) {
  try {
    let read = 0
    for (let r, left = Infinity; !r || r.remaining && r.remaining < left;) { left = r ? r.remaining : Infinity; r = await post(`/albums/look?fresh=${!r}`); read += r.read; toast(r.remaining ? `Reading… ${r.remaining} to go` : 'Looked') }
    await app.refresh(); toast(read ? `${read} photo${read === 1 ? '' : 's'} read` : 'Nothing new in your albums')
  } catch (e) { app.fail(e) }
}

/** The tab in Review. */
export async function photosTab(app) {
  const d = await api('/albums/waiting'), good = d.stops.filter(s => s.state === 'good').length
  return [h('div', { class: 'head' }, h('p', {}, h('b', { class: 'ink' }, `${d.stops.length} to take in`), good > 0 && `, ${good} of them with everything agreeing`, d.unread > 0 && `. Immich is still reading ${d.unread}`, '. '), h('span', { class: 'grow' }), h('button', { onclick: () => app.go('settings') }, 'Albums'), h('button', { class: 'primary', onclick: () => lookNow(app) }, 'Look now')),
    d.problem && h('p', { class: 'warn' }, d.problem),
    h('p', { class: 'sub' }, 'An album is only a hint. What a photo shows is read from the photo, and the car from its miles. Nothing is recorded until you take it in.'),
    d.stops.length ? d.stops.slice(0, 40).map(s => stop(app, d, s)) : h('p', {}, 'No photos wait. New ones are looked for every half hour while the app runs.'), d.stops.length > 40 && h('p', { class: 'sub' }, `${d.stops.length - 40} older ones follow as these are done.`)]
}

function stop(app, d, s) {
  const cur = app.status.currency, car = d.cars.find(c => c.id === s.asset_id), [kind, words] = STATE[s.state], ready = s.state === 'good'
  const facts = [s.merchant, s.amount && `${s.back ? 'back: ' : ''}${plain(s.amount, cur)}`, s.gallons && `${s.gallons.toFixed(3)} gallons`, s.odometer && `${s.odometer.toLocaleString()} ${car?.distance_unit || 'mi'}`, car && s.what !== 'receipt' && car.name].filter(Boolean)
  const leave = () => app.act(() => post('/albums/leave', { ids: s.photos.map(p => p.id) }), 'Left in Immich')
  return h('section', { class: 'need stop' }, h('div', { class: 'stoppics' }, s.photos.map(p => h('button', { class: 'plainbtn', title: 'See it large', onclick: () => large(p) }, h('img', { src: picture(p.id), alt: `${SHOWS[p.kind]}, ${p.name}`, loading: 'lazy' }), sub(SHOWS[p.kind])))),
    h('div', {}, h('p', {}, h('b', { class: 'ink' }, `${WHAT[s.what]}, ${s.day}`), ' ', h('span', { class: kind }, words)), facts.length > 0 && h('p', {}, facts.join(', ')),
      h('ul', { class: 'why-list' }, s.checks.map(c => h('li', { class: c.ok === false ? 'warn' : c.ok ? '' : 'sub' }, h('span', { 'aria-label': c.ok ? 'Agrees' : c.ok === false ? 'Against' : 'Open' }, c.ok ? '✓ ' : c.ok === false ? '✗ ' : '? '), c.says))),
      h('p', { class: 'sub small' }, s.albums.length ? `In ${s.albums.map(a => `“${a}”`).join(', ')}` : 'In no album any more'),
      h('div', { class: 'rowacts' }, ready && h('button', { class: 'primary', onclick: () => app.act(() => post('/albums/take', asRead(s)), 'Taken in') }, 'Take it in'), h('button', { class: ready ? '' : 'primary', onclick: () => takeForm(app, d, s) }, ready ? 'Change first' : 'Check and take in'), h('button', { class: 'link small', onclick: leave }, 'Not for this app'))))
}

/** What was read, as it goes in when nothing is changed. */
const asRead = s => ({ ...Object.fromEntries(s.photos.filter(p => !['unclear', 'again'].includes(p.kind)).map(p => [p.kind, p.id])), again: s.photos.filter(p => p.kind === 'again').map(p => p.id), day: s.day, asset_id: s.what === 'receipt' ? null : s.asset_id, amount: s.amount, for_fuel: s.for_fuel, back: s.back, merchant: s.merchant || '', gallons: s.gallons, odometer: s.odometer, category: s.category })

const large = p => { ask(p.name, h('img', { class: 'look', src: picture(p.id, true), alt: SHOWS[p.kind] }), 'Close', async () => {}) }

function takeForm(app, d, s) {
  const cur = app.status.currency, kinds = Object.entries({ ...SHOWS, again: 'The same again, drop it', unclear: 'Leave this one out' }).map(([id, name]) => ({ id, name }))
  const says = s.photos.map(p => [p, pick(kinds, p.kind)]), unit = () => d.cars.find(c => c.id === +f.car.value)?.distance_unit || 'mi'
  const f = { day: input(s.day, { type: 'date', required: true, max: today() }), shop: input(s.merchant, { maxlength: 80 }), amount: input(s.amount ? fromCents(s.amount) : '', { inputmode: 'decimal', placeholder: '0.00' }), gallons: input(s.gallons, { inputmode: 'decimal' }), miles: input(s.odometer, { inputmode: 'numeric' }),
    car: pick(d.cars, s.asset_id, 'No car'), full: h('input', { type: 'checkbox', checked: true }), other: input(s.rest?.gallons, { inputmode: 'decimal', placeholder: 'none' }), otherCat: categorySelect(app, null, 'Choose what it counts as'), cat: categorySelect(app, s.category, 'As it is') }
  const row = (...x) => h('div', { class: 'fields' }, field(...x)), parts = { shop: row('Shop', 'k-s', f.shop), amount: row('Paid', 'k-p', f.amount), cat: row('Category', 'k-c', f.cat), car: row('Car', 'k-a', f.car), gallons: row('Gallons', 'k-g', f.gallons), other: row('Gallons of these not for the car', 'k-og', f.other), otherCat: row('They count as', 'k-oc', f.otherCat), full: h('p', {}, h('label', {}, f.full, ' Filled to the top')), miles: row('Odometer', 'k-o', f.miles) }
  const show = () => {
    const has = new Set(says.map(([, x]) => x.value)), car = !!f.car.value
    parts.shop.hidden = parts.cat.hidden = !has.has('receipt'); parts.amount.hidden = !has.has('receipt') && !has.has('pump')
    parts.gallons.hidden = parts.full.hidden = parts.other.hidden = !car || !(has.has('receipt') || has.has('pump')); parts.otherCat.hidden = parts.other.hidden || !f.other.value.trim(); parts.miles.hidden = !car
  }
  says.forEach(([p, x]) => { x.setAttribute('aria-label', `What ${p.name} shows`); x.onchange = show }); f.car.onchange = f.other.oninput = show
  show()
  ask(`${WHAT[s.what]}, ${s.day}`, [h('div', { class: 'stoppics large' }, says.map(([p, x]) => h('div', {}, h('a', { href: picture(p.id, true), target: '_blank', title: 'Open it beside this' }, h('img', { src: picture(p.id, true), alt: SHOWS[p.kind] })), x))),
    s.checks.filter(c => c.ok === false).map(c => h('p', { class: 'warn' }, c.says)), row('Date', 'k-d', f.day), Object.values(parts), h('p', { class: 'sub' }, 'Check each number against the picture. The photos are copied into the app; Immich keeps its own.')], 'Take it in', async () => {
    const shown = k => !parts[k].hidden, got = {}, again = says.filter(([, x]) => x.value === 'again').map(([p]) => p.id)
    for (const [p, x] of says) { if (['unclear', 'again'].includes(x.value)) continue; if (got[x.value]) throw new Error(`Two photos are marked as ${SHOWS[x.value].toLowerCase()}. Leave one out.`); got[x.value] = p.id }
    const amount = shown('amount') && f.amount.value.trim() ? toCents(f.amount.value) : null
    if (shown('amount') && f.amount.value.trim() && !(amount > 0)) throw new Error('Write the amount like 20.00.')
    const other = shown('other') && f.other.value.trim() ? number(f.other.value, 'the gallons not for the car') : null
    if (other && !f.otherCat.value) throw new Error('Choose what the gas not for the car counts as, or leave its gallons empty.')
    await post('/albums/take', { ...got, again, other_gallons: other, other_category: other ? f.otherCat.value : null, payment: s.payment?.id ?? null, day: f.day.value, asset_id: +f.car.value || null, amount, for_fuel: amount === s.amount ? s.for_fuel : null, back: s.back, merchant: shown('shop') ? f.shop.value.trim() : '', gallons: shown('gallons') && f.gallons.value.trim() ? number(f.gallons.value, 'the gallons') : null,
      whole: f.full.checked, odometer: shown('miles') && f.miles.value.trim() ? number(f.miles.value, 'the odometer') : null, category: shown('cat') && f.cat.value ? f.cat.value : null })
    await app.refresh(); toast('Taken in')
  })
}

/** The connection and the albums, in Settings. */
export function albumsPart(app, d) {
  const connect = () => {
    const address = input(d.address || 'http://127.0.0.1:2283', { required: true, maxlength: 300 }), key = input('', { type: 'password', autocomplete: 'off', required: !d.address, placeholder: d.address ? 'the saved one' : '' })
    ask('Connect Immich', [h('p', {}, 'In Immich, open Account settings, then API keys, and make a key with only these permissions: ', h('b', { class: 'ink' }, 'album.read, asset.read, asset.view, asset.download'), '. With them the app can look and copy, but never change or delete a photo.'), h('div', { class: 'fields' }, field('Address', 'i-a', address), field('Key', 'i-k', key)),
      h('p', { class: 'sub' }, 'The key stays on this computer, in a file only you can read. It is in no backup the app makes.')], 'Connect', async () => { await api('/immich', { method: 'PUT', body: { address: address.value.trim(), key: key.value.trim() || null } }); await app.refresh() })
  }
  const add = async () => {
    try {
      const list = await api('/immich/albums')
      if (!list.length) return toast('Every album in Immich is on the list already. Make a new one there first.')
      const which = pick(list.map(a => ({ id: a.ref, name: `${a.name} (${a.count})` })), list[0].ref)
      ask('Add an album', [h('div', { class: 'fields' }, field('Album', 'i-w', which)), h('p', { class: 'sub' }, 'Every photo in it is looked at for receipts, gas pumps and odometers. What it shows is read from the photo, so one album can hold all of them.')], 'Add', async () => { await post('/albums', { ref: which.value }); await app.refresh(); lookNow(app) })
    } catch (e) { app.fail(e) }
  }
  const hint = async (a, patch) => { try { await api(`/albums/${a.id}`, { method: 'PUT', body: { asset_id: a.asset_id, category: a.category, ...patch } }); await app.refresh() } catch (e) { app.fail(e) } }
  const drop = async (path, said) => { try { await api(path, { method: 'DELETE' }); await app.refresh(); toast(said) } catch (e) { app.fail(e) } }
  const cars = app.status.assets.filter(a => a.kind === 'car')
  const row = a => {
    const car = pick(cars, a.asset_id, 'Any'), cat = categorySelect(app, a.category, 'None')
    car.setAttribute('aria-label', `Car for ${a.name}`); cat.setAttribute('aria-label', `Category for ${a.name}`)
    car.onchange = () => hint(a, { asset_id: +car.value || null }); cat.onchange = () => hint(a, { category: cat.value })
    return h('tr', {}, h('td', {}, a.name, sub(`${a.photos} photo${a.photos === 1 ? '' : 's'}, ${a.waiting} to take in`)), h('td', {}, car), h('td', {}, cat), h('td', {}, h('button', { onclick: () => drop(`/albums/${a.id}`, 'Off the list. What was taken in stays.') }, 'Take off the list')))
  }
  return h('section', {}, h('div', { class: 'head' }, h('h2', {}, 'Photos from Immich'), h('span', { class: 'grow' }), d.address && h('button', { onclick: add }, 'Add an album'), d.address && d.albums.length > 0 && h('button', { onclick: () => lookNow(app) }, 'Look now'), h('button', { class: d.address ? '' : 'primary', onclick: connect }, d.address ? 'Change' : 'Connect')),
    d.address ? h('p', {}, `Connected to ${d.address}. ${d.looked ? `Last looked ${new Date(d.looked).toLocaleString()}. ` : ''}`, h('button', { class: 'link', onclick: () => drop('/immich', 'Disconnected. The key is gone.') }, 'Disconnect')) : h('p', {}, 'Photos of receipts, gas pumps and the odometer can come straight from albums you choose. The app looks at the photos and never changes them.'),
    d.problem && h('p', { class: 'warn' }, d.problem), d.address && d.extra.length > 0 && h('p', { class: 'warn' }, d.extra.includes('all') ? 'This key may do everything in Immich. One that can only look would be safer.' : `This key may do more than the app needs: ${d.extra.slice(0, 6).join(', ')}.`),
    d.albums.length > 0 && [table(['Album', 'Meant for car', 'Propose category', ''], d.albums.map(row)), h('p', { class: 'sub' }, 'Both are hints. A car is still checked by its miles, and a category is proposed when you take a receipt in.')])
}
