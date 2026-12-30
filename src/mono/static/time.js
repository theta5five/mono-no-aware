// Where time goes: one day, totals, hours worked, pay to come, activities, places and the phone that reports.
import { amt, api, ask, field, fromCents, h, pick, plain, post, seg, svg, table, toast, toCents, today, trustOf } from './lib.js'

const TABS = [['day', 'Day'], ['totals', 'Totals'], ['hours', 'Hours'], ['pay', 'Pay'], ['activities', 'Activities'], ['places', 'Places'], ['phone', 'Phone'], ['past', 'Past']]
const WEEK = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'], MODES = { drive: 'Driving or riding', walk: 'On foot', cycle: 'Cycling', fly: 'Flying' }
const HOW = { said: 'you said so', off: 'day off', seen: 'from your phone', usual: 'usual hours', away: 'phone was elsewhere', none: '' }
const s = { tab: 'day', day: null, span: 'week', at: null, activity: null, month: null, key: null }
const dur = m => { m = Math.round(m); return m >= 6000 ? `${Math.round(m / 60).toLocaleString()}h` : m >= 60 ? `${Math.floor(m / 60)}h${m % 60 ? ` ${m % 60}m` : ''}` : `${m}m` }
const how = q => q.app && q.how === 'seen' ? `from ${q.app}` : HOW[q.how]
const clock = ts => new Date(ts * 1000).toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit' })
const move = (day, n) => { const d = new Date(day + 'T12:00'); d.setDate(d.getDate() + n); return d.toISOString().slice(0, 10) }
const says = day => new Date(day + 'T12:00').toLocaleDateString(undefined, { weekday: 'short', month: 'short', day: 'numeric' })
const colour = a => a && a.position < 8 ? `var(--a${a.position})` : 'var(--pencil)'
const dot = c => h('i', { class: 'dot', style: `background:${c}` })
const far = m => m >= 1609 ? `${(m / 1609.344).toFixed(1)} mi` : `${Math.round(m * 3.281 / 10) * 10} ft`
/** "7.5", "7:30" or "7h 30m" to minutes. */
export const toMinutes = text => { const t = String(text).trim().toLowerCase(), a = t.match(/^(\d+):([0-5]\d)$/), b = t.match(/^(?:(\d+)\s*h)?\s*(?:(\d+)\s*m)?$/); if (a) return +a[1] * 60 + +a[2]; if (t && b && (b[1] || b[2])) return +(b[1] || 0) * 60 + +(b[2] || 0); return /^\d+([.,]\d+)?$/.test(t) ? Math.round(parseFloat(t.replace(',', '.')) * 60) : null }

export async function timeView(app, arg) {
  if (arg?.tab) { Object.assign(s, arg); for (const k of Object.keys(arg)) delete arg[k] }
  app.here({ tab: s.tab, ...(s.tab === 'day' && s.day && { day: s.day }) })
  const go = (tab, more = {}) => { if (tab !== s.tab) return app.go('time', { ...more, tab }); Object.assign(s, more); app.redraw() }
  const d = await api('/time/activities'), head = (...more) => h('div', { class: 'head' }, h('h1', {}, 'Time'), seg(TABS, s.tab, t => go(t), 'What to show'), h('span', { class: 'grow' }), more)
  if (!d.activities.length && !['phone', 'past'].includes(s.tab)) return [head(), h('div', { class: 'empty' }, h('h1', {}, 'Where your time goes'), h('p', {}, 'Your phone can report where you are through OwnTracks, and the app works out visits, trips and hours. It also works without a phone: say which days you usually work, and correct what was different.'),
    h('p', {}, 'Start with a few activities: Home, Work, Sleep, Self-employment, Hobby and Exercise. You can rename, delete or add any.'), h('div', { class: 'pair' }, h('button', { class: 'primary', onclick: () => app.act(() => post('/time/activities/starters'), 'Activities added').then(() => go('activities')) }, 'Add these activities'), h('button', { onclick: () => go('phone') }, 'Connect a phone'), h('button', { onclick: () => go('past') }, 'Bring in Life Cycle, Moves or Arc')))]
  return { day: dayTab, totals: totalsTab, hours: hoursTab, pay: payTab, activities: activitiesTab, places: placesTab, phone: phoneTab, past: pastTab }[s.tab](app, d, head, go)
}

function tipOver(box, tip, text) { return { onpointermove: e => { const r = box.getBoundingClientRect(); tip.textContent = text; tip.hidden = false; tip.style.left = Math.max(0, Math.min(e.clientX - r.left + 12, r.width - tip.offsetWidth)) + 'px'; tip.style.top = Math.max(0, e.clientY - r.top - 34) + 'px' }, onpointerleave: () => { tip.hidden = true } } }

// One day
async function dayTab(app, d, head, go) {
  s.day ||= today()
  const x = await api(`/time/day?day=${s.day}`), by = Object.fromEntries(d.activities.map(a => [a.id, a])), worked = d.activities.filter(a => !['home', 'sleep'].includes(a.kind))
  const name = g => g.type === 'trip' ? g.activity || (g.label && g.label !== 'Transport' ? g.label : MODES[g.mode]) : g.activity || g.name || 'A place without a name', fill = g => g.type === 'trip' ? 'var(--text)' : g.activity_id ? colour(by[g.activity_id]) : 'var(--place)'
  const box = h('div', { class: 'ring' }), tip = h('div', { class: 'tip', hidden: true }), R = 92, whole = x.to - x.from, at = (t, r) => { const a = (t - x.from) / whole * 2 * Math.PI; return `${110 + r * Math.sin(a)} ${110 - r * Math.cos(a)}` }
  const arc = (a, b) => { b = Math.min(b, a + whole - 60); return `M${at(a, R)}A${R} ${R} 0 ${(b - a) / whole > .5 ? 1 : 0} 1 ${at(b, R)}` }
  const known = x.segments.reduce((n, g) => n + g.end - g.start, 0), label = (t, r, text) => { const [px, py] = at(t, r).split(' '), e = svg('text', { x: px, y: +py + 4, 'text-anchor': 'middle' }); e.textContent = text; return e }
  box.append(svg('svg', { viewBox: '0 0 220 220', role: 'img', 'aria-label': `The day as a ring, midnight at the top. ${dur(known / 60)} known` }, svg('circle', { cx: 110, cy: 110, r: R, fill: 'none', stroke: 'var(--raise)', 'stroke-width': 16 }),
    ...x.segments.map(g => svg('path', { d: arc(g.start, Math.max(g.end - whole / 500, g.start + 60)), fill: 'none', stroke: fill(g), 'stroke-width': 16, ...(g.by === 'usual' ? { 'stroke-dasharray': '3 2', opacity: .75 } : {}), ...tipOver(box, tip, `${name(g)}\n${clock(g.start)} to ${clock(g.end)}, ${dur((g.end - g.start) / 60)}${g.by === 'usual' ? '\nusual hours, not seen' : g.by === 'past' ? `\nfrom ${g.app}` : ''}`) })),
    ...[0, 6, 12, 18].map(n => label(x.from + n / 24 * whole, 72, ['12am', '6am', '12pm', '6pm'][n / 6]))), tip)
  const sums = Object.entries(x.sums).filter(([k, v]) => v >= 60).sort((a, b) => (a[0] === 'unknown') - (b[0] === 'unknown') || b[1] - a[1])
  const apps = new Set(x.segments.map(g => g.by === 'past' ? g.app : null)), one = apps.size === 1 && [...apps][0]
  const doing = g => sayForm(app, worked, { day: s.day, start: new Date(g.start * 1000).toTimeString().slice(0, 5), minutes: Math.round((g.end - g.start) / 60) })
  return [head(h('button', { class: 'primary', onclick: () => sayForm(app, worked, { day: s.day }) }, 'Add time')),
    dayBar(s.day, v => go('day', { day: v })),
    h('div', { class: 'daygrid' }, h('div', {}, box, h('ul', { class: 'plain sums' }, sums.map(([k, v]) => h('li', {}, dot(sumColour(k, by)), h('span', {}, sumName(k, by)), h('span', { class: 'r' }, dur(v / 60)))))),
      h('div', {}, x.hours.length > 0 && h('section', {}, h('h2', {}, 'Hours that count'), table(['For', '>Hours', 'Based on', ''], x.hours.map(q => h('tr', {}, h('td', {}, q.activity), h('td', { class: 'r' }, h('span', { class: q.how === 'said' ? 'ink' : 'guess' }, dur(q.count)), q.paid_off > 0 && h('div', { class: 'sub small' }, `${dur(q.paid_off)} paid off`)), h('td', {}, q.off || how(q), q.look && h('div', { class: 'warn small' }, q.look)),
        h('td', {}, h('div', { class: 'pair' }, q.how !== 'said' && q.day <= today() && (q.how !== 'off' || q.look) && h('button', { onclick: () => confirmDays(app, q.activity_id, [q.day]) }, 'Right'), h('button', { onclick: () => dayForm(app, by[q.activity_id], q) }, 'Change'))))))),
        h('section', {}, h('h2', {}, 'Through the day'), one && h('p', { class: 'sub' }, `All from ${one}.`), x.segments.length ? table(['When', 'What', '>Time', ''], x.segments.filter(g => g.end - g.start >= 60).map(g => h('tr', {}, h('td', { class: 'nowrap' }, `${clock(g.start)} – ${g.open && x.now < x.to ? 'now' : clock(g.end)}`),
          h('td', {}, dot(fill(g)), ' ', name(g), g.type === 'trip' && g.metres > 0 && h('span', { class: 'sub' }, ` ${far(g.metres)}`), g.activity && g.name && g.name !== g.activity && h('span', { class: 'sub' }, ` ${g.name}`), g.by === 'usual' && h('span', { class: 'sub' }, ' usual hours'), g.by === 'you' && h('span', { class: 'sub' }, ' you said so'), g.by === 'past' && !one && h('span', { class: 'sub small' }, ` ${g.app}`), g.place && g.place !== name(g) && h('div', { class: 'sub small' }, g.place), there(g) && h('div', { class: 'sub small' }, there(g)),
            g.beside && h('div', { class: 'sub small' }, `${far(g.beside.metres)} ${g.beside.way} of ${g.beside.name}`), g.silence > 7200 && h('div', { class: 'sub small' }, `no report for ${dur(g.silence / 60)} in between`)),
          h('td', { class: 'r nowrap' }, dur((g.end - g.start) / 60)), h('td', {}, h('div', { class: 'pair' }, g.type === 'stay' && !g.spot && g.lat != null && h('button', { onclick: () => spotForm(app, d, { lat: g.lat, lon: g.lon }) }, 'Name it'), g.by !== 'you' && h('button', { class: 'link small', onclick: () => doing(g) }, 'Change'), g.by === 'you' && h('button', { class: 'link small', onclick: () => app.act(() => api(`/time/say/${g.stretch_id}`, { method: 'DELETE' }), 'Taken back') }, 'Take back'))))))
          : h('p', { class: 'sub' }, s.day > today() ? 'This day is still to come.' : 'Nothing is known about this day. Add time by hand, or connect a phone for the days ahead.')),
        x.paid.length > 0 && h('section', {}, h('h2', {}, 'Paid that day'), table(['Paid to', '>Amount', 'Where'], x.paid.map(i => h('tr', {}, h('td', {}, h('button', { class: 'link', onclick: () => app.go('review', { kind: 'item', id: i.id }) }, i.title)), h('td', { class: 'r' }, amt(i.amount, app.status.currency, 'ink')), h('td', {}, i.says, i.start && h('span', { class: 'sub' }, ` ${clock(i.start)}`)))))),
        x.said.filter(e => !e.start).length > 0 && h('section', {}, h('h2', {}, 'What you added'), table(['For', '>How long', 'Note', ''], x.said.filter(e => !e.start).map(e => h('tr', {}, h('td', {}, e.activity, e.whole ? h('span', { class: 'sub' }, ' total for the day') : null), h('td', { class: 'r' }, dur(e.minutes)), h('td', {}, e.note), h('td', {}, h('button', { class: 'link small', onclick: () => app.act(() => api(`/time/say/${e.id}`, { method: 'DELETE' }), 'Taken back') }, 'Take back')))))))) ]
}
/** The local time where it happened, when that was in another time zone. */
const there = g => g.zone == null || g.zone === -new Date(g.start * 1000).getTimezoneOffset() ? '' : `${new Date((g.start + g.zone * 60) * 1000).toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit', timeZone: 'UTC' })} local time there`
const sumName = (k, by) => k.startsWith('name:') ? k.slice(5) : k === 'unknown' ? 'Not known' : k === 'place' ? 'Elsewhere' : k.startsWith('trip:') ? MODES[k.slice(5)] : by[k]?.name || 'Deleted'
const sumColour = (k, by) => k === 'unknown' ? 'var(--raise)' : k === 'place' || k.startsWith('name:') ? 'var(--place)' : k.startsWith('trip:') ? 'var(--text)' : colour(by[k])
const dayBar = (day, set) => h('div', { class: 'head' }, h('button', { 'aria-label': 'The day before', onclick: () => set(move(day, -1)) }, '←'), h('input', { type: 'date', value: day, 'aria-label': 'Day', onchange: e => e.target.value && set(e.target.value) }), h('button', { 'aria-label': 'The day after', onclick: () => set(move(day, 1)) }, '→'), h('b', { class: 'ink' }, says(day)), day !== today() && h('button', { class: 'link', onclick: () => set(today()) }, 'Today'))
const confirmDays = (app, activity_id, days) => app.act(() => post('/time/confirm', { activity_id, days }), days.length > 1 ? `${days.length} days confirmed` : 'Confirmed')

function sayForm(app, list, v) {
  if (!list.length) return toast('Add an activity first.')
  const f = { a: pick(list, v.activity_id || list[0].id), day: h('input', { type: 'date', required: true, value: v.day }), start: h('input', { type: 'time', value: v.start || '' }), long: h('input', { required: true, placeholder: '2:30 or 2.5', value: v.minutes ? `${Math.floor(v.minutes / 60)}:${String(v.minutes % 60).padStart(2, '0')}` : '' }), note: h('input', { maxlength: 300 }) }
  ask('Add time', [h('p', {}, 'It comes on top of what is already counted for that activity. With a start time it also takes that part of the day in the timeline.'), h('div', { class: 'fields' }, field('Activity', 't-a', f.a), field('Day', 't-d', f.day), field('Started', 't-s', f.start), field('How long', 't-l', f.long), field('Note', 't-n', f.note))], 'Add', async () => {
    const minutes = toMinutes(f.long.value); if (!minutes) throw new Error('Write how long, like 2:30 or 2.5.')
    await post('/time/say', { activity_id: +f.a.value, day: f.day.value, start: f.start.value || null, minutes, note: f.note.value }); await app.refresh(); toast('Added')
  })
}

function dayForm(app, a, q) {
  const total = q.how === 'said' ? q.count - q.more : q.count - q.more, f = { long: h('input', { required: true, value: `${Math.floor(total / 60)}:${String(total % 60).padStart(2, '0')}` }), note: h('input', { maxlength: 300, value: q.note || '' }), off: h('input', { maxlength: 60, placeholder: 'Vacation', value: q.off_id ? q.off : '' }), paid: h('input', { type: 'checkbox' }) }
  const off = h('button', { type: 'button', onclick: async () => { try { await post(`/time/activities/${a.id}/off`, { first: q.day, last: q.day, name: f.off.value.trim() || 'Day off', paid: f.paid.checked }); document.querySelector('#dialog').close(); await app.refresh(); toast('Day off') } catch (e) { app.fail(e) } } }, 'It was a day off')
  ask(`${a.name}, ${says(q.day)}`, [h('p', {}, [q.usual > 0 && `Usually ${dur(q.usual)}. `, q.seen != null && `${q.app || 'The phone'} saw ${dur(q.seen)} there. `, q.off && `${q.off}. `]), h('div', { class: 'fields' }, field('Hours that day', 't-l', f.long), field('Note', 't-n', f.note)),
    h('div', { class: 'offer' }, h('div', { class: 'fields' }, field('Or a day off', 't-o', f.off)), h('p', {}, h('label', {}, f.paid, ' Paid')), h('div', { class: 'pair' }, off, q.off_id && h('button', { type: 'button', onclick: async () => { await api(`/time/off/${q.off_id}`, { method: 'DELETE' }); document.querySelector('#dialog').close(); await app.refresh() } }, 'Not a day off after all')))], 'Save hours', async () => {
    const minutes = toMinutes(f.long.value); if (minutes == null) throw new Error('Write the hours like 8:00 or 7.5.')
    await post('/time/say', { activity_id: a.id, day: q.day, minutes, whole: true, note: f.note.value }); await app.refresh(); toast('Saved')
  })
}

// Totals
async function totalsTab(app, d, head, go) {
  const x = await api(`/time/totals?span=${s.span}${s.at ? `&at=${s.at}` : ''}`), by = Object.fromEntries(x.activities.map(a => [a.id, a])), rank = k => k === 'unknown' ? 1e6 : k === 'place' ? 1e5 : k.startsWith('name:') ? 9e4 : k.startsWith('trip') ? 1e4 : by[k]?.position ?? 1e3
  const keys = [...new Set([...Object.keys(x.sums), ...Object.keys(x.previous)])].filter(k => (x.sums[k] || 0) + (x.previous[k] || 0) >= 60).sort((a, b) => rank(a) - rank(b)), known = keys.filter(k => k !== 'unknown').reduce((n, k) => n + (x.sums[k] || 0), 0), n = x.parts.length
  const W = 760, H = 210, L = 44, box = h('div', { class: 'chart' }), tip = h('div', { class: 'tip', hidden: true }), top = Math.max(...x.parts.map(p => Object.values(p.sums).reduce((a, b) => a + b, 0)), 86400), bw = Math.min((W - L) / Math.max(n, s.span === 'week' ? 7 : 1) - 3, 56), step = (W - L) / Math.max(n, s.span === 'week' ? 7 : 1)
  const fold = sums => Object.entries(sums).reduce((o, [k, v]) => { k = k.startsWith('name:') ? 'place' : k; o[k] = (o[k] || 0) + v; return o }, {}), shades = [...new Set(keys.map(k => k.startsWith('name:') ? 'place' : k))].sort((a, b) => rank(a) - rank(b))
  const bars = x.parts.flatMap((p, i) => { let y = H - 24; const part = fold(p.sums); return shades.filter(k => k !== 'unknown' && part[k] >= 60).map(k => { const t = part[k] / top * (H - 34); y -= t; return svg('rect', { x: L + i * step, y, width: bw, height: Math.max(t - 2, 1), fill: sumColour(k, by), rx: 1, ...tipOver(box, tip, `${p.at}\n${sumName(k, by)} ${dur(part[k] / 60)}`) }) }) })
  const word = (t, p) => { const e = svg('text', p); e.textContent = t; return e }, every = Math.ceil(n / 12), scale = s.span === 'year' ? [0, .5, 1] : [0, 1 / 3, 2 / 3, 1]
  box.append(svg('svg', { viewBox: `0 0 ${W} ${H}`, role: 'img', 'aria-label': `Hours by activity from ${x.first} to ${x.last}. The table below has the same figures` }, ...scale.flatMap(q => [svg('line', { x1: L, x2: W, y1: H - 24 - q * (H - 34), y2: H - 24 - q * (H - 34), stroke: 'var(--rule)' }), word(`${Math.round(top * q / 3600)}h`, { x: L - 6, y: H - 20 - q * (H - 34), 'text-anchor': 'end' })]), ...bars,
    ...x.parts.map((p, i) => i % every ? null : word(s.span === 'week' ? says(p.at).split(',')[0] : s.span === 'month' ? String(+p.at.slice(8)) : p.at.slice(5), { x: L + i * step + bw / 2, y: H - 6, 'text-anchor': 'middle' })).filter(Boolean)), tip)
  const change = k => { const a = x.sums[k] || 0, b = x.previous[k] || 0, off = (a - b) / 60; return !b && !a ? '' : Math.abs(off) < 1 ? 'the same' : `${off > 0 ? '+' : '−'}${dur(Math.abs(off))}` }
  return [head(h('a', { class: 'button', href: `/api/time/hours.csv?first=${x.first}&last=${x.last}` }, 'Save hours as CSV')),
    h('div', { class: 'head' }, seg([['week', 'Week'], ['month', 'Month'], ['year', 'Year']], s.span, v => go('totals', { span: v }), 'How long'), h('button', { 'aria-label': 'Earlier', onclick: () => go('totals', { at: x.before }) }, '←'), h('b', { class: 'ink' }, `${x.first} to ${x.last}`), h('button', { 'aria-label': 'Later', disabled: x.after > today(), onclick: () => go('totals', { at: x.after }) }, '→')),
    known ? [h('div', { class: 'legend' }, keys.filter(k => k !== 'unknown' && k !== 'place' && !/^(name|trip):/.test(k)).map(k => h('span', {}, dot(sumColour(k, by)), ' ', sumName(k, by))), keys.some(k => k.startsWith('trip:')) && h('span', {}, dot('var(--text)'), ' On the way'), keys.some(k => k === 'place' || k.startsWith('name:')) && h('span', {}, dot('var(--place)'), ' Anything else')), box, x.guessed > 0 && h('p', { class: 'sub' }, `${dur(x.guessed / 60)} of this comes from usual hours, not from your phone.`),
      table(['What', '>Time', '>Share', `>${s.span === 'week' ? 'Per day' : 'Per week'}`, x.running ? `>Than the ${s.span} before by then` : `>Than the ${s.span} before`], keys.map(k => h('tr', {}, h('td', {}, dot(sumColour(k, by)), ' ', sumName(k, by)), h('td', { class: 'r' }, dur((x.sums[k] || 0) / 60)), h('td', { class: 'r' }, k === 'unknown' ? '' : `${Math.round((x.sums[k] || 0) / known * 100)}%`), h('td', { class: 'r' }, dur((x.sums[k] || 0) / 60 / Object.values(x.sums).reduce((a, b) => a + b, 0) * 86400 * (s.span === 'week' ? 1 : 7))), h('td', { class: 'r sub' }, change(k)))))] : h('p', { class: 'sub' }, 'Nothing is known about these days yet.')]
}

// Hours of one activity, month by month
async function hoursTab(app, d, head, go) {
  const list = d.activities.filter(a => !['home', 'sleep'].includes(a.kind))
  if (!list.length) return [head(), h('p', {}, 'Add a job, self-employment or hobby under Activities first.')]
  const a = list.find(q => q.id === s.activity) || list.find(q => q.usual.length) || list[0], month = s.month ||= today().slice(0, 7), x = await api(`/time/hours?activity_id=${a.id}&month=${month}`)
  const shift = n => { const [y, m] = month.split('-').map(Number), t = new Date(Date.UTC(y, m - 1 + n, 1)); return t.toISOString().slice(0, 7) }, first = (new Date(x.days[0].day + 'T12:00').getDay()), counted = x.days.filter(q => !q.ahead), total = counted.reduce((n, q) => n + q.count, 0), off = counted.reduce((n, q) => n + q.paid_off, 0)
  const open = counted.filter(q => ['seen', 'usual'].includes(q.how) && !q.look && q.day < today()), look = counted.filter(q => q.look)
  return [head(h('button', { class: 'primary', onclick: () => sayForm(app, list, { day: today(), activity_id: a.id }) }, 'Add time')),
    h('div', { class: 'head' }, h('label', {}, 'Activity ', h('select', { value: a.id, onchange: e => go('hours', { activity: +e.target.value }) }, list.map(q => h('option', { value: q.id }, q.name)))), h('button', { 'aria-label': 'Earlier month', onclick: () => go('hours', { month: shift(-1) }) }, '←'), h('b', { class: 'ink' }, month), h('button', { 'aria-label': 'Later month', onclick: () => go('hours', { month: shift(1) }) }, '→'),
      h('span', {}, h('b', { class: 'ink' }, dur(total)), ' so far', off > 0 && `, and ${dur(off)} paid time off`), h('span', { class: 'grow' }), open.length > 0 && h('button', { onclick: () => confirmDays(app, a.id, open.map(q => q.day)) }, `Confirm ${open.length} usual ${open.length > 1 ? 'days' : 'day'}`)),
    !a.usual.length && h('p', { class: 'offer' }, `No usual hours are set for ${a.name}. `, h('button', { class: 'link', onclick: () => usualForm(app, a) }, 'Set usual days and hours')),
    look.length > 0 && h('div', { class: 'needs looks' }, h('p', {}, h('b', { class: 'ink' }, `${look.length} to look at. `), 'What was seen doesn’t fit your usual day.'), table(['Day', 'What', '>Counted', ''], look.map(q => h('tr', {}, h('td', { class: 'nowrap' }, says(q.day)), h('td', {}, q.look), h('td', { class: 'r' }, dur(q.count)), h('td', {}, h('div', { class: 'pair' }, h('button', { onclick: () => confirmDays(app, a.id, [q.day]) }, 'Right'), q.usual > 0 && q.count !== q.usual && h('button', { onclick: () => app.act(() => post('/time/say', { activity_id: a.id, day: q.day, minutes: q.usual, whole: true }), 'Usual hours') }, `Worked ${dur(q.usual)}`), h('button', { onclick: () => dayForm(app, a, q) }, 'Change'))))))),
    h('div', { class: 'cal', role: 'grid' }, ['Sun', ...WEEK.slice(0, 6)].map(w => h('span', { class: 'sub' }, w)), Array.from({ length: first }, () => h('span')), x.days.map(q => h('button', { class: `calday ${q.how} ${q.look ? 'look' : ''} ${q.day === x.today ? 'now' : ''}`, title: [q.off || how(q), q.look, q.note].filter(Boolean).join('. '), onclick: () => dayForm(app, a, q) }, h('small', {}, +q.day.slice(8)), h('b', {}, q.count ? dur(q.count) : q.paid_off ? dur(q.paid_off) : q.off ? 'off' : ''), h('small', { class: 'why' }, q.off || (q.how === 'said' ? '✓' : q.how === 'seen' ? q.app || 'phone' : q.how === 'usual' ? 'usual' : q.how === 'away' ? 'away' : ''))))),
    h('p', { class: 'sub' }, 'Click a day to change it. ✓ is what you confirmed or entered. Those days stay as they are, whatever changes later.')]
}

// Pay
async function payTab(app, d, head, go) {
  const x = await api('/time/pay'), cur = app.status.currency, none = d.activities.filter(a => ['work', 'self'].includes(a.kind) && !a.pay), STATE = { paid: ['pass', 'Paid'], open: ['review', 'Being earned'], owed: ['review', 'Owed to you'], missing: ['fail', 'Not seen'], coming: ['', 'To come'] }
  const BY = { same: 'like earlier paychecks of the same length', learned: 'learned from your earlier paychecks', level: 'its workdays at your current pay', rate: 'rate, less tax and deductions', gross: 'before tax', rule: 'the usual paycheck' }
  return [head(), h('p', { class: 'sub' }, 'What your hours should bring in, before it arrives. These are estimates, so they never count as money you have. The paycheck itself still comes from your bank’s files.'),
    x.pay.length > 0 && h('p', { class: 'big' }, h('span', { class: 'guess' }, plain(x.owed, cur)), h('span', { class: 'sub' }, ' earned and not paid yet')),
    x.pay.map(p => h('section', {}, h('div', { class: 'head' }, h('h2', {}, p.activity), p.schedule && h('span', { class: 'sub' }, p.schedule.rule.employer || p.schedule.rule.name), h('button', { class: 'link', onclick: () => payForm(app, d, d.activities.find(a => a.id === p.activity_id)) }, 'How it is paid')),
      p.schedule ? [p.schedule.closed > 0 && h('p', {}, plain(p.schedule.closed, cur), ' is for finished pay periods, the rest for the one still running.'),
        table(['Work from', 'Payday', '>Hours', '>Expected', '>Came', 'State', ''], p.schedule.periods.map(q => h('tr', {}, h('td', { class: 'nowrap' }, `${says(q.first)} – ${says(q.last)}`), h('td', { class: 'nowrap' }, q.payday), h('td', { class: 'r' }, dur(q.minutes), q.off > 0 && h('div', { class: 'sub small' }, `+ ${dur(q.off)} paid off`)),
          h('td', { class: 'r' }, amt(q.amount, cur, 'guess'), h('div', { class: 'sub small' }, BY[q.by])), h('td', { class: 'r' }, q.came ? [h('button', { class: 'link', onclick: () => app.go('review', { kind: 'item', id: q.came.id }) }, plain(q.came.amount, cur)), q.amount != null && h('div', { class: 'sub small' }, q.came.amount === q.amount ? 'exactly' : `${q.came.amount > q.amount ? '+' : '−'}${plain(Math.abs(q.came.amount - q.amount), cur)}`)] : q.state === 'open' ? h('span', { class: 'sub small' }, `${plain(q.so_far, cur)} so far`) : ''),
          h('td', {}, h('span', { class: `badge ${STATE[q.state][0]}` }, STATE[q.state][1])), h('td', {}, q.look > 0 && h('button', { class: 'link small', onclick: () => go('hours', { activity: p.activity_id, month: q.last.slice(0, 7) }) }, `${q.look} to look at`)))))]
        : p.billed ? table(['Since', '>Hours', '>Worked for', '>Came in', '>Still owed'], [h('tr', {}, h('td', {}, p.billed.since || 'No hours yet'), h('td', { class: 'r' }, dur(p.billed.minutes)), h('td', { class: 'r' }, amt(p.billed.earned, cur, 'guess')), h('td', { class: 'r' }, h('button', { class: 'link', onclick: () => moneyForm(app, d.activities.find(a => a.id === p.activity_id)) }, plain(p.billed.paid, cur))), h('td', { class: 'r' }, amt(p.billed.owed, cur, 'guess')))])
          : h('p', { class: 'warn' }, 'The paycheck rule it used is gone. Choose another one under “How it is paid”.'))),
    none.map(a => h('div', { class: 'needs' }, h('p', {}, h('b', { class: 'ink' }, `${a.name}: `), a.kind === 'work' ? 'say which paycheck it comes with and which days each one covers.' : 'say what an hour is worth to see what is still owed.'), !a.usual.length && a.kind === 'work' && h('p', { class: 'sub' }, 'Set the usual days and hours too, so it works without a phone.'),
      h('div', { class: 'pair' }, h('button', { class: 'primary', onclick: () => payForm(app, d, a) }, 'Set how it is paid'), !a.usual.length && h('button', { onclick: () => usualForm(app, a) }, 'Set usual hours'))))]
}

function payForm(app, d, a) {
  if (!d.rules.length && d.proposed.length && a.kind === 'work') return ask('Your paycheck rule comes first', [h('p', {}, `The app already found your paychecks: ${d.proposed[0].says}. Look that rule over and start using it, then come back here.`)], 'Look it over', async () => { app.go('regular', { draft: d.proposed[0] }) })
  const p = a.pay || {}, rule = h('select', { value: p.regular_id ?? (a.kind === 'work' && !a.pay ? d.rules[0]?.id ?? '' : '') }, h('option', { value: '' }, 'No fixed payday, I send bills or get paid now and then'), d.rules.map(r => h('option', { value: r.id }, r.employer ? `${r.name} from ${r.employer}` : r.name)))
  rule.value = p.regular_id ?? (a.kind === 'work' && !a.pay ? d.rules[0]?.id ?? '' : '')
  const DAYS = Array.from({ length: 31 }, (_, n) => ({ id: String(n + 1), name: n === 30 ? 'the last day' : `the ${n + 1}${[, 'st', 'nd', 'rd'][n + 1 > 3 && n + 1 < 21 ? 0 : (n + 1) % 10] || 'th'}` })), [c1, c2] = (p.cutoffs || '10,25').split(',')
  const f = { rule, c1: pick(DAYS, c1), c2: pick(DAYS, c2 || '25'), lag: h('input', { type: 'number', min: 0, max: 60, value: p.lag ?? 5 }), rate: h('input', { inputmode: 'decimal', placeholder: 'learned from your paychecks', value: p.rate ? fromCents(p.rate) : '' }), keep: h('input', { inputmode: 'decimal', placeholder: 'learned', value: p.keep ? p.keep / 10 : '' }), over: h('input', { type: 'number', min: 1, max: 168, placeholder: 'none', value: p.overtime || '' }) }
  const parts = h('div', { class: 'fields' }), draw = () => {
    const r = d.rules.find(q => q.id === +f.rule.value), days = r?.every === 'twice', weeks = r && ['weekly', '2weeks'].includes(r.every)
    f.rate.placeholder = r ? 'learned from your paychecks' : '45.00'
    parts.replaceChildren(...[field('Paid through', 'p-r', f.rule), r && !weeks && field(days ? 'First covers work up to' : 'Covers work up to', 'p-1', f.c1), days && field('Second covers work up to', 'p-2', f.c2), weeks && field('Days from the last day covered to payday', 'p-g', f.lag), field('An hour, before tax', 'p-h', f.rate), r && field('Left after tax, %', 'p-k', f.keep), field('Overtime after, hours a week', 'p-o', f.over)].flat().filter(Boolean))
  }
  f.rule.onchange = draw; draw()
  ask(`${a.name}: how it is paid`, [parts, h('p', { class: 'sub' }, 'Each paycheck covers the days since the one before it ended. For example, with the 10th and the 25th, the first covers the 26th to the 10th and the second the 11th to the 25th. Leave the rate empty to learn the amounts from your earlier paychecks. Overtime counts as time and a half.'), a.pay && h('p', {}, h('button', { type: 'button', class: 'link', onclick: () => { document.querySelector('#dialog').close(); app.act(() => api(`/time/activities/${a.id}/pay`, { method: 'DELETE' }), 'No pay expected from it') } }, 'Don’t expect pay from this'))], 'Save', async () => {
    const r = d.rules.find(q => q.id === +f.rule.value), rate = f.rate.value.trim() ? toCents(f.rate.value) : null, keep = f.keep.value.trim() ? Math.round(parseFloat(f.keep.value) * 10) : null
    if (f.rate.value.trim() && !(rate > 0)) throw new Error('Write the rate like 25.00.')
    if (keep != null && !(keep > 0 && keep <= 1000)) throw new Error('What is left is a percentage, like 82.')
    await api(`/time/activities/${a.id}/pay`, { method: 'PUT', body: { regular_id: r?.id || null, rate, keep: r ? keep : null, overtime: +f.over.value || null, cutoffs: r?.every === 'twice' ? `${f.c1.value},${f.c2.value}` : f.c1.value, lag: +f.lag.value || 0 } }); s.tab = 'pay'; await app.refresh(); toast('Saved')
  })
}

function usualForm(app, a, u) {
  const v = u || { weekdays: '0,1,2,3,4', start: '08:00', stop: '16:30', unpaid: 30, first: today(), until: null }, on = new Set(v.weekdays.split(',').map(Number)), f = { start: h('input', { type: 'time', required: true, value: v.start }), stop: h('input', { type: 'time', required: true, value: v.stop }), unpaid: h('input', { type: 'number', min: 0, max: 600, value: v.unpaid }), first: h('input', { type: 'date', required: true, value: v.first }), until: h('input', { type: 'date', value: v.until || '' }) }
  if (a.kind === 'sleep' && !u) { WEEK.forEach((_, n) => on.add(n)); f.start.value = '23:00'; f.stop.value = '07:00'; f.unpaid.value = 0 }
  ask(`${a.name}: usual hours`, [h('div', { class: 'pagepicks', role: 'group', 'aria-label': 'Days of the week' }, WEEK.map((w, n) => h('label', {}, h('input', { type: 'checkbox', checked: on.has(n), onchange: e => e.target.checked ? on.add(n) : on.delete(n) }), ` ${w}`))), h('div', { class: 'fields' }, field('From', 'u-s', f.start), field('To', 'u-e', f.stop), field('Unpaid break, minutes', 'u-b', f.unpaid), field('Since', 'u-f', f.first), field('Until', 'u-u', f.until)),
    h('p', { class: 'sub' }, 'These count when nothing better is known: no location that day and nothing you said. When your hours change, end these and add new ones, so earlier days keep theirs. You can also add several, such as a shorter Friday.')], 'Save', async () => {
    if (!on.size) throw new Error('Choose at least one day.')
    await api(u ? `/time/usual/${u.id}` : `/time/activities/${a.id}/usual`, { method: u ? 'PUT' : 'POST', body: { weekdays: [...on], start: f.start.value, stop: f.stop.value, unpaid: +f.unpaid.value || 0, first: f.first.value, until: f.until.value || null } }); await app.refresh(); toast('Saved')
  })
}

// Activities
async function activitiesTab(app, d, head) {
  const cur = app.status.currency, del = (path, said) => app.act(() => api(path, { method: 'DELETE' }), said)
  return [head(h('button', { class: 'primary', onclick: () => activityForm(app, d) }, 'New activity')), h('p', { class: 'sub' }, 'Jobs, your own business, hobbies and anything else you spend time on. Each can have places, usual hours, days off, and money that belongs to it.'),
    d.activities.map(a => h('article', { class: 'rule act' }, h('div', { class: 'head' }, h('h2', {}, dot(colour(a)), ' ', a.name), h('span', { class: 'kind' }, d.kinds[a.kind]), h('span', { class: 'grow' }), h('button', { onclick: () => activityForm(app, d, a) }, 'Edit'), h('button', { onclick: () => del(`/time/activities/${a.id}`, `Deleted ${a.name}`) }, 'Delete')),
      a.kind !== 'home' && h('p', {}, h('b', { class: 'ink' }, 'Usual hours: '), a.usual.map(u => h('span', { class: 'chip' }, `${u.weekdays === '0,1,2,3,4' ? 'Mon to Fri' : u.weekdays === '0,1,2,3,4,5,6' ? 'Every day' : u.weekdays.split(',').map(n => WEEK[n]).join(', ')} ${u.start}–${u.stop}${u.unpaid ? `, ${u.unpaid} min break` : ''}${u.until ? `, until ${u.until}` : ''} `, h('button', { class: 'link small', onclick: () => usualForm(app, a, u) }, 'Change'), ' ', h('button', { class: 'link small', onclick: () => del(`/time/usual/${u.id}`, 'Usual hours deleted') }, 'Delete'))), ' ', h('button', { class: 'link', onclick: () => usualForm(app, a) }, a.usual.length ? 'Add more' : 'Set')),
      h('p', {}, h('b', { class: 'ink' }, 'Places: '), a.spots.length ? a.spots.join(', ') : h('span', { class: 'sub' }, 'none, choose one under Places')),
      !['home', 'sleep'].includes(a.kind) && [h('p', {}, h('b', { class: 'ink' }, 'Days off: '), a.holidays.length ? `${a.holidays.length} holidays${a.holiday_paid ? ', paid' : ''}` : 'no holidays', a.off.map(o => h('span', { class: 'chip' }, `${o.day} ${o.name}${o.minutes ? ', paid' : ''} `, h('button', { class: 'link small', onclick: () => del(`/time/off/${o.id}`, 'Taken back') }, 'Take back'))), ' ', h('button', { class: 'link', onclick: () => offForm(app, a) }, 'Add days off')),
        h('p', {}, h('b', { class: 'ink' }, 'Pay: '), a.pay ? [d.rules.find(r => r.id === a.pay.regular_id)?.name || 'no fixed payday', a.pay.rate && `, ${plain(a.pay.rate, cur)} an hour`, a.pay.regular_id && `, work up to the ${a.pay.cutoffs.replace(',', ' and the ')}`] : h('span', { class: 'sub' }, 'none'), ' ', h('button', { class: 'link', onclick: () => payForm(app, d, a) }, a.pay ? 'Change' : 'Set')),
        h('p', {}, h('b', { class: 'ink' }, 'Money: '), a.items ? `${plain(a.in, cur)} in, ${plain(Math.abs(a.out), cur)} out, ${plain(a.in + a.out, cur)} left ` : h('span', { class: 'sub' }, 'nothing tied to it yet '), h('button', { class: 'link', onclick: () => moneyForm(app, a) }, a.items ? `See all ${a.items} or add more` : 'Add income or expenses'))]))]
}

function activityForm(app, d, a) {
  const f = { name: h('input', { required: true, maxlength: 60, value: a?.name || '' }), kind: pick(Object.entries(d.kinds).map(([id, name]) => ({ id, name })), a?.kind || 'hobby'), paid: h('input', { type: 'checkbox', checked: a ? !!a.holiday_paid : true }) }, on = new Set(a ? a.holidays : []), list = h('details', { open: a?.kind === 'work' }, h('summary', {}, 'Holidays you have off'), h('div', { class: 'hols' }, d.holidays.map(x => h('label', {}, h('input', { type: 'checkbox', checked: on.has(x.key), onchange: e => e.target.checked ? on.add(x.key) : on.delete(x.key) }), ` ${x.name} `, h('span', { class: 'sub small' }, x.next)))), h('p', {}, h('label', {}, f.paid, ' They are paid')))
  const show = () => { list.hidden = ['home', 'sleep', 'hobby'].includes(f.kind.value) }
  f.kind.onchange = show; show()
  ask(a ? `Edit ${a.name}` : 'New activity', [h('div', { class: 'fields' }, field('Name', 'v-n', f.name), field('Kind', 'v-k', f.kind)), list], 'Save', async () => { await api(a ? `/time/activities/${a.id}` : '/time/activities', { method: a ? 'PUT' : 'POST', body: { name: f.name.value, kind: f.kind.value, holidays: [...on], holiday_paid: f.paid.checked } }); await app.refresh(); toast('Saved') })
}
function offForm(app, a) {
  const f = { first: h('input', { type: 'date', required: true, value: today() }), last: h('input', { type: 'date', required: true, value: today() }), name: h('input', { required: true, maxlength: 60, value: 'Vacation' }), paid: h('input', { type: 'checkbox', checked: true }) }
  ask(`${a.name}: days off`, [h('div', { class: 'fields' }, field('First day', 'o-f', f.first), field('Last day', 'o-l', f.last), field('What for', 'o-n', f.name)), h('p', {}, h('label', {}, f.paid, ' Paid, for the usual hours'))], 'Save', async () => { const r = await post(`/time/activities/${a.id}/off`, { first: f.first.value, last: f.last.value, name: f.name.value, paid: f.paid.checked }); await app.refresh(); toast(`${r.days} ${r.days > 1 ? 'days' : 'day'} off`) })
}

/** Money that belongs to an activity, and a search to tie more to it. */
async function moneyForm(app, a) {
  const box = h('div'), find = h('input', { type: 'search', placeholder: 'A name or a category', 'aria-label': 'Find items to add' }), on = new Set(), cur = app.status.currency
  let timer
  const row = (i, last) => h('tr', {}, h('td', { class: 'nowrap' }, i.date), h('td', {}, i.merchant, i.by === 'rule' && h('div', { class: 'sub small' }, 'found by its paycheck rule'), i.tied && h('div', { class: 'sub small' }, 'tied to another activity')), h('td', { class: 'r' }, amt(i.amount, cur, trustOf(i))), h('td', {}, last))
  const draw = async () => {
    const m = await api(`/time/activities/${a.id}/money?find=${encodeURIComponent(find.value.trim())}`); on.clear()
    const add = h('button', { type: 'button', class: 'primary', disabled: true, onclick: async () => { try { await post('/time/tie', { ids: [...on], activity_id: a.id }); find.value = ''; await draw(); app.redraw() } catch (e) { app.fail(e) } } }, 'Add chosen'), tell = () => { add.disabled = !on.size; add.textContent = on.size ? `Add ${on.size}` : 'Add chosen' }
    const boxes = (m.found || []).map(i => [i, h('input', { type: 'checkbox', 'aria-label': `Choose ${i.merchant}`, onchange: e => { e.target.checked ? on.add(i.id) : on.delete(i.id); tell() } })])
    box.replaceChildren(...[m.found && h('section', {}, h('div', { class: 'head' }, h('h3', {}, `${m.found.length}${m.found.length === 200 ? ' or more' : ''} found`), m.found.length > 0 && h('button', { type: 'button', onclick: () => { boxes.forEach(([i, b]) => { b.checked = true; on.add(i.id) }); tell() } }, 'Choose all'), add), m.found.length > 0 && h('div', { class: 'tall' }, table(['Date', 'Who', '>Amount', ''], boxes.map(([i, b]) => row(i, b))))),
      h('section', {}, h('h3', {}, `Belongs to ${a.name}: ${plain(m.in, cur)} in, ${plain(Math.abs(m.out), cur)} out`), m.items.length ? h('div', { class: 'tall' }, table(['Date', 'Who', '>Amount', ''], m.items.slice(0, 200).map(i => row(i, i.by === 'you' && h('button', { type: 'button', class: 'link small', onclick: async () => { await post('/time/tie', { ids: [i.id], activity_id: null }); await draw(); app.redraw() } }, 'Take off'))))) : h('p', { class: 'sub' }, 'Nothing yet. Search for a client, a shop or a category above.'))].filter(Boolean))
  }
  find.oninput = () => { clearTimeout(timer); timer = setTimeout(() => draw().catch(app.fail), 250) }
  await draw().catch(app.fail)
  ask(`Money for ${a.name}`, [h('p', { class: 'sub' }, 'Tying an item to an activity changes neither its category nor its amount.'), find, box], 'Done', async () => {})
}

// Places
async function placesTab(app, d, head) {
  const x = await api('/time/spots'), name = id => d.activities.find(a => a.id === id)?.name
  return [head(h('button', { onclick: () => app.go('places') }, 'Purchases, photos and tracks')),
    x.unnamed.length > 0 && h('section', {}, h('h2', {}, `Places without a name (${x.unnamed.length})`), h('p', { class: 'sub' }, 'From the last 60 days, most time first. Naming one also names every earlier visit.'), table(['Where', '>Visits', '>Time there', 'Last', ''], x.unnamed.map(p => h('tr', {}, h('td', {}, p.guess && h('b', { class: 'ink' }, p.guess === 'home' ? 'Probably home. ' : 'Probably work. '), p.beside ? `${far(p.beside.metres)} ${p.beside.way} of ${p.beside.name}` : '', h('div', { class: 'sub small' }, `${p.lat.toFixed(5)}, ${p.lon.toFixed(5)}`)), h('td', { class: 'r' }, p.visits), h('td', { class: 'r' }, dur(p.minutes)), h('td', { class: 'nowrap' }, p.last), h('td', {}, h('button', { onclick: () => spotForm(app, d, { lat: p.lat, lon: p.lon, guess: p.guess }) }, 'Name it')))))),
    h('section', {}, h('div', { class: 'head' }, h('h2', {}, 'Your places'), h('button', { onclick: () => spotForm(app, d, {}) }, 'Add a place')), x.spots.length ? table(['Name', 'Activity', '>Reach', 'Position', ''], x.spots.map(p => h('tr', {}, h('td', {}, p.name, p.origin === 'owntracks' && h('span', { class: 'sub small' }, ' from OwnTracks')), h('td', {}, name(p.activity_id) || h('span', { class: 'warn' }, 'none yet')), h('td', { class: 'r' }, `${p.radius} m`), h('td', { class: 'sub' }, `${p.lat.toFixed(5)}, ${p.lon.toFixed(5)}`), h('td', {}, h('div', { class: 'pair' }, h('button', { onclick: () => spotForm(app, d, p) }, 'Edit'), h('button', { onclick: () => app.act(() => api(`/time/spots/${p.id}`, { method: 'DELETE' }), `Deleted ${p.name}`) }, 'Delete'))))))
      : h('p', { class: 'sub' }, 'None yet. They appear here once your phone has reported a visit, or you can add one by its position. No map service is contacted, so nobody learns where you go.'))]
}
function spotForm(app, d, p) {
  const guess = p.guess && d.activities.find(a => a.kind === p.guess), f = { name: h('input', { required: true, maxlength: 80, value: p.name || guess?.name || '' }), act: pick(d.activities, p.activity_id ?? guess?.id, 'None'), at: h('input', { required: true, value: p.lat != null ? `${p.lat}, ${p.lon}` : '', placeholder: '40.12345, -75.12345' }), radius: h('input', { type: 'number', min: 30, max: 5000, value: p.radius || 150 }) }
  ask(p.id ? `Edit ${p.name}` : 'Name this place', [h('div', { class: 'fields' }, field('Name', 'l-n', f.name), field('Time there is for', 'l-a', f.act), field('Position', 'l-p', f.at), field('Reach, metres', 'l-r', f.radius)), h('p', { class: 'sub' }, 'Reports within the reach count as being there. Use more for a large site, less when two places are close together.')], 'Save', async () => {
    const at = f.at.value.split(',').map(Number)
    if (at.length !== 2 || at.some(n => !Number.isFinite(n))) throw new Error('Write the position as latitude, longitude.')
    await api(p.id ? `/time/spots/${p.id}` : '/time/spots', { method: p.id ? 'PUT' : 'POST', body: { name: f.name.value, lat: at[0], lon: at[1], radius: +f.radius.value, activity_id: +f.act.value || null } }); await app.refresh(); toast('Saved')
  })
}

// The phone
async function phoneTab(app, d, head) {
  const x = await api('/time/phones'), local = ['localhost', '127.0.0.1'].includes(location.hostname), other = x.hosts.find(q => q.includes('.')), base = local ? other ? `https://${other}${location.port ? ':' + location.port : ''}` : location.origin : location.origin, url = base + x.path
  const add = () => { const name = h('input', { required: true, maxlength: 60, placeholder: 'My phone' }); ask('Connect a phone', [h('p', {}, 'It gets a key of its own. The key can only send locations: it can’t open the app or read anything.'), h('div', { class: 'fields' }, field('Name', 'h-n', name))], 'Make a key', async () => { const r = await post('/time/phones', { name: name.value }); s.key = { ...r, name: name.value }; await app.refresh() }) }
  const file = h('input', { type: 'file', accept: '.rec,.txt', multiple: true, hidden: true }); let target
  file.onchange = async () => { const form = new FormData(); [...file.files].forEach(f => form.append('files', f)); try { const r = await api(`/time/phones/${target}/recorder`, { method: 'POST', form }); await app.refresh(); toast(`${r.read} positions read, ${r.added} new`) } catch (e) { app.fail(e) } }
  const copy = text => h('button', { type: 'button', onclick: async () => { try { await navigator.clipboard.writeText(text); toast('Copied') } catch { toast('Select the text and copy it.') } } }, 'Copy')
  const line = (label, text) => h('tr', {}, h('td', {}, label), h('td', {}, h('code', {}, text)), h('td', {}, text.length > 8 && copy(text)))
  const ago = ts => ts ? new Date(ts * 1000).toLocaleString() : 'nothing yet'
  return [head(h('button', { class: 'primary', onclick: add }, 'Connect a phone')), !x.on && h('p', { class: 'warn' }, 'Keeping locations is switched off in Settings, so what phones send is let go.'),
    s.key && h('div', { class: 'needs' }, h('h2', {}, `Set up OwnTracks on ${s.key.name}`), h('p', {}, 'In OwnTracks, open the connection settings and fill in these. The key is shown only now.'), table(['Setting', 'Value', ''], [line('Mode', 'HTTP'), line('URL', url), line('Authentication', 'On'), line('User name', 'me'), line('Password', s.key.key), line('Tracker ID', 'me'), line('Encryption key', '(empty)')]),
      h('p', { class: 'sub' }, 'The phone has to reach this address. Through Tailscale that works while Tailscale is on; otherwise OwnTracks keeps what it recorded and sends it later. “Significant changes” is the monitoring mode that spares the battery.'), base.startsWith('http:') && h('p', { class: 'warn' }, 'This address isn’t encrypted. Use it only on a network you trust.'), h('button', { onclick: () => { s.key = null; app.redraw() } }, 'I have it, hide the key')),
    x.phones.length ? table(['Phone', 'Last position', '>Positions', '>Battery', 'Use it', ''], x.phones.map(p => h('tr', {}, h('td', {}, p.name, p.problem && h('div', { class: 'warn small' }, p.problem)), h('td', {}, ago(p.last), p.last_at && h('div', { class: 'sub small' }, `last heard ${new Date(p.last_at).toLocaleString()}`)), h('td', { class: 'r' }, p.fixes.toLocaleString()), h('td', { class: 'r' }, p.battery == null ? '' : `${p.battery}%`), h('td', {}, h('input', { type: 'checkbox', checked: !!p.counts, 'aria-label': `Use ${p.name} for visits`, onchange: async e => { await api(`/time/phones/${p.id}`, { method: 'PATCH', body: { counts: e.target.checked } }); app.redraw() } })),
      h('td', {}, h('div', { class: 'pair' }, h('button', { title: 'The .rec files of an OwnTracks Recorder', onclick: () => { target = p.id; file.click() } }, 'Add its history'), h('button', { onclick: () => ask(`Remove ${p.name}?`, [h('p', {}, `Its key stops working and its ${p.fixes.toLocaleString()} positions are deleted. This can’t be undone. Hours you confirmed stay.`)], 'Remove', async () => { await api(`/time/phones/${p.id}`, { method: 'DELETE' }); await app.refresh() }) }, 'Remove'))))))
      : !s.key && h('div', { class: 'empty' }, h('h1', {}, 'No phone connected'), h('p', {}, 'OwnTracks is a free app for iPhone and Android that sends your position only to an address you choose. Here that is this computer. Locations stay in this app’s own database.')), file,
    x.phones.some(p => p.fixes) && h('p', {}, h('button', { class: 'link', onclick: () => { const day = h('input', { type: 'date', required: true }); ask('Forget old positions', [h('p', {}, 'Deletes every position from before this day. It can’t be undone. Confirm the hours of those days first if you want to keep them.'), h('div', { class: 'fields' }, field('Before', 'h-d', day))], 'Delete them', async () => { const r = await api(`/time/fixes?before=${day.value}`, { method: 'DELETE' }); await app.refresh(); toast(`${r.deleted} positions deleted`) }) } }, 'Forget old positions'))]
}

// What other trackers recorded, before this app or beside it
async function pastTab(app, d, head) {
  const x = await api('/time/history'), path = h('input', { value: s.path || '', placeholder: '/home/me/location-data', 'aria-label': 'Folder or file on the computer', size: 44 }), open = x.names.filter(n => !n.activity_id), sure = open.filter(n => n.guess)
  const read = h('button', { class: 'primary', onclick: async () => {
    if (!path.value.trim()) return toast('Write where the export is.')
    s.path = path.value; read.disabled = true; read.textContent = 'Reading…'
    try { const r = await post('/time/history', { path: path.value }); await app.refresh(); toast(Object.values(r.read).map(a => `${a.name}: ${a.first} to ${a.last}`).join('. ')) } catch (e) { read.disabled = false; read.textContent = 'Read it'; app.fail(e) }
  } }, 'Read it')
  const set = (n, place, v) => app.act(() => post('/time/history/names', { names: [{ app: n.app, label: n.label, place, activity_id: v === 'new' ? null : +v || null, create: v === 'new' }] }), 'Saved')
  const choose = (n, p) => { const q = h('select', { 'aria-label': `Activity for ${n.label}${p ? ` at ${p.place}` : ''}`, onchange: e => set(n, p?.place || '', e.target.value) }, h('option', { value: '' }, p ? 'As above' : 'None'), d.activities.map(a => h('option', { value: a.id }, a.name)), !p && !d.activities.some(a => a.name.toLowerCase() === n.label.toLowerCase()) && h('option', { value: 'new' }, 'New activity with this name')); q.value = (p || n).activity_id ?? ''; return q }
  const opened = s.opened ||= new Set(), key = n => `${n.app} ${n.label}`, shown = n => opened.has(key(n)) || n.places.some(p => p.activity_id)
  const row = n => [h('tr', {}, h('td', {}, n.label, h('div', { class: 'sub small' }, n.app_name, n.places.length > 1 && !shown(n) && [', ', h('button', { class: 'link small', onclick: () => { opened.add(key(n)); app.redraw() } }, `${n.places.length} places`)])), h('td', { class: 'r' }, dur(n.seconds / 60)), h('td', { class: 'r' }, n.times.toLocaleString()), h('td', { class: 'nowrap sub' }, `${n.first} to ${n.last}`), h('td', {}, choose(n))),
    ...(shown(n) ? n.places.slice(0, 20).map(p => h('tr', { class: 'under' }, h('td', {}, `at ${p.place}`), h('td', { class: 'r' }, dur(p.seconds / 60)), h('td'), h('td', { class: 'nowrap sub' }, `${p.first} to ${p.last}`), h('td', {}, choose(n, p)))) : [])]
  return [head(), h('p', { class: 'sub' }, 'Years of history from Life Cycle, Moves and Arc. It fills the times your phone didn’t report to this app. What you said always comes first.'),
    h('div', { class: 'offer' }, h('p', {}, 'Give the folder or file on the computer this app runs on. Zip files can stay zipped, and nothing in there is changed.'), h('div', { class: 'pair where' }, path, read), h('p', { class: 'sub small' }, 'Reading a newer export later adds the new days and replaces the ones it covers.')),
    x.histories.length > 0 && table(['App', 'From', 'To', '>Visits and trips', 'Use it', ''], x.histories.map(a => h('tr', {}, h('td', {}, a.name, h('div', { class: 'sub small' }, `read ${a.read_at.slice(0, 10)}`)), h('td', { class: 'nowrap' }, a.first), h('td', { class: 'nowrap' }, a.last), h('td', { class: 'r' }, a.entries.toLocaleString()), h('td', {}, h('input', { type: 'checkbox', checked: !!a.counts, 'aria-label': `Use ${a.name}`, onchange: e => app.act(() => api(`/time/history/${a.id}`, { method: 'PATCH', body: { counts: e.target.checked } }), 'Saved') })),
      h('td', {}, h('button', { onclick: () => ask(`Remove what ${a.name} recorded?`, [h('p', {}, 'The export itself stays where it is, so you can read it again. Hours you confirmed stay too.')], 'Remove', async () => { await api(`/time/history/${a.id}`, { method: 'DELETE' }); await app.refresh() }) }, 'Remove'))))),
    x.histories.length > 1 && h('p', { class: 'sub' }, 'Where several know the same moment, the one higher up in this list counts.'),
    x.names.length > 0 && h('section', {}, h('h2', {}, 'What they called things'), h('p', { class: 'sub' }, 'Choose the activity each name stands for. Names without one still show under their own name. If you had several jobs that were all called Work, open its places and choose one for each.'),
      sure.length > 0 && h('div', { class: 'needs' }, h('p', {}, h('b', { class: 'ink' }, 'These look clear: '), sure.map(n => `${n.label} (${n.app_name})`).join(', '), '.'), h('button', { class: 'primary', onclick: () => app.act(() => post('/time/history/names', { names: sure.map(n => ({ app: n.app, label: n.label, activity_id: n.guess })) }), 'Saved') }, 'Set them all')),
      table(['Name', '>Time', '>Times', 'When', 'Activity'], x.names.slice(0, s.all ? undefined : 40).flatMap(row)), x.names.length > 40 && !s.all && h('button', { class: 'link', onclick: () => { s.all = true; app.redraw() } }, `Show all ${x.names.length}`))]
}

/** On an item's own page: which activity it was for. */
export const activityPick = (app, b) => {
  if (!b.activities?.length) return null
  const p = pick(b.activities, b.activity?.id, 'None'); p.id = 'f-activity'
  p.onchange = () => app.act(() => post('/time/tie', { ids: [b.item.id], activity_id: +p.value || null }), 'Saved', null, { kind: 'item', id: b.item.id })
  return h('p', {}, h('label', {}, 'Belongs to the activity ', p))
}
