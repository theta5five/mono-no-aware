# Foundation

What this system rests on, as currently understood. It condenses the "Software Architecture Phases" chat (30 July to 24 August 2026) and what was decided while building. It should make sense without reading that chat.

[[Feature reference]] tests features against it. [[Plan]] says what happens next. [[Architecture]] maps it onto the tables and files.

**Where each point comes from**
- **You**: you said it, with the date.
- **Chat**: the assistant proposed it in that chat and you built on it or didn't object. Weaker than your own words.
- **Building**: found or decided while making the app.

## What it is for

Keep information from any source without having to fix it first, then work out what it says, whether it is true, and what it means together. Money comes first, with location and recipes close behind (You, 30 July).

It isn't a ledger that breaks when an import is wrong or incomplete (You, 12 October). Not knowing is a normal state here, not an error.

Outside its purpose: ads, subscriptions, sharing by itself, and acting without your check (You, 30 July). It isn't a backup system for your files (You, 3 August), though it keeps copies of its own records and what you added to it (You, 29 December).

## The path

```mermaid
flowchart TB
  A[Artifact: a file, left where it is or added on purpose] --> N[Analysis: what was looked at, and how]
  N --> E[Evidence: the line or page]
  E --> S[Assertion: what it says]
  U[You: something you report] --> S
  S --> R[Resolution: which assertions are about the same thing]
  R --> K[Knowledge: the usable picture]
  K <--> C[Continuity: how it changes over time, and what that rules out]
  K --> Q[Questions and views: ledger, forecast, plans]
  C --> Q
  I[Expectations and intentions] -. compared, never mixed .-> Q
  R -. asks for a closer look .-> N
```

The order is strict: everything comes from the level before it, in one direction, without skipping (You, 5 August). The one way back is a request for a closer look. Your path also has **Observation** between evidence and assertion. The app joins the two for now, see "Not settled" 4.

| Layer | Answers | Doesn't answer |
|---|---|---|
| Artifact | What exists, and where? | What is in it |
| Analysis | What was examined, with which settings? | Whether the result is right |
| Evidence | Where exactly does it say so? | What it means |
| Assertion | What does this source say? | Whether it is true |
| Resolution | Which ones are about the same thing? Which disagree? | How good is good enough |
| Knowledge | What do we go by now? | What will happen |
| Continuity | Does it add up over time? | Which side is wrong when it doesn't |

"Fact" isn't a layer. It is a word for knowledge that is good enough for a purpose (Chat, 7 August, after your question about claim and fact).

## Principles

Each has a number so it can be referred to. The last column names tests that fail if the app breaks it. An empty cell means nothing checks it yet.

### Information

| | Principle | From | Checked by |
|---|---|---|---|
| F1 | **Nothing is true by itself.** It takes your confirmation, balances that prove it, or a document you vouched for. A conflict takes it back. Confirming mainly means nothing was assumed: a guessed category or a prediction is never treated as fact. Where statements in a row agree, the amounts and dates are taken as true and checking turns to catching errors. | You, 30 July, 16 and 20 December | `test_nothing_is_confirmed_by_importing`, `test_a_conflict_takes_acceptance_back` |
| F2 | **Everything leads back to its source**, including what you typed, down to the box on the page it was read from. | Chat, 7 August; You, 20 December | `test_graph_runs_one_way_from_file_to_item`, `test_the_page_shows_its_tables_and_what_was_read`, `test_the_page_says_what_was_pulled_from_each_table` |
| F3 | **What a source said is never rewritten.** Corrections are added beside it. | You, 5 August | `test_gap_is_explained_and_a_correction_lasts` |
| F4 | **Copies of one original aren't extra proof**, though they can help read it. | You, 1 August | `test_copies_of_a_receipt_are_one_source` |
| F5 | **Alike isn't the same.** A match is a proposal with a reason, and can be undone. | You, 1 August | `test_unclear_duplicate_is_held_then_merged_and_undone`, `test_wrong_match_can_be_split` |
| F6 | **Sure, exact and complete are separate**, per field, and never one score. | You, 6 August | `test_tax_needs_more_than_budgeting` |
| F7 | **Good enough depends on the task.** Each task says what it needs and learns what falls short. | You, 6 August | `test_tax_needs_more_than_budgeting` |
| F8 | **Left out on purpose, not known, not looked at and not needed are different.** | You, 7 August | `test_things_left_out_on_purpose`, `test_not_arrived_and_not_known_are_different` |

### Time

| | Principle | From | Checked by |
|---|---|---|---|
| F9 | **Continuity proves and exposes.** Known states, plus what happened between them, must agree. A gap is reported with its size, not explained away. A statement that should exist and isn't there is a gap too. | You, 7 August and 20 December | `test_balances_prove_the_items_between_them`, `test_a_gap_is_found_explained_and_closes_when_fixed`, `test_months_with_a_statement_missing_ones_and_days_an_export_covers` |
| F10 | **Derived is never stored as observed.** It is worked out again each time and says what it rests on. | Chat, 7 August | `test_manual_balance_is_an_estimate_and_steps_aside` |

### You

| | Principle | From | Checked by |
|---|---|---|---|
| F11 | **You decide, and can take it back.** Nothing you confirmed changes silently. | You, 30 July | `test_confirmed_values_survive_new_documents`, `test_undo_refuses_when_later_decisions_depend_on_it` |
| F12 | **Every rule can be seen and changed.** That includes the category remembered for a name, and how a document's tables are read. | You, 17 and 20 December | `test_every_suggestion_says_where_it_came_from`, `test_starters_can_be_changed_switched_off_and_undone`, `test_a_general_name_is_not_remembered_and_what_is_remembered_can_be_changed`, `test_one_corrected_column_changes_the_reading_and_the_other_guesses` |
| F13 | **One decision can cover many things**, after showing what it would touch. | You, 1 August | `test_one_choice_places_the_group`, `test_a_rule_that_breaks_statements_says_so_first_and_undo_marks_them_again` |
| F14 | **Detail is layered, never required.** A total, its categories and its lines always add up to the same amount. | You, 30 July | `test_every_detail_level_adds_up`, `test_dividing_by_hand_adds_detail_and_can_be_taken_back` |

### System

| | Principle | From | Checked by |
|---|---|---|---|
| F15 | **It works without any outside service.** Outside help is optional and says what it sends. | You, 7 August | `test_lookup_can_be_switched_off` |
| F16 | **Existing isn't reading.** A file is examined because you or a rule of yours asked, cheap steps first. | You, 1, 3 and 4 August | `test_folders_are_read_in_place`, `test_photos_get_a_deeper_look_only_when_asked` |
| F17 | **Keep what a decision rested on; let go of the rest.** A faulty reader must not fill the disk. | You, 5 August | `test_better_reader_replaces_its_own_work_only` |
| F18 | **Features use the foundation and don't shape it.** See the intake questions below. | Chat, 9 August | |

## Refined on 19 December

Testing finance features against the principles showed gaps. These are **proposals that the app now follows**. Say if you disagree with one.

**R1. Intent isn't knowledge.** Budgets and goals are neither observed nor predicted: they are what you mean to do. The August design had no place for them. They are kept apart, compared with knowledge, and can never create or change an item, a category or a balance. Checked by `test_plans_expectations_and_goals_never_touch_what_is_known`. A rule beside an expectation may suggest a category, like any other rule; the expectation itself never does.

**R2. An expectation is written down before the date.** You wanted to see how accurate predictions were over time (10 June 2025, and predictions as a source on 5 August). That only works if changing a bill later doesn't rewrite what was expected earlier. Checked by `test_changing_an_expectation_leaves_what_was_said_about_the_past`.

**R3. Absence needs coverage.** A missing bill means something only if your files cover that day. Otherwise the answer is "can't tell yet". This applies F8 to time. Checked by `test_not_arrived_and_not_known_are_different`.

**R4. A view never changes what it shows.** Your lenses (21 February) answer different questions about the same items. Spreading a yearly bill over twelve months creates no transactions. Checked by `test_spread_shares_an_amount_over_its_months_and_changes_nothing`.

**R5. Setting money aside is a label.** It doesn't move money, so it can't put an account out of balance. If more is promised than an account holds, the app says so. Checked by `test_a_goal_says_what_it_takes_and_notices_money_promised_twice`.

**R6. Some states have no movements.** A house or car is worth something on a day, with nothing in between to add up. Its worth counts from the day you say it and is never carried back. Checked by `test_things_owned_count_from_the_day_their_worth_was_said`.

**R7. Detail may come from you.** F14 assumed detail comes from a receipt. You can also say what an amount was made of. Yours goes before the receipt's, and the purchase stays one item.

**R8. A witness is checked before it is believed.** A location in a file says where the file claims to be from, not where you were. Each source is held against the others first, and one that can't be checked says so and isn't used. Checked by `test_which_photos_count_and_why` and `test_only_photos_that_hold_up_say_where_you_paid`.

## Kinds of statement

Everything the app holds is one of these. Mixing two of them is the most common way a finance tool goes wrong.

| Kind | Example | Counts as having happened? | Kept in |
|---|---|---|---|
| Observed | The bank lists $60.56 on 8 December | When accepted (F1) | `record`, then `item` |
| Reported | "About $50 on gas last week" | When confirmed, marked rough until then | `record` with role `typed` |
| Derived | The balance on 30 November | No, it is worked out | nowhere |
| Expected | Water, about $60, on 8 January | No | `expectation`, `prediction` |
| Intended | At most $450 on groceries | No | `budget`, `goal`, `future`, `retirement` |
| Supposed | What if I saved 5% more, or began a business? | No | nowhere: only on the page, in Retirement and “Would it pay?”. Scenarios you can name and keep aren't built |

## Intake questions for a new feature

1. Which questions does it answer, and for whom?
2. Which kinds of statement does it need from the table above?
3. What must be known, how surely and how exactly (F6, F7)?
4. What does it show when that isn't there (F8, R3)?
5. Does it need something the foundation can't express? If so, change the foundation first, in general terms.
6. Does it work with nothing but your files (F15)? If an outside service helps, what does it learn about you?
7. What would let it change knowledge by accident? Write that test first.

## Not settled

1. **Several candidates.** You described three gas stations at one place (6 August). Today a question offers only the best match.
2. **Who and what.** One item can point at one car or house, one activity and a project. Who paid, who used it and who was there aren't modelled (You, 6 August).
3. **Planner.** Nothing yet picks the cheapest next step, or offers to fix a whole batch of wrong timestamps at once (You, 1 August).
4. **Observations of their own.** Needed once two readers look at one photo and disagree.
5. **Graph database.** You said the graph does need to be a graph database in some form (8 August). Today tables are in charge and the graph is drawn from them, so this is **not yet what you asked for**. A graph database can be filled from the same data later.
6. **Several people, devices and silos.** Each person has their own instance. Syncing and conflicting views aren't built (You, 30 July).
7. **Reuse before building.** The 24 August reply advised checking existing tools before each large area. It is done for finance in [[Feature reference]], not for photos or maps.
