# What comes next

The larger steps are in [[Plan]]. These are smaller and fit anywhere. Last gone through on 29 December 2026.

## Expected by now, and missing

Found by going through the whole app. The first ones matter most.

- [x] **Start by itself.** The app runs only while somebody has started it. After a restart of the computer it stays off until then, and the phone's positions wait. *Done 29 December, for Linux with systemd*
- [x] **Backups on a schedule, and a way back.** A copy is made only before an update changes the tables. It holds the database but not the added files, old copies are never cleared, and restoring is done by hand. *Done 29 December*
- [x] **The browser's Back button.** It leaves the app instead of going to the page before. One document or item has no address of its own, so it can't be bookmarked or reopened. *Done 29 December*
- [ ] **Fewer entries in the menu.** 24 pages in one list, which is long on a phone. Proposed: five areas with tabs (Today, Money, Future, Life, Records). (You, 29 December: later, once the pages themselves have settled.)
- [ ] **Search** looks at names of items, documents and notes, not at amounts, categories, accounts or receipt lines. Documents has no search box of its own. (You, 29 December: later.)
- [ ] **Save as a spreadsheet.** Only hours can be saved as CSV. The ledger, purchases and a year for taxes can't. (You, 29 December: perhaps later.)
- [ ] **Sharing proven items.** Sharing takes only items you confirmed yourself. Those the bank's balances prove are refused, though the app counts them as true. The file and the server take them since 29 December, with how each is known and a lasting name. Choosing them on a page is still open (You: keep it in mind, no need for it in full yet).
- [x] **Changing or removing a note.** A note can only be undone in Decisions, and that list shows the last 300. The same goes for the worth of a car or house you typed. *Done 29 December, with the other things you can type*
- [x] **A year for taxes:** interest, dividends, sales, contributions and deductible spending together, saying what isn't proven *Done 29 December. The boxes of tax forms still aren't read*
- [x] **Paying a loan off sooner:** what an extra amount a month saves in interest and time *Done 29 December*
- [x] **Reminders** for late bills, missing statements and pay that didn't come. The app shows them, but only when you look. *Done 29 December, at the top of Review. Nothing is sent to a phone*
- [x] **Yearly figures that age:** IRS limits (known to 2027), typical prices, sales tax rates and consumer prices are typed in. Nothing says when one is due. *Done 29 December, among the reminders*
- [x] **On the phone's home screen** as an app of its own *Done 29 December*

## Connections between kinds of data

What becomes possible because several kinds are here at once. None needs a new outside service.

- [x] **Where purchases were made**, from bank, receipts, trackers and photos. *Done 29 December*
- [x] **Photos checked against trackers**, read where they are. *Done 29 December*
- [ ] **Visits without a bill, and bills without a visit.** Appointments are in both the trackers and the payments, so a missed charge or one for a day you weren't there can be shown.
- [ ] **A journey as one thing.** Days away from home, with their purchases, photos and distance: what it cost in all, and per day.
- [ ] **What a pastime costs per hour.** Hours come from Time, money from its purchases and projects.
- [ ] **Miles between fill-ups**, from trips by car when no odometer was noted, and what the way to work costs.
- [ ] **Drives for a business**, as a dated list for taxes.
- [x] **Receipts, gas pumps and odometers from Immich albums**, checked against payments and each car's miles. *Built 1 January*
- [ ] **Photos of receipts already in the library.** A photo taken minutes after a purchase, at that shop, is worth offering to read. Everything else stays unread.
- [ ] **A better first guess at a category** from what a tracker called the stop.
- [ ] **Photos beside what they belong to:** a car repair, work on the house, a batch being brewed.
- [ ] **Home on a map without a map service.** Places are shown by name and position only.

## Smaller

- [x] Read real CSV and PDF files and fix what they miss. *Done along the way since 21 December*
- [ ] Try the OBD2 reader on a real log
- [x] Try the Schwab reader on your own statements. *Done 22 to 26 December*
- [ ] Rename a shop everywhere in one step
- [x] Pay stubs: read gross pay, deductions and net pay from their tables. *Done 21 December. They add no transaction; splitting the deposit into gross and deductions is open*
- [ ] Read the boxes on tax forms
- [ ] When OCR misreads a figure, use the column it stands in to tell a balance from an amount
- [x] Let a table's kind be changed by hand from the page. *Done 21 December, per document*
- [x] Use a corrected table for other statements from the same bank
- [x] Loan parts of a statement: payments split into principal and interest, so they add up too
- [ ] Adjustment view: a month of car pooling as income that offsets a cost you didn't have (your note, 22 February)
- [ ] Remember and show month-end notes next to the snapshot
- [ ] Meals and recipes, linked to grocery lines
- [ ] Optional local AI model for hard layouts
