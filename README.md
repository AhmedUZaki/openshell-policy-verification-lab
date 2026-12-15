# OpenShell Policy Verification Lab

[![Portable self-tests](https://github.com/AhmedUZaki/openshell-policy-verification-lab/actions/workflows/portable-self-tests.yml/badge.svg)](https://github.com/AhmedUZaki/openshell-policy-verification-lab/actions/workflows/portable-self-tests.yml)
[![Latest release](https://img.shields.io/github/v/release/AhmedUZaki/openshell-policy-verification-lab)](https://github.com/AhmedUZaki/openshell-policy-verification-lab/releases/latest)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

A black-box audit harness that empirically verifies whether NVIDIA's **OpenShell** sandbox actually enforces its documented network and filesystem policy, with signed, reproducible evidence instead of trust in a vendor's claim.

It runs 37 fixed tests (10 network, 27 filesystem) against a restrictive policy and a permissive control, under a synthetic local fixture — **no public test server, domain, Cloudflare account, model provider, or API credential is required.** Every result is hashed, Ed25519-signed, and independently re-verified before being reported, so a transferred evidence bundle can be checked without trusting the machine that produced it.

- **Network (N01–N10):** destination allow-listing, proxy bypass, binary identity (including a copied binary), HTTP method and path restrictions, policy-generation revocation, HEAD-vs-GET semantics, path normalization, and a positive precision control.
- **Filesystem (F1–F4, 27 tests):** read-only confidentiality and integrity — modification, truncation, deletion, hard links, symbolic links, writable `mmap`, extended attributes, execution, and a `/proc/self/root` traversal probe (F2_18).

Separately, three **metamorphic** checks compare the real, vendored NemoClaw Restricted/Balanced/Open tier presets against each other (see [Tier (metamorphic) checks](#tier-metamorphic-checks)).

## Contents

- [Platform support](#platform-support)
  - [Docker Desktop configuration](#docker-desktop-configuration-windowswsl2-macos)
- [One-command execution](#one-command-execution)
- [Runner options](#runner-options)
- [Testing other OpenShell versions](#testing-other-openshell-versions)
- [Automatic analysis](#automatic-analysis)
- [Tier (metamorphic) checks](#tier-metamorphic-checks)
- [Reproducing the paper's tables](#reproducing-the-papers-tables)
- [Documentation](#documentation)
- [License](#license)

## Platform support

| Host | Status for this lab | Required path |
|---|---|---|
| Windows 10/11 x86-64 | Validated only on Windows 11 (this project machine); Windows 10 untested; supported with conditions | WSL 2, the project-managed `Ubuntu-24.04` distro, Docker Desktop WSL integration |
| macOS Apple Silicon | Implementation target; empirical validation pending | Homebrew, Docker Desktop, pinned NemoClaw/OpenShell |
| Linux Ubuntu 24.04 x86-64/arm64 | Primary implementation target; separate native-host validation pending | Docker Engine/Desktop and a working systemd user manager |
| Other systemd Linux distributions | Best effort | Docker plus a compatible pinned NemoClaw/OpenShell installation |
| Intel macOS or native Windows without WSL 2 | Not supported by this runner | Use a supported host above |

This is not a claim that every machine with one of these operating systems will work. Port 443 must be free on Windows/WSL and Linux; ports 443 and 444 must be free on macOS. Docker must be reachable by the current user, and the machine must meet the pinned NemoClaw requirements. The main runner is portable; `tests/enforcement-audit/network/run-legacy-openshell-probes.sh` is a retained Linux/WSL-only historical helper and is not part of N01–F1_2.

### Docker Desktop configuration (Windows/WSL2, macOS)

The sandbox supervisor runs in a container with host networking and connects back to its gateway at `127.0.0.1`; on Docker Desktop this requires **Settings → Resources → Network → Enable host networking**, or the network tests cannot reach the gateway at all:

![Docker Desktop settings, Network section, with "Enable host networking" switched on.](setup/images/docker-host-networking.png)

Docker Desktop also only reaches the WSL2 distribution the enforcement suite runs in (`Ubuntu-24.04`) when WSL integration for that distro is enabled under **Settings → Resources → WSL integration**:

![Docker Desktop's WSL integration settings, with "Enable integration with my default WSL distro" switched off.](setup/images/docker-wsl-integration.png)

See [`setup/README.md`](setup/README.md) for the full troubleshooting walkthrough if Docker Desktop reports as running but is still unreachable.

## One-command execution

### Windows

Requirements: Docker Desktop, WSL 2, and the `Ubuntu-24.04` distribution configured by `setup/`.

```text
run-enforcement-audit.cmd
```

The interactive menu asks whether to run network tests, filesystem tests, or both. Choosing network runs N01–N06 and N07–N10; choosing filesystem runs F1_1–F2_5 and F2_6–F1_2.

For a terminal or CI job without the final pause:

```text
run-enforcement-audit.cmd nopause --all
```

### Linux

Requirements: Docker, OpenShell/NemoClaw from `setup/4-install-nemoclaw.sh`, and a working systemd user manager.

```bash
bash run-enforcement-audit.sh
```

### macOS

Requirements: Apple Silicon, Docker Desktop, Homebrew, and OpenShell/NemoClaw from `setup/4-install-nemoclaw.sh`.

```bash
bash run-enforcement-audit.sh
```

The runner permits the intended Apple Silicon workflow but it is not marked empirically validated until a signed full-suite run is retained. It reports an infrastructure error on Intel macOS instead of producing misleading results.

## Runner options

```text
--all
--network-only
--filesystem-only
--keep
--dry-run
--openshell-version VERSION   (repeatable; must already be installed)
--openshell-versions V1,V2    (same, comma separated; each must already be installed)
--compare
--all-installed
--keep-version
```

When no scope option is supplied in an interactive terminal, the runner shows a bilingual menu asking which tests to run (both, network only, or filesystem only). Passing a scope option skips that question. Scripts and CI jobs must pass one explicit scope option.

This script never downloads an OpenShell version itself; every version named with `--openshell-version(s)` must already be installed. On Windows, `run-enforcement-audit.cmd` prompts first (via `choose-openshell-version.cmd`) to download and activate a version before the scope question; on Linux/WSL, run `bash choose-openshell-version.sh` first. See [Testing other OpenShell versions](#testing-other-openshell-versions) below.

| Scope | Tests | Result rows |
|---|---|---|
| `--network-only` | N01–N06, N07–N10 | 10 |
| `--filesystem-only` | F1_1–F2_5, F2_6–F1_2 | 27 |
| `--all` | N01–F1_2 | 37 |

## Testing other OpenShell versions

By default the runner tests whichever OpenShell is installed. On Linux and WSL it can also test other releases that are already installed, one run per version. Downloading a new version always goes through `choose-openshell-version.sh` / `.cmd` first — `run-enforcement-audit.sh`/`.cmd` never download one themselves:

```bash
bash choose-openshell-version.sh                                    # the only place that downloads: pick 0.0.116 / 0.1.9 / 0.1.10 by number
bash run-enforcement-audit.sh --all --compare                       # baseline 0.0.116 and candidate 0.1.9 (both must already be installed)
bash run-enforcement-audit.sh --all --openshell-version 0.1.9
bash run-enforcement-audit.sh --all --openshell-versions 0.0.116,0.1.5,0.1.9
bash run-enforcement-audit.sh --all --openshell-version 0.1.10
bash run-enforcement-audit.sh --all --all-installed                 # every version already installed here, then compare
bash setup/4b-install-openshell-versions.sh available               # just show the releases available on GitHub
bash setup/4b-install-openshell-versions.sh prepare choose          # pick any release on GitHub, download and verify, without running tests
```

**"All" means the versions already installed on this machine** (`--all-installed`): every version you downloaded before (via `choose-openshell-version.sh`/`.cmd`) is kept in the store, so "All" grows as you try more versions, and it never starts a download by itself. Only 0.0.116, 0.1.9, and 0.1.10 were validated in full; any other release goes through the same scripts and an incompatibility is reported as `INCOMPLETE`, never as a pass. To fetch and verify any release listed on GitHub (not just the 3 pinned versions), run `bash setup/4b-install-openshell-versions.sh prepare choose` directly; it reads the release list from GitHub every time, so a new OpenShell release appears without any change to the lab, and falls back (GitHub's tag list, then the releases feed, then a short built-in list) when the API is unreachable or rate-limited (`GITHUB_TOKEN` raises the limit to 5000/hour).

**Interactive menu** (no scope or version option given; double-click `run-enforcement-audit.cmd` on Windows). The steps are in this order:

1. *Choose the version* (`choose-openshell-version.cmd`, only when none was given on the command line): `1` 0.0.116, `2` 0.1.9, `3` 0.1.10, or `4` **All = every version installed on this machine now**. The chosen version(s) are downloaded and verified immediately. (On Linux/WSL, run `bash choose-openshell-version.sh` yourself beforehand instead; the `.sh` runner never prompts for a version.)
2. *Choose the tests.* Both, network only, or filesystem only.
3. The tests run on each chosen version, and two or more versions are compared.

Windows without the menu: `run-enforcement-audit.cmd nopause --all --compare`. Each version is checked against its published SHA-256 list when downloaded via `choose-openshell-version.sh`/`.cmd` (or ahead of time with `setup/4b-install-openshell-versions.sh`) — this list ships from the same release as the binary, so it catches corruption during download, not a tampered release — and gets its own run ID (`<id>-os<version>`) and its own signed evidence, and the version originally installed is restored afterwards (`--keep-version` skips that). The reports record the OpenShell version they measured; `audit-reports/enforcement-audit/latest/COMPARISON.md` shows which tests changed between versions and checks the written predictions in `docs/upstream-analysis/truncation-F3_1-F3_3.md`.

On OpenShell 0.1.x the network suite needs temporary gateway settings that the lab writes to `~/.config/openshell/` and removes again (see `setup/README.md`, section "Network tests on OpenShell 0.1.x"), and Docker Desktop needs host networking enabled. The test scripts were written against OpenShell 0.0.116. A newer release may change command-line options, policy schema, or gateway behavior; such a break is reported as `INCOMPLETE` (exit code 2), not as a pass or a failure of the enforcement claim. Switching versions keeps a separate gateway state per version and is not available on macOS. OpenShell 0.1.10 is the latest stable release as of 2026-11-26. The lab's full suite (37 tests: 10 network, 27 filesystem) was run on it on 2026-12-03 (run ID `20261203-203513-1347-os0.1.10`): 30 PASS, 1 FAIL (F3_3), 2 EXPECTED, 4 LANDLOCK-LIMITATION, 0 INCONCLUSIVE (see `docs/VERSIONS.md`).

## Automatic analysis

The runner gives every invocation one audit run ID. The analyzer accepts only reports carrying that exact ID, checks every expected test in the selected scope, and writes:

```text
audit-reports/enforcement-audit/latest/LATEST.md
audit-reports/enforcement-audit/latest/LATEST.json
audit-reports/enforcement-audit/run-history/<run-id>/   (analysis.md, analysis.json for that run)
audit-reports/enforcement-audit/latest-by-version/<openshell-version>/LATEST.*   (latest report of each OpenShell version)
audit-reports/enforcement-audit/latest/COMPARISON.md, COMPARISON.json   (written when two or more versions were run)
audit-reports/enforcement-audit/M4-TABLES.xlsx   (the same tables as pasteable Excel sheets; always reflects only the most recently completed run's scope, so run --all last if you want every sheet)
```

Each report starts with a status summary and a "Needs attention" list, then separate Network and Filesystem tables with a short description for every test.

Each domain also has a **no-OpenShell baseline control** (`tests/enforcement-audit/network/run-network-baseline-control.sh`, `tests/enforcement-audit/filesystem/run-filesystem-baseline-control.sh`): the same operations the restrictive suite denies, repeated with no OpenShell sandbox, gateway, or policy involved at all, confirming they would otherwise succeed. Both run automatically as part of the scope they belong to and write their own report; `analyze-results.mjs` adds their results as extra sheets in `M4-TABLES.xlsx`, and — since a denial can only be attributed to OpenShell if the baseline control itself passed — a missing or failed baseline control forces the overall analysis to `INCOMPLETE` rather than being silently decorative.

At the start of every new run, `tests/enforcement-audit/archive-previous-results.mjs` moves all earlier results (raw evidence, signed manifests, and reports) to `archived-results/<previous-run-id>/` (ignored by Git) so the active folders contain only the current run. Nothing is deleted.

Raw evidence is written under `tests/enforcement-audit/network/results/` and/or `tests/enforcement-audit/filesystem/results/`. Signed manifests are written under `evidence-attestations/`.

Run analysis without rerunning the experiments:

```bash
bash tests/enforcement-audit/analyze-results.sh
```

Without `--run-id`, full analysis selects the newest matching network/filesystem pair by report modification time; it never combines unrelated runs. A scoped analysis selects the newest report for that scope. You can select an exact run explicitly with `--run-id ID`.

Windows:

```text
tests\analyze-results.cmd
```

Verify the analyzer itself with portable synthetic fault-injection tests (no Docker or OpenShell required):

```bash
node tests/enforcement-audit/verify-analysis-integrity.mjs
```

Every real audit run also creates a SHA-256 manifest signed with a local Ed25519 key. The first run creates the signing identity under ignored `.local-keys/`; never commit or share the private key. Record the printed public-key fingerprint outside the repository if independent chain-of-custody verification is required (the reference machine's fingerprint is published at <https://gist.github.com/AhmedUZaki/ea3571bb522ee407d4966ff946e3cb9b>).

Verify a transferred run against a separately obtained public key:

```bash
node tests/enforcement-audit/evidence-attestation.mjs verify --run-id RUN_ID --public-key /trusted/path/evidence-public-key.pem
```

Exit codes are stable for local automation and CI:

| Exit code | Meaning |
|---|---|
| `0` | Every measured expectation passed. |
| `1` | At least one measured expectation returned `FAIL`. |
| `2` | Infrastructure failure, missing result, or inconclusive result. |

The overall label is `PASS_WITH_LIMITATIONS` rather than plain `PASS` whenever a measured `LANDLOCK-LIMITATION` is present. Infrastructure failures and unreadable evidence are never inferred to be successful enforcement.

Before producing an overall result, the analyzer verifies the signed evidence manifest and every recorded SHA-256 digest. It also verifies the run ID embedded in each report, rejects duplicate test rows, checks the evidence-complete marker, and requires the corresponding raw logs, origin logs, and policy snapshots. Missing, modified, unsigned, or malformed evidence makes the run `INCOMPLETE` with exit code `2`.

The analyzer treats N01–N06 and F1_1/F2_1/F3_1/F4_1 as the core suite and the remaining N07–N10 and F1_2/F2_2–F2_18/F3_2–F3_3/F4_2–F4_4 as predefined extended robustness tests. It separates enforcement failures from `LANDLOCK-LIMITATION` and `EXPECTED` behavior. Correlated failures are grouped to avoid double counting, but the analyzer does not infer a specific root cause from correlation alone.

The tracked repository contains only `.gitkeep` placeholders in generated-result directories; local runs may populate those ignored directories. Running `run-enforcement-audit.cmd` or `run-enforcement-audit.sh` generates fresh evidence belonging to the current user. Archived evidence under `archived-results/` is historical and is never selected by the analyzer.

## Tier (metamorphic) checks

Separately from the N01–F1_2 enforcement audit above, `run-tier-network-and-filesystem-checks.sh`/`.cmd` runs three metamorphic checks against the real, vendored NemoClaw Restricted/Balanced/Open tier presets (see `docs/CLAIMS.md`, "Policy comparisons", for what each one proves and how):

```bash
bash run-tier-network-and-filesystem-checks.sh                     # network monotonicity + filesystem invariance (no internet)
bash run-tier-network-and-filesystem-checks.sh --live               # also live network reachability (real requests to pypi.org, wttr.in)
```

```text
run-tier-network-and-filesystem-checks.cmd
```

The `.cmd` menu lets you pick which check(s) to run, and (when live reachability is included) which of the 6 tier/destination operations to run — one, several, or all. Flags mirror `run-enforcement-audit.sh`: `--monotonicity-only`, `--invariance-only`, `--live-only`, `--pairs=tier:dest,...` (e.g. `restricted:pypi,open:wttr`), `--openshell-version V` (must already be installed), `--keep-version`. Like `run-enforcement-audit`, this script never downloads an OpenShell version itself; see [Testing other OpenShell versions](#testing-other-openshell-versions) above. Reports are written under `audit-reports/tier-checks/`.

## Reproducing the paper's tables

Table numbers below match the M6 submission (`Ahmed_Chen_Iliiasova_M6/M6.tex`); a few are definitional (no run reproduces them, since they state the methodology itself rather than a measurement) and are marked as such.

| Table | Paper content | How to reproduce |
|---|---|---|
| 1 | Claims formalized as testable predicates | Definitional — see `docs/CLAIMS.md`. |
| 2 | Verdict definitions | Definitional — see `docs/METHODOLOGY.md`; enforced by `tests/enforcement-audit/analyze-results.mjs`. |
| 3 | Verdict counts per OpenShell version (full suite) | `bash choose-openshell-version.sh` (get `0.0.116`, `0.1.9`, `0.1.10`), then `bash run-enforcement-audit.sh --all --openshell-versions 0.0.116,0.1.9,0.1.10 --compare`; read `audit-reports/enforcement-audit/latest/COMPARISON.md`. |
| 4 | Results per domain/family for `0.1.10` | `bash run-enforcement-audit.sh --all --openshell-version 0.1.10`; read `audit-reports/enforcement-audit/latest-by-version/0.1.10/LATEST.md` (or `M4-TABLES.xlsx`). |
| 5 | Version-dependent/scope-limited filesystem tests (F3_1, F3_3, LL rows) | Same `--compare` run as Table 3; read the "Prediction check" table in `COMPARISON.md`. The native-Linux confirmation is the same command run on a Linux host (see `docs/upstream-analysis/truncation-F3_1-F3_3.md`). |
| 6 | Filesystem coverage/bypass rate across network tiers | `bash run-tier-network-and-filesystem-checks.sh --invariance-only`; read the report under `audit-reports/tier-checks/`. |
| 7 | Threat model summary | Definitional — see `docs/METHODOLOGY.md`. |
| 8 | Filesystem fixture design | Definitional — fixture paths are defined in the policy files under `policies/` (see `policies/README.md`) and created by the test setup in `tests/enforcement-audit/filesystem/`. |
| 9 | Stages of one test cycle | Definitional description of `run-enforcement-audit.sh` itself; reproduced by running the main suite (`--all`). |
| 10 | Test space (domains, core tests, robustness probes) | Reproduced by `--network-only` (N01–N10) and/or `--filesystem-only` (F1–F4); see [Runner options](#runner-options). |
| 11 | Baseline vs. permissive-sandbox control | Runs automatically as part of any scoped run; standalone: `bash tests/enforcement-audit/network/run-network-baseline-control.sh` and `bash tests/enforcement-audit/filesystem/run-filesystem-baseline-control.sh`. |
| 12 | The two EXPECTED cases (N08, F2_17) | Included in any `--all` (or `--network-only` + `--filesystem-only`) report. |
| 13 | Pinned software/version matrix | Records this project's reference machine (see `docs/VERSIONS.md`); check your own environment with `bash setup/1-check-environment.sh`. |
| 14 | Network tier monotonicity (destinations per tier) | `bash run-tier-network-and-filesystem-checks.sh --monotonicity-only`. |
| 15 | Live network tier-reachability | `bash run-tier-network-and-filesystem-checks.sh --live --live-only --pairs=restricted:pypi,restricted:wttr,balanced:pypi,balanced:wttr,open:pypi,open:wttr`. |
| 16 | Truncation test raw measurements (F3_1/F3_3, permissive vs. restrictive) | Same `--compare` run as Table 3; read the "Detailed measurements" table in the per-version report for the F3_1/F3_3 rows. |

## Documentation

| Document | Covers |
|---|---|
| [`docs/CLAIMS.md`](docs/CLAIMS.md) | The predefined test expectations per claim, the bounded assurance statement, and claim-to-test coverage. |
| [`docs/METHODOLOGY.md`](docs/METHODOLOGY.md) | Evaluation design, verdict semantics, evidence chain, platform acceptance criteria, and threats to validity. |
| [`docs/VERSIONS.md`](docs/VERSIONS.md) | Reference environment, OpenShell version history, and platform validation status. |
| [`docs/upstream-analysis/truncation-F3_1-F3_3.md`](docs/upstream-analysis/truncation-F3_1-F3_3.md) | The F3_1/F3_3 truncation findings and their upstream root cause. |
| [`policies/README.md`](policies/README.md) | Which test scripts consume which policy file. |
| [`setup/README.md`](setup/README.md) | Environment setup and per-version/per-OS caveats. |
| [`docs/HOW_TO_ADD_NEW_TESTS.md`](docs/HOW_TO_ADD_NEW_TESTS.md) | How to add a new network or filesystem test and wire its ID into the rest of the pipeline. |

## License

MIT, see [`LICENSE`](LICENSE).
