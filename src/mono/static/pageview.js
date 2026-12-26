// What a document was taken for, what was pulled from which part of it, and the boxes to correct that on the page itself.
import { api, h, pick, plain, post, svg, toast } from './lib.js'
import { accountForm } from './views.js'

const show = { tables: true, columns: true, lines: false }
let page = 1, shownFor = null, why = false, open = null                     // open: whether the page view is unfolded; null until the user says
const share = (n, whole) => Math.max(0, Math.min(1, n / whole))
export const partOf = (id, n, [x0, y0, x1, y1]) => `/api/sources/${id}/pages/${n}/part?x0=${x0.toFixed(5)}&y0=${y0.toFixed(5)}&x1=${x1.toFixed(5)}&y1=${y1.toFixed(5)}`

const checkList = (app, checks) => checks.length > 0 && h('ul', { class: 'checks' }, checks.map(c => h('li', { class: c.ok ? 'yes' : c.ok === false ? 'no' : 'unsure' },
  h('span', { class: 'sign', role: 'img', 'aria-label': c.ok ? 'Proven' : c.ok === false ? 'Wrong' : 'Can’t tell' }, c.ok ? '✓' : c.ok === false ? '✗' : '?'),
  c.item_id ? h('button', { class: 'link', onclick: () => app.go('review', { kind: 'item', id: c.item_id }) }, c.says) : c.says)))
const because = why => why.length ? `, because ${why.length > 1 ? `${why.slice(0, -1).join(', ')} and ${why.at(-1)}` : why[0]}` : ''
const effect = (app, r) => [h('b', {}, r.name), `: ${r.rows ? `${r.rows} transaction${r.rows === 1 ? '' : 's'}` : 'no transactions'}`,
  r.in > 0 && `, ${plain(r.in, app.status.currency)} in`, r.out < 0 && `, ${plain(-r.out, app.status.currency)} out`, '. ']

let busy = false
async function keep(app, run, said) {
  if (busy) return toast('Still reading it again. One moment.')
  busy = true
  document.querySelectorAll('.verdict button, .verdict select, .pageview button, .pageview select, .tools button').forEach(b => { b.disabled = true })
  try {
    toast('Reading it again…')
    try { await run() } finally { busy = false }
    const last = (await api('/decisions'))[0]
    await app.refresh()
    toast(said, last && { label: 'Undo', run: () => app.undo(last.id) })
  } catch (e) { app.fail(e); app.redraw() }
}

/** Every criterion for a correct reading, and how this document does on it. */
export function readingVerdict(app, r) {
  if (!r || r.state === 'none') return null
  const sign = c => c.ok ? ['yes', '✓', 'Holds'] : c.ok === false ? ['no', '✗', 'Doesn’t hold'] : ['unsure', '?', 'Not known']
  return h('details', { class: `verdict ${{ pass: 'yes', fail: 'no' }[r.state] || ''}`, open: r.state !== 'pass' }, h('summary', {}, h('b', { class: { pass: 'goodtext', fail: 'warn' }[r.state] || 'guessy' }, `${{ pass: '✓ ', fail: '✗ ', review: '? ' }[r.state]}${r.says}`), h('span', { class: 'sub' }, ` ${r.criteria.filter(c => c.ok).length} of ${r.criteria.length} checks hold`)),
    r.state === 'pass' && h('p', { class: 'sub' }, 'Its amounts and dates need no checking by you.'),
    h('ul', { class: 'checks' }, r.criteria.map(c => { const [cls, mark, says] = sign(c); return h('li', { class: cls }, h('span', { class: 'sign', role: 'img', 'aria-label': says }, mark), h('span', {}, h('span', { class: 'ink' }, c.says), !c.needed && c.ok === null && h('span', { class: 'sub' }, ' (not needed)'), c.why && h('div', { class: 'sub' }, `${c.why[0].toUpperCase()}${c.why.slice(1)}`))) })),
    h('button', { class: 'link', onclick: () => app.go('documents', { criteria: true }) }, 'What counts as read correctly'))
}

/** What it is, why, what proves it, and the other things it could be. */
export function verdictPart(app, d) {
  const j = d.judged, id = d.source.id
  if (!j) return null
  const tried = h('div', { 'aria-live': 'polite' }), article = n => /^[aeiou]/i.test(n) ? 'an' : 'a'
  const kinds = app.status.read_as.map(([k, t]) => ({ id: k, name: t }))
  const as = pick(kinds, kinds.some(k => k.id === j.kind) ? j.kind : 'document'); as.setAttribute('aria-label', 'What this document is')
  const attempt = async kind => {
    as.value = kind
    if (kind === j.kind) return tried.replaceChildren()
    tried.replaceChildren(h('p', { class: 'sub' }, 'Trying it…'))
    try {
      const r = await post(`/sources/${id}/try`, { read_as: kind })
      tried.replaceChildren(h('div', { class: 'trying' }, h('p', {}, 'Read that way it is a ', effect(app, r)), checkList(app, r.checks), h('div', { class: 'head' },
        h('button', { class: 'primary', onclick: () => keep(app, () => post('/sources/many', { ids: [id], read_as: kind }), 'Read again as you said') }, `Yes, it’s ${article(r.name)} ${r.name.split(/,| or /)[0].toLowerCase()}`),
        h('button', { onclick: () => { as.value = j.kind; tried.replaceChildren() } }, 'Leave it as it was'))))
    } catch (e) { tried.replaceChildren(h('p', { class: 'warn' }, e.message)) }
  }
  as.onchange = () => attempt(as.value)
  const others = j.others.filter(o => !o.wrong && o.kind !== 'document')
  const wrong = j.checks.filter(c => !c.ok), more = h('div', { hidden: !why },
    h('p', {}, j.by === 'app' ? `${j.name}${because(j.why)}.` : `Read as ${article(j.name)} ${j.name.toLowerCase()}, as you said.`),
    checkList(app, j.checks.filter(c => c.ok)),
    h('div', { class: 'head' }, j.by === 'app' && h('button', { title: 'Rule this out and let the app take its next best guess', onclick: () => keep(app, () => post(`/sources/${id}/wrong`), 'Ruled out. This is the next best guess.') }, 'That’s wrong, guess again'),
      (j.by === 'you' || j.ruled_out.length > 0) && h('button', { onclick: () => keep(app, () => post('/sources/many', { ids: [id], read_as: 'auto' }), 'Read again, letting the app decide') }, 'Let the app decide')),
    others.length > 0 && h('p', { class: 'sub' }, 'It could also be ', others.map((o, n) => [n ? '; ' : '', h('button', { class: 'link', onclick: () => attempt(o.kind) }, o.name.toLowerCase()), ` (${o.why.join(', ')})`]), '.'),
    j.ruled_out.length > 0 && h('p', { class: 'sub' }, `You ruled out: ${j.ruled_out.map(k => (kinds.find(x => x.id === k)?.name || k).toLowerCase()).join(', ')}.`))
  return h('div', { class: 'verdict' },
    h('div', { class: 'head' }, h('label', {}, j.by === 'you' ? 'You said this is: ' : 'This looks like: ', as), h('span', { class: 'grow' }),
      h('button', { class: 'link', 'aria-expanded': String(why), onclick: e => { why = !why; more.hidden = !why; e.target.setAttribute('aria-expanded', why); e.target.textContent = why ? 'Less' : 'Why, and what else it could be' } }, why ? 'Less' : 'Why, and what else it could be')),
    checkList(app, wrong), tried, more)
}

/** Which account each page is about, for when the app can't tell. */
function pageAccounts(app, d) {
  const name = v => v ? app.status.accounts.find(a => a.id === +v)?.name || 'an account' : 'no transactions', chosen = Object.keys(d.page_map).length > 0, picks = []
  const send = (pages, said) => keep(app, () => api(`/sources/${d.source.id}/pages`, { method: 'PUT', body: { pages } }), said)
  return h('details', { class: 'pageacc' }, h('summary', {}, chosen ? `Pages by account: ${Object.entries(d.page_map).map(([p, v]) => `${p} ${name(v)}`).join(', ')}` : 'Accounts by page: worked out by the app'),
    h('p', { class: 'sub' }, 'Only needed when the parts above are wrong. Choosing one also fills the pages after it.'),
    h('div', { class: 'pagepicks' }, Array.from({ length: d.pages }, (_, n) => {
      const p = pick([...app.status.accounts, { id: 0, name: 'No transactions' }], d.page_map[n + 1] ?? '', 'Choose…')
      picks.push(p)
      p.onchange = () => { for (let k = n + 1; k < picks.length && !picks[k].dataset.set; k++) picks[k].value = p.value; p.dataset.set = '1' }
      return h('label', {}, `Page ${n + 1} `, p)
    })), h('div', { class: 'head' }, h('button', { class: 'primary', onclick: () => {
      if (picks.some(p => p.value === '')) return toast('Choose an account, or “No transactions”, for every page.')
      send(Object.fromEntries(picks.map((p, n) => [n + 1, +p.value])), 'Pages sorted. Balances and matches were worked out again.')
    } }, 'Use these pages'), chosen && h('button', { onclick: () => send({}, 'Worked out by the app again') }, 'Let the app work it out')))
}

/** The page with its boxes, and a card for each part. A change is tried out first and kept only when the user says so. */
function pagePart(app, d) {
  const s = d.source, id = s.id, pages = s.mime === 'application/pdf' ? Math.max(1, d.pages) : 1
  const roles = Object.fromEntries(app.status.column_roles), kinds = Object.fromEntries(app.status.box_kinds)
  const stage = h('div', { class: 'stage' }), cards = h('div', { class: 'cards' }), bar = h('div', { class: 'head tools' })
  let l = null, draft = null, tried = null, whole = null, mode = null, turn = 0, chosen = null, layer = null, problem = ''

  // From what the server says (pixels) to what it is sent (shares of the page), and back
  const boxOf = t => { const p = t.by === 'app' || t.by === 'same' ? 5 : 0, [a, b, c, e] = t.box; return [share(a - p * 2, l.width), share(b - p, l.height), share(c + p * 2, l.width), share(e + p, l.height)] }
  const columnsOf = t => {
    const out = t.columns.map(c => ({ x0: c.x0, x1: c.x1, role: ['you', 'bank'].includes(c.by) ? c.role : null })).sort((a, b) => a.x0 - b.x0)
    out.forEach((c, n) => { const next = out[n + 1], room = next ? Math.max(0, next.x0 - c.x1) / 2 : 6; const grow = Math.min(6, room); c.x1 += grow; if (next) next.x0 -= grow })
    if (out[0]) out[0].x0 -= 6
    return out.filter(c => c.x1 - c.x0 > 3).map(c => ({ x0: share(c.x0, l.width), x1: share(c.x1, l.width), role: c.role }))
  }
  const start = t => ({ id: t.id, page, box: boxOf(t), kind: t.said ?? null, columns: t.by === 'app' || !t.drawn_columns ? null : columnsOf(t), account_id: t.account_id ?? null })
  const pixels = b => [b[0] * l.width, b[1] * l.height, b[2] * l.width, b[3] * l.height]
  const body = () => ({ page: draft.page, box: draft.box, kind: draft.kind, columns: draft.columns, account_id: draft.account_id ?? null, id: draft.id })

  const change = (t, how) => { open = true; if (!draft) { draft = start(t); tried = t }; how(draft); attempt() }
  const cancel = () => { turn++; draft = tried = whole = mode = null; problem = ''; paint() }
  async function attempt() {
    const mine = ++turn; whole = null; problem = ''; open = true; paint()
    try {
      const r = await post(`/sources/${id}/boxes/try`, body())
      if (mine !== turn) return
      tried = r; paint()
      const w = await post(`/sources/${id}/try`, { box: body() })
      if (mine === turn) { whole = w; paint() }
    } catch (e) { if (mine === turn) { problem = e.message; paint() } }
  }
  const save = () => keep(app, () => post(`/sources/${id}/boxes`, body()), 'Kept, and read again with it')
  const drop = t => keep(app, () => api(`/sources/${id}/boxes/${t.id}`, { method: 'DELETE' }), 'Back to what the app makes of it')

  // Drawing
  const at = e => { const p = new DOMPoint(e.clientX, e.clientY).matrixTransform(layer.getScreenCTM().inverse()); return [share(p.x, l.width), share(p.y, l.height)] }
  const track = (e, move, done) => {
    e.preventDefault(); e.stopPropagation()
    const go = x => move(at(x)), stop = () => { removeEventListener('pointermove', go); removeEventListener('pointerup', stop); removeEventListener('pointercancel', stop); done() }
    addEventListener('pointermove', go); addEventListener('pointerup', stop); addEventListener('pointercancel', stop)
  }
  function press(e) {
    if (!mode || e.button) return
    const [x, y] = at(e)
    if (mode === 'table') {
      draft = { id: null, page, box: [x, y, x, y], kind: null, columns: null, account_id: null }; tried = whole = null
      track(e, ([a, b]) => { draft.box = [Math.min(x, a), Math.min(y, b), Math.max(x, a), Math.max(y, b)]; over() }, () => {
        const b = draft.box; if (b[2] - b[0] < .01 || b[3] - b[1] < .005) { draft = null; return paint() }
        mode = null; attempt()
      })
    } else {
      const c = { x0: x, x1: x, role: null }, before = draft.columns || (tried ? columnsOf(tried) : [])
      track(e, ([a]) => { c.x0 = Math.max(draft.box[0], Math.min(x, a)); c.x1 = Math.min(draft.box[2], Math.max(x, a)); draft.columns = [...before, c]; over() }, () => {
        if (c.x1 - c.x0 < .004) { draft.columns = before; return paint() }
        // The new one wins: columns it covers mostly go away, the others give way.
        draft.columns = [...before.filter(b => Math.min(b.x1, c.x1) - Math.max(b.x0, c.x0) < .5 * (b.x1 - b.x0)).map(b => b.x0 < c.x0 ? { ...b, x1: Math.min(b.x1, c.x0) } : { ...b, x0: Math.max(b.x0, c.x1) }), c].sort((a, b) => a.x0 - b.x0)
        mode = null; attempt()
      })
    }
  }
  let nudged
  /** An edge to drag, or to move with the arrow keys. set(value) gets a share of the page. */
  const handle = (line, across, label, get, set) => svg('line', { x1: line[0], y1: line[1], x2: line[2], y2: line[3], class: `grip ${across ? 'ew' : 'ns'}`, tabindex: 0, role: 'slider', 'aria-label': label, 'aria-valuemin': 0, 'aria-valuemax': 100, 'aria-valuenow': Math.round(get() * 100), 'data-grip': label,
    onpointerdown: e => track(e, p => { set(p[across ? 0 : 1]); over() }, attempt),
    onkeydown: e => {
      const by = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -1, ArrowDown: 1 }[e.key]
      if (!by || across !== /Left|Right/.test(e.key)) return
      e.preventDefault(); e.stopPropagation(); set(Math.max(0, Math.min(1, get() + by * (e.shiftKey ? .01 : .002)))); over(label); clearTimeout(nudged); nudged = setTimeout(attempt, 500)
    } })

  /** Boxes of one table: itself, its columns and the rows its figures object to. */
  function shapes(t, live) {
    const g = svg('g', { class: `table${chosen === t && !live ? ' chosen' : ''}` }), p = !live && (t.by === 'app' || t.by === 'same') ? 5 : 0, x0 = t.box[0] - p, y0 = t.box[1] - p, x1 = t.box[2] + p, y1 = t.box[3] + p, size = Math.max(14, l.width / 75)
    const word = (x, y, text, cls) => { const el = svg('text', { x, y, 'font-size': size, class: cls }); el.textContent = text; return el }
    if (show.columns || live) t.columns.forEach(c => {
      g.append(svg('rect', { x: c.x0, y: y0, width: Math.max(1, c.x1 - c.x0), height: y1 - y0, class: `col ${c.role || ''}` }, svg('title', {}, `${roles[c.role] || 'Not known'}: ${c.why || ''}`)))
      if (c.role) g.append(word(c.x0 + 2, y1 + size * 1.1, roles[c.role], 'coltag'))
    })
    for (const r of t.rows || []) if (r.ok === false) g.append(svg('rect', { x: r.box[0] - 4, y: r.box[1] - 2, width: r.box[2] - r.box[0] + 8, height: r.box[3] - r.box[1] + 4, class: 'badrow' }, svg('title', {}, 'The figures don’t follow here')))
    if (show.tables || live) g.append(svg('rect', { x: x0, y: y0, width: x1 - x0, height: y1 - y0, class: `tbl ${t.kind}${live ? ' live' : ''}`, onclick: () => !mode && !draft && select(t) }, svg('title', {}, `${t.kind_name}: ${t.why}`)),
      word(x0, y0 - size * .35, `${t.kind_name}${t.title ? `: ${t.title.slice(0, 60)}` : ''}`, `tbltag ${t.kind}`))
    return g
  }
  function select(t) { chosen = t; over(); cards.querySelector(`[data-n="${l.tables.indexOf(t)}"]`)?.scrollIntoView({ block: 'nearest', behavior: 'smooth' }) }

  function over(focus) {
    const old = layer
    focus = typeof focus === 'string' ? focus : old?.contains(document.activeElement) ? document.activeElement.dataset.grip : null
    layer = svg('svg', { viewBox: `0 0 ${l.width} ${l.height}`, class: `overlay${mode ? ' drawing' : ''}`, role: 'group', 'aria-label': 'Boxes on this page', onpointerdown: press })
    const others = l.tables.filter(t => !draft || t.id == null || t.id !== draft.id).filter(t => !draft || !covers(pixels(draft.box), t.box))
    layer.append(...others.map(t => shapes(t)))
    if (show.lines && !draft) for (const m of l.marks) {
      const [x0, y0, x1, y1] = m.box, go = () => m.state === 'row' ? app.go('review', { kind: 'item', id: m.item_id }) : app.go('readrule', { id: m.rule })
      layer.append(svg('rect', { x: x0 - 4, y: y0 - 2, width: x1 - x0 + 8, height: y1 - y0 + 4, class: `mark ${m.state === 'row' ? 'read' : 'out'}`, tabindex: 0, role: 'button', onclick: go, onkeydown: e => e.key === 'Enter' && go() },
        svg('title', {}, m.state === 'row' ? `Read as ${m.says}. Click to open it` : `Left out by a rule: ${m.says}. Click to see the rule`)))
    }
    if (draft) {
      const b = pixels(draft.box), cols = draft.columns ? draft.columns.map((c, n) => ({ ...tried?.columns[n], role: c.role || (tried?.columns.length === draft.columns.length ? tried.columns[n].role : null), x0: c.x0 * l.width, x1: c.x1 * l.width })) : tried?.columns || []
      layer.append(shapes({ kind: draft.kind || tried?.kind || 'table', kind_name: kinds[draft.kind || tried?.kind] || 'New box', title: tried?.title || '', why: '', columns: cols, rows: tried?.rows, box: b }, true))
      if (!mode) {
        const set = n => v => { const k = [...draft.box]; k[n] = n < 2 ? Math.min(v, k[n + 2] - .01) : Math.max(v, k[n - 2] + .01); draft.box = k }
        const edges = draft.columns || []
        edges.forEach((c, n) => { for (const side of ['x0', 'x1']) layer.append(handle([c[side] * l.width, b[1], c[side] * l.width, b[3]], true, `${side === 'x0' ? 'Left' : 'Right'} edge of column ${n + 1}`, () => c[side], v => {
          const near = edges[side === 'x0' ? n - 1 : n + 1], touching = near && Math.abs(near[side === 'x0' ? 'x1' : 'x0'] - c[side]) < .002
          c[side] = side === 'x0' ? Math.min(Math.max(v, near && !touching ? near.x1 : draft.box[0]), c.x1 - .005) : Math.max(Math.min(v, near && !touching ? near.x0 : draft.box[2]), c.x0 + .005)
          if (touching) side === 'x0' ? near.x1 = Math.max(near.x0 + .005, c.x0) : near.x0 = Math.min(near.x1 - .005, c.x1)
        })) })
        layer.append(...[[[b[0], b[1], b[0], b[3]], true, 'Left edge', 0], [[b[2], b[1], b[2], b[3]], true, 'Right edge', 2], [[b[0], b[1], b[2], b[1]], false, 'Top edge', 1], [[b[0], b[3], b[2], b[3]], false, 'Bottom edge', 3]]
          .map(([line, across, name, n]) => handle(line, across, `${name} of the table`, () => draft.box[n], set(n))))
      }
    }
    old?.parentNode === stage ? old.replaceWith(layer) : stage.append(layer)
    if (focus) layer.querySelector(`[data-grip="${focus}"]`)?.focus()
  }
  const covers = (a, b) => { const w = Math.min(a[2], b[2]) - Math.max(a[0], b[0]), t = Math.min(a[3], b[3]) - Math.max(a[1], b[1]); return w > 0 && t > 0 && w * t > .4 * (b[2] - b[0]) * (b[3] - b[1]) }

  // Cards: one part of the page each
  function card(t, n, live) {
    const box = live ? draft.box : boxOf(t), [x0, y0, x1, y1] = pixels(box), whose = { you: 'as you marked it', same: 'as you said elsewhere', bank: 'like this bank’s other statements', app: 'found by the app' }[live ? 'you' : t.by]
    const said = live ? draft.kind : t.said, kind = pick(app.status.box_kinds.map(([k, name]) => ({ id: k, name })), said || '', said ? 'Let the app work it out' : `${t.kind_name} (worked out)`)
    kind.setAttribute('aria-label', 'What this part is'); kind.onchange = () => change(t, x => { x.kind = kind.value || null })
    const crop = h('div', { class: 'cut' }, h('img', { src: partOf(id, page, box), alt: `${t.title || t.kind_name}, cut out of the page`, loading: 'lazy' }))
    const lines = svg('svg', { viewBox: `${x0} ${y0} ${Math.max(1, x1 - x0)} ${Math.max(1, y1 - y0)}`, class: 'overlay', 'aria-hidden': 'true', preserveAspectRatio: 'none' })
    for (const c of t.columns) lines.append(svg('rect', { x: c.x0, y: y0, width: Math.max(1, c.x1 - c.x0), height: y1 - y0, class: `col ${c.role || ''}` }))
    for (const r of t.rows) if (r.ok === false) lines.append(svg('rect', { x: r.box[0], y: r.box[1], width: r.box[2] - r.box[0], height: r.box[3] - r.box[1], class: 'badrow' }))
    crop.append(lines)
    const columns = t.columns.length > 0 && h('div', { class: 'scroll' }, h('table', { class: 'cols' }, h('thead', {}, h('tr', {}, ['Column', 'What it holds', 'Because', live && ''].filter(x => x !== false && x != null).map(x => h('th', {}, x)))), h('tbody', {}, t.columns.map((c, k) => {
      const mine = c.by === 'you', role = pick(app.status.column_roles.map(([r, name]) => ({ id: r, name })), mine ? c.role : '', mine ? 'Let the app work it out' : `${roles[c.role] || 'Not known'} (worked out)`)
      role.setAttribute('aria-label', `What column ${k + 1} holds`)
      role.onchange = () => change(t, x => { x.columns = x.columns || columnsOf(tried || t); if (x.columns[k]) x.columns[k].role = role.value || null })
      return h('tr', {}, h('td', {}, c.name || h('span', { class: 'sub' }, `${k + 1}, no heading`)), h('td', {}, role), h('td', { class: 'sub' }, c.why), live && h('td', {}, h('button', { 'aria-label': `Take away column ${k + 1}`, title: 'Take this column away', onclick: () => change(t, x => { x.columns = (x.columns || columnsOf(tried || t)).filter((_, i) => i !== k); if (!x.columns.length) x.columns = null }) }, '×')))
    }))))
    const pulled = t.rows.length > 0 && h('div', {}, h('p', { class: 'sub' }, `Pulled from it, ${t.rows.length} line${t.rows.length === 1 ? '' : 's'}:`), h('div', { class: 'scroll' }, h('table', { class: 'pulled' }, h('thead', {}, h('tr', {}, t.columns.map(c => h('th', {}, roles[c.role] || c.name || '?')))),
      h('tbody', {}, t.rows.map(r => h('tr', { class: [r.state !== 'row' && 'sub', r.ok === false && 'badline'].filter(Boolean).join(' '), title: r.ok === false ? 'The figures don’t follow here' : { opening: 'Opening balance, not a transaction', closing: 'Closing balance, not a transaction', total: 'A total, not a transaction', words: 'No figures: belongs to the line above, or is only wording' }[r.state] }, r.cells.map(c => h('td', {}, c))))))))
    const held = live ? draft.account_id : t.account_id, owner = s.kind === 'statement' && (counts(t) || held) && pick([...app.status.accounts, { id: 'new', name: 'Add a new account…' }], held ?? '', d.sections.length > 1 ? 'The part it stands in' : `${d.sections[0]?.account || 'No account yet'} (this document’s)`)
    if (owner) owner.onchange = () => {
      const to = id => change(t, x => { x.account_id = id })
      if (owner.value !== 'new') return to(owner.value ? +owner.value : null)
      owner.value = held ?? ''
      accountForm(app, { institution: s.institution, type: t.columns.some(c => c.role === 'principal') ? 'loan' : 'checking' }, async id => { app.status = await api('/status'); to(id) })
    }
    return h('article', { class: `cutcard${live ? ' live' : ''}`, 'data-n': n }, h('header', {}, h('b', {}, t.title || (live && !draft.id && !t.title ? 'Your box' : '(no title)')), kind, h('small', { class: 'sub' }, whose)),
      owner && h('label', { class: 'owner' }, 'Belongs to ', owner), crop, h('p', { class: 'sub' }, `${t.kind_name}, because ${t.why}.`, t.kind === 'transactions' || t.kind === 'checks' ? ' Its rows count as transactions.' : t.kind === 'ignore' ? ' Nothing in it is used.' : ''), checkList(app, t.checks),
      live ? [columns, pulled] : (columns || pulled) && h('details', {}, h('summary', {}, `${t.columns.length} column${t.columns.length === 1 ? '' : 's'}: ${t.columns.map(c => (roles[c.role] || 'not known').toLowerCase()).join(', ')}`), columns, pulled),
      !live && !draft && h('div', { class: 'head' }, h('button', { onclick: () => { draft = start(t); draft.columns = draft.columns || (t.columns.length ? columnsOf(t) : null); tried = t; attempt(); stage.scrollIntoView({ block: 'nearest' }) } }, 'Adjust boxes'),
        t.kind !== 'ignore' && h('button', { onclick: () => change(t, x => { x.kind = 'ignore' }) }, 'Leave it out'), t.by === 'you' && h('button', { onclick: () => drop(t) }, 'Back to the app’s guess')))
  }
  function liveCard() {
    const now = d.judged, better = whole && now && (whole.proven && !now.proven ? 'Now it adds up.' : whole.proven === false && now.proven ? 'Before this it added up, so check again.' : '')
    return h('div', { class: 'trying' }, tried ? card(tried, 'live', true) : h('p', { class: 'sub' }, 'Looking inside the box…'), problem && h('p', { class: 'warn', role: 'alert' }, problem),
      h('div', { 'aria-live': 'polite' }, whole ? [h('p', {}, 'With this the document is a ', effect(app, whole), better && h('b', { class: whole.proven ? 'goodtext' : 'warn' }, better)), checkList(app, whole.checks)] : !problem && h('p', { class: 'sub' }, 'Working out what it does to the whole document…')),
      h('div', { class: 'head keepbar' }, h('button', { class: 'primary', disabled: !tried || !!problem, onclick: save }, 'Keep this'), h('button', { onclick: cancel }, 'Cancel')))
  }
  function tools() {
    const tick = Object.entries({ tables: 'Tables', columns: 'Columns', lines: 'Lines counted' }).map(([k, t]) => h('label', {}, h('input', { type: 'checkbox', checked: show[k], onchange: e => { show[k] = e.target.checked; over() } }), ' ', t))
    bar.replaceChildren(...[pages > 1 && h('div', { class: 'seg', role: 'group', 'aria-label': 'Page' }, Array.from({ length: pages }, (_, n) => h('button', { 'aria-pressed': String(n + 1 === page), onclick: () => { page = n + 1; cancelQuiet(); load() } }, n + 1))),
      h('button', { 'aria-pressed': String(mode === 'table'), onclick: () => { if (mode === 'table') return cancel(); cancelQuiet(); mode = 'table'; paint() } }, mode === 'table' ? 'Drag over the table…' : 'Draw a box'),
      draft && tried && mode !== 'table' && h('button', { 'aria-pressed': String(mode === 'column'), onclick: () => { mode = mode === 'column' ? null : 'column'; paint() } }, mode === 'column' ? 'Drag across the column…' : 'Draw a column'),
      draft?.columns && !mode && h('button', { onclick: () => { draft.columns = null; attempt() } }, 'Find the columns again'), h('span', { class: 'grow' }), ...tick].filter(Boolean))
  }
  const counts = t => +['transactions', 'checks', 'items', 'earnings'].includes(t.kind)
  const cancelQuiet = () => { turn++; draft = tried = whole = mode = chosen = null; problem = '' }
  function paint() {
    if (!l) return
    tools(); over()
    const read = l.marks.filter(m => m.state === 'row').length, out = l.marks.length - read
    cards.replaceChildren(...(draft ? [liveCard()] : [h('p', { class: 'sub' }, l.tables.length ? `${l.tables.length} part${l.tables.length === 1 ? '' : 's'} on this page. ` : 'No tables found on this page. If there is one, draw a box around it. ',
      `${read} line${read === 1 ? '' : 's'} counted as transactions${out ? `, ${out} left out by rules` : ''}.`), ...l.tables.map((t, n) => [t, n]).sort(([a], [b]) => counts(b) - counts(a)).map(([t, n]) => card(t, n, false))]))
  }
  async function load() {
    const mine = ++turn, n = page
    l = null; layer = null; bar.replaceChildren(); cards.replaceChildren(h('p', { class: 'sub' }, 'Looking at the page…'))
    stage.replaceChildren(h('img', { src: `/api/sources/${id}/pages/${n}?large=true`, alt: `Page ${n} of ${s.name}`, draggable: 'false' }))
    try {
      const got = await api(`/sources/${id}/pages/${n}/layout`)
      if (mine === turn) { l = got; paint() }
    } catch (e) { if (mine === turn) { cards.replaceChildren(h('p', { class: 'warn' }, e.message)); tools() } }
  }
  stage.addEventListener('keydown', e => { if (e.key === 'Escape' && (draft || mode)) cancel() })
  return { el: h('div', {}, bar, h('div', { class: 'pageview' }, stage, cards)), load }
}

function figuresPart(app, d) {
  const all = [...d.sections.flatMap(x => x.details.map(f => ({ ...f, part: x.label, currency: x.currency }))), ...d.details.map(f => ({ ...f, part: 'Whole document' }))]
  const alone = d.source.kind !== 'statement'
  return all.length > 0 && h('details', { open: alone }, h('summary', {}, alone ? `Figures it states (${all.length})` : `Figures it states besides transactions (${all.length})`),
    h('div', { class: 'scroll' }, h('table', {}, h('thead', {}, h('tr', {}, ['As printed', 'Value', d.sections.length > 1 ? 'Account’s part' : '', 'Where'].filter(Boolean).map(t => h('th', {}, t)))),
      h('tbody', {}, all.map(f => h('tr', {}, h('td', {}, f.name, f.subject && h('div', { class: 'sub' }, f.subject)), h('td', { class: 'ink' }, f.kind === 'money' && f.amount != null ? plain(f.amount, f.currency || app.status.currency) : f.value),
        d.sections.length > 1 && h('td', {}, f.part || 'Whole document'), h('td', { class: 'sub' }, f.table_title ? `“${f.table_title}”, ` : '', f.line ? `line ${f.line}` : '')))))),
    !alone && h('p', { class: 'sub' }, 'They show on the account’s page, next to the same figure from earlier statements.'))
}

export function readingPart(app, d) {
  const roles = Object.fromEntries(app.status.column_roles)
  if (shownFor !== d.source.id) { page = 1; shownFor = d.source.id; open = null; why = false }
  if (!d.pictures) return h('div', {}, d.tables.length > 0 && h('details', { class: 'reading' }, h('summary', {}, `Tables found in it (${d.tables.length})`), h('ul', { class: 'tables' }, d.tables.map(t => h('li', {}, h('b', {}, t.title || '(no title)'), ` is ${t.kind_name.toLowerCase()}, because ${t.why}. `,
    h('span', { class: 'sub' }, t.columns.map(c => `${c.name || 'no heading'}: ${(roles[c.role] || 'not known').toLowerCase()}`).join(' | ')))))), figuresPart(app, d))
  const view = pagePart(app, d), unfold = open ?? !!(d.judged && !d.judged.proven)
  let loaded = false
  const once = () => { if (!loaded) { loaded = true; view.load() } }
  if (unfold) once()
  return h('div', {}, h('details', { class: 'reading', open: unfold, ontoggle: e => { if (e.target.open !== unfold || open != null) open = e.target.open; if (e.target.open) once() } },
    h('summary', {}, `What was pulled from where${d.pages > 1 ? ` (${d.pages} pages)` : ''}`), d.pages > 1 && d.source.kind === 'statement' && pageAccounts(app, d), view.el), figuresPart(app, d))
}
