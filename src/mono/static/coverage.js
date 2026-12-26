// Which months (or quarters, or years) each account's documents cover, and what its statements say besides transactions.
import { api, h, plain } from './lib.js'

const SAYS = { statement: 'Statement', missing: 'No statement, though there should be one', export: 'Every day is in an export', partial: 'Some days are in an export', none: 'Nothing', closed: 'The account was closed', future: 'Not yet' }
const UNIT = { month: 'month', quarter: 'quarter', year: 'year' }

function cell(app, c, year) {
  const docs = c.statements, label = `${c.label} ${year}`
  const why = docs.length ? `${label}: ${docs.map(d => `${d.name} (${d.from} to ${d.to}), ${d.says || 'nothing to check'}`).join('; ')}`
    : c.state === 'partial' ? `${label}: ${Math.round(c.share * 100)}% of the days are in an export` : c.state === 'missing' && c.share ? `${label}: ${SAYS.missing}. An export covers ${Math.round(c.share * 100)}% of the days`
      : `${label}: ${SAYS[c.state]}`
  const el = h(docs.length ? 'button' : 'span', { class: `cov ${c.state} ${c.badge || ''}`, title: why, 'aria-label': why, ...(docs.length && { onclick: () => app.go('document', docs[0].source_id) }) }, c.label.slice(0, 3))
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

export async function coverageOf(app) {
  const all = await api('/coverage'), accounts = await api('/accounts')
  const by = Object.fromEntries(accounts.map(a => [a.id, a]))
  const blocks = all.accounts.filter(a => a.kind).map(a => {
    const head = [a.institution, a.name].filter(Boolean).join(', ') + (a.last4 ? ` …${a.last4}` : '') + (a.closed_on ? `, closed ${a.closed_on}` : '')
    const note = [a.statements && `${a.statements} statement${a.statements === 1 ? '' : 's'}`, a.exports.length && `${a.exports.length} export${a.exports.length === 1 ? '' : 's'}`,
      a.missing.length && `${a.missing.length} missing`].filter(Boolean).join(', ')
    return h('section', { class: 'covblock' }, h('h2', {}, head, ' ', h('span', { class: 'sub' }, note)),
      h('div', { class: `covgrid per-${a.kind}`, role: 'group', 'aria-label': `${head}, documents by ${UNIT[a.kind]}` }, a.years.map(y => [h('span', { class: 'covyear' }, y.year), ...y.cells.map(c => cell(app, c, y.year))])),
      a.missing.length > 0 && h('p', { class: 'warn' }, `Missing: ${a.missing.slice(0, 12).join(', ')}${a.missing.length > 12 ? ` and ${a.missing.length - 12} more` : ''}. Going by the statements before and after, or by how often they come.`),
      a.exports.length > 0 && h('p', { class: 'sub' }, 'Exports: ', a.exports.map((e, n) => [n ? '; ' : '', h('button', { class: 'link', onclick: () => app.go('document', e.source_id) }, e.name), ` ${e.from} to ${e.to}`])),
      figures(app, by[a.id] || a))
  })
  if (!blocks.length) return null
  return [h('h2', { class: 'gap' }, 'Documents over time'),
    h('p', { class: 'sub' }, 'One box per statement period. Click a box to open its statement.', all.unplaced ? ` ${all.unplaced} statement part(s) aren’t in an account yet, so they aren’t shown.` : ''),
    h('div', { class: 'covkey' }, [['statement pass', 'Statement, adds up'], ['statement review', 'Statement, something to check'], ['statement fail', 'Statement, doesn’t add up'], ['missing', 'Missing'], ['export', 'Export, every day'], ['partial', 'Export, some days'], ['none', 'Nothing']]
      .map(([k, t]) => h('span', {}, h('span', { class: `cov ${k}`, 'aria-hidden': 'true' }), t))), ...blocks]
}
