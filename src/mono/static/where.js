// Addresses: every page, document and item has one, so Back works, a page can be reloaded or bookmarked, and a link opened beside this one.

/** Pages that need to know what to show. Without it, the page they were reached from. */
const NEEDS = { loan: 'accounts', document: 'documents', rule: 'rules', regular: 'rules', readrule: 'rules', search: 'ledger' }
const small = v => ['string', 'number', 'boolean'].includes(typeof v)

/** 'document', 12 gives '#document/12'; 'review', {kind: 'item', id: 3} gives '#review?kind=item&id=3'. What can't be written, such as an unsaved draft, is left out. */
export function address(name, what) {
  if (what == null) return '#' + name
  if (small(what)) return `#${name}/${encodeURIComponent(what)}`
  const parts = Object.entries(what).filter(([, v]) => small(v) && v !== '')
  return '#' + name + (parts.length ? '?' + new URLSearchParams(parts) : '')
}
const value = v => /^\d{1,15}$/.test(v) ? Number(v) : v === 'true' ? true : v === 'false' ? false : v

/** The other way round: [name, what]. known: the names there are. */
export function place(hash, known) {
  const m = String(hash).replace(/^#/, '').match(/^([a-z]+)(?:\/([^?]*)|\?(.*))?$/)
  if (!m || !known.includes(m[1])) return ['review', null]
  let what = null
  try { what = m[2] ? value(decodeURIComponent(m[2])) : m[3] ? Object.fromEntries([...new URLSearchParams(m[3])].map(([k, v]) => [k, value(v)])) : null } catch { /* a broken address opens the page itself */ }
  return what == null && NEEDS[m[1]] ? [NEEDS[m[1]], null] : [m[1], what]
}
