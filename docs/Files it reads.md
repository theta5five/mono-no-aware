# Files it reads

| File | What is taken | Watch for |
|---|---|---|
| CSV from a bank or card | date, name, amount, running balance | Choose the account when adding. Card exports with positive purchases are flipped only if the account type is credit card |
| OFX, QFX, QBO | the same, plus bank transaction IDs and the account | The most reliable format. Prefer it when your bank offers it |
| Quicken file from a broker (QFX, OFX) | holdings of the day, their value and what happened, for each account in it | Cash moving in and out of the broker's own cash account is left out |
| Coinbase transaction history (CSV) | every coin in and out, with price and fee | Stablecoins become a savings account, other coins go on the Crypto page |
| Coinbase monthly statement of coins (PDF) | what was held | Adds no rows: the transaction history has them |
| Coinbase statement of stocks (PDF) | holdings and value, on the Investments page | |
| Schwab statement (PDF) | account value, holdings, what happened, all on the Investments page | Checked four ways against its own totals. Statements from before Schwab's current layout may give only the values |
| Schwab history and positions (CSV) | what happened since the last statement; today's holdings and value | Export positions for one account at a time. What a statement lists isn't counted twice |
| LPL statement (PDF) | value, holdings and what happened, for each account in it | Read in today's layout and the two used until the end of 2023. Quarter-end statements repeat the quarter; each row counts once |
| Mint export (CSV) | what no statement covers, and Mint's categories for the rest | Add the statements too: they go first and prove Mint's rows |
| Credit card statement (PDF) from Citi, Capital One or Wells Fargo | balances before and after, purchases, payments, fees and interest | Has a reader of its own, checked against the printed balances. Other cards go through the general reader below |
| Federal student loan statement (Aidvantage, PDF) | payments, interest and principal for each loan | Unpaid interest isn't counted in what is owed |
| PDF statement, any other bank | period, opening and closing balance, rows, tables and their columns, rates and totals for the year | Money in or out comes from the sign, running balance, the table's columns or section. The page says if the rows miss the closing balance. Scans keep their columns |
| Receipt: PDF, photo or text | shop, date, total, lines, gallons, odometer | If the lines don't add up to the total, it says so |
| Home Depot receipt or refund (PDF) | each thing with its number, savings, tax, card, job name | Money back is read as money in |
| Online order or checkout page (PDF) | order number, things, shipping, tax, card | A page without a date uses the day it was saved. Some state only the total |
| Paycheck stub: PDF, photo or text | gross, net, earnings, what was taken off, totals for the year, pay date | Adds no transaction. It says whether gross minus deductions is the net, and whether the deposit is among your items |
| Bill or invoice | amount due and due date | Adds no transaction. Its payment is on your statement or receipt |
| Tax form | which form and year | Its boxes aren't read, only kept and searchable |
| Photo | time and place from the camera, then text | HEIC works. Photos of receipts, gas pumps and odometers can also come from albums in Immich |
| GPX | trips and points | |
| Life Cycle (CSV), Moves (export zip), Arc (daily GPX) | visits and activities of past years | Added under Time > Past, not with Add files. Read where they are, never changed |
| OwnTracks on a phone | positions, sent as they happen | Set up under Time > Phone. A Recorder file can be added there too |
| OBD2 CSV (Torque, Car Scanner style) | trip distance, top speed, coolant, fault codes, odometer | Built to the usual column names, only tested on invented logs |
| Shared file from another instance | items | Always arrives unconfirmed |
| Anything else | kept and searchable if it has text | Word and Excel files are kept but not read |

## When a statement reads badly

Open it from Documents. The top says what it was taken for and what couldn't be proven. "What was pulled from where" shows the tables and columns on the picture of each page. Correct a wrong one there, or draw a box around one that was missed. See [[How it works]]. If its rows miss the closing balance, the page lists what could explain the gap: a row that went the other way, a line that wasn't read, or an item in your account that isn't on the statement. Each can be fixed with a button, and any row can be corrected. Corrections are kept apart from the reading and applied again whenever the file is read again.

If that isn't enough: Run `python -m mono layout 2`, with the number from the document's link. It prints the layout with every digit and name masked, which is safe to share when asking for help.

All reading happens on your machine. Nothing is sent anywhere.

## Which days a statement covers

The dates written on the balances come first ("Beginning balance on 10/27", "Ending balance on 11/25"), then a printed range, then other dates near the word statement. A missing year is taken from the full dates around it. A row dated before the first day still counts if the balances need it, and is left out if the statement adds up without it.
