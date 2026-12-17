# How it works

```mermaid
flowchart LR
  F[Source: a file] --> R[Record: what it claims]
  R -- link, proposed --> I[Item: one real event]
  I --> D{You decide}
  D --> C[Confirmed]
  D --> X[Rejected]
```

A bank row and a receipt for the same purchase are two **records** linked to one **item**. The item counts once, and both documents stay attached.

## Three kinds of figure

| On screen | Meaning |
|---|---|
| solid | you confirmed it |
| dotted underline | not confirmed yet |
| `~` | an estimate or a rough entry |

A total is solid only when everything in it is confirmed. The Ledger can also show confirmed items only.

## Levels of detail

Months, categories, purchases, receipt lines, then the original document. The first four always add up to the same total. If a receipt doesn't explain the whole amount, such as a tip, the rest shows as "Not itemised".

## Matching

1. **The same file** is recognised by its contents, even when renamed.
2. **Bank row and bank row**: the same bank transaction ID settles it. Otherwise same account, same amount, within 4 days and a similar name. Two identical rows in one file are always two purchases.
3. **Receipt and bank row**: same amount, similar name, up to 6 days for the bank to post.
4. **Not sure**: same amount but different names, or a bank amount up to 35% above the receipt (a tip). You get a question, and the newer item stays out of totals until you answer.
5. **Transfers**: the same amount leaving one account and entering another within 5 days, with transfer wording. Not counted as spending.

A wrong match can be split. A split is remembered.

## Confirming

- New documents never change a confirmed item. They wait under "New documents for confirmed items".
- If you type a value no document shows, the item says it rests on your word.
- Every decision is logged and can be undone, unless a later decision depends on it.
- Removing a document is the exception: it can't be undone, and is refused once you've confirmed anything from it.

## Does it add up?

Between two stated balances, the items should explain the change exactly.

- **Adds up**: every amount in that stretch is proven, even before you confirm it.
- **Off by something**: it appears under "Doesn't add up" in Review, with items that would explain the gap. The app never picks one for you.

Review also points out an odometer going backwards, two places too far apart in time, impossible photo dates and regular charges that didn't show up.

## How good is this

Each field has three separate answers: how sure, how exact, and whether it is known at all. They are never mixed into one score. Copies of one receipt count as one source. A task then says what it needs, so the same item can be good enough for budgeting but not for taxes.

## Rough entries

"About $50, some time that month" is kept as you said it. A bank row or receipt that fits joins it and supplies the real figures. If the name doesn't match, you get a question.

## Reading again

When a reader improves, Documents offers to read those files again. Unchanged entries are left alone, changed ones are replaced, and nothing you confirmed is altered. Old readings are kept only where a decision rested on them.

## Folders left in place

Files you add by hand are copied. Folders added in Settings are not: files are noted, read and left where they are. Photos get a quick look at time and place, and text is read only if you ask. If a file later changes, it isn't passed off as the original.

## Typed balances

"Type current amount" sets the starting point for estimates. It never creates a transaction. When a statement with the same or a later date arrives, the statement takes over and the typed amount stays in history.

## Notes

Notes are observations. They appear beside related items and never change a figure.

## Sharing

Each person runs their own instance. "Share selected" in the Ledger saves a file with confirmed items. Account names, notes and originals are left out. The other person adds that file like any document, and it arrives unconfirmed.
