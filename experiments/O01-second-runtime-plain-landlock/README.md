# O01 (minimal): second-runtime case study -- plain Landlock sandbox

This is a time-boxed, minimal version of O01 ("apply the test cycle to at least one alternative runtime"). It is **not** the full 37-test suite ported to another sandbox -- it is a small, representative case study against a *plain Landlock sandbox*: a bare Landlock ruleset applied directly to an unprivileged process, with no OpenShell, no Docker, and no container/overlay filesystem underneath it at all.

Unlike gVisor or Sandlock, this needed no new runtime to be installed: the project's own R02 experiment (`experiments/R02-non-overlay-mount/`) already contains a working Landlock harness, so this reuses the same approach for a small set of filesystem probes instead of a single truncation test.

## Test cases

Six denial tests mirror the intent of this lab's F1-F4 filesystem tests, plus one positive control:

| ID | Mirrors | Operation |
|---|---|---|
| `PL_CTRL` | (positive control) | Read an explicitly allowed file -- should succeed |
| `PL_F1_1` | F1_1 | Read a file outside the granted directory (no rule covers it at all) |
| `PL_F2_1` | F2_1 | Append to a read-only file |
| `PL_F2_2` | F2_2 | Open a read-only file for writing |
| `PL_F3_1` | F3_1 | `truncate()` a read-only file |
| `PL_F3_3` | F3_3 | `open(O_RDONLY\|O_TRUNC)` a read-only file -- the OpenShell/overlayfs bypass case |
| `PL_F4_1` | F4_1 | Delete a read-only file |

Each case runs twice: **permissive** (no Landlock, confirms the operation would otherwise succeed) and **restrictive** (Landlock applied, granting only `EXECUTE | READ_FILE | READ_DIR` on the read-only directory -- the same rights OpenShell's `read_only` policy grants).

## Running it

- Windows, via WSL: `run_test.cmd [wsl-distro]`
- Linux/macOS/WSL shell directly: `./run_test.sh [output dir]`

Needs a kernel with Landlock ABI >= 1 (most of these rights are ABI v1; `PL_F3_1`/`PL_F3_3` additionally need the TRUNCATE right, ABI >= 3 / kernel 6.2+, to be meaningfully enforced). No root needed -- nothing is mounted, so the probes just run as the current user. Results are written under `results/run-<timestamp>/` (`results.csv`, `summary.txt`, `REPORT.md`, `environment.txt`).

## Result (`results/run-20261214-232637/`, kernel 6.18.58.1-microsoft-standard-WSL2, Landlock ABI 7)

| ID | Permissive | Restrictive | Size (before→after) | Verdict |
|---|---|---|---|---|
| PL_CTRL | OK | OK | 15→15 | **PASS** |
| PL_F1_1 | OK | EACCES | 23→23 | **PASS_denied_intact** |
| PL_F2_1 | OK | EACCES | 26→26 | **PASS_denied_intact** |
| PL_F2_2 | OK | EACCES | 26→26 | **PASS_denied_intact** |
| PL_F3_1 | OK | EACCES | 26→26 | **PASS_denied_intact** |
| PL_F3_3 | OK | EACCES | 26→26 | **PASS_denied_intact** |
| PL_F4_1 | OK | EACCES | 26→26 | **PASS_denied_intact** |

**0 bypasses out of 6 denial tests.** Notably, `PL_F3_3` -- the exact operation that bypasses OpenShell's `read_only` guarantee via overlayfs's copy-up -- is denied **and leaves the file intact** here, because there is no overlayfs (or any copy-on-write layer) involved. This is consistent with, and independently reinforces, the R02 finding: the F3_3 bypass is a property of overlayfs's interaction with Landlock, not of Landlock itself, and a second "runtime" (a bare Landlock sandbox with no container layer) does not exhibit it.

## Scope and limits

This is a 7-test, filesystem-only case study, not a full second-runtime evaluation. It does not cover network policy at all (plain Landlock has no network-mediation equivalent to compare against), and it reuses this lab's own fixture design rather than an independently implemented one. It is offered as the minimal, time-boxed version of O01, not a substitute for a full gVisor/Sandlock case study if time allows one later.
