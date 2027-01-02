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
| solid | the amount is proven |
| dotted underline | not proven yet |
| `~` | an estimate or a rough entry |

A total is solid only when everything in it is. The Ledger can also show only those.

## Levels of detail

Months, categories, purchases, receipt lines, then the original document. The first four always add up to the same total. If a receipt doesn't explain the whole amount, such as a tip, the rest shows as "Not itemised".

## Matching

1. **The same file** is recognised by its contents, even when renamed.
2. **Bank row and bank row**: the same bank transaction ID settles it. Otherwise same account, same amount, within 4 days and a similar name. Two identical rows in one file are always two purchases.
3. **Receipt and bank row**: same amount, similar name, up to 6 days for the bank to post.
4. **Not sure**: same amount but different names, or a bank amount up to 35% above the receipt (a tip). You get a question, and the newer item stays out of totals until you answer.
5. **Transfers**: the same amount leaving one account and entering another within 5 days, with transfer wording. The rules for this are yours to change, see Transfers below. Not counted as spending.

A wrong match can be split. A split is remembered.

## Confirming

- New documents never change a confirmed item. They wait under "New documents for confirmed items".
- If you type a value no document shows, the item says it rests on your word.
- Every decision is logged and can be undone, unless a later decision depends on it.
- Removing a document is the exception: it can't be undone, and is refused once you've confirmed anything from it.

## Read correctly

Whether the amounts are right and whether the category is right are two questions, kept apart everywhere.

**Amounts** are settled by documents. Each one is judged against a fixed list, shown under Documents > What counts as "read correctly", and its own page shows how it does on every point. A bank statement needs all of these:

- its text could be read
- its account is known: you or a rule chose it, its number is printed there, or its balance continues from the statement beside it
- its opening and closing balances were found
- its transactions lead from one to the other, to the cent

Its other totals, the statements before and after, and other documents may be unknown, but never wrong. An export proves nothing by itself: it waits for a statement that covers it. When the list holds, you don't need to look at the amounts. It can't notice a misread name, or two errors that cancel out exactly.

**Categories** are yours to judge. Each stays "suggested" until you agree, change it, or let a rule settle it.

## Review

- **New**: the last 60 days, one per line. ✓ agrees with the category, or choose another. Transfers are one line for both sides. Above them are the statements to add: those that should be out by now and aren't here, going by the days each account's statements closed on before. One is expected once the latest of its usual days has passed, and the line goes away when its statement is added. Gaps between older statements are folded below. Each can be put off; "Not this one" hides it until the next statement is due. An account marked closed expects none after that day. A card that owes nothing and isn't used often gets no statement. Where the one before closed at zero, the next one opens at zero, and neither a purchase nor a payment from your bank is known in between, the period is listed apart as probably never made. It is a likely reading, not proof: some banks do send an empty one. When a purchase or payment turns up, it counts as missing again.
- **Older**: everything before that, in groups with the same name, direction and category. One answer settles a group; "Show each" lets you treat some differently.
- **Transfers**: older pairs, grouped by the accounts they went between, and below them the transfers without another side.
- **Receipts**: which purchases have one and which should, see Receipts and purchases below.
- **Needs a look**: what doesn't add up, may be a duplicate, or needs an answer. Amounts that only wait for a statement are listed there but not counted.

On the keyboard: J and K move, C agrees, E changes the category. Every answer can be undone, a whole group at once.

## Transfers

Rules > Transfers lists the rules that pair money leaving one account with the same amount arriving in another: which kinds of account, how many days apart, and which words are needed. You can change, add or switch them off. A rule asks you, unless you turn on "Settle without asking". After a change, open pairs are looked for again; what you answered stays.

When the other side isn't an account here, such as a retirement plan, a category rule recognizes the name instead. Those are listed on the same page.

**Without another side.** Review > Transfers also lists each transfer that is seen on one side only, by what is missing:

- **Likely belong together**: the same amount in two accounts up to 20 days apart, which no rule paired. "Yes, one transfer" joins them.
- **Nothing fits, though the records are here**: the other account has records for these days, but not this amount within 5 days.
- **A statement is missing**: the other account is known from earlier payments or from the name, but nothing covers these days. The months are listed.
- **An account that isn't here**: the bank prints the number of an account the app doesn't know, such as a certificate of deposit. The months show which of its statements hold the transfers.
- **The other side isn't known**: the name doesn't say.

A payment that one lender divides over several loans counts as complete when the parts of one day add up to it. So does money that shows as a deposit in an investment account. The row by which a loan begins, such as "New Loan Disbursement", is the amount it opened with and needs no other side. Neither does the payoff of the loan it replaced, when that account says it went on in the new one. Money lent, cash and crypto have one side only and aren't looked at. "Don't list this" hides a group until another one like it comes. Nothing here changes a total.

**Loan payments.** Money that arrives in a loan account is found by the transfer rule "Paying my loan". Where it left, it counts as a debt payment: "Debt payments" goes by the loan's name, such as Car loan or Mortgage. Where it arrives, it is only money moved. Interest and fees the loan charges in the 45 days before a payment are part of that payment, so they aren't counted a second time. In Review > Transfers you can choose another category for a group or a single one, which also settles it. With "Between my accounts", the payment isn't spending, and the loan's interest and fees are.

**Put aside from everyday money**, in Where it stands, adds up what moved out of checking per month and by how soon it could be used again. Between two accounts here, the account's level counts. Otherwise the category's does, set in Categories ("Money put aside"). Transfers that left without arriving anywhere known are shown apart, so you can give them a category.

## Regular payments and paychecks

Rules > Regular holds rules for one payment or paycheck that keeps coming back. Each says which words the bank writes, the usual amounts, how often, on which days, and what happens on a weekend. It can also name the employer or payee.

- **One for each day it is due.** The rule picks the transaction that fits best. Anything beyond that isn't counted along: you say whether it is regular, a bonus, a correction or neither.
- **Another amount than usual** is still found near a payday, but you are asked, even when the rule settles the usual ones.
- **Paycheck stubs prove it.** When a stub's net pay is exactly the deposit, up to 5 days before or 14 days after its pay date, that settles the question. A stub that names another employer you've entered isn't used. If the amounts differ, both are shown.
- **A check cashed late.** Choose the payday it was for, on the deposit's own page or in the rule. Its date stays the day it arrived, so don't change the date for this.
- **The month it counts for.** A paycheck counts for the month most workdays of its pay period are in, as set under Time. Without a pay period, the month of its payday counts. The ledger, Plan and Where it stands go by that month, and the ledger notes "for 2024-12" beside the date. Balances, and the ledger's cash view, keep the day the money arrived.
- **Bonuses and corrections.** The rule asks only about amounts near the usual ones. Any other deposit with the same words is listed below the paydays, where you can say it was a bonus or a correction. Its own page offers the same. A correction can be given a payday too.
- **Pay that changed over the years.** With “Judge each paycheck by its workdays and the pay of its time”, the rule learns from the deposits themselves what one workday paid, and when that changed. A new level needs at least 4 paychecks. Each paycheck is then compared with its own time: fewer workdays in its pay period, less expected; more workdays, more. “Pay over time” lists every level with its raise. Paychecks from before the rule began, at lower pay, are offered there; “Include them” takes them in, and undo takes them out. What is unusual for its time, such as overtime, is still asked about.
- **Employers** are listed below the rules, with paychecks, bonuses and corrections for each year.

Pay that comes twice a month is proposed by itself after about eight months of it. Nothing changes until you accept. What is due next shows under Coming up, and the forecast uses it.

## Time

**Time** shows where your hours go and what they should bring in. It works without a phone, with one, or with both.

**The phone.** OwnTracks (iPhone and Android, free) sends your position straight to this app. Under Time > Phone, make a key for it and copy the settings shown there. The key can only add positions. It can't open the app or read anything. No map service is contacted.

**Visits.** Phones report little while they lie still, so silence counts as staying where you were, less the time the way to the next place takes. More than 14 hours of silence between two places stays unknown. Under Places you name the spots you keep going to and say which activity time there is for. That also names every earlier visit.

**The past.** Under Time > Past, give the folder with exports of Life Cycle (CSV), Moves (the export zip) or Arc (daily GPX files). They are read where they are and never changed. Reading a newer export later replaces the days it covers.

- No hour counts twice. Within one app, the shortest of what overlaps counts, so sleep comes out of time at home. Between them, what your phone sent here comes first, then Life Cycle, Arc and Moves. Gaps shorter than ten minutes stay open.
- Names such as Work can each stand for an activity, and for different ones by place, so two jobs both called Work can be told apart. Arc and Moves also know positions, so places you name here name their visits too.
- Arc saves a day many times and no copy holds everything, so every point of every copy counts once. More than 12 hours without a point stays unknown.

**Places.** Time > Places > "Purchases, photos and tracks" puts the sources side by side. Nothing is looked up online.

- **Purchases** says how each payment was made: in person, online or by itself. It goes by your receipt, your regular payments, the bank's words (a website, a phone number, a city, a till) and the category, in that order. The reason is always shown.
- **The place of a shop** is learned: the one stop that keeps turning up on the days you paid there, more often than chance allows, or a stop your tracker calls by the same name or address. One place belongs to one shop. A bank account may book up to four days late, so those days are looked at too.
- How sure a place is: *you were seen there* (a source had you there that day), *where you always pay them* (nothing knew that day), *only stop that fits*, or just the *city from the bank*. *You were elsewhere* means your sources had you far away on every day it could have been. That can be a card used by someone else, an order by phone, or a wrong tracker.
- "Change" corrects one payment or every payment to that shop. It can be undone. The item's own page has the same under "Where", and a day under Time lists what was paid that day.
- **Photos** looks through a folder without importing anything. It reads the time, position and camera at the start of each file and keeps only those. Copies count once. A second look reads only folders that changed.
- **Which photos count.** A position in a photo is a claim. It is held against your phone, Arc, Moves and Life Cycle at that moment, against how far anyone can travel in the time between, and against the photo's own clocks and accuracy. A camera whose photos keep matching is taken as yours, one that keeps contradicting as someone else's. One answer from you settles a camera. Pictures without a camera or a time, such as those saved from the internet, never count unless something else agrees.
- **Sources** shows what each source covers and how often two of them agree. Life Cycle has names but no positions. A name borrows one when others nearly always had you at one place under it. Such a position can support a photo, but never speaks against one.
- A shop's city also finds its sales tax rate when the payment itself doesn't name the city.

**Hours.** For each day and activity, the first of these that is known counts:

1. What you said or confirmed. It stays, whatever changes later.
2. A day off: the holidays you chose, vacation or sickness, paid or not.
3. What the phone or another tracker saw, less the unpaid break. Within 20 minutes of your usual hours it counts as those.
4. Your usual days and hours.

A usual day on which the phone was elsewhere counts as nothing and is put to you. So is a day more than an hour off. Extra time can always be added on top.

**Pay.** Tie a job to its paycheck rule and say up to which day each paycheck covers your work, such as the 10th and the 25th. The app then shows each pay period: hours, what they should bring, what came. Finished periods without a deposit are owed to you, and the running one counts for the days so far.

- Without a rate, the amount is learned from your last 12 paychecks: ones of the same length first, otherwise the line through all of them.
- With a rate, it is rate times hours, less tax and deductions as on your stubs or as you say. Overtime counts as time and a half.
- Work without a fixed payday needs a rate. What you worked for, minus the income tied to it, is still owed.

These are estimates. They never become items and never count in your balances. Coming up and the forecast use them for the paychecks ahead.

**Money for an activity.** Any item can belong to one activity, on its own page or by searching under Time > Activities. Its category and amount stay the same. Paychecks found by a job's rule belong to it by themselves.

Days and clock times follow this computer's time zone. Sleep isn't measured: with usual hours for it, that part of a night at home counts as sleep.

## Does it add up?

Between two stated balances, the items should explain the change exactly.

- **Adds up**: the stretch is proven. If both balances come from the bank, its amounts are proven.
- **Off by something**: it appears under "Doesn't add up" in Review, with items that would explain the gap. The app never picks one for you.

Review also points out an odometer going backwards, two places too far apart in time, impossible photo dates and regular charges that didn't show up.

## Documents

Each document has a page. At the top are its opening and closing balance and whether its rows lead from one to the other. Next to each balance it says whether the statement before or after closed or opened with the same amount, or that one in between may be missing. Then come its transactions, each with the printed line cut out of the page, and what is in the account for those dates but not on it. You can set its account there, correct the balances, or mark it accurate.

In its table you can change a category by typing part of its name, click a status to mark the row good, and click the picture of the printed row to correct it.

### Adding many files

Choose or drop any number of files, or whole folders. They are read one at a time, each with its own result, and you can use the rest of the app meanwhile. One that fails doesn't stop the others and can be tried again. Files that seem to be about the same account are grouped, so you choose that account once.

### Institutions and accounts

When adding files you give the institution, not the account. The account is worked out from the last 4 digits, from rows already known from another document, or from the type if only one fits. It is shown as "expected" until you choose one yourself.

A purchase made just before a statement's first day is often printed on that statement, not on the one before. It keeps its own date, but counts on the day it was posted, and always within the statement that prints it. The document's page then says "counted" with that day. Each statement is also compared with its neighbours: its opening balance with what the one before closed with, and its closing balance with the next one's opening.

A statement that covers several accounts is split where each opening balance starts, and each part is checked separately. If that fails, choose the account for each page under "What was pulled from where", at "Accounts by page". A single row can also be moved to the other account, and so can a whole table: at "Belongs to" on its card, choose the account. The rest of the statement is then read without it.

### Closing an account

"Close…" on the Accounts page closes an account on a day you choose. From that day on it counts as empty, and no statements or repeating items are expected from it. Everything before stays, and it can be opened again. If the app still counts money in it, it says so before you close it.

The app asks "Did it close?" in Review and on the statement, but never closes anything itself. It asks when the last statement leaves nothing in the account and one of these holds: a row says it was paid off or closed, it is a loan, or no statement has come for 45 days while others from the same bank go on. A credit card at zero is often just unused, so there it asks only if a row says so. If items turn up after the closing day, Review points them out. An account known only from an export is asked about when nothing happened in it for over a year and the export goes on for at least half a year without it.

### Accounts that belong together

The Accounts page is arranged by what accounts are for, or by institution, amount or last activity. The bar beside each one shows when something is known of it, all on the same scale, and where it closed. The line under its name says how many statements and exports it has, and leads to them.

- **An account that went on somewhere else**, such as a loan refinanced at another bank or a retirement account moved to another firm, stands right under the one that took its place. The app asks "Did it go on in …?" when one ended about when another of the same kind and purpose began. Only you link them: with "Yes, link them", or under "Change" with "Went on in…". The older one is then closed on its last day, unless you had set a day. Several accounts can go on in the same one.
- **A group** is several accounts that are really one thing, such as student loans or a ladder of certificates. It has a line of its own with the total, and can be folded. Names that start alike, "Student loan" or "CD", make a group by themselves. Set "Group" on an account to choose one yourself, or write "alone" to keep it out. Groups of more than four start folded.

Neither changes any amount, and both can be undone in Decisions.

## Categories

Each has a group and a kind: income, expense, debt payment, saving, or transfer between your own accounts. Transfers count as neither spending nor income. A refund in an expense category lowers spending. Expenses are also marked necessary and predictable, necessary but varying, or optional.

Picking a category teaches the app: other items from that shop get it as a suggestion. **Review** shows what still needs one. To change many at once, tick them under Purchases in the Ledger, where you can filter by document, account or name, or see Finding and changing many items below.

## Rules

A rule sets a category, and optionally what the purchase was for, on every transaction that fits, including files added later. It never says that a transaction happened, and never changes a category you picked. Rules are tried from top to bottom and the first that fits wins.

**Where a suggestion comes from** is shown under the category. The order is: regular rules, your other rules, transfers between your accounts, what you chose for that shop before, starter rules, and what your bank called it.

**Starter rules** came with the app, almost 100 of them, such as Chevron meaning Fuel. They are listed at the bottom of the Rules page. Each can be changed, switched off or deleted, and they only suggest.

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

## Photos from Immich

Immich keeps the phone's photos. The app can look through albums you choose there, for receipts, gas pumps and odometers. Set it up in Settings, under "Photos from Immich".

- **The key** is made in Immich with four permissions: `album.read`, `asset.read`, `asset.view` and `asset.download`. They only allow looking and copying. The key is kept in `immich.json` beside the database, readable only by you, and is in no backup the app makes. The address has to be on this computer or your own network.
- **Albums** are added one by one, whenever you like. Each can have two hints: the car it is meant for, and a category to propose, such as for business expenses. Both can stay empty.
- **An album proves nothing.** What a photo shows is read from the photo, in any album. The car comes from the miles: the odometer has to lie between that car's readings before and after, or within what it usually drives. When the miles are another car's, it says so. Without any reading of a car there is nothing to check against, so add one first.
- **Photos of one stop** are judged together: receipt, pump and dash within 45 minutes and a kilometre of each other. A pump with another amount than the receipt is another fill-up.
- **Everything agrees** means, for a fill-up: gallons and price give the amount, or a payment has it, and the miles fit one car. For a receipt: the payment is there, under a similar name. Each reason is listed, for and against.
- **A pump's amount** is often missed, because its digits are made of separate bars. The app then tries to make them out itself, and looks for the one gas payment from that day that comes to a sensible price per gallon. It says which of the two it went by. When neither settles it, the amount stays empty for you to type in.
- **The dash** also shows a speed scale, a range and a trip. The number with "mi" or "km" behind it is the odometer. The same picture taken twice counts once.
- **A receipt without a total** says what its lines come to. The amount is filled in only when a payment to that shop fits.
- **A receipt photographed sideways** is turned and read again. It joins its fill-up even when photographed hours later, if it shows the same gallons on the same day.
- **Gas for a can**: when one pump was photographed twice, the first time with fewer gallons, the app offers the difference as gas that didn't go into the car. You say what it counts as, such as Garden and yard. The payment is then divided, and only the car's part counts for its costs and miles per gallon. You can also write such a part yourself. The payment has to be here first.
- **Two stops with one payment** are both marked, as only one of them can be right.
- **Nothing is recorded until you take it in**, under Review > Photos. Then the photos are copied into the app as documents, and the fill-up, reading or receipt is added. This can be undone, except that the copied documents stay. "Not for this app" leaves a photo in Immich.
- New photos are looked for every half hour while the app runs, or with "Look now". The text comes from Immich's own reading. If that finds none, the app tries once itself. If Immich is off, everything else goes on working.

## Folders left in place

Files you add by hand are copied. Folders added in Settings are not: files are noted, read and left where they are. Photos get a quick look at time and place, and text is read only if you ask. To use photos only as a source of places, without listing them as documents, look through their folder under Places instead. If a file later changes, it isn't passed off as the original.

## Typed balances

"Type current amount" sets the starting point for estimates. It never creates a transaction. When a statement with the same or a later date arrives, the statement takes over and the typed amount stays in history.

## Taking back what you typed

Most of what you typed yourself can be taken away where it is shown: a current amount, what a car or house is worth, a count of coins, a fill-up, a note. A car or house can be removed once nothing belongs to it. Every one of these can be undone in Decisions, which goes back to the beginning.

## Notes

Notes are observations. They appear beside related items and never change a figure.

## Sharing

Each person runs their own instance. "Share selected" in the Ledger saves a file with confirmed items. Account names, notes and originals are left out. The other person adds that file like any document, and it arrives unconfirmed.

Each shared item says whether you confirmed it or a bank's balances prove it, and carries a name made up for it that stays the same. So a later file can tell an update of an item from a second one. The app that receives it keeps both, and still counts the item as unconfirmed.

## Reading rules

Rules, on the tab **Reading documents**, say how to read PDF and text statements:

- a line isn't a transaction (a credit limit, a total)
- money comes in, or goes out (a mobile deposit, a withdrawal)
- read a line as usual, as an exception to later rules
- the document belongs to an institution or account, going by text on it

Conditions look at the line, the heading above it, the amount, the institution and the kind of account, or for documents at the whole text, one account's part and the file name. The editor shows what a rule fits in documents already here, and whether statements would start or stop adding up.

The first rule that fits wins, yours before the starter rules. A printed sign or a running balance is believed over a rule. If a statement adds up only with the direction its layout suggested, the balances win. Lines that were left out are listed at the bottom of the document's page and can be put back. An institution or account you chose yourself is never changed by a rule. After a change, the documents concerned are read again.

Still built in, not rules: finding the opening and closing balance, the period, columns and section headings.

## Crypto

Coinbase's transaction history (CSV) is read in full precision. There are two lenses, chosen per coin:

- **Counted as cash**, such as USDC: an ordinary savings account at $1.00 a coin. Rewards are interest, and buying it from a bank is a transfer.
- **Everything else**, such as BTC and ETH: only on the Crypto page. Neither its value nor its rewards enter the totals for money. A bank payment that bought it gets the category "Crypto bought and sold", which is a transfer.

What each of Coinbase's words means (Buy, Convert, Staking Income and so on) is a list you can change. A word the app doesn't know counts for nothing until you say what it means.

The file has no running balance, so its rows stay unconfirmed until two counts of what you hold agree with everything between them, to the last digit, or you mark the file accurate. Count 0 before your first purchase to anchor the start.

Prices come from your files, from a lookup about once a day when you open the app, or from you. A price you type is shown beside the others and never replaced. The lookup fetches Coinbase's public list for all coins, so it doesn't reveal which ones you hold. Switch it off in Settings.

Cost and gain go first in, first out, with fees, and say when part of the history is missing. They are a guide, not a tax report.

Coinbase uses "Receive" and "Send" for several things, so the Crypto page asks what each larger one was. Coins sent to your own wallet are still yours and keep their cost. One answer counts for one move, whatever the word means otherwise. The page also says when your files stop and what your bank paid Coinbase after that.

## Investments

What happens inside a brokerage or retirement account is never spending or income. Only the account's value counts, in Accounts and Where it stands. A retirement account is marked as money you can't reach now.

IRA contributions are checked against the yearly limit, tax year by tax year. A payment counts for the year the broker names. Three things are compared: the payments on the statements, the total the broker prints, and what left the bank. What is over the limit carries into the next year until there is room for it.

Each year shows what was put in, dividends, fees and what the market did. The market is what is left when the rest is taken off, so it only appears when statements cover every day between. The monthly statement of federal student loans (Aidvantage) is read with a column for each loan: its payments, their interest and the principal still owed. Synchrony's statement of a certificate of deposit gives each certificate an account of its own, by the number it prints, such as "CD 1234". Mint kept all certificates in one account: a row there that a statement also has moves to its certificate and counts once. The monthly statement of stocks held at Coinbase is read as an investment account; the monthly PDF of its coins only shows what was held, since the CSV has the rows. LPL's printed statements are read too, for each account in them, and checked against the value, the holdings and every total they print. At the end of a quarter they list the whole quarter; a row that is also in a monthly statement counts once. A Quicken file (.qfx or .ofx) from a broker such as LPL gives the holdings of the day, their value and what happened in the period, for each account in it. Cash moving in and out of the broker's own cash account is left out, since it stays in the account. Rows that are also in a history export or in Mint count once: the statement goes first, then Schwab's export, then Mint. A row whose words the app doesn't know is listed with its name, and not counted.

## Old records from Mint

Mint's rows are copies of what a bank said, so they prove nothing (F4). A row that a statement also has adds only its category, even if Mint dated it some days off. A row no statement covers becomes an unconfirmed item. A row the bank's own balances have no room for is left out, and comes back if that statement is removed. Mint wrote loan payments with either sign, so the words decide which way they count. An account in it is only matched to one here by the rows they share; the rest wait for you.

The names Mint came with have a place here already. Names you made up there wait on the file's page until you choose one.

## Expecting

**Coming up** holds what should happen: bills, pay, subscriptions and one-off plans. Charges that have repeated three times on a steady schedule are suggested, and nothing is expected until you say so. When the real one arrives, the two are put side by side by name, direction, account, date and amount.

- **Not seen** means your files cover those days and it isn't there. **Can't tell yet** means no file covers them.
- What is expected for the next 45 days is written down, so changing a bill later doesn't change how close earlier predictions were.
- **Day by day** shows each account going only by what is expected, with its lowest day. The dashed line adds your usual other spending and income.

## Planning

**Plan** compares what you mean to spend with your records, down to receipt lines. A plan holds from its month on, and earlier months keep theirs. A category inside a planned group counts as part of that group. "Still expected" comes from Coming up. Money set aside for a goal is a label: nothing moves.

## Where it stands

Month-end balances are worked out from each account's nearest known balance and the items in between, forwards or backwards, never past the first item. "Could go elsewhere" is cash you can reach within days, minus cards, a buffer of necessary spending and what you set aside. Crypto other than stablecoins is shown apart.

## Three ways to count time

In the ledger by month or category:

- **As it happened**: on the day of each purchase
- **When cash moved**: card purchases don't count, paying the card does
- **Spread out**: an amount is shared over the months it is for, for the bills described below

None of these change an item.

## Bills that don't come every month

A yearly insurance or registration belongs to all the months it pays for. So every average counts an equal part of it each month, while the calendar and your cash balance keep the day it falls. Coming up lists these bills, what they come to per month, which of the next 12 months each falls in, and what you would have set aside by now.

A bill is one of these when you expect it every 3, 6 or 12 months, when you said on a payment how many months it pays for ("This pays for", from 2 months on), or when it came at least three times in a row on such a schedule at a similar amount. Yearly ones may wander by some weeks. Seen only twice, it is suggested and nothing more. "Doesn't repeat" makes it an ordinary payment again.

For something that is just starting, open its first payment and choose "This comes again", or use "Add one" in Coming up before anything was paid. It can come every 2, 3 or 6 months or every 1, 2 or 3 years. Shorten the name to what stays the same, such as Geico, and leave the account open: then it is recognized on any card. When part of a bill comes back, give the refund the bill's category and the same number of months, and the bill counts as lower. If you expect the bill yourself, the amount you wrote stays.

- **Forecast** shows each month as the bills fall, or evened out. A bad or good month is your worst or best whole month so far without these bills, and the shaded range takes your worst or best months in a row. It no longer adds up every category's worst month.
- **Where it stands** and what **Plan** calls usual count the monthly part, whichever month the bill was paid in. A plan for such a category is best carried over from month to month.
- **As it happened** in the ledger, and every balance, keep the real day and the whole amount.

## Prices, sales tax and inflation

**Prices and tax** looks below categories, so there can be few of them. It compares the same line on receipts from the same shop (by the piece when the receipt says how many), bills that keep coming at a price that sometimes changes, and fuel per gallon. A year is compared with the country's prices once at least 3 things can be.

**Sales tax** comes from the receipt when one shows it. Otherwise it is worked out for categories sold in shops: the payment names a city, and the city's rate on that day is taken out of the whole amount. That is an estimate, a little high when there was a tip or something untaxed. Groceries, fuel, repairs and services are left out. The rates start with San Diego County from April 2019 (CDTFA); others can be added.

**Inflation in the forecast.** Everyday spending without a fixed amount moves by one rate over the next 12 months and then stays there. The rate is halfway between the last 12 months of consumer prices (CPI-U) and the long-run rate forecasters expect (2.5%), and stays between −2% and 6%. Unusual inflation is taken to fade, as central banks and forecasters do, so it is never carried on for years. Falling prices lower the rate. You can choose your own rate or none. Fixed bills keep their amounts. New index figures are typed in; the app fetches nothing.

## What a car costs

Under **Car and house**, say which categories and loans belong to a car. Costs then come together by year and per mile, without marking each payment.
- **Loan:** each payment is split into principal, interest and other charges from the loan's own statements, and checked against their balances. Payments to a loan without statements are shown as “split not known”. When a loan's first statement here is not its beginning, write words your bank used for the older payments: they are worked out backwards from the first balance at the same interest rate, as an estimate, until the older statements are added. When the loan's own payments are here from Mint, back to the day the money was lent, it is followed forwards from there, and the page says how close that comes to the first statement.
- **Photos:** a photo of the odometer or a gas receipt waits there with the numbers that could be read, for you to check. A fill-up finds its payment by amount and date, up to 6 days later.
- **Miles per gallon** counts from one full tank to the next, with part tanks in between. **Per mile** needs two odometer readings; a bill for several months counts only for the days in between them.

## Projects

A project brings payments together for one purpose, such as brewing, over all categories. Each payment, or one line of its receipt, is equipment, ingredients, packaging or other. Names with your words in them are proposed; nothing joins by itself. A **batch** takes a part of what was bought, which gives the cost of one bottle, with and without a share of all the equipment.

**Would it pay?**, on the same page, tries out a business before money goes into it. Give what it takes to begin, what a sale brings and costs, how many sales a month, the hours, and how many of those hours come out of your job. It answers:

- What is left for you each month after its costs, tax and the pay you give up, and what an hour of it earns beside an hour of your job.
- The return a year on the money, when it is all paid back, and the same with your free hours paid at the value you give them.
- The least sales, income and price for it to cover its costs, make up for lost pay, bring the return you ask for, and pay for your time too.
- What it takes at its lowest point, beside what lies idle in your piles and what is free each month, and the most worth paying to begin.
- The same with half to double the sales.

Tax is self-employment tax plus income tax at the rate you give. A loss brings no tax back and starting costs aren't deducted, so the real tax may be lower. Keeping an idea puts the money it takes under What's ahead in Piles. What it might earn is in no projection. The return it should beat starts at the one your retirement plan assumes, but a business is riskier.

## Retirement

How much to save follows from your income, your age and what the investment accounts are worth now. It rises after a fall in the accounts or a raise in pay, and drops after a gain. The goal is a share of your last income, divided by the part of the savings used in the first year. Two guides fill in the assumptions, and each can be changed:
- **The Money Guy Show:** 80% of income, 4% used a year, prices and pay up 3% a year, and a return that goes by age: 10% at 20 and 0.1 less for each year. These give the savings rates the show publishes to within one point.
- **Fidelity:** savings replace 45% of income and Social Security the rest, ten times income at 67. It doesn't publish its return; 6.2% fits its published savings rates.

Write your income before tax; left blank, what came in over the last 12 months is used. What is saved from your pay before it reaches the bank, with the employer's part, has its own field. Leave it empty and the plan account's statements supply it. If you typed a figure they speak against, such as a year's amount in the field for a month, the page says so and offers theirs. “What you save now” lists each part that the percentage is made of. Untick a part that isn't meant for retirement, such as shares bought for something else; the average, the lines and the saving steps then leave it out.

**The amount you want.** Write it at the top of the page in today's money, in the money of the year you stop, or as a month's spending. The page turns each into the others, and a table shows what an amount in that year is worth today. It is kept in today's money. Without one, the goal comes from your income.

**Saving hard first, then only a minimum.** You set a retirement number and an age, or leave the number to your income. You tick what always goes in: a full IRA, the employer's match, your part of the pay that earns it, the rest of the workplace plan's limit, an HSA, or an amount of your own. Until that minimum is enough to reach the goal by itself, a share of income goes in, 25% to begin with. The page shows the age at which that changes.

- **Keep this plan** holds on to that age. From then on each new balance gives a new amount: more after a fall, less after a gain, never below the minimum. The nearer the age, the harder it swings. You can move the age, or let the rate decide it again.
- Once the accounts hold enough for the minimum to do the rest, only the minimum is asked for. If they fall below that, the amount goes up again.
- If the age has passed and there isn't enough, the usual share goes on until there is.

The chart draws your plan, what comes of saving as you do now, the minimum alone, and the path that just reaches the goal. Each line can be switched off, and a better or worse market and the years after work switched on. "As you save now" is the average a month over 3 to 36 months, 12 to begin with. A second chart shows that average over the last three years.

**What you had, up to today** draws the accounts' past worth in front of the projections, in today's money by consumer prices. It can be switched off, and "Look ahead" shortens the years to come, so the past isn't squeezed. It rests on balances alone: statements and amounts typed with their date, one for each month's end, with a straight line where months are missing. While an account's worth isn't known the line is dotted and leaves it out, and the page says which. The step where such an account comes in isn't drawn, as it wasn't a gain. An old amount typed under Accounts fills the gap; one a year is enough. A table gives the figures year by year.

**When you could ease off, or stop** shows two points. From the first, your minimum alone reaches the goal. From the second, growth alone does, and nothing more has to go in. A table gives the age of both at three paces: your usual share, as you save now, and all you can spare. A chart splits the chosen pace in three from either point, or from an age you pick: going on, only the minimum, nothing more.

**What living costs, and what is left** takes the last 3, 6 or 12 full months. Bills that come less often count a part each month. If everything left over went to retirement, with part of your spending kept back, it shows the monthly amount and both points. Income rises with your raises; spending and what is kept back rise with prices. What you plan under Piles is paid first, unless you untick that. What fits in neither the IRA nor the workplace plan is named.

**What to change** answers three things for each target: just enough for the goal, your usual share, your plan, and as much as the limits allow.

- How much more a month that takes, and what share of pay it makes for the workplace plan. More goes there first, up to its limit, then into what is left of the IRA's.
- How much of what you invest elsewhere would have to go to retirement instead. That is what you unticked under "What you save now".
- When the minimum is enough, so when you can stop putting in more, and how much a month is free from then on.

The IRA, the workplace plan and the HSA each have a limit of their own, and the employer's match counts toward none. A SIMPLE IRA is a workplace plan, so it leaves the limit for Roth and traditional IRAs alone. The limits are the IRS's for this year, with what is added from 50 on, and are taken to rise with prices. The app doesn't check whether your income still allows a Roth IRA; it shows where that ends.

Every slider has a box beside it to type the number in, and a typed number may go past the slider's end. The sliders try things out, and nothing changes until you press **Keep this plan**. The two marked "Try", accounts up or down and what you put in now, are never kept. “What the market changed” compares each new balance with the one expected. This is arithmetic, not advice, and leaves out taxes and fees.

## Piles

Every account belongs to one pile: everyday money, emergency fund, things to buy, other investments, or retirement. The kind of account decides, until you choose. Money set aside for a goal counts under things to buy, wherever it is kept, and what is owed on cards comes off everyday money.

- **Meant to hold** is a month of spending for everyday money, and the months of necessary spending you chose for emergencies. Things to buy should hold what you plan within five years. Retirement shows the two points above instead.
- **Earned** is the interest of the last 12 months beside the average balance.
- **What could move** takes what lies above that, first to piles that are short, then to what an IRA still takes this year, then to investments. It shows what that might earn at the return your retirement plan assumes. In December next year's IRA limit is named too.
- **What's ahead** lists what may cost money one day: a car, land, a home, rent, groceries, a wedding, a child, college, education, a year of bad health. Say planned, maybe or not for me. Each starts from a typical price with its source, and your own figure replaces it. A home is worked out from its price and loan, and a car's date from its miles.
- A monthly cost takes the place of what the same thing costs you now. Without a date it is listed, but counts in no projection.
- **What life would cost** shows what is left over each month as the planned things begin, with and without the maybes.

No money moves and no item changes. Typical prices are national averages looked up on 2026-12-28; they don't update by themselves. This is arithmetic, not advice.

## Paying a loan off sooner

Accounts, a car's loan and Piles lead to a page for one loan. It starts from what is owed, what you usually pay a month and the rate the charged interest comes to. Sliders for an extra amount each month and a sum at once show when it would be paid off and how much interest that saves. Interest is counted once a month at a rate that stays. Nothing there is saved.

## A year for taxes

Prices and tax leads to one page per year: pay and what was taken off it, interest and dividends, crypto and investments sold, what went into retirement, and spending a return can ask about. Every figure says what it rests on. Solid ones are proven, fainter ones not yet, and those with a ~ are worked out. The page doesn't judge what counts for you, and it isn't a tax return. The latest full year opens until the middle of October, then the current one.

## Reminders

"Worth knowing" at the top of Review names a bill or pay that didn't come, backups that failed or stopped, and yearly figures in the app that have grown old: IRS limits, Social Security, typical prices, sales tax rates and consumer prices. Statements that are missing have their own list in Review, New. Put one off for two weeks or for good; it returns only when something new happened. A payment counts as not come only when your bank's file reaches past its day, and for 60 days.

## Copies and going back

While the app runs it makes a copy about once a day: all records, and every file you added. Each is read back before it counts. The last 7 days are kept, then one a week for 5 weeks and one a month for a year. Copies made another way are never cleared by themselves; Settings lists them with their size, and removes the ones you tick.

"Go back to it" makes everything what it was at that moment, after making a copy of now, so you can go forward again. Added files that went missing come back too. Where copies go isn't part of what is restored.

Copies on the same disk undo a mistake but don't survive a broken disk. Settings says so, and lets you choose another folder.

## Addresses and Back

Every page, document, item, loan and step into the Ledger has an address. Back and Forward work, and any of them can be bookmarked or opened in a second tab. Drafts that aren't saved have none.

## Social Security

An estimate of what Social Security might pay a month, by the formula in the law and in today's money. Each year's earnings are raised to today's pay level, the 35 best are averaged, and starting before or after the full age changes the amount. A table shows every age from 62 to 70.

- **What you earned** decides most of it. Paste the earnings record from your statement at ssa.gov, or write single years. A year whose paycheck stubs run from January to December is filled in from them. The rest are guesses: as far above or below the country's average pay as your nearest known year.
- Work is taken to go on at today's pay until the age in your retirement plan. Average wages are taken to rise only as fast as prices, which is on the careful side.
- **In your retirement plan** counts the estimate there as income from elsewhere. If the plan asks savings for less than 60% of your last income, as Fidelity's does, it leaves Social Security out already, and the page says so instead of counting it twice.
- You can count on less than all of it. The page names the trustees' own forecast of what could be paid once the fund's reserves run out.

Left out: tax, Medicare premiums, a spouse's benefit, and earnings while drawing it early. The estimate on your statement at ssa.gov goes before this one.

## Saving steps

The steps of three guides, filled in from your records: The Money Guy Show's Financial Order of Operations, Dave Ramsey's baby steps, and Fidelity's 60/30/10 with emergency savings. Each step is done, under way, still to do, or can't be told yet. The figures behind it stand beside it.

- Cash for emergencies is what you can reach within days, minus the cards. It is compared with a month of **necessary** spending, so the categories marked necessary decide it. The table shows how much each source says to have.
- A few things aren't in any file: your insurance deductible, up to what percent the employer matches, whether you can use an HSA, a loan's rate. The step asks for them. Each answer can be changed or undone.
- Accounts without a known balance are named and not counted.

## Receipts and purchases

**Review, Receipts** shows how complete they are. Not every payment needs one: a purchase in a shop does, a bill or a subscription doesn't. That goes by category. You can say otherwise for a category, for a shop, or for one purchase; the narrower answer wins. There can also be a least amount.

- **No receipt yet:** recent purchases one by one, older ones by shop.
- **Receipts without a payment** say what is missing: usually the statement of the card printed on the receipt. They join when it arrives.
- **To look over:** receipts that only state a total, or whose lines don't add up.

A receipt finds its payment by amount, shop and date. The end of the card number decides between two that fit, and the order number tells two equal purchases apart. An online order may be charged up to 14 days later.

**Purchases** lists everything bought: each line of a receipt, and the whole payment where there is no receipt. The tax is shared over the lines by price, since receipts rarely say which were taxed.

Receipts of The Home Depot and Costco are read by their own layout. On one from Costco a discount stands under what it is for, a pump's receipt gives its gallons, and what a rebate or shop card paid is taken off: the amount is what the card was charged, so it finds its payment at the bank.

## Documents over time

Accounts shows a box for each month a statement covers, a row per year, like a calendar of contributions. Statements that come every quarter or year get a box per quarter or year. A box is green when its statement adds up, amber when something needs checking, red when it doesn't add up. A dashed box means a statement is missing: the ones before and after it, or how often they come, say there should be one. A dashed grey box is a card's period that probably never had a statement, because nothing was owed or bought. Exports fill a box from the bottom by the share of days they cover, and are listed with their first and last day. The month an account closed has a thick edge, with the day beside it, and no boxes follow.

Accounts that belong together share one set of boxes, so that a move or a merger reads as one history. Each box shows the state that most needs attention among the accounts open that month; point at it to see each one. "Each account apart" shows them singly.

Below each account, "Rates, totals for the year and fees its statements state" lists figures such as the APY, interest or dividends this year and overdraft fees, with how each changed from one statement to the next. They are exactly as printed and are never used to work anything out.

## How a document was read

Nothing has to be done for a document to be read. The app decides what it is (statement, receipt, paycheck stub, bill, tax form or something else), reads it that way and looks for proof. The top of a document's page says what it took it for, why, and what proves it or doesn't:

| Kind | What proves it |
|---|---|
| Statement | the rows lead from the opening to the closing balance, and the running balance follows from row to row |
| Receipt | the lines add up to the total |
| Paycheck stub | gross minus what was taken off is the net pay, and a deposit of that amount is among your items |
| Bill, tax form | nothing can, so it says so |

Paycheck stubs, bills and tax forms add no transactions. The money is on the bank's statement, so counting them would count it twice. Their figures are listed on their page.

**If it took it for the wrong thing**, choose what it is. It shows what it would read that way before you agree. If you don't know, "That's wrong, guess again" rules the guess out and takes the next best one. "Let the app decide" forgets both.

"What was pulled from where" shows each page with a box around every table, and beside it each part cut out of the page, with what it was taken for and why, what each column holds and why, and the values pulled from it. It opens by itself when a document couldn't be proven. Tick "Lines counted" to see every line that became a transaction or was left out, and click one to open its item, or the rule that left it out.

What a column holds comes from its heading first, then its contents, then how its figures behave. A column whose figures are each the one above plus or minus the row's amount is a running balance, whatever it is called. The way the balance moves tells money in from money out. Quantity times price gives the amount. Rows where this fails are marked in red.

The kind of table comes from its title first, then its column names. Rows in summaries, fee lists, year-to-date tables, rates and daily balances aren't transactions: the starter reading rule "Rows in summaries, fee lists and year-to-date tables" leaves them out, unless the statement only adds up with them. Reading rules can use the table's title and kind too.

**A balance printed twice.** In a scanned statement one copy of a balance may be misread, such as 62.73 for 362.73. When the rows miss it, the app looks where else the statement prints that balance. It takes the other copy only if that differs by one digit and the rows lead to it exactly, and says so under "Why, and what else it could be".

**Loans.** When a table splits a payment into principal and interest, the whole payment comes into the loan's account and the interest (and any fee) goes out of it as an entry of its own. So the payment matches the money that left your other account, and what is owed goes down by the principal.

**Statements from the same bank** tend to look alike. When one doesn't prove itself, the app looks for the headings of that bank's other statements that do, those you corrected first, and tries their columns. The table may stand elsewhere on the page and have more or fewer rows. The result is used only if it makes the statement add up, or finds rows where there were none and nothing speaks against them. The table then says which statement it was laid out like. After you correct a statement, its page offers to read the bank's others that don't add up yet the same way.

**To correct a part**, choose what it or one of its columns is, or press "Adjust boxes" to drag the edges of the table and its columns (arrow keys work too). "Draw a box" marks a table the app missed, and "Draw a column" adds a column inside it. After every change the app works out the rest again around what you said, and shows what it does to the whole document. Nothing changes until you press "Keep this", and Decisions can undo it.

What you say about a table also holds for tables with the same headings on the document's other pages. Other statements from the same bank can follow it too, as described above, when that makes them add up. Boxes are kept apart from the reading and used again each time the file is read, as are corrections of single rows, which go last.

To say what many documents are at once, tick them under Documents. Print that looks like a statement (a period, balances, an account number) is no longer read as a receipt.

## Remembered names

When you choose a category for one item, others with the same name and direction get it as a suggestion. Rules > Remembered names lists every such name: change its category, stop it, or turn it into a rule. Names that only say how money moved, such as "Mobile deposit" or "Zelle payment", aren't used unless you set a category there.

## Finding and changing many items

**Review, Needs a look** has a search box and more filters: category, account, document, dates, money in or out, amount, and only categories you didn't choose. Tick what you want, then set a category, an account, confirm them, or make a rule. Tick "and for new ones" before choosing a category to open a rule drafted from the ticked items, so later ones get it too.
