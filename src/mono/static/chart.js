// One line chart for money over time, with a pointer that reads out each point. The table beside it has the same figures.
import { h, plain, svg } from './lib.js'

/** points: [{label, tick (a shorter label for the axis), ...values}], series: [[key, name, colour, dashed? (true, or the dashes), stepped?]]. named: whether to write the names above. A null value leaves a gap. */
export function lines(points, series, cur, about, named = true) {
  const W = 760, H = 220, L = 84, R = 12, T = 12, B = 30
  const all = [0, ...points.flatMap(p => series.map(([k]) => p[k])).filter(v => v != null)], lo = Math.min(...all), hi = Math.max(...all), span = hi - lo || 1
  const x = i => L + i * (W - L - R) / Math.max(points.length - 1, 1), y = v => T + (hi - v) / span * (H - T - B)
  const path = ([k, , , , stepped]) => { let d = '', on = false, last; points.forEach((p, i) => { if (p[k] == null) { on = false; return } d += on ? (stepped ? `H${x(i)}V${y(p[k])}` : `L${x(i)} ${y(p[k])}`) : `M${x(i)} ${y(p[k])}`; on = true; last = p }); return last ? d : '' }
  const tip = h('div', { class: 'tip', hidden: true }), cross = svg('line', { y1: T - 4, y2: H - B + 4, stroke: 'var(--pencil)', visibility: 'hidden' })
  const dots = series.map(s => svg('circle', { r: 4.5, fill: s[2], stroke: 'var(--ground)', 'stroke-width': 2, visibility: 'hidden' }))
  const hide = () => { tip.hidden = true; [cross, ...dots].forEach(n => n.setAttribute('visibility', 'hidden')) }
  const move = e => {
    const r = pic.getBoundingClientRect(), i = Math.max(0, Math.min(points.length - 1, Math.round(((e.clientX - r.left) / r.width * W - L) / ((W - L - R) / Math.max(points.length - 1, 1))))), p = points[i]
    cross.setAttribute('x1', x(i)); cross.setAttribute('x2', x(i)); cross.setAttribute('visibility', 'visible')
    series.forEach(([k], n) => { dots[n].setAttribute('visibility', p[k] == null ? 'hidden' : 'visible'); if (p[k] != null) { dots[n].setAttribute('cx', x(i)); dots[n].setAttribute('cy', y(p[k])) } })
    tip.textContent = [p.label, ...series.map(([k, name]) => `${name} ${p[k] == null ? 'not known' : plain(p[k], cur)}`)].join('\n'); tip.hidden = false
    tip.style.left = Math.min(x(i) / W * r.width + 10, r.width - tip.offsetWidth) + 'px'
  }
  const short = v => (v / 100).toLocaleString(undefined, { style: 'currency', currency: cur, notation: 'compact' })
  const ticks = [...new Set([hi, 0, lo])].filter((v, i, a) => a.every((o, j) => j >= i || Math.abs(y(o) - y(v)) > 16))
  const word = (text, props) => { const t = svg('text', props); t.textContent = text; return t }
  const every = Math.ceil(points.length / 7)
  const pic = svg('svg', { viewBox: `0 0 ${W} ${H}`, role: 'img', 'aria-label': about, onpointermove: move, onpointerleave: hide },
    ...ticks.flatMap(v => [svg('line', { x1: L, x2: W - R, y1: y(v), y2: y(v), stroke: 'var(--rule)' }), word(short(v), { x: L - 8, y: y(v) + 4, 'text-anchor': 'end' })]),
    ...series.map(s => svg('path', { d: path(s), fill: 'none', stroke: s[2], 'stroke-width': 2, ...(s[3] ? { 'stroke-dasharray': s[3] === true ? '5 4' : s[3] } : {}) })),
    ...points.flatMap((p, i) => i % every === 0 && (i === 0 || points.length - 1 - i >= every * .8) || i === points.length - 1 ? [word(p.tick || p.label, { x: x(i), y: H - 8, 'text-anchor': i === 0 ? 'start' : i === points.length - 1 ? 'end' : 'middle' })] : []), cross, ...dots)
  const key = named && series.length > 1 && h('div', { class: 'legend' }, series.map(([, name, colour, dashed]) => { const s = svg('svg', { width: 22, height: 8, 'aria-hidden': 'true' }, svg('line', { x1: 0, x2: 22, y1: 4, y2: 4, stroke: colour, 'stroke-width': 2, ...(dashed ? { 'stroke-dasharray': dashed === true ? '5 4' : dashed } : {}) })); return h('span', {}, s, ' ', name) }))
  return h('div', {}, key, h('div', { class: 'chart' }, pic, tip))
}
