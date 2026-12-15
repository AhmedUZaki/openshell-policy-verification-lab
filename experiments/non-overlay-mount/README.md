# R02: is the F3_3 bypass specific to overlayfs?

The F3_3 finding (`docs/upstream-analysis/truncation-F3_1-F3_3.md`) is that `open(O_RDONLY|O_TRUNC)` on a Landlock-protected `read_only` file returns `EACCES` but still empties the file, because the container's overlayfs copies the file up (creating a zero-length copy) *before* Landlock's truncate check runs and denies the call.

This experiment asks: is that specific to overlayfs's copy-on-write behavior, or would any secondary mount (e.g. a plain bind mount, which does not copy-on-write) trigger the same bypass?

## Method

`landlock_bind_mount_test.py` is a standalone Landlock-only harness — no OpenShell, no Docker. For each case it creates a file, applies a Landlock ruleset granting only `EXECUTE | READ_FILE | READ_DIR` on its directory (the same rights as an OpenShell `read_only` path), and calls `open(O_RDONLY|O_TRUNC)` on the file as an unprivileged user. It compares:

- **plain** — an ordinary directory, no extra mount (negative control).
- **bind** — the same directory bind-mounted (`mount --bind`) elsewhere. A second mount, but not a union/copy-on-write filesystem. This is R02's actual question.
- **overlay-lower** — the file lives only in overlayfs's lower layer (the original F3_3 condition).
- **overlay-upper**, plus `O_WRONLY|O_TRUNC` and `os.truncate()` on the lower file — the same controls as the original overlay-only test, kept for consistency.

## Running it

- Windows, via WSL: `run_test.cmd [runs] [wsl-distro]`
- Linux/macOS/WSL shell directly: `./run_test.sh [runs] [output dir]`

Needs root (to mount filesystems) and a kernel with Landlock ABI >= 3 (6.2+); `sudo` is used automatically when not already root. Results are written under `results/run-<timestamp>/` (`results.csv`, `summary.txt`, `environment.txt`).

## Result (`results/run-20261214-231634/`, kernel 6.18.58.1-microsoft-standard-WSL2, Landlock ABI 7, 5 runs)

| Filesystem | Landlock applied | Result | File size (before→after) |
|---|---|---|---|
| plain | yes | EACCES | 35→35 (intact) |
| **bind** | yes | EACCES | **35→35 (intact)** |
| overlay-lower | yes | EACCES | **35→0 (emptied — the bypass)** |
| overlay-upper | yes | EACCES | 35→35 (intact) |

`bind` behaves identically to `plain` (denied and intact, 5/5 runs) while `overlay-lower` still shows the bypass (denied but emptied, 5/5 runs). A bind mount does not copy-on-write, so this isolates overlayfs's copy-up step as the cause of F3_3, not "any secondary mount."

This result is also recorded in `docs/upstream-analysis/truncation-F3_1-F3_3.md` and cited in the M6 paper's "Confirmed bypass: F3_3" paragraph.
