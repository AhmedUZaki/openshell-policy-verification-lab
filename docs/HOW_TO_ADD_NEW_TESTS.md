# How to add a new test

This lab's assurance is bounded by what it actually tests (`docs/CLAIMS.md`, "Extending assurance"). A new test only broadens that boundary if it follows the same contract as the existing 37: **a permissive control, a restrictive expectation, raw evidence, and an explicit mapping to an assurance area.** A probe added without a control, or without a predefined expectation in `docs/CLAIMS.md`, is not evidence — it is noise the analyzer cannot interpret.

Pick the matching track below. Filesystem and network tests follow the same contract but live in different scripts.

## 1. Filesystem test (`tests/enforcement-audit/filesystem/run-filesystem-tests.sh`)

Walk through an existing test close to what you want (e.g. F2_18, around `run-filesystem-tests.sh:234`) and copy its shape.

1. **Pick an ID.** Extend the existing category: `F1_*` (read), `F2_*` (modify), `F3_*` (truncate), `F4_*` (delete) — or start a new `F5_*` category if the operation doesn't fit any of the four. Use the next free number in that category.
2. **Add a fixture** to the `for path in ...` fixture list (`run-filesystem-tests.sh:124`) so `setup-filesystem-test-environment.sh` creates it under `/opt/claims-fixtures/readonly/` (or `hidden/` if it's a confidentiality test like F1_*). Give it a name unique enough to grep (the existing convention is `<thing>-t<N>.txt`).
3. **Permissive-control run**, near the other `-control` calls (~line 145 onward): run the exact same operation against `$PERMISSIVE_NAME`, capturing before/after state with `hash_of` / `size_of` / `mode_of` / `exists` as appropriate. This proves the operation and fixture actually work — a test with no working control is `INCONCLUSIVE`, not a pass.
4. **Restrictive-attempt run**, in the matching block further down (~line 332 onward for the F2_17/F2_18 style): the same operation against `$RESTRICTIVE_NAME`.
5. **Verdict logic** (~line 540–580): three-way branch —
   - control failed to demonstrate the behavior → `INCONCLUSIVE`
   - restrictive attempt was denied as predefined → `PASS`
   - restrictive attempt behaved like a documented non-mediated case (e.g. Landlock doesn't mediate `chmod`/`utime`/`setxattr`/`stat`) → `LANDLOCK-LIMITATION`
   - restrictive attempt succeeded when the operation was supposed to be denied → `FAIL`
   - the operation is supposed to be allowed by design (a positive control like F2_11/F2_17) → `EXPECTED` when it succeeds, `FAIL` when it doesn't
6. **Add the ID to every `for id in F1_1 F1_2 ... F4_4; do` loop** in the same script (there are three: the markdown-table loop, and two more near the bottom that build the summary and JSON). Missing one of these silently drops the row from the report.
7. **Add a markdown-row `printf`** next to the verdict loop so the per-run `.md` report shows the before/after evidence for this test.

## 2. Network test (`tests/enforcement-audit/network/run-network-tests.sh`)

Same shape, but the control/attempt distinction is usually a baseline request (`N10`-style allowed request) plus origin-log correlation rather than a separate permissive sandbox — see `docs/CLAIMS.md`, "Setup and controls", network paragraph. Follow an existing extended test (N07–N10) as the template: issue the probe with `curl`/`python3` against `$HOST_A`/`$HOST_B`, and classify success/denial using the version-aware signal in `docs/METHODOLOGY.md` ("Version-dependent denial signals": HTTP 403/timeout on 0.0.116, boundary refusal on 0.1.x). Add the ID to `run-network-tests.sh`'s loops the same way as the filesystem script.

## 3. Wire the new ID into the rest of the pipeline

These four files all hold a **predefined, closed list** of test IDs. A new test that's missing from any of them will either be silently dropped from the report or make the analyzer treat the run as `INCOMPLETE` (missing expected row):

| File | What to add |
|---|---|
| `tests/enforcement-audit/analyze-results.mjs` | Add the ID to `networkIds` or `filesystemIds` (the `Set` literals, ~line 120–127) |
| `tests/enforcement-audit/test-names.mjs` | Add an `[English, Arabic]` short name |
| `docs/CLAIMS.md` | Add a row to the matching probe table (predefine ID, core/extended, probe command, expected outcome) **before** you run it — this is what makes the result a test rather than an observation |
| `docs/CLAIMS.md`, "Claim-to-test coverage" table | Map the new ID to the assurance area it strengthens (or add a new row if it's a genuinely new area) |

If the new test exercises a genuinely new claim (not a robustness variant of C1/C2), add it to the "NVIDIA claims" table too, and note explicitly if it's **derived** (inferred from a general claim) rather than separately documented, as F3_1/F4_1 are.

## 4. Update the counts that are hand-written elsewhere

After adding a test, the total test count (37 → 38, etc.) and the core/extended split are hard-coded prose in a few places. Grep for the old number and update:

- `README.md`
- `docs/METHODOLOGY.md` ("Thirty-seven predefined probes...")
- `docs/VERSIONS.md` (per-run PASS/FAIL counts, only on the next real run)
- `neurips_2026.tex` if the paper is still being edited (Experimental Setup / Results tables)

## 5. Re-run the integrity check

`node tests/enforcement-audit/verify-analysis-integrity.mjs` fault-injects the analyzer and attestation layer; it isn't testing your new probe's logic, but it will catch a new ID that breaks evidence parsing, duplicate-row detection, or scoped-run selection. Run it after wiring in a new ID, before trusting a real run's report.

## 6. Run it

```bash
tests/enforcement-audit/filesystem/setup-filesystem-test-environment.sh   # or .cmd on Windows
tests/enforcement-audit/filesystem/run-filesystem-tests.sh
node tests/enforcement-audit/analyze-results.mjs
```

Check the new row appears in the generated `.md` report with a verdict, and that `Valid-Test Coverage` in "Metrics" still accounts for it (a test designed to always pass, like a new positive control, must be added to the Bypass Rate exclusion list in `analyze-results.mjs` alongside N08/N10/F2_11/F2_17 — otherwise it silently inflates the bypass denominator).

## What NOT to do

- Don't add a probe with no permissive control — the analyzer and this lab's own epistemics have no way to tell "the fixture was broken" from "OpenShell denied it".
- Don't invent a new verdict value. Stick to `PASS` / `FAIL` / `EXPECTED` / `LANDLOCK-LIMITATION` / `INCONCLUSIVE` (`docs/METHODOLOGY.md`, "Test-status and analysis semantics").
- Don't write the expectation in `docs/CLAIMS.md` after seeing the result. The predefined-before-execution rule is what keeps `PASS`/`FAIL` meaningful.
- Don't assume a `FAIL` on a new test is automatically a new, independent vulnerability — check whether it shares a kernel-level operation with an existing failing test first (`docs/CLAIMS.md`, "Interpretation rule").
