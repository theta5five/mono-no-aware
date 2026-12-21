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

## What counts as true

1. **You confirmed it.**
2. **The bank's own balances prove it.** It lies between two balances stated on bank statements (PDF or OFX), and everything in between adds up to the cent.
3. **You marked its document as accurate**, on the document's page.

An export on its own stays unconfirmed, even if its own running balance adds up. If a conflict turns up later, 2 and 3 are withdrawn by themselves and Review says what doesn't fit.

Categories are separate: proven balances make the date and amount true, never the category. A category counts as chosen only when you or a rule of yours chose it. Everywhere else it says "suggested", and the ledger's categories say how many of their items are suggested. Predictions never count as having happened.

## Three kinds of figure

| On screen | Meaning |
|---|---|
| solid | taken as true |
| dotted underline | not confirmed yet |
| `~` | an estimate or a rough entry |

A total is solid only when everything in it is. The Ledger can also show only those.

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

- **Adds up**: the stretch is proven. If both balances come from the bank, its items are taken as true.
- **Off by something**: it appears under "Doesn't add up" in Review, with items that would explain the gap. The app never picks one for you.

Review also points out an odometer going backwards, two places too far apart in time, impossible photo dates and regular charges that didn't show up.

## Documents

Each document has a page showing the balances it states, whether its rows lead from one to the other, which items it confirms and which only it mentions, and what is in the account for those dates but not on it. You can set its account there, correct the balances, or mark it accurate.

In its table you can change a category by typing part of its name, click a status to mark the row good, and click the picture of the printed row to correct it.

### Adding many files

Choose or drop any number of files, or whole folders. They are read one at a time, each with its own result, and you can use the rest of the app meanwhile. One that fails doesn't stop the others and can be tried again. Files that seem to be about the same account are grouped, so you choose that account once.

### Institutions and accounts

When adding files you give the institution, not the account. The account is worked out from the last 4 digits, from rows already known from another document, or from the type if only one fits. It is shown as "expected" until you choose one yourself.

A statement that covers several accounts is split where each opening balance starts, and each part is checked separately. If that fails, choose the account for each page under "Pages and accounts". A single row can also be moved to the other account.

## Categories

Each has a group and a kind: income, expense, debt payment, saving, or transfer between your own accounts. Transfers count as neither spending nor income. A refund in an expense category lowers spending. Expenses are also marked necessary and predictable, necessary but varying, or optional.

Picking a category teaches the app: other items from that shop get it as a suggestion. **One by one** walks through what still needs one, using only the keyboard if you like. To change many at once, tick them under Purchases in the Ledger, where you can filter by document, account or name.

## Rules

A rule sets a category, and optionally what the purchase was for, on every transaction that fits, including files added later. It never says that a transaction happened, and never changes a category you picked. Rules are tried from top to bottom and the first that fits wins.

**Where a suggestion comes from** is shown under the category. The order is: your rules, transfers between your accounts, what you chose for that shop before, starter rules, and what your bank called it.

**Starter rules** came with the app, about 90 of them, such as Chevron meaning Fuel. They are listed at the bottom of the Rules page. Each can be changed, switched off or deleted, and they only suggest.

**Conditions** can look at who, amount, money in or out, institution, account, day, weekday, month, date, the bank's own category, the document, receipts and their lines, notes, and what it's for. Each takes several values, meaning any of them, and can be turned into "is not". Groups combine them as all, any or none, and can sit inside each other.

**Expected amount** is separate. Something that fits the conditions but not the amount is marked unusual and waits for your answer instead of getting the category.

| Setting | Range allowed |
|---|---|
| A range I set | exactly that |
| A percentage | smallest and largest from the year around it, with that much more either way |
| Some of the spread | the same, widened by a multiple of the difference between them |

With "allow the same again next year", the typical amount of the last year is compared with the year before. If it rose by 5, the range reaches 5 higher for each year ahead, while the old amount still fits. It needs two years of history.

**Belongs and doesn't belong** are your answers. The expected amount learns only from those that belong. Choosing a category for an item a rule suggested counts as an answer too.

**Refine** looks at the ones that belong and offers to narrow each aspect to what they have in common. You pick which. **Make a rule**, in the Ledger, works out the fewest conditions that fit the ticked transactions and no others. Any that are identical to a ticked one are left out one by one.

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

### Reading rules

Rules, on the tab **Reading documents**, say how to read PDF and text statements:

- a line isn't a transaction (a credit limit, a total)
- money comes in, or goes out (a mobile deposit, a withdrawal)
- read a line as usual, as an exception to later rules
- the document belongs to an institution or account, going by text on it

Conditions look at the line, the heading above it, the amount, the institution and the kind of account, or for documents at the whole text, one account's part and the file name. The editor shows what a rule fits in documents already here, and whether statements would start or stop adding up.

The first rule that fits wins, yours before the starter rules. A printed sign or a running balance is believed over a rule. If a statement adds up only with the direction its layout suggested, the balances win. Lines that were left out are listed at the bottom of the document's page and can be put back. An institution or account you chose yourself is never changed by a rule. After a change, the documents concerned are read again.

Still built in, not rules: finding the opening and closing balance, the period, columns and section headings.

### Crypto

Coinbase's transaction history (CSV) is read in full precision. There are two lenses, chosen per coin:

- **Counted as cash**, such as USDC: an ordinary savings account at $1.00 a coin. Rewards are interest, and buying it from a bank is a transfer.
- **Everything else**, such as BTC and ETH: only on the Crypto page. Neither its value nor its rewards enter the totals for money. A bank payment that bought it gets the category "Crypto bought and sold", which is a transfer.

What each of Coinbase's words means (Buy, Convert, Staking Income and so on) is a list you can change. A word the app doesn't know counts for nothing until you say what it means.

The file has no running balance, so its rows stay unconfirmed until two counts of what you hold agree with everything between them, to the last digit, or you mark the file accurate. Count 0 before your first purchase to anchor the start.

Prices come from your files, from a lookup about once a day when you open the app, or from you. A price you type is shown beside the others and never replaced. The lookup fetches Coinbase's public list for all coins, so it doesn't reveal which ones you hold. Switch it off in Settings.

Cost and gain go first in, first out, with fees, and say when part of the history is missing. They are a guide, not a tax report.

### Expecting

**Coming up** holds what should happen: bills, pay, subscriptions and one-off plans. Charges that have repeated three times on a steady schedule are suggested, and nothing is expected until you say so. When the real one arrives, the two are put side by side by name, direction, account, date and amount.

- **Not seen** means your files cover those days and it isn't there. **Can't tell yet** means no file covers them.
- What is expected for the next 45 days is written down, so changing a bill later doesn't change how close earlier predictions were.
- **Day by day** shows each account going only by what is expected, with its lowest day. The dashed line adds your usual other spending and income.

### Planning

**Plan** compares what you mean to spend with your records, down to receipt lines. A plan holds from its month on, and earlier months keep theirs. A category inside a planned group counts as part of that group. "Still expected" comes from Coming up. Money set aside for a goal is a label: nothing moves.

### Where it stands

Month-end balances are worked out from each account's nearest known balance and the items in between, forwards or backwards, never past the first item. "Could go elsewhere" is cash you can reach within days, minus cards, a buffer of necessary spending and what you set aside. Crypto other than stablecoins is shown apart.

### Three ways to count time

In the ledger by month or category:

- **As it happened**: on the day of each purchase
- **When cash moved**: card purchases don't count, paying the card does
- **Spread out**: an amount is shared over the months it is for, going by what you say on the item or by a quarterly, half-yearly or yearly expectation

None of these change an item.

### Documents over time

Accounts shows a box for each month a statement covers, a row per year, like a calendar of contributions. Statements that come every quarter or year get a box per quarter or year. A box is green when its statement adds up, amber when something needs checking, red when it doesn't add up. A dashed box means a statement is missing: the ones before and after it, or how often they come, say there should be one. Exports fill a box from the bottom by the share of days they cover, and are listed with their first and last day.

Below each account, "Rates, totals for the year and fees its statements state" lists figures such as the APY, interest or dividends this year and overdraft fees, with how each changed from one statement to the next. They are exactly as printed and are never used to work anything out.

### How a document was read

On a document's page, "How it was read" draws on the page what the reader found: each table with its title and kind (transactions, summary, fees, year to date, interest and dividends, rates, daily balances), its columns, and every line that became a transaction or was left out. Point at a table to see what each column was read as. Click a line to open its item, or the rule that left it out.

The kind of table comes from its title first, then its column names. Rows in summaries, fee lists, year-to-date tables, rates and daily balances aren't transactions: the starter reading rule "Rows in summaries, fee lists and year-to-date tables" leaves them out, unless the statement only adds up with them. Reading rules can use the table's title and kind too.

Some documents are read as the wrong thing. Under Documents, tick them and choose what they are: a statement, a receipt or something with nothing to count. They are read again that way, and the app keeps to it. "Let the app decide again" undoes that. Print that looks like a statement (a period, balances, an account number) is no longer read as a receipt.

### Remembered names

When you choose a category for one item, others with the same name and direction get it as a suggestion. Rules > Remembered names lists every such name: change its category, stop it, or turn it into a rule. Names that only say how money moved, such as "Mobile deposit" or "Zelle payment", aren't used unless you set a category there, and One by one doesn't tick "do the same for the rest" for them.

### Finding and changing many items

Review has a search box and more filters: category, account, document, dates, money in or out, amount, and only categories you didn't choose. Tick what you want, then set a category, an account, confirm them, or make a rule. Tick "and for new ones" before choosing a category to open a rule drafted from the ticked items, so later ones get it too.
