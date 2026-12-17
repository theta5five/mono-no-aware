# Architecture

Based on "Software Architecture Phases" (30 July to 24 August 2026), mainly its consolidated specification of 7 August and what you said after it. Section numbers refer to that specification.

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
| Blacklisting (42) | `ignored` | Fingerprint only. Means unwanted, not untrue |
| Retention (46, 47) | `_forget` in `ingest/` | Replaced readings are kept only if a decision rested on them |
| Cheap work first (2.8) | photo time and place first, text only if asked | Only this one step so far |

## Rules the code keeps

1. Nothing is true by itself. It takes your confirmation, bank balances that prove it, or a document you vouched for (your words, 16 December 2026).
2. Every item leads back to where it came from, including things you typed.
3. Copies of one original never count as separate confirmation.
4. New information never silently changes something you confirmed.
5. Uncertainty is never squeezed into one number.
6. Everything works without any outside service.
7. A file existing doesn't mean it has to be read.
8. Left out on purpose is different from missing.

`tests/test_architecture.py` and `tests/test_core.py` check these, apart from 6, which holds because the server code makes no outside calls.

## Choices made while building

**Analysis comes before Evidence.** You asked on 5 August whether it should. The 7 August specification lists Evidence first, but the 9 August reply uses your order. This app uses yours: something has to look at a file before a line in it can be evidence.

**Tables are the authority and the graph is derived.** You were sure that facts belong in relational tables, and also said the DAG needs to be a graph in some form. `GET /api/items/{id}/graph` gives any item as nodes and edges, built from the tables. If a graph database earns its place later, it can be filled from the same data without moving the authority.

**Levels have gaps.** How sure runs 0 to 50 in tens, so a level can go between two others without renumbering. 35 ("you confirmed it, no document") already does.

**Acceptance is worked out, not stored.** `trust.py` decides each time, so a new conflict takes it back without anything having to be undone.

## Still open

1. **Graph database or not.** The chat suggested modelling ten scenarios in two or three systems first. Seven are already tests here: copies of one receipt, receipt plus bank row, corrected reading, report without evidence, conflicting amounts, line items, and impossible place or date. Predictions, batch clock correction and two disconnected devices are not.
2. **Keep observations separately?** Needed once two readers look at the same photo and disagree.
3. **Ambiguity with several candidates.** Today a question offers the single best match. Your "three gas stations" case needs a list.
4. **Attribution.** An item can point at one car, house or other thing. Who paid, who used it and who was there are not modelled.
5. **Planner.** Findings suggest causes, but nothing yet decides the cheapest next step or fixes 400 wrong timestamps in one decision.
6. **Predictions as assertions.** The forecast is calculated, not stored, so a prediction can't yet be matched to what happened.
7. **Pending transactions.**
8. **Silos, several people and syncing.** Today: one instance per person or purpose, and sharing by file.
9. **Reusing existing software.** The 24 August reply recommended a full audit before building more. Reused so far: Tesseract, Poppler, pypdf, Pillow, SQLite. Worth checking first: ExifTool, PostGIS with MobilityDB for location, Immich or PhotoPrism for photos, and the W3C PROV vocabulary for export.
