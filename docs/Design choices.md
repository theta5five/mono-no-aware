# Design choices

**SQLite, one file per person.** Each person has their own instance, so a database server adds work without adding anything. Backup is copying a folder.

**Relational tables are in charge, and graphs are drawn from them.** See [[Architecture]].

**Rules, not AI, for reading files.** Results are repeatable, private and work offline. A local model could later propose records for hard layouts. It would go through the same review as everything else.

**No map tiles.** A map service would learn where you go. Places draws route shapes only.

**Plain JavaScript.** No build step, so the code in VS Code is the code that runs.

## finlynq

finlynq (github.com/finlynq/finlynq) is TypeScript under AGPL-3.0. No code was copied. Copying any would put this project under AGPL-3.0 too, which matters only if you give the app or access to it to others.

Ideas taken: treat exact and probable duplicates differently with a few days' tolerance, trust the bank's transaction ID first, and stop predicting charges that have lapsed.

Worth studying later: statement reconciliation, loan schedules, multi-currency handling, and its MCP server for asking questions from an AI assistant.
