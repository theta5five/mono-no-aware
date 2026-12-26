// Crypto: stablecoins seen as savings, and the other coins kept apart from the money.
import { again } from './reading.js'
import { amt, api, ask, field, h, pick, plain, post, toast, today } from './lib.js'

const table = (heads, rows) => h('div', { class: 'scroll' }, h('table', {}, h('thead', {}, h('tr', {}, heads.map(x => h('th', { class: x.startsWith('>') && 'r' }, x.replace('>', ''))))), h('tbody', {}, rows)))
const coins = q => { const [a, b = ''] = q.replace('-', '').split('.'); return (q.startsWith('-') ? '−' : '') + a.replace(/\B(?=(\d{3})+$)/g, ',') + (b ? '.' + b : '') }
const dollars = v => { const n = Number(v); return `$${n.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: n >= 1 ? 2 : 6 })}` }
const FROM = { lookup: 'looked up', file: 'from your file' }
const reread = async (app, ids) => { if (!ids.length) return app.refresh(); const all = await api('/sources'); return again(app, all.filter(s => ids.includes(s.id))) }
const num = (value, hint) => h('input', { required: true, inputmode: 'decimal', value: value ?? '', placeholder: hint || '' })

export async function cryptoView(app) {
  const d = await api('/crypto'), cash = d.coins.filter(c => c.cash && (c.moves || c.counted)), rest = d.coins.filter(c => !c.cash && (c.moves || c.counted))
  const count = c => {
    const f = { q: num(c.held.startsWith('-') ? '' : c.held), on: h('input', { type: 'date', required: true, value: today(), max: today() }) }
    ask(`How much ${c.symbol} do you hold?`, [h('p', {}, 'Copy it from Coinbase with all its digits. Two counts that agree with everything between them prove those rows.'), c.first && !c.counted && h('p', { class: 'sub' }, `If you held none before your first file, add a count of 0 dated before ${c.first} as well.`),
      h('div', { class: 'fields' }, field('Amount', 'c-q', f.q), field('At the end of', 'c-d', f.on))], 'Save count', async () => { await post(`/crypto/coins/${c.id}/count`, { quantity: f.q.value, as_of: f.on.value }); await app.refresh() })
  }
  const price = c => {
    const f = { p: num(c.own_price?.price, '65000'), on: h('input', { type: 'date', required: true, value: today() }) }
    ask(`A price for ${c.symbol}`, [h('p', {}, 'Shown beside the looked-up price, never instead of it, until you remove it. Use it for a price you care about, or to see what your coins would be worth.'), h('div', { class: 'fields' }, field('Price in dollars', 'p-p', f.p), field('As of', 'p-d', f.on))], 'Use this price', async () => { await post(`/crypto/coins/${c.id}/price`, { price: f.p.value, at: f.on.value }); await app.refresh() })
  }
  const add = () => {
    const f = { m: pick([['buy', 'Bought'], ['sell', 'Sold'], ['income', 'Reward or interest'], ['spend', 'Used to pay'], ['receive', 'Moved in'], ['send', 'Moved out']].map(([id, name]) => ({ id, name })), 'buy'), s: h('input', { required: true, placeholder: 'BTC', maxlength: 12, list: 'coinnames' }), q: num('', '0.01'), p: h('input', { inputmode: 'decimal', placeholder: 'per coin' }), t: h('input', { inputmode: 'decimal', placeholder: 'or the total, fees included' }), fee: h('input', { inputmode: 'decimal', placeholder: '0.00' }), on: h('input', { type: 'date', required: true, value: today(), max: today() }), n: h('input', { maxlength: 300 }) }
    ask('Add a crypto transaction', [h('p', {}, 'If a file later lists the same one, the file’s version takes its place.'), h('datalist', { id: 'coinnames' }, d.coins.map(c => h('option', { value: c.symbol }))), h('div', { class: 'fields' }, field('What', 'm-m', f.m), field('Coin', 'm-s', f.s), field('Quantity', 'm-q', f.q), field('At price', 'm-p', f.p), field('Total', 'm-t', f.t), field('Fee', 'm-f', f.fee), field('Date', 'm-d', f.on), field('Note', 'm-n', f.n))], 'Add it', async () => {
      await post('/crypto/moves', { means: f.m.value, symbol: f.s.value.trim(), quantity: f.q.value, price: f.p.value.trim() || null, total: f.t.value.trim() || null, fee: f.fee.value.trim() || null, date: f.on.value, note: f.n.value.trim() || null }); await app.refresh(); toast('Added')
    })
  }
  const look = async () => { try { toast('Getting prices…'); await post('/crypto/lookup'); await app.refresh(); toast('Prices updated') } catch (e) { app.fail(e) } }
  const lens = async (c, yes) => { try { const r = await api(`/crypto/coins/${c.id}`, { method: 'PATCH', body: { cash: yes } }); await reread(app, r.again) } catch (e) { app.fail(e) } }
  const head = h('div', { class: 'head' }, h('h1', {}, 'Crypto'), h('span', { class: 'grow' }), d.coins.length > 0 && h('button', { onclick: look }, 'Look up prices now'), h('button', { onclick: add }, 'Add one by hand'))
  if (!d.coins.length) return [head, h('div', { class: 'empty' }, h('h1', {}, 'No crypto yet'), h('p', {}, 'Add a transaction history from Coinbase as CSV, or type one in. Stablecoins such as USDC are shown as savings. Other coins stay on this page, apart from your money.'))]
  const basis = c => [c.counted ? `You counted ${coins(c.counted.quantity)} on ${c.counted.as_of}` : `Files since ${c.first}, not counted yet`, c.negative && h('div', { class: 'warn' }, 'Less than nothing: part of the history is missing.'),
    c.gaps.map(g => h('div', { class: 'warn' }, `${g.gap.startsWith('-') ? 'Short by' : 'Over by'} ${coins(g.gap.replace('-', ''))} between ${g.from} and ${g.to}`))]
  const held = c => [h('span', { class: c.sure ? 'ink' : 'pencil' }, coins(c.held)), c.away && h('div', { class: 'sub' }, `and ${coins(c.away)} in your own wallet`)]
  const SAY = { receive: 'From my own wallet', income: 'A reward, gift or payment to me', buy: 'I bought it elsewhere', send: 'To my own wallet', spend: 'I paid or gave it away', ignore: 'Leave it out', upgrade: 'It’s the same coin under a new name' }
  const explain = async (x, means) => { try { const r = await api(x.kind === 'type' ? `/crypto/types/${x.type_id}` : '/crypto/choices', { method: 'PUT', body: x.kind === 'type' ? { means } : { ref: x.ref, means } }); await reread(app, r.again); toast('Saved. You can undo it in Decisions') } catch (e) { app.fail(e) } }
  const NOW = { income: 'a reward or gift', ignore: 'left out', receive: 'from your own wallet', send: 'to your own wallet', spend: 'paid', buy: 'bought', unknown: 'nothing yet' }
  const doubts = d.check.length > 0 && h('section', {}, h('h2', {}, 'What was this?'), h('p', { class: 'sub' }, 'Coinbase uses one word for several things. Your answer decides what you still own and what it cost you.'),
    d.check.map(x => h('div', { class: 'offer' }, h('p', {}, `${x.says}. `, h('span', { class: 'sub' }, [x.value && `Worth ${dollars(x.value)} then.`, x.kind === 'move' && `Counted as ${NOW[x.now] || x.now} now.`].filter(Boolean).join(' '))), h('div', { class: 'head' }, x.answers.map(a => h('button', { onclick: () => explain(x, a) }, SAY[a]))))))
  const v = d.covers, reach = v?.old && h('p', { class: 'warn' }, `Your Coinbase files end on ${v.to}, so this is what you held then, at today’s prices.`, v.later.count > 0 && ` Since then your bank shows ${v.later.count} payment${v.later.count === 1 ? '' : 's'} with Coinbase, ${plain(Math.abs(v.later.amount))} ${v.later.amount < 0 ? 'paid in' : 'paid out to you'} altogether.`, ' Export a newer transaction history from Coinbase to bring it up to date.')
  const total = k => rest.reduce((s, c) => s + (c[k] ?? 0), 0), unknown = d.types.filter(t => t.means === 'unknown')
  return [head, reach, doubts,
    unknown.length > 0 && h('p', { class: 'warn' }, `Not counted yet: ${unknown.map(t => t.name).join(', ')}. Say below what ${unknown.length > 1 ? 'they mean' : 'it means'}.`),
    cash.length > 0 && h('section', {}, h('h2', {}, 'Stablecoins, seen as savings'), h('p', { class: 'sub' }, 'Counted as $1.00 each and kept in Accounts beside your other savings. They aren’t an insured bank deposit.'),
      table(['Coin', '>Held', '>As money', 'Interest', '>Yearly rate', 'Based on', ''], cash.map(c => h('tr', {}, h('td', {}, h('b', { class: 'ink' }, c.symbol), c.price && Math.abs(c.price.price - 1) > 0.01 && h('div', { class: 'warn' }, `Trading at ${dollars(c.price.price)}`)), h('td', { class: 'r' }, held(c)), h('td', { class: 'r' }, amt(c.worth, 'USD', c.sure ? 'ink' : 'pencil')),
        h('td', {}, c.income.slice(0, 3).map(i => h('div', {}, `${plain(i.value)} in ${i.year}`))), h('td', { class: 'r' }, c.rate != null ? h('span', { class: 'guess', title: 'Interest over the last year of your files, against the average held' }, `${c.rate.toFixed(2)}%`) : ''), h('td', {}, basis(c)),
        h('td', {}, h('div', { class: 'pair' }, h('button', { onclick: () => count(c) }, 'Count it'), h('button', { class: 'link', onclick: () => lens(c, false) }, 'Not as cash'))))))),
    rest.length > 0 && h('section', {}, h('h2', {}, 'Other coins'), h('p', { class: 'sub' }, 'Not part of any total for your money.', d.last_lookup ? ` Prices looked up ${new Date(d.last_lookup).toLocaleString()}.` : ''),
      h('div', { class: 'sum' }, h('span', {}, 'Worth ', amt(total('worth'), 'USD', 'guess')), rest.some(c => c.own_worth != null) && h('span', {}, 'At your prices ', amt(rest.reduce((s, c) => s + (c.own_worth ?? c.worth ?? 0), 0), 'USD', 'guess'))),
      table(['Coin', '>Held', '>Price', '>Worth', '>At your price', '>Cost', '>Gain if sold', 'Based on', ''], rest.map(c => h('tr', {}, h('td', {}, h('b', { class: 'ink' }, c.symbol)), h('td', { class: 'r' }, held(c)),
        h('td', { class: 'r' }, c.price ? [dollars(c.price.price), h('div', { class: 'sub' }, `${FROM[c.price.by]} ${c.price.at.slice(0, 10)}`)] : ''), h('td', { class: 'r' }, c.worth != null && amt(c.worth, 'USD', 'guess')),
        h('td', { class: 'r' }, c.own_price && [amt(c.own_worth, 'USD', 'guess'), h('div', { class: 'sub' }, `at ${dollars(c.own_price.price)} `, h('button', { class: 'link', 'aria-label': `Remove your price for ${c.symbol}`, onclick: () => app.act(() => api(`/crypto/prices/${c.own_price.id}`, { method: 'DELETE' }), 'Price removed') }, '✕'))]),
        h('td', { class: 'r' }, plain(c.cost), !c.complete && h('div', { class: 'sub' }, 'partly unknown')), h('td', { class: 'r' }, c.gain != null ? amt(c.gain, 'USD', 'guess') : h('span', { class: 'sub' }, 'needs full history')), h('td', {}, basis(c)),
        h('td', {}, h('div', { class: 'stack' }, h('button', { onclick: () => price(c) }, 'Type a price'), h('button', { onclick: () => count(c) }, 'Count it'), h('button', { class: 'link', onclick: () => lens(c, true) }, 'Treat as cash'))))))),
    rest.some(c => c.gains.length) && h('section', {}, h('h2', {}, 'Gains when sold, swapped or spent'), h('p', { class: 'sub' }, 'First bought, first sold, fees included. A guide, not a tax report.'), table(['Year', 'Coin', '>Gain', ''], rest.flatMap(c => c.gains.map(g => h('tr', {}, h('td', {}, g.year), h('td', {}, c.symbol), h('td', { class: 'r' }, plain(g.gain)), h('td', { class: 'sub' }, g.incomplete && 'Some coins have no known cost, so they are left out')))))),
    d.rewards.length > 0 && h('section', {}, h('h2', {}, 'Rewards by month'), h('div', { class: 'sum' }, rest.filter(c => c.income[0]).map(c => h('span', {}, `${c.symbol} in ${c.income[0].year} `, plain(c.income[0].value)))), h('p', { class: 'sub' }, 'Worth is what they were worth when they came. Rewards in coins that aren’t cash don’t count as income in the ledger.'),
      table(['Month', 'Coin', 'Kind', '>Quantity', '>Worth', ''], d.rewards.slice(0, shown).map(g => h('tr', {}, h('td', { class: 'nowrap' }, g.month), h('td', {}, g.symbol), h('td', {}, g.type), h('td', { class: 'r' }, coins(g.quantity)), h('td', { class: 'r' }, plain(g.value)),
        h('td', {}, g.count > 1 ? h('details', {}, h('summary', { class: 'sub' }, `${g.count} rewards`), h('table', {}, h('tbody', {}, g.rows.map(m => h('tr', {}, h('td', { class: 'nowrap' }, m.day), h('td', { class: 'r' }, coins(m.quantity)), h('td', { class: 'r' }, m.value && dollars(m.value))))))) : h('span', { class: 'sub' }, g.rows[0].day))))),
      d.rewards.length > shown && h('button', { onclick: () => { shown += 60; app.redraw() } }, 'Show older ones')),
    d.moves.length > 0 && h('section', {}, h('h2', {}, 'Bought, sold and moved'), table(['Date', 'What', 'Coin', '>Quantity', '>Price', '>Total', '>Fee', 'Paid from'], d.moves.slice(0, 300).map(m => h('tr', {}, h('td', { class: 'nowrap' }, m.day), h('td', {}, m.type, m.chosen && h('div', { class: 'sub' }, `You said: ${d.means[m.means]} `, h('button', { class: 'link', onclick: () => explain({ kind: 'move', ref: m.ref }, null) }, 'Undo')), h('div', { class: 'sub' }, m.typed ? 'Typed by you' : m.note)), h('td', {}, m.symbol),
      h('td', { class: 'r' }, h('span', { class: m.sure ? 'ink' : 'pencil' }, coins(m.quantity))), h('td', { class: 'r' }, m.price && dollars(m.price)), h('td', { class: 'r' }, m.value && dollars(m.value)), h('td', { class: 'r' }, Number(m.fee) ? dollars(m.fee) : ''),
      h('td', {}, m.paid_by ? h('button', { class: 'link', onclick: () => app.go('review', { kind: 'item', id: m.paid_by }) }, 'Your bank') : m.means === 'buy' && !m.cash && m.quantity[0] !== '-' && (!m.other || m.other === 'USD') ? h('span', { class: 'sub' }, 'No matching bank payment found') : m.other && m.other !== 'USD' ? m.other : '')))),
      d.moves.length > 300 && h('p', { class: 'sub' }, `The latest 300 of ${d.moves.length}.`)),
    h('section', {}, h('details', { open: unknown.length > 0 }, h('summary', {}, 'What Coinbase’s words mean'), h('p', { class: 'sub' }, 'These rules decide how each kind of row counts. Change any of them; files are read again if needed.'), table(['Word', 'Means', '>Rows'], d.types.map(t => {
      const s = pick(Object.entries(d.means).map(([id, name]) => ({ id, name })), t.means); s.setAttribute('aria-label', `Meaning of ${t.name}`)
      s.onchange = async () => { try { const r = await api(`/crypto/types/${t.id}`, { method: 'PUT', body: { means: s.value } }); await reread(app, r.again) } catch (e) { app.fail(e) } }
      return h('tr', {}, h('td', {}, t.name), h('td', {}, s), h('td', { class: 'r' }, t.used))
    }))))]
}
let shown = 40
