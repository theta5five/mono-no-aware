// Which months (or quarters, or years) each account's documents cover, and what its statements say besides transactions.
import { api, h, plain } from './lib.js'

const SAYS = { statement: 'Statement', missing: 'No statement, though there should be one', export: 'Every day is in an export', partial: 'Some days are in an export', quiet: 'Probably no statement, as the card wasn’t used', none: 'Nothing', closed: 'The account was closed', future: 'Not yet' }
const UNIT = { month: 'month', quarter: 'quarter', year: 'year' }

function cell(app, c, year) {
  const docs = c.statements, label = `${c.label} ${year}`
  const why = docs.length ? `${label}: ${docs.map(d => `${d.name} (${d.from} to ${d.to}), ${d.says || 'nothing to check'}`).join('; ')}`
    : c.state === 'partial' ? `${label}: ${Math.round(c.share * 100)}% of the days are in an export` : c.state === 'missing' && c.share ? `${label}: ${SAYS.missing}. An export covers ${Math.round(c.share * 100)}% of the days`
      : `${label}: ${SAYS[c.state]}${c.why ? `. ${c.why}` : ''}`
  const apart = c.parts?.length > 1 || c.parts?.some(p => p.ends) ? `. ${c.parts.map(p => `${p.name}: ${SAYS[p.state].toLowerCase()}${p.ends ? ', closed' : ''}`).join('; ')}` : c.ends ? '. The account closed here' : ''
  const el = h(docs.length ? 'button' : 'span', { class: `cov ${c.state} ${c.badge || ''} ${c.ends ? 'closes' : ''}`, title: why + apart, 'aria-label': why + apart, ...(docs.length && { onclick: () => app.go('document', docs[0].source_id) }) }, c.label.slice(0, 3))
  if (c.share && c.state !== 'statement') el.style.setProperty('--share', `${Math.round(c.share * 100)}%`)
  return el
}

/** Statements in a row that say the same, as one stretch. Newest first. */
const runs = history => history.reduce((out, x) => { const r = out.at(-1); if (r && r.first.value === x.value) r.last = x; else out.push({ first: x, last: x }); return out }, [])

function figures(app, a) {
  const box = h('div', {}, h('p', { class: 'sub' }, 'Loading…'))
  const load = async () => {
    const list = await api(`/accounts/${a.id}/details`)
    if (!list.length) return box.replaceChildren(h('p', { class: 'sub' }, 'Its statements state no rates, totals for the year or fees that could be read.'))
    const show = x => x.kind === 'money' && x.amount != null ? plain(x.amount, a.currency) : x.value
    box.replaceChildren(h('div', { class: 'scroll' }, h('table', {}, h('thead', {}, h('tr', {}, ['As printed', 'Latest', 'Stated', 'Before that'].map(t => h('th', {}, t)))),
      h('tbody', {}, list.map(f => h('tr', {}, h('td', {}, f.name, f.subject && h('div', { class: 'sub' }, f.subject), f.latest.table_title && h('div', { class: 'sub' }, `in “${f.latest.table_title}”`)),
        h('td', { class: 'ink' }, show(f.latest)), h('td', { class: 'nowrap' }, h('button', { class: 'link', onclick: () => app.go('document', f.latest.source_id) }, runs(f.history)[0].last.as_of === f.latest.as_of ? f.latest.as_of : `since ${runs(f.history)[0].last.as_of}`)),
        h('td', { class: 'sub' }, runs(f.history).slice(1, 6).map((r, n) => [n ? '; ' : '', h('button', { class: 'link', title: r.last.source_name, onclick: () => app.go('document', r.last.source_id) },
          `${show(r.last)} ${r.first.as_of === r.last.as_of ? `on ${r.last.as_of}` : `from ${r.last.as_of} to ${r.first.as_of}`}`)]), f.changed ? '' : runs(f.history).length === 1 && f.history.length > 1 ? `the same on all ${f.history.length}` : '')))))),
      h('p', { class: 'sub' }, 'These are what the statements say, not worked out. Each counts from its statement’s closing date.'))
  }
  const d = h('details', { ontoggle: e => e.target.open && load().catch(app.fail) }, h('summary', {}, 'Rates, totals for the year and fees its statements state'), box)
  return d
}

/** One row of boxes for a year. After an account closed there are no boxes, only the day. */
function yearRow(app, a, y) {
  const cells = [...y.cells]
  while (cells.length && cells.at(-1).state === 'closed') cells.pop()
  if (!cells.length) return null
  const left = y.cells.length - cells.length, shut = cells.some(c => c.ends) && a.closed_on
  const end = left > 0 && h('span', { class: 'covend' }, shut ? `Closed ${a.closed_on}` : '')
  if (end) end.style.gridColumn = `span ${left}`
  return [h('span', { class: 'covyear' }, y.year), ...cells.map(c => cell(app, c, y.year)), end]
}

const grid = (app, a, head) => h('div', { class: `covgrid per-${a.kind}`, role: 'group', 'aria-label': `${head}, documents by ${UNIT[a.kind]}` }, a.years.map(y => yearRow(app, a, y)))

/** all: /coverage. accounts: /accounts. place: account ids in the order they stand above. */
export function coverageOf(app, all, accounts, place) {
  const by = Object.fromEntries(accounts.map(a => [a.id, a]))
  const single = a => {
    const head = [a.institution, a.name].filter(Boolean).join(', ') + (a.last4 ? ` …${a.last4}` : '') + (a.closed_on ? `, closed ${a.closed_on}` : '')
    const never = a.quiet?.length, note = [a.statements && `${a.statements} statement${a.statements === 1 ? '' : 's'}`, a.exports.length && `${a.exports.length} export${a.exports.length === 1 ? '' : 's'}`,
      a.missing.length && `${a.missing.length} missing`, never && `${never} probably never made`].filter(Boolean).join(', ')
    return h('section', { class: 'covblock', id: `papers-${a.id}` }, h('h2', {}, head, ' ', h('span', { class: 'sub' }, note)),
      grid(app, a, head),
      a.missing.length > 0 && h('p', { class: 'warn' }, `Missing: ${a.missing.slice(0, 12).join(', ')}${a.missing.length > 12 ? ` and ${a.missing.length - 12} more` : ''}. Going by the statements before and after, or by how often they come.`),
      a.exports.length > 0 && h('p', { class: 'sub' }, 'Exports: ', a.exports.map((e, n) => [n ? '; ' : '', h('button', { class: 'link', onclick: () => app.go('document', e.source_id) }, e.name), ` ${e.from} to ${e.to}`])),
      figures(app, by[a.id] || a))
  }
  const sorted = all.accounts.filter(a => a.kind).toSorted((x, y) => place.indexOf(x.id) - place.indexOf(y.id)), done = new Set()
  const joint = t => {
    const began = a => by[a.id]?.first || '9999', mine = sorted.filter(a => t.ids.includes(a.id)), oldest = mine.toSorted((x, y) => began(x).localeCompare(began(y)))
    const chain = mine.filter(a => !by[a.id]?.moved_to).length === 1
    return h('section', { class: 'covblock', id: `papers-set-${t.ids[0]}` }, h('h2', {}, t.name, ' ', h('span', { class: 'sub' }, `${mine.length} accounts, ${t.statements} statement${t.statements === 1 ? '' : 's'}${t.missing.length ? `, ${t.missing.length} missing` : ''}`)),
      h('p', { class: 'sub' }, oldest.map(a => `${a.name}${a.closed_on ? ` (closed ${a.closed_on})` : ''}`).join(chain ? ', then ' : ', ')),
      grid(app, t, t.name), h('details', {}, h('summary', {}, 'Each account apart'), mine.map(single)))
  }
  const blocks = sorted.map(a => {
    const t = all.together.find(x => x.ids.includes(a.id))
    if (!t) return single(a)
    if (done.has(t)) return null
    done.add(t)
    return joint(t)
  }).filter(Boolean)
  if (!blocks.length) return null
  return [h('h2', { class: 'gap' }, 'Documents over time'),
    h('p', { class: 'sub' }, 'One box per statement period. Click a box to open its statement.', all.unplaced ? ` ${all.unplaced} statement part(s) aren’t in an account yet, so they aren’t shown.` : ''),
    h('div', { class: 'covkey' }, [['statement pass', 'Statement, adds up'], ['statement review', 'Statement, something to check'], ['statement fail', 'Statement, doesn’t add up'], ['missing', 'Missing'], ['quiet', 'Probably never made'], ['export', 'Export, every day'], ['partial', 'Export, some days'], ['none', 'Nothing'], ['none closes', 'An account closed']]
      .map(([k, t]) => h('span', {}, h('span', { class: `cov ${k}`, 'aria-hidden': 'true' }), t))), ...blocks]
}
