# Feature reference

What Finlynq and other finance services offer, and how each thing fits the [[Foundation]]. Checked 19 December 2026 against the pages under Sources, which are mostly the makers' own descriptions. None of the services was tried. "Most" is general knowledge, not checked one by one. Services change, so check again before relying on a detail. The column **Here** was brought up to date on 29 December 2026.

**Status:** ✅ in the app · 🟡 partly · ⬜ not built · 🚫 doesn't fit

**How to read "Fits as":** the kind of statement it needs (observed, reported, derived, expected, intended, supposed) and the principles that matter most.

## In short

- Most features are **derived views** over items and balances. They need nothing new from the foundation.
- Budgets and goals needed a kind of statement the August design lacked: **intended** (R1). Bills use **expected**, which was in the design but not built (R2). Both are in now.
- What-if tools need a third, **supposed**. Retirement and “Would it pay?” do it while the page is open. Scenarios that can be named and kept are the next change to the foundation.
- What no service looked at here advertises is the part this app is built around: showing why a figure is believed, and what is missing.

## Recording and importing

| Feature | Seen in | Fits as | Here |
|---|---|---|---|
| CSV, OFX/QFX, PDF | Finlynq; PocketSmith (not PDF) | Observed. F2, F3 | ✅ |
| Excel | Finlynq | Observed | ⬜ One more reader |
| Receipts and photos, with lines | Finlynq has no receipt reading in the documents read | Observed. F4, F14, F16 | ✅ |
| Which purchases lack a receipt, and everything bought | Your request, 27 December | Derived from receipt lines and categories. F4 | ✅ |
| Review before anything counts | Finlynq: queue for every import | F1. Here items count as unconfirmed at once, so totals are useful before you review | ✅ Different on purpose |
| Skipping repeats on import | Finlynq: fingerprint of payee and bank ID | F4, F5. Here unclear ones become a question | ✅ |
| Bank connection | Finlynq through SimpleFIN; Rocket Money | Observed, through an outside service. F15 | ⬜ Optional. See [[Plan]] |
| Statements by email | Finlynq hosted | Same readers, another way in | ⬜ Later: watching a mail folder |
| Moving from another app | Finlynq; PocketSmith, from YNAB | Observed, with that app as the source | ✅ From Mint, with its rows placed beside the bank's. Others through CSV |
| Combined statements, one part per account | Not found in the documents read | F9 | ✅ |
| Editable rules for reading statements | Finlynq has import templates | F12 | ✅ |

## Organizing

| Feature | Seen in | Fits as | Here |
|---|---|---|---|
| Categories in groups | Most | Derived from rules, or your choice | ✅ |
| Rules | Finlynq, Firefly III, Actual | F12, F13 | ✅ With if/and/or/not, expected amounts and a preview |
| Splitting a transaction | Finlynq | F14, R7 | ✅ New: **Divide it** on any item |
| Tags | Finlynq, Firefly III | Reported, a free label on an item | 🟡 Projects gather payments across categories. No free tags, so nothing for trips |
| Finding anything | Most | Derived | 🟡 By name. Not by amount, category or receipt line |
| Saving as a spreadsheet | Most | A view, taken out | 🟡 Hours only |
| Transfers between own accounts | Finlynq | F5 | ✅ By rules you can see and change. Asks, unless you let a rule settle it |
| Reconciling with a statement | Finlynq | F9 | ✅ Automatic, with the size of any gap |
| Bulk edits | Finlynq | F13 | ✅ |
| Undo and history | Finlynq has an audit page | F11 | ✅ Every decision |

## Planning

| Feature | Seen in | Fits as | Here |
|---|---|---|---|
| Monthly budget per category | Finlynq, YNAB, Monarch, Copilot, Rocket Money | Intended. R1 | ✅ New: **Plan** |
| Rollover | YNAB, Monarch, Copilot | Intended, plus derived | ✅ New |
| Envelope budgeting, where every dollar gets a job | YNAB, Actual | Intended. Needs exact cash, so it's only as good as the balances | 🟡 Goals set money aside. Full envelopes aren't built |
| Savings goals, "piggy banks" | Finlynq, Firefly III, Monarch | Intended. R5 | ✅ New |
| What money is for, and large costs ahead | Your request, 28 December | Intended. R5 | ✅ **Piles** |
| Bills and subscriptions | Finlynq, Firefly III, Monarch, Copilot, Rocket Money | Expected. R2, R3 | ✅ New: **Coming up**. Suggested from your records, with price changes |
| Cancelling or haggling for you | Rocket Money, for 35 to 60% of the first year's saving when haggling | Acting for you | 🚫 No acting without your check |
| Reminders | Rocket Money | Expected | ✅ At the top of Review, for what is late, missing or grown old. Nothing is sent to a phone |

## Looking ahead

| Feature | Seen in | Fits as | Here |
|---|---|---|---|
| Daily balance forecast | PocketSmith, up to 30 years; Finlynq has a forecast page | Expected, plus derived | ✅ New: per account, with its lowest day |
| Typical spending ahead | PocketSmith, Finlynq | Derived, shown with best and worst | ✅ |
| How close predictions were | Not found in the documents read | R2 | ✅ New |
| What-if scenarios | PocketSmith, ProjectionLab; Finlynq has a scenarios page | Supposed | 🟡 For retirement and for a business idea, not for bills and plans in general |
| Independence date | Finlynq, ProjectionLab, Ghostfolio | Supposed | ✅ **Retirement**: when saving could ease off or stop, and what to change |
| Monte Carlo | Finlynq, ProjectionLab | Supposed | ⬜ A better and a worse market are shown instead |
| Social Security estimate | Your request, 27 December | Derived, with guessed years marked | ✅ |
| Would a business pay? | Your request, 28 December | Supposed | ✅ On the Projects page |

## Balances and wealth

| Feature | Seen in | Fits as | Here |
|---|---|---|---|
| Net worth over time | Finlynq, Monarch, Copilot, Rocket Money | Derived. F9, F10 | ✅ New: **Where it stands**. Never fills in what isn't known |
| Worth of a house or car | Monarch; Copilot (house) | Reported. R6 | ✅ New, typed by you |
| Cash by how soon you can use it, spare money, how long cash lasts | Your snapshot idea, 23 March | Derived, with a buffer you choose | ✅ New |
| Loans with a payment schedule | Finlynq | Expected, plus continuity between payments | 🟡 What is owed, and each payment split into principal and interest, from statements. No schedule ahead |
| Paying debts off in the best order | Finlynq | Supposed | ⬜ After loans and what-if |
| Stocks and funds: holdings, gains, dividends | Finlynq, Ghostfolio | Observed quantities and prices | 🟡 Schwab, LPL, Quicken files and stocks at Coinbase. Values come from the files, with no price lookup |
| IRA contributions beside the limit | Your files | Observed, compared with a yearly limit | ✅ |
| Crypto | Finlynq, Ghostfolio, Copilot | Same | ✅ Stablecoins as savings, the rest apart |
| Several currencies in one total | Finlynq, PocketSmith, Firefly III | Derived, with an outside rate | 🟡 Kept apart, not converted |

## Understanding

| Feature | Seen in | Fits as | Here |
|---|---|---|---|
| Reports by month and category | Most | Derived | ✅ |
| As it happened, when cash moved, spread out | Your lenses, 21 February | Derived. R4 | ✅ New, in the ledger |
| What counts as necessary | Your notes, 10 June 2025 | A property of the category | ✅ |
| What a car really costs, per mile | LubeLogger (all costs of a vehicle) | Derived from items and odometer readings | ✅ |
| Fuel economy and service reminders | LubeLogger, Fuelly | Derived, and expected by distance instead of date | 🟡 Miles per gallon from full tank to full tank. No reminders |
| Prices of the same thing over time, and your own inflation | Your request, 26 December | Derived from receipt lines and bills | ✅ **Prices and tax** |
| Projects and batches, with the cost of one bottle | Your request, 26 December | Derived | ✅ |
| Where hours go, and the pay they should bring | Your request, 25 December | Observed positions, expected pay | ✅ **Time** |
| Best card for each purchase | Your notes, 5 June. Card reward apps exist | Supposed | ⬜ |
| Taxes, fees and rewards per purchase | Your notes, 5 June | Derived from receipt lines, plus your card's terms | 🟡 Tax only |
| Saving steps of well-known guides, filled in | Your request, 27 December | Derived. Answers no file holds are asked | ✅ |
| Tax page | Finlynq | Derived. F7: needs more proof than a budget | 🟡 Each item says if it is good enough for taxes |
| A health score | Finlynq mobile design | One number for many things | 🚫 F6. Shown as separate figures instead |

## Access

| Feature | Seen in | Fits as | Here |
|---|---|---|---|
| Asking an AI assistant | Finlynq: built-in chat and over 90 tools | F15. Sends your data wherever the assistant runs | ⬜ Read-only and local, if at all |
| Phone app | Finlynq, all paid services | | 🟡 Works in a phone browser through a VPN |
| Shared household | Monarch, YNAB, Copilot | Not settled 6 in [[Foundation]] | 🟡 Share items by file |
| Encryption by the app | Finlynq: names and notes, not amounts or dates | | ⬜ Use disk encryption. A forgotten Finlynq password loses the data |

## Finlynq in more detail

Looked at: its README, documentation, changelog and the names of its pages, as of 17 December 2026 (commit `02f9e94`). Its source code wasn't read, because it is under AGPL-3.0 and nothing here may be copied from it.

- **Strong at:** breadth. Investments, loans with six payment rhythms, many currencies, AI tools, bank connection, phone apps.
- **Works differently:** an import waits in a queue until you approve it, then it is simply in the books. There are no levels of certainty afterwards.
- **Worth learning from:** a loan takes its balance from the linked account when there is one, and from the schedule when there isn't. That is continuity before prediction, and the plan for loans here follows it.

## Sources

Finlynq: <https://github.com/finlynq/finlynq> · YNAB, Monarch, Copilot: <https://wallethub.com/edu/b/ynab-vs-monarch-vs-copilot-vs-wallethub/150687>, <https://www.copilot.money/compare/ynab> · Firefly III: <https://docs.firefly-iii.org/explanation/firefly-iii/about/introduction/> · Actual: <https://actualbudget.org/docs/tour> · PocketSmith: <https://www.pocketsmith.com/ynab-alternative/> · Rocket Money: <https://www.cnbc.com/select/rocket-money-review/> · Ghostfolio: <https://openapps.pro/apps/ghostfolio> · ProjectionLab: <https://projectionlab.com/fire> · LubeLogger: <https://docs.lubelogger.com/Records>, <https://apps.umbrel.com/app/lubelogger> · Fuelly: <https://apps.apple.com/app/id295905460> · SimpleFIN: <https://beta-bridge.simplefin.org/>

Your own notes are named by date and are in the vault under `81 Source Chats`.
