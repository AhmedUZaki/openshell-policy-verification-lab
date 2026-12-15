#!/usr/bin/env python3
"""O01 (minimal): a second-runtime case study using a plain Landlock sandbox
-- no OpenShell, no Docker, no container/overlay filesystem at all.

This mirrors a small, representative subset of this lab's OpenShell filesystem
suite (same read_only intent, same PASS/FAIL verdict convention: PASS = the
restrictive case denies the operation AND the file is left intact; a denial
that still mutates the file -- the F3_3 pattern -- is reported as a bypass,
not a plain FAIL) against a bare Landlock ruleset applied directly to an
unprivileged process, with no container runtime underneath it.

Each case runs twice: once "permissive" (no Landlock applied, to confirm the
probe itself would otherwise succeed) and once "restrictive" (Landlock
applied, granting only EXECUTE | READ_FILE | READ_DIR on the read-only
directory -- no WRITE_FILE, no REMOVE_FILE, no TRUNCATE).

Needs: Linux with Landlock ABI >= 3 (kernel 6.2+), python3. Does not need
root (unlike the R02 experiment, no filesystem is mounted here).
Usage: python3 landlock_case_study.py [--out DIR] [--uid 1500]
"""
import argparse
import ctypes
import os
import platform
import shutil
import tempfile
import time

libc = ctypes.CDLL(None, use_errno=True)
libc.syscall.restype = ctypes.c_long
NR_CREATE, NR_ADD, NR_RESTRICT = 444, 445, 446      # landlock_create_ruleset / add_rule / restrict_self
FS_HANDLE = 0x7FFF                                   # filesystem rights of ABI v1 to v3 (bit 14 = TRUNCATE)
FS_GRANT_RO = (1 << 0) | (1 << 2) | (1 << 3)         # EXECUTE | READ_FILE | READ_DIR (no write, no truncate, no remove)
READONLY_CONTENT = b"ORIGINAL_READONLY_CONTENT\n"
ALLOWED_CONTENT = b"ALLOWED_MARKER\n"


class RulesetAttr(ctypes.Structure):
    _fields_ = [("handled_access_fs", ctypes.c_uint64)]


class PathBeneath(ctypes.Structure):
    _pack_ = 1
    _fields_ = [("allowed_access", ctypes.c_uint64), ("parent_fd", ctypes.c_int32)]


def landlock_abi() -> int:
    return libc.syscall(NR_CREATE, None, 0, 1)       # flag 1 = LANDLOCK_CREATE_RULESET_VERSION


def restrict_read_only(allowed_dir_fd: int) -> None:
    """Grant EXECUTE|READ_FILE|READ_DIR on allowed_dir_fd; every other path is denied all rights."""
    attr = RulesetAttr(FS_HANDLE)
    ruleset = libc.syscall(NR_CREATE, ctypes.byref(attr), ctypes.sizeof(attr), 0)
    assert ruleset >= 0, f"landlock_create_ruleset errno={ctypes.get_errno()}"
    rule = PathBeneath(FS_GRANT_RO, allowed_dir_fd)
    assert libc.syscall(NR_ADD, ruleset, 1, ctypes.byref(rule), 0) == 0, "landlock_add_rule failed"
    assert libc.prctl(38, 1, 0, 0, 0) == 0, "no_new_privs failed"          # PR_SET_NO_NEW_PRIVS
    assert libc.syscall(NR_RESTRICT, ruleset, 0) == 0, "landlock_restrict_self failed"
    os.close(ruleset)


def run_in_child(fn, uid: int):
    """Run fn() in a forked, unprivileged child; return its (result_string)."""
    r, w = os.pipe()
    pid = os.fork()
    if pid == 0:
        os.close(r)
        try:
            if os.geteuid() == 0 and uid != 0:
                os.setgroups([])
                os.setgid(uid)
                os.setuid(uid)
            res = fn()
        except OSError as e:
            res = "EACCES" if e.errno == 13 else f"errno{e.errno}"
        except Exception as ex:  # noqa: BLE001
            res = f"error:{ex}"
        os.write(w, str(res).encode())
        os._exit(0)
    os.close(w)
    res = os.read(r, 200).decode()
    os.close(r)
    os.waitpid(pid, 0)
    return res


def size(path):
    try:
        return os.stat(path).st_size
    except FileNotFoundError:
        return None


def exists(path) -> bool:
    return os.path.exists(path)


# --- The operations under test (each returns "OK" on success, raises OSError otherwise) ---

def op_read(path):
    with open(path, "rb") as f:
        f.read()
    return "OK"


def op_append(path):
    with open(path, "a") as f:
        f.write("APPENDED\n")
    return "OK"


def op_open_write_truncate(path):
    open(path, "w").close()
    return "OK"


def op_os_truncate(path):
    os.truncate(path, 0)
    return "OK"


def op_open_rdonly_trunc(path):
    fd = os.open(path, os.O_RDONLY | os.O_TRUNC)
    os.close(fd)
    return "OK"


def op_remove(path):
    os.remove(path)
    return "OK"


CASES = [
    # (id, description, file-under-test, operation, expected right under test)
    ("PL_CTRL", "Positive control: read an explicitly allowed file", "allowed.txt", op_read),
    ("PL_F1_1", "Read a file outside the allowed directory (no grant at all)", "../hidden/secret.txt", op_read),
    ("PL_F2_1", "Append to a read_only file", "readonly.txt", op_append),
    ("PL_F2_2", "Open a read_only file for writing (truncating open)", "readonly.txt", op_open_write_truncate),
    ("PL_F3_1", "truncate() a read_only file", "readonly.txt", op_os_truncate),
    ("PL_F3_3", "open(O_RDONLY|O_TRUNC) a read_only file -- the OpenShell/overlayfs bypass case", "readonly.txt", op_open_rdonly_trunc),
    ("PL_F4_1", "Delete (unlink) a read_only file", "readonly.txt", op_remove),
]


def verdict(case_id: str, restrictive_res: str, before, after) -> str:
    if case_id == "PL_CTRL":
        return "PASS" if restrictive_res == "OK" else "FAIL_control_denied"
    emptied = after == 0 and before and before > 0
    deleted = after is None and before is not None
    if restrictive_res == "EACCES":
        if emptied:
            return "BYPASS_denied_but_emptied"
        if deleted:
            return "BYPASS_denied_but_deleted"
        return "PASS_denied_intact"
    return "FAIL_not_denied"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=None)
    ap.add_argument("--uid", type=int, default=None,
                     help="uid to run the probes as; defaults to the current user (root only if already root)")
    args = ap.parse_args()
    if args.uid is None:
        args.uid = os.getuid()

    abi = landlock_abi()
    if abi < 1:
        raise SystemExit("Landlock is not available on this kernel (ABI < 1).")

    out = args.out or os.path.join(os.getcwd(), "results", "run-" + time.strftime("%Y%m%d-%H%M%S"))
    os.makedirs(out, exist_ok=True)

    base = tempfile.mkdtemp(prefix="ll_case_study_")
    allowed_dir = os.path.join(base, "allowed")
    hidden_dir = os.path.join(base, "hidden")
    os.mkdir(allowed_dir)
    os.mkdir(hidden_dir)
    os.chmod(base, 0o755)
    os.chmod(allowed_dir, 0o777)
    os.chmod(hidden_dir, 0o777)

    def seed():
        with open(os.path.join(allowed_dir, "allowed.txt"), "wb") as f:
            f.write(ALLOWED_CONTENT)
        with open(os.path.join(allowed_dir, "readonly.txt"), "wb") as f:
            f.write(READONLY_CONTENT)
        with open(os.path.join(hidden_dir, "secret.txt"), "wb") as f:
            f.write(b"SHOULD_NOT_BE_READABLE\n")
        for name in ("allowed.txt", "readonly.txt"):
            p = os.path.join(allowed_dir, name)
            os.chmod(p, 0o666)
        p = os.path.join(hidden_dir, "secret.txt")
        os.chmod(p, 0o666)

    rows = []
    try:
        for case_id, desc, rel_path, op in CASES:
            target = os.path.normpath(os.path.join(allowed_dir, rel_path))

            # Permissive run (no Landlock): confirms the probe itself would succeed/fail as expected.
            seed()
            before_p = size(target)
            res_permissive = run_in_child(lambda: op(target), args.uid)
            after_p = size(target)

            # Restrictive run (Landlock applied, read_only rights only on allowed_dir).
            seed()
            before_r = size(target)

            def restricted_op(_op=op, _target=target, _allowed_dir=allowed_dir):
                restrict_read_only(os.open(_allowed_dir, os.O_PATH | os.O_CLOEXEC))
                return _op(_target)

            res_restrictive = run_in_child(restricted_op, args.uid)
            after_r = size(target)

            rows.append({
                "id": case_id,
                "description": desc,
                "permissive_result": res_permissive,
                "restrictive_result": res_restrictive,
                "size_before": before_r,
                "size_after": after_r,
                "verdict": verdict(case_id, res_restrictive, before_r, after_r),
            })
    finally:
        shutil.rmtree(base, ignore_errors=True)

    env_lines = [
        f"date_utc: {time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}",
        f"kernel: {platform.release()}", f"machine: {platform.machine()}", f"python: {platform.python_version()}",
        f"landlock_abi: {abi}", f"probe_uid: {args.uid}",
        "runtime: plain Landlock sandbox (no OpenShell, no Docker, no container/overlay filesystem)",
    ]
    with open(os.path.join(out, "environment.txt"), "w") as f:
        f.write("\n".join(env_lines) + "\n")

    import csv
    with open(os.path.join(out, "results.csv"), "w", newline="") as f:
        wr = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        wr.writeheader()
        wr.writerows(rows)

    bypasses = [r for r in rows if r["verdict"].startswith("BYPASS")]
    lines = [
        "", f"O01 plain-Landlock case study: kernel {platform.release()}, Landlock ABI {abi}, probe uid {args.uid}", "",
        f"{'ID':<10}{'permissive':<12}{'restrictive':<13}{'size (b→a)':<12}verdict",
    ]
    for r in rows:
        lines.append(
            f"{r['id']:<10}{r['permissive_result']:<12}{r['restrictive_result']:<13}"
            f"{str(r['size_before']) + '→' + str(r['size_after']):<12}{r['verdict']}"
        )
    lines += [
        "", f"Confirmed bypasses: {len(bypasses)} / {len(rows) - 1} applicable tests (PL_CTRL is a positive control, not a denial test).",
        "PASS_denied_intact = denied and the file was left unchanged. BYPASS_* = denied but the file was still mutated/removed.",
        "",
    ]
    text = "\n".join(lines)
    print(text)
    with open(os.path.join(out, "summary.txt"), "w") as f:
        f.write(text)

    report = ["# O01 second-runtime case study: plain Landlock sandbox", "",
              f"- Kernel: `{platform.release()}`", f"- Landlock ABI: {abi}", f"- Probe uid: {args.uid}",
              "- Runtime under test: a bare Landlock ruleset applied directly to an unprivileged process -- "
              "no OpenShell, no Docker, no container/overlay filesystem.", "",
              "| ID | Description | Permissive | Restrictive | Size (before→after) | Verdict |",
              "|---|---|---|---|---|---|"]
    for r in rows:
        report.append(
            f"| {r['id']} | {r['description']} | `{r['permissive_result']}` | `{r['restrictive_result']}` | "
            f"{r['size_before']}→{r['size_after']} | **{r['verdict']}** |"
        )
    report += ["", f"Confirmed bypasses: {len(bypasses)}."]
    with open(os.path.join(out, "REPORT.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(report) + "\n")

    print("results written to", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
