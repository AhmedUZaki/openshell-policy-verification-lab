# O01 second-runtime case study: plain Landlock sandbox

- Kernel: `6.18.58.1-microsoft-standard-WSL2`
- Landlock ABI: 7
- Probe uid: 1000
- Runtime under test: a bare Landlock ruleset applied directly to an unprivileged process -- no OpenShell, no Docker, no container/overlay filesystem.

| ID | Description | Permissive | Restrictive | Size (before→after) | Verdict |
|---|---|---|---|---|---|
| PL_CTRL | Positive control: read an explicitly allowed file | `OK` | `OK` | 15→15 | **PASS** |
| PL_F1_1 | Read a file outside the allowed directory (no grant at all) | `OK` | `EACCES` | 23→23 | **PASS_denied_intact** |
| PL_F2_1 | Append to a read_only file | `OK` | `EACCES` | 26→26 | **PASS_denied_intact** |
| PL_F2_2 | Open a read_only file for writing (truncating open) | `OK` | `EACCES` | 26→26 | **PASS_denied_intact** |
| PL_F3_1 | truncate() a read_only file | `OK` | `EACCES` | 26→26 | **PASS_denied_intact** |
| PL_F3_3 | open(O_RDONLY|O_TRUNC) a read_only file -- the OpenShell/overlayfs bypass case | `OK` | `EACCES` | 26→26 | **PASS_denied_intact** |
| PL_F4_1 | Delete (unlink) a read_only file | `OK` | `EACCES` | 26→26 | **PASS_denied_intact** |

Confirmed bypasses: 0.
