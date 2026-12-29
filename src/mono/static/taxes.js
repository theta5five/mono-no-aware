// One calendar year, the way a tax return asks about it.
import { amt, api, empty, h, pick, r, sub, table } from './lib.js'

export async function taxesView(app, year) {
  const d = await api('/taxes' + (year ? `?year=${year}` : '')), cur = app.status.currency
  if (!d.year) return [empty('No year to sum up yet', 'Add statements or paycheck stubs, and each year is put together here.')]
  const which = pick(d.years, d.year); which.setAttribute('aria-label', 'Year'); which.onchange = () => app.go('taxes', Number(which.value))
  const open = x => x.go ? h('button', { class: 'link', onclick: () => app.go(...x.go) }, x.name) : x.name, all = d.parts.flatMap(p => p.rows), unsure = all.filter(x => !x.sure).length
  return [h('div', { class: 'head' }, h('h1', {}, `Tax year ${d.year}`), which, h('span', { class: 'grow' }), h('button', { onclick: () => print() }, 'Print')),
    h('p', {}, `What is here about ${d.year}, not a tax return. ${d.over ? '' : 'The year isn’t over, so everything still grows. '}${unsure ? `${unsure} of ${all.length} figures rest on something not proven yet; they are fainter, and estimates have a ~.` : 'Every figure is proven.'}`),
    d.uncategorised > 0 && h('p', { class: 'needs' }, `${d.uncategorised} payments in ${d.year} have no category, so some could be missing below. `, h('button', { class: 'link', onclick: () => app.go('ledger', { category: 'Uncategorised', year: Number(d.year) }) }, 'See them')),
    d.parts.map(p => {
      const groups = [...new Set(p.rows.map(x => x.group))]
      return h('section', {}, h('h2', {}, p.title), p.note && h('p', { class: 'sub' }, p.note), table(['', '>Amount', 'Rests on'], groups.flatMap(g => [g && h('tr', { class: 'tier' }, h('td', { colspan: 3 }, g)),
        ...p.rows.filter(x => x.group === g).map(x => h('tr', {}, h('td', { class: g && 'within' }, open(x)), r(amt(x.amount, cur, x.sure ? 'ink' : x.rough ? 'guess' : 'pencil')), h('td', { class: 'sub' }, x.says || (x.count ? `${x.count} payment${x.count === 1 ? '' : 's'}, all proven` : 'Proven'))))]).filter(Boolean)))
    }),
    h('section', {}, h('h2', {}, 'Tax forms here'), d.forms.length ? h('ul', {}, d.forms.map(f => h('li', {}, h('button', { class: 'link', onclick: () => app.go('document', f.id) }, f.name), f.form && `, form ${f.form}`))) : h('p', {}, `None for ${d.year}. W-2s and 1099s can be added like any document.`), sub('Forms are kept and searchable, but their boxes aren’t read yet, so the figures above come from your own records.'))]
}
