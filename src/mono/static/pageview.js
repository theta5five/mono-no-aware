// How a document was read: its tables, their columns, and every line that became a transaction or was left out, drawn on the page.
import { api, h, pick, plain, post, svg, toast } from './lib.js'

const show = { tables: true, columns: true, lines: true }
const ROLE = { date: 'Date', description: 'Description', out: 'Money out', in: 'Money in', balance: 'Balance', amount: 'Amount', rate: 'Rate', year: 'Year to date', period: 'This period',
  interest: 'Interest', dividend: 'Dividends', check: 'Check number', account: 'Account' }
let page = 1, shownFor = null

function overlay(app, l) {
  const w = l.width, size = Math.max(14, w / 70), layer = svg('svg', { viewBox: `0 0 ${w} ${l.height}`, class: 'overlay', role: 'img', 'aria-label': 'What was found on this page' })
  const tag = (x, y, text, cls) => { const t = svg('text', { x: x + size * .3, y: y - size * .35, 'font-size': size, class: cls }); t.textContent = text; return t }
  const groups = l.tables.map(t => {
    const g = svg('g', { class: 'table' }), [x0, y0, x1, y1] = t.box
    if (show.columns) for (const c of t.columns) {
      const [a, b, e, f] = c.box
      g.append(svg('rect', { x: a - 3, y: b - 3, width: e - a + 6, height: f - b + 6, class: `col ${c.role || ''}` }, svg('title', {}, `Column: ${c.name || 'no name'}${c.role ? `, read as ${ROLE[c.role].toLowerCase()}` : ''}`)))
    }
    if (show.tables) g.append(svg('rect', { x: x0 - 8, y: y0 - 6, width: x1 - x0 + 16, height: y1 - y0 + 12, class: `tbl ${t.kind}`, tabindex: 0 }, svg('title', {}, `${t.kind_name}: ${t.title || 'no title'}. ${t.why}`)))
    if (show.columns) for (const c of t.columns) if (c.role) g.append(tag(c.box[0] - 3, c.box[3] + size * 1.25, ROLE[c.role], 'coltag'))
    return g
  })
  layer.append(...groups)
  if (show.lines) for (const m of l.marks) {
    const [x0, y0, x1, y1] = m.box
    layer.append(svg('rect', { x: x0 - 4, y: y0 - 2, width: x1 - x0 + 8, height: y1 - y0 + 4, class: `mark ${m.state === 'row' ? 'read' : 'out'}`, tabindex: 0,
      onclick: () => m.state === 'row' ? app.go('review', { kind: 'item', id: m.item_id }) : app.go('readrule', { id: m.rule }) },
    svg('title', {}, m.state === 'row' ? `Read as ${m.says}. Click to open it` : `Left out by a rule: ${m.says}. Click to see the rule`)))
  }
  if (show.tables) for (const t of l.tables) layer.append(tag(t.box[0] - 8, t.box[1] - 6, `${t.kind_name}${t.title ? `: ${t.title.slice(0, 70)}` : ''}`, `tbltag ${t.kind}`))
  return layer
}

const legend = () => h('div', { class: 'covkey' }, [['tbl', 'Table, rows can be transactions'], ['tbl skip', 'Table whose rows aren’t transactions'], ['col out', 'Money out column'], ['col in', 'Money in column'],
  ['mark read', 'Read as a transaction'], ['mark out', 'Left out by a rule']].map(([k, t]) => h('span', {}, h('span', { class: `swatch ${k}`, 'aria-hidden': 'true' }), t)), h('span', { class: 'sub' }, 'Point at a table to see what each column was read as.'))

export function readingPart(app, d) {
  const s = d.source, id = s.id
  if (shownFor !== id) { page = 1; shownFor = id }
  const pages = s.mime === 'application/pdf' ? Math.max(1, d.pages) : 1
  const stage = h('div', { class: 'stage' }), notes = h('div', {})
  const draw = async () => {
    const img = h('img', { src: `/api/sources/${id}/pages/${page}?large=true`, alt: `Page ${page} of ${s.name}` })
    stage.replaceChildren(img); notes.replaceChildren(h('p', { class: 'sub' }, 'Looking at the page…'))
    try {
      const l = await api(`/sources/${id}/pages/${page}/layout`)
      stage.replaceChildren(img, overlay(app, l))
      const read = l.marks.filter(m => m.state === 'row').length, out = l.marks.length - read
      notes.replaceChildren(legend(), h('p', { class: 'sub' }, l.tables.length ? `${l.tables.length} table${l.tables.length === 1 ? '' : 's'} on this page. ` : 'No tables found on this page. ',
        `${read} line${read === 1 ? '' : 's'} read as transactions${out ? `, ${out} left out by rules` : ''}. Hover over a box to see why.`),
      l.tables.length > 0 && h('ul', { class: 'tables' }, l.tables.map(t => h('li', {}, h('b', {}, t.title || '(no title)'), ` is ${t.kind_name.toLowerCase()}, because ${t.why}. `,
        h('span', { class: 'sub' }, t.columns.map(c => c.name || ROLE[c.role] || '?').join(' | '), `, ${t.rows} line${t.rows === 1 ? '' : 's'}`)))))
    } catch (e) { notes.replaceChildren(h('p', { class: 'warn' }, e.message)) }
  }
  const toggles = Object.entries({ tables: 'Tables', columns: 'Columns', lines: 'Lines read' }).map(([k, t]) => h('label', {}, h('input', { type: 'checkbox', checked: show[k], onchange: e => { show[k] = e.target.checked; draw() } }), ' ', t))
  const pager = pages > 1 && h('div', { class: 'seg', role: 'group', 'aria-label': 'Page' }, Array.from({ length: pages }, (_, n) => h('button', { 'aria-pressed': String(n + 1 === page), onclick: e => {
    page = n + 1; e.target.parentElement.querySelectorAll('button').forEach((b, k) => b.setAttribute('aria-pressed', String(k === n))); draw()
  } }, n + 1)))
  const as = pick(app.status.read_as.map(([k, t]) => ({ id: k, name: t })), s.read_as || '', 'Let the app decide')
  as.setAttribute('aria-label', 'What this document is')
  as.onchange = async () => {
    try { toast('Reading it again…'); await post('/sources/many', { ids: [id], read_as: as.value || 'auto' }); await app.refresh(); toast(as.value ? 'Read again as you said' : 'Read again, letting the app decide') } catch (e) { app.fail(e) }
  }
  const all = [...d.sections.flatMap(x => x.details.map(f => ({ ...f, part: x.label, currency: x.currency }))), ...d.details.map(f => ({ ...f, part: 'Whole document' }))]
  const figures = all.length > 0 && h('details', {}, h('summary', {}, `Figures it states besides transactions (${all.length})`),
    h('div', { class: 'scroll' }, h('table', {}, h('thead', {}, h('tr', {}, ['As printed', 'Value', d.sections.length > 1 ? 'Account’s part' : '', 'Where'].filter(Boolean).map(t => h('th', {}, t)))),
      h('tbody', {}, all.map(f => h('tr', {}, h('td', {}, f.name, f.subject && h('div', { class: 'sub' }, f.subject)), h('td', { class: 'ink' }, f.kind === 'money' && f.amount != null ? plain(f.amount, f.currency || app.status.currency) : f.value),
        d.sections.length > 1 && h('td', {}, f.part || 'Whole document'), h('td', { class: 'sub' }, f.table_title ? `“${f.table_title}”, ` : '', `line ${f.line}`)))))),
    h('p', { class: 'sub' }, 'They show on the account’s page, next to the same figure from earlier statements.'))
  const body = [h('div', { class: 'head' }, h('label', {}, 'It is ', as), pager, h('span', { class: 'grow' }), ...toggles),
    d.pictures ? [h('div', { class: 'pageview' }, stage, notes)] : h('p', { class: 'sub' }, 'There’s no picture of this file to draw on.'),
    !d.pictures && d.tables.length > 0 && h('ul', { class: 'tables' }, d.tables.map(t => h('li', {}, h('b', {}, t.title || '(no title)'), ` is ${t.kind_name.toLowerCase()}, because ${t.why}. `, h('span', { class: 'sub' }, t.columns.join(' | '))))),
    figures]
  const box = h('details', { class: 'reading', ontoggle: e => { if (e.target.open && d.pictures && !stage.childElementCount) draw() } }, h('summary', {}, 'How it was read: tables, columns and lines'), body)
  return box
}
