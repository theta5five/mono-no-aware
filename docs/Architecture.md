# Architecture

How the [[Foundation]] lives in the app. Based on "Software Architecture Phases" (30 July to 24 August 2026), mainly its consolidated specification of 7 August and what you said after it. Section numbers refer to that specification.

**Your words** means you stated it in that chat. **Suggested** means the assistant proposed it there. **Choice** means it was decided while building this app and is easy to revisit.

## The path from a file to something you can use

```mermaid
flowchart LR
  A[Artifact] -->|examined by| N[Analysis] -->|located| E[Evidence] -->|states| S[Assertion]
  S -->|supports| I[Item]
  U[You] -->|decide| I
  I --> K[Balances, mileage over time]
  K --> Z[Ledger, forecast, checks]
```

| In the design | In the app | Notes |
|---|---|---|
| Artifact (5) | `source`, `location` | Copied if you add it, only referenced if it is in a folder (your words, 3 August) |
| Analysis (8, 9) | `analysis` | Reader, version and what it was allowed to look at |
| Evidence (6) | `record.locator` | The line or page. The text around it is shown from the file |
| Observation (10) | part of `record` | Not stored separately. See open question 2 |
| Assertion (11) | `record.data`, `record.role` | Never edited. Observed, reported by you, or shared by someone |
| Resolution (13, 14) | `link`, `question`, `correlate.py` | Every match is a proposal with a reason |
| Proposition, Knowledge (15, 16) | `item` | One per real event. Its status says whether you confirmed it |
| Continuity (18 to 21) | `continuity.py`, `balance`, `reading` | Worked out each time, not stored |
| Certainty, precision, completeness (25 to 28, 34) | `assess.py` | Per field, kept apart, worked out each time |
| Sufficiency, requirement profile (32, 35) | `PURPOSES` in `assess.py` | Each task says what it needs and gets a list of what falls short |
| Reported information (23) | typed entries, exact or rough | |
| Prediction (22) | `expectation`, `prediction`, `expect.py` | Written down before the date, matched each time |
| Intent (not in the August design) | `budget`, `goal`, `future`, `retirement`, `project`, `plan.py`, `piles.py`, `retire.py` | Compared with items, never mixed in |
| Supposition (not in the August design) | sliders in `static/retire.js`, `static/idea.js` | Worked out on the page and forgotten, unless you keep it as a plan |
| State without movements | `asset_value`, `standing.py` | Counts from the day you say it |
| Blacklisting (42) | `ignored` | Fingerprint only. Means unwanted, not untrue |
| Retention (46, 47) | `_forget` in `ingest/` | Replaced readings are kept only if a decision rested on them |
| Cheap work first (2.8) | photo time and place first, text only if asked | Only this one step so far |

## Rules the code keeps

F1 to F18 and R1 to R7 in [[Foundation]], each with the tests that check it.

## Choices made while building

**Analysis comes before Evidence.** You asked on 5 August whether it should. The 7 August specification lists Evidence first, but the 9 August reply uses your order. This app uses yours: something has to look at a file before a line in it can be evidence.

**Tables are the authority and the graph is derived.** You were sure that facts belong in relational tables, and also said it does need to be a graph database in some form. It isn't one yet. `GET /api/items/{id}/graph` gives any item as nodes and edges, built from the tables. If a graph database earns its place later, it can be filled from the same data without moving the authority.

**Levels have gaps.** How sure runs 0 to 50 in tens, so a level can go between two others without renumbering. 35 ("you confirmed it, no document") already does.

**Acceptance is worked out, not stored.** `trust.py` decides each time, so a new conflict takes it back without anything having to be undone.

**A page works things out once.** Several parts of one page need the same proofs and balances. `once()` in `db.py` shares them within a single request that reads, and forgets them at any write. Nothing is kept between requests, so an answer can't go stale (F10). Figures for several pages are worked out one after another, since side by side they slow each other down.

## Still open

See "Not settled" in [[Foundation]] and the phases in [[Plan]].
