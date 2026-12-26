// Pieces the time pages are made of.
import { h } from './lib.js'
export * from './lib.js'
export const seg = (options, value, set, label) => h('div', { class: 'seg', role: 'group', 'aria-label': label }, options.map(([k, t]) => h('button', { 'aria-pressed': String(k === value), onclick: () => set(k) }, t)))
export const table = (heads, rows) => h('div', { class: 'scroll' }, h('table', {}, h('thead', {}, h('tr', {}, heads.map(x => h('th', { class: x.startsWith('>') && 'r' }, x.replace('>', ''))))), h('tbody', {}, rows)))
