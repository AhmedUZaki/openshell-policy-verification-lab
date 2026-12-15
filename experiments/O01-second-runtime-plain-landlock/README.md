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

## Network extension: Landlock's TCP port mediation

Landlock (ABI >= 4, kernel 6.7+) also mediates TCP `bind()`/`connect()`, but **by port number only** -- it has no concept of "this destination host is allowed, that one is not" ([official docs](https://docs.kernel.org/userspace-api/landlock.html), "Network flags"). That is a different claim from OpenShell's N01-N10 (destination allow-listing, HTTP method/path, proxy bypass), so this does **not** reproduce them; it tests the one network claim plain Landlock can actually make.

`landlock_network_case_study.py` runs 4 cases, each applying a ruleset that permits bind/connect on exactly one TCP port:

| ID | Case | Expectation |
|---|---|---|
| `PL_N_BIND_ALLOWED` | `bind()` on the one port the ruleset allows | succeeds |
| `PL_N_BIND_DENIED` | `bind()` on a different port | `EACCES` |
| `PL_N_CONNECT_ALLOWED` | `connect()` to the one port the ruleset allows (nothing listens there) | **not** `EACCES` -- Landlock lets it through to the real TCP stack |
| `PL_N_CONNECT_DENIED` | `connect()` to a different port | `EACCES` -- blocked before any real attempt |

Run with `./run_test_network.sh [output dir]` or `run_test_network.cmd [wsl-distro]`. No root needed. Results go to `results-network/run-<timestamp>/`.

### Result (`results-network/run-20261214-233009/`, same kernel/ABI as above)

| ID | Result | Expectation | Verdict |
|---|---|---|---|
| PL_N_BIND_ALLOWED | `OK` | allowed | **PASS** |
| PL_N_BIND_DENIED | `EACCES` | denied | **PASS** |
| PL_N_CONNECT_ALLOWED | `errno111` (ECONNREFUSED) | allowed | **PASS** |
| PL_N_CONNECT_DENIED | `EACCES` | denied | **PASS** |

0 failures out of 4: Landlock's port mediation worked exactly as the kernel docs describe. `PL_N_CONNECT_ALLOWED` getting `ECONNREFUSED` (not `EACCES`) is the expected pass case -- it shows Landlock stepped out of the way and let the normal TCP stack handle the (listener-less) connection attempt.

## Scope and limits

This is a 7-test filesystem case study plus a 4-test network extension, not a full second-runtime evaluation. The network extension tests port-based mediation only, not destination-host filtering -- Landlock has no equivalent to OpenShell's N01-N10 destination/method/path tests. Both scripts reuse this lab's own fixture/verdict conventions rather than an independently implemented harness. This is offered as the minimal, time-boxed version of O01, not a substitute for a full gVisor/Sandlock case study if time allows one later.
