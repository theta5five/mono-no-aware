# Files it reads

| File | What is taken | Watch for |
|---|---|---|
| CSV from a bank or card | date, name, amount, running balance | Choose the account when adding. Card exports with positive purchases are flipped only if the account type is credit card |
| OFX, QFX, QBO | the same, plus bank transaction IDs and the account | The most reliable format. Prefer it when your bank offers it |
| Coinbase transaction history (CSV) | every coin in and out, with price and fee | Stablecoins become a savings account, other coins go on the Crypto page |
| PDF statement | period, opening and closing balance, rows, tables and their columns, rates and totals for the year | Money in or out comes from the sign, running balance, the table's columns or section. The page says if the rows miss the closing balance. Scans keep their columns |
| Receipt: PDF, photo or text | shop, date, total, lines, gallons, odometer | If the lines don't add up to the total, it says so |
| Photo | time and place from the camera, then text | HEIC works |
| GPX | trips and points | |
| OBD2 CSV (Torque, Car Scanner style) | trip distance, top speed, coolant, fault codes, odometer | Built to the usual column names, only tested on invented logs |
| Shared file from another instance | items | Always arrives unconfirmed |
| Anything else | kept and searchable if it has text | Word and Excel files are kept but not read |

## When a statement reads badly

Open it from Documents and open "How it was read". It shows the tables found and the lines read on the picture of each page, so you can see whether a table was taken for the wrong kind or a column for the wrong thing. If its rows miss the closing balance, the page lists what could explain the gap: a row that went the other way, a line that wasn't read, or an item in your account that isn't on the statement. Each can be fixed with a button, and any row can be corrected. Corrections are kept apart from the reading and applied again whenever the file is read again.

If that isn't enough: Run `python -m mono layout 2`, with the number from the document's link. It prints the layout with every digit and name masked, which is safe to share when asking for help.

All reading happens on your machine. Nothing is sent anywhere.

## Which days a statement covers

The dates written on the balances come first ("Beginning balance on 10/27", "Ending balance on 11/25"), then a printed range, then other dates near the word statement. A missing year is taken from the full dates around it. A row dated before the first day still counts if the balances need it, and is left out if the statement adds up without it.
