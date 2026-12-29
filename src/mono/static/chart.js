// One line chart for money over time, with a pointer that reads out each point. The table beside it has the same figures.
import { h, plain, svg } from './lib.js'

/** points: [{label, tick (a shorter label for the axis), ...values}], series: [[key, name, colour, dashed? (true, or the dashes), stepped?]]. named: whether to write the names above. A null value leaves a gap.
 *  Points may have `at`, a number, when they aren't evenly spread; the one with `mark` gets an upright line and its tick is always written. */
export function lines(points, series, cur, about, named = true) {
  const small = innerWidth < 600, W = small ? 390 : 760, H = 220, L = small ? 62 : 84, R = 12, T = 12, B = 30          // drawn narrower on a phone, so the words keep their size
  const all = [0, ...points.flatMap(p => series.map(([k]) => p[k])).filter(v => v != null)], lo = Math.min(...all), hi = Math.max(...all), span = hi - lo || 1
  const spread = points.length > 1 && points[0].at != null, from = points[0]?.at, wide = spread ? points.at(-1).at - from || 1 : Math.max(points.length - 1, 1)
  const x = i => L + (spread ? points[i].at - from : i) * (W - L - R) / wide, y = v => T + (hi - v) / span * (H - T - B)
  const path = ([k, , , , stepped]) => { let d = '', on = false, last; points.forEach((p, i) => { if (p[k] == null) { on = false; return } d += on ? (stepped ? `H${x(i)}V${y(p[k])}` : `L${x(i)} ${y(p[k])}`) : `M${x(i)} ${y(p[k])}`; on = true; last = p }); return last ? d : '' }
  const tip = h('div', { class: 'tip', hidden: true }), cross = svg('line', { y1: T - 4, y2: H - B + 4, stroke: 'var(--pencil)', visibility: 'hidden' })
  const dots = series.map(s => svg('circle', { r: 4.5, fill: s[2], stroke: 'var(--ground)', 'stroke-width': 2, visibility: 'hidden' }))
  const hide = () => { tip.hidden = true; [cross, ...dots].forEach(n => n.setAttribute('visibility', 'hidden')) }
  const move = e => {
    const r = pic.getBoundingClientRect(), px = (e.clientX - r.left) / r.width * W, i = spread ? points.reduce((b, _, j) => Math.abs(x(j) - px) < Math.abs(x(b) - px) ? j : b, 0) : Math.max(0, Math.min(points.length - 1, Math.round((px - L) / ((W - L - R) / wide)))), p = points[i]
    cross.setAttribute('x1', x(i)); cross.setAttribute('x2', x(i)); cross.setAttribute('visibility', 'visible')
    series.forEach(([k], n) => { dots[n].setAttribute('visibility', p[k] == null ? 'hidden' : 'visible'); if (p[k] != null) { dots[n].setAttribute('cx', x(i)); dots[n].setAttribute('cy', y(p[k])) } })
    tip.textContent = [p.label, ...series.filter(([k]) => !spread || p[k] != null).map(([k, name]) => `${name} ${p[k] == null ? 'not known' : plain(p[k], cur)}`)].join('\n'); tip.hidden = false
    tip.style.left = Math.min(x(i) / W * r.width + 10, r.width - tip.offsetWidth) + 'px'
  }
  const short = v => (v / 100).toLocaleString(undefined, { style: 'currency', currency: cur, notation: 'compact' })
  const ticks = [...new Set([hi, 0, lo])].filter((v, i, a) => a.every((o, j) => j >= i || Math.abs(y(o) - y(v)) > 16))
  const word = (text, props) => { const t = svg('text', props); t.textContent = text; return t }
  const every = Math.ceil(points.length / (small ? 4 : 7)), last = points.length - 1, today = points.findIndex(p => p.mark)
  /** Which points get their tick written: evenly one in so many, or, when spread, those with room beside the ones already there. */
  const written = () => {
    if (!spread) return points.map((_, i) => i).filter(i => i % every === 0 && (i === 0 || last - i >= every * .8) || i === last)
    const out = [...new Set([today, 0, last])].filter(i => i >= 0).filter((i, n, a) => a.slice(0, n).every(j => Math.abs(x(i) - x(j)) > 70))
    points.forEach((p, i) => { if (out.every(j => Math.abs(x(i) - x(j)) > 95 && points[j].tick !== p.tick)) out.push(i) })
    return out
  }
  const pic = svg('svg', { viewBox: `0 0 ${W} ${H}`, role: 'img', 'aria-label': about, onpointermove: move, onpointerleave: hide },
    ...ticks.flatMap(v => [svg('line', { x1: L, x2: W - R, y1: y(v), y2: y(v), stroke: 'var(--rule)' }), word(short(v), { x: L - 8, y: y(v) + 4, 'text-anchor': 'end' })]),
    ...series.map(s => svg('path', { d: path(s), fill: 'none', stroke: s[2], 'stroke-width': 2, ...(s[3] ? { 'stroke-dasharray': s[3] === true ? '5 4' : s[3] } : {}) })),
    ...(today > 0 && today < last ? [svg('line', { x1: x(today), x2: x(today), y1: T, y2: H - B, stroke: 'var(--rule)' })] : []),
    ...written().map(i => word(points[i].tick || points[i].label, { x: x(i), y: H - 8, 'text-anchor': i === 0 ? 'start' : i === last ? 'end' : 'middle' })), cross, ...dots)
  const key = named && series.length > 1 && h('div', { class: 'legend' }, series.map(([, name, colour, dashed]) => { const s = svg('svg', { width: 22, height: 8, 'aria-hidden': 'true' }, svg('line', { x1: 0, x2: 22, y1: 4, y2: 4, stroke: colour, 'stroke-width': 2, ...(dashed ? { 'stroke-dasharray': dashed === true ? '5 4' : dashed } : {}) })); return h('span', {}, s, ' ', name) }))
  return h('div', {}, key, h('div', { class: 'chart' }, pic, tip))
}
