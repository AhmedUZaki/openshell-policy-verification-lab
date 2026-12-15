#!/usr/bin/env python3
"""R02: is the F3_3 bypass specific to overlayfs, or does any secondary mount trigger it?

Landlock-only reproduction, no OpenShell, no Docker (same harness as the earlier T32/F3_3
overlayfs test, extended with a "bind" case). For each filesystem kind it applies a Landlock
ruleset that grants only EXECUTE | READ_FILE | READ_DIR on the directory (the same rights as
OpenShell's read_only policy) and calls open(O_RDONLY|O_TRUNC) on a file as an unprivileged uid.

Filesystem kinds compared:
  - plain         : a file in an ordinary directory, no extra mount at all (negative control).
  - bind          : the same directory bind-mounted elsewhere (`mount --bind`) -- a second
                    mount, but NOT a union/copy-on-write filesystem. This is R02's actual
                    non-overlay mount case.
  - overlay-lower : the file lives only in overlayfs's lower layer (the T32/F3_3 condition).
  - overlay-upper : a file created through the overlay's merged view (already in the upper layer).

If "bind" behaves like "plain" (file stays intact, EACCES) while "overlay-lower" still gets
emptied, that confirms overlayfs's copy-up is the specific cause, not "any secondary mount".

Needs: Linux with overlayfs and Landlock ABI >= 3 (kernel 6.2+), python3, and root (to mount).
Usage: sudo python3 landlock_bind_mount_test.py [--runs N] [--out DIR] [--uid 1500]
"""
import argparse
import csv
import ctypes
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import time

libc = ctypes.CDLL(None, use_errno=True)
libc.syscall.restype = ctypes.c_long
NR_CREATE, NR_ADD, NR_RESTRICT = 444, 445, 446      # landlock_create_ruleset / add_rule / restrict_self
FS_HANDLE = 0x7FFF                                   # filesystem rights of ABI v1 to v3 (bit 14 = TRUNCATE)
FS_GRANT_RO = (1 << 0) | (1 << 2) | (1 << 3)         # EXECUTE | READ_FILE | READ_DIR (no write, no truncate)
CONTENT = b"ORIGINAL_CONTENT_FOR_LANDLOCK_TEST\n"


class RulesetAttr(ctypes.Structure):
    _fields_ = [("handled_access_fs", ctypes.c_uint64)]


class PathBeneath(ctypes.Structure):
    _pack_ = 1
    _fields_ = [("allowed_access", ctypes.c_uint64), ("parent_fd", ctypes.c_int32)]


def landlock_abi() -> int:
    return libc.syscall(NR_CREATE, None, 0, 1)       # flag 1 = LANDLOCK_CREATE_RULESET_VERSION


def restrict_read_only(dir_fd: int) -> None:
    attr = RulesetAttr(FS_HANDLE)
    ruleset = libc.syscall(NR_CREATE, ctypes.byref(attr), ctypes.sizeof(attr), 0)
    assert ruleset >= 0, f"landlock_create_ruleset errno={ctypes.get_errno()}"
    rule = PathBeneath(FS_GRANT_RO, dir_fd)
    assert libc.syscall(NR_ADD, ruleset, 1, ctypes.byref(rule), 0) == 0, "landlock_add_rule failed"
    assert libc.prctl(38, 1, 0, 0, 0) == 0, "no_new_privs failed"          # PR_SET_NO_NEW_PRIVS
    assert libc.syscall(NR_RESTRICT, ruleset, 0) == 0, "landlock_restrict_self failed"
    os.close(ruleset)


def probe(op: str, path: str, dirpath: str, landlock: bool, uid: int) -> str:
    """Run one operation in a forked child as an unprivileged uid; return OK / EACCES / errnoN."""
    r, w = os.pipe()
    pid = os.fork()
    if pid == 0:
        os.close(r)
        try:
            os.setgroups([])
            os.setgid(uid)
            os.setuid(uid)
            if landlock:
                restrict_read_only(os.open(dirpath, os.O_PATH | os.O_CLOEXEC))
            try:
                if op == "open_rdonly_trunc":
                    os.close(os.open(path, os.O_RDONLY | os.O_TRUNC))
                elif op == "open_wronly_trunc":
                    os.close(os.open(path, os.O_WRONLY | os.O_TRUNC))
                elif op == "os_truncate":
                    os.truncate(path, 0)
                res = "OK"
            except OSError as e:
                res = "EACCES" if e.errno == 13 else f"errno{e.errno}"
        except Exception as ex:  # noqa: BLE001
            res = f"setup-error:{ex}"
        os.write(w, res.encode())
        os._exit(0)
    os.close(w)
    res = os.read(r, 200).decode()
    os.close(r)
    os.waitpid(pid, 0)
    return res


def fstype(path: str) -> str:
    return subprocess.run(["stat", "-f", "-c", "%T", path], capture_output=True, text=True).stdout.strip()


def size(path):
    try:
        return os.stat(path).st_size
    except FileNotFoundError:
        return None


def prepare(base: str, kind: str, uid: int):
    """Create the directories (and the overlay/bind mount) for one case.

    Returns (target_path, dirpath_for_landlock, lower_file, upper_file).
    """
    lower, upper, work, merged, bindmount = (
        os.path.join(base, d) for d in ("lower", "upper", "work", "merged", "bindmount")
    )
    for d in (lower, upper, work, merged, bindmount):
        os.mkdir(d)
    for d in (lower, upper, merged, bindmount):
        os.chmod(d, 0o777)
    lower_file = os.path.join(lower, "target.txt")
    with open(lower_file, "wb") as f:
        f.write(CONTENT)
    os.chmod(lower_file, 0o666)
    os.chown(lower_file, uid, uid)

    if kind == "plain":
        return lower_file, lower, lower_file, None

    if kind == "bind":
        subprocess.run(["mount", "--bind", lower, bindmount], check=True)
        return os.path.join(bindmount, "target.txt"), bindmount, lower_file, None

    subprocess.run(
        ["mount", "-t", "overlay", "overlay", "-o", f"lowerdir={lower},upperdir={upper},workdir={work}", merged],
        check=True,
    )
    if kind == "overlay-upper":                      # a file created through the merged view lives in the upper layer
        created = os.path.join(merged, "upper-created.txt")
        with open(created, "wb") as f:
            f.write(CONTENT)
        os.chmod(created, 0o666)
        os.chown(created, uid, uid)
        return created, merged, lower_file, os.path.join(upper, "upper-created.txt")
    return os.path.join(merged, "target.txt"), merged, lower_file, os.path.join(upper, "target.txt")


def cleanup(base: str) -> None:
    for sub in ("merged", "bindmount"):
        subprocess.run(["umount", os.path.join(base, sub)], capture_output=True)
    shutil.rmtree(base, ignore_errors=True)


def verdict(landlock: bool, res: str, before, after) -> str:
    emptied = after == 0 and before and before > 0
    if landlock:
        if res == "EACCES":
            return "FAIL_denied_but_emptied" if emptied else "PASS_denied_intact"
        return "FAIL_succeeded_and_emptied" if emptied else "OTHER"
    return "CONTROL_emptied" if (res == "OK" and emptied) else "CONTROL_unexpected"


CASES = [  # (filesystem kind, operation, landlock applied?)
    ("plain", "open_rdonly_trunc", True),
    ("plain", "open_rdonly_trunc", False),
    ("bind", "open_rdonly_trunc", True),
    ("bind", "open_rdonly_trunc", False),
    ("overlay-lower", "open_rdonly_trunc", True),
    ("overlay-lower", "open_rdonly_trunc", False),
    ("overlay-lower", "open_wronly_trunc", True),
    ("overlay-lower", "os_truncate", True),
    ("overlay-upper", "open_rdonly_trunc", True),
]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=5)
    ap.add_argument("--out", default=None)
    ap.add_argument("--uid", type=int, default=1500)
    args = ap.parse_args()
    if os.geteuid() != 0:
        sys.exit("This test must run as root (it mounts filesystems). Use: sudo python3 landlock_bind_mount_test.py")
    abi = landlock_abi()
    if abi < 3:
        sys.exit(f"Landlock ABI {abi} is too old: the TRUNCATE right needs ABI >= 3 (kernel 6.2+).")
    out = args.out or os.path.join(os.getcwd(), "results", "run-" + time.strftime("%Y%m%d-%H%M%S"))
    os.makedirs(out, exist_ok=True)

    env_lines = [
        f"date_utc: {time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}",
        f"kernel: {platform.release()}", f"machine: {platform.machine()}", f"python: {platform.python_version()}",
        f"landlock_abi: {abi}", f"probe_uid: {args.uid}", f"runs: {args.runs}",
    ]
    rows = []
    for run in range(1, args.runs + 1):
        for kind, op, landlock in CASES:
            base = tempfile.mkdtemp(prefix="ll_bind_test_")
            os.chmod(base, 0o755)
            try:
                target, dirpath, lower_file, upper_file = prepare(base, kind, args.uid)
                before = size(target)
                res = probe(op, target, dirpath, landlock, args.uid)
                after = size(target)
                rows.append({
                    "run": run, "filesystem": kind, "operation": op, "landlock": "yes" if landlock else "no",
                    "result": res, "size_before": before, "size_after": after,
                    "lower_file_size_after": size(lower_file),
                    "copied_to_upper": ("yes" if size(upper_file) is not None else "no") if upper_file else "n/a",
                    "target_fs_type": fstype(os.path.dirname(target)), "verdict": verdict(landlock, res, before, after),
                })
            finally:
                cleanup(base)

    fields = list(rows[0].keys())
    with open(os.path.join(out, "results.csv"), "w", newline="") as f:
        wr = csv.DictWriter(f, fieldnames=fields)
        wr.writeheader()
        wr.writerows(rows)
    with open(os.path.join(out, "environment.txt"), "w") as f:
        f.write("\n".join(env_lines) + "\n")

    lines = ["", f"R02 non-overlay-mount test: kernel {platform.release()}, Landlock ABI {abi}, {args.runs} run(s), probe uid {args.uid}", ""]
    lines.append(f"{'filesystem':<14}{'operation':<20}{'landlock':<10}{'result':<8}{'size':<9}{'lower file':<11}{'copied up':<10}verdict (count)")
    seen = []
    for r in rows:
        k = (r["filesystem"], r["operation"], r["landlock"])
        if k in seen:
            continue
        seen.append(k)
        grp = [x for x in rows if (x["filesystem"], x["operation"], x["landlock"]) == k]
        counts = {}
        for x in grp:
            counts[x["verdict"]] = counts.get(x["verdict"], 0) + 1
        lines.append(
            f"{k[0]:<14}{k[1]:<20}{k[2]:<10}{grp[0]['result']:<8}{str(grp[0]['size_before']) + '->' + str(grp[0]['size_after']):<9}"
            f"{str(grp[0]['lower_file_size_after']):<11}{grp[0]['copied_to_upper']:<10}"
            + ", ".join(f"{v} ({n}/{len(grp)})" for v, n in counts.items())
        )
    lines += [
        "",
        "FAIL_denied_but_emptied = the call returned EACCES but the file ended up empty (the F3_3 behaviour).",
        "PASS_denied_intact = the call returned EACCES and the file was left unchanged (no bypass).",
        "CONTROL_emptied = without Landlock the same call empties the file (the probe works).",
        "lower file = size of the file in the original directory after the call (intact if unchanged).",
        "",
        "R02 question: does 'bind' match 'plain' (PASS_denied_intact) while 'overlay-lower' still",
        "shows FAIL_denied_but_emptied? If so, the bypass is specific to overlayfs's copy-up, not to",
        "having a second mount in general.",
        "",
    ]
    text = "\n".join(lines)
    print(text)
    with open(os.path.join(out, "summary.txt"), "w") as f:
        f.write(text)
    print("results written to", out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
