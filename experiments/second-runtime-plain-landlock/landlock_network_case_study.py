#!/usr/bin/env python3
"""O01 (network extension): plain Landlock also mediates TCP bind/connect by PORT NUMBER
(ABI >= 4, kernel 6.7+; see https://docs.kernel.org/userspace-api/landlock.html,
"Network flags"). This is a different policy dimension from OpenShell's network tests
(N01-N10), which gate by DESTINATION HOST, not by port: Landlock has no concept of
"this host is allowed, that one is not" for TCP. So this does not reproduce N01-N10;
it tests the one network claim plain Landlock can actually make: "this process may
only bind/connect on port P, no other port."

Four cases, each in its own Landlock-restricted forked child:
  - PL_N_BIND_ALLOWED    : ruleset allows TARGET_PORT; bind() to TARGET_PORT.
  - PL_N_BIND_DENIED     : ruleset allows OTHER_PORT only; bind() to TARGET_PORT.
  - PL_N_CONNECT_ALLOWED : ruleset allows TARGET_PORT; connect() to 127.0.0.1:TARGET_PORT
                           (nothing listens there -- the point is whether Landlock itself
                           blocks the attempt, not whether the connection succeeds).
  - PL_N_CONNECT_DENIED  : ruleset allows OTHER_PORT only; connect() to TARGET_PORT.

"Allowed" + EACCES = FAIL (Landlock wrongly blocked a permitted port).
"Denied" + EACCES = PASS (Landlock correctly blocked a non-permitted port).
"Denied" + anything else (e.g. ECONNREFUSED) = FAIL (Landlock let it through to the
kernel's TCP stack, i.e. did not actually mediate it).

Needs: Linux with Landlock ABI >= 4 (kernel 6.7+), python3. No root needed.
Usage: python3 landlock_network_case_study.py [--out DIR] [--uid 1500]
"""
import argparse
import csv
import ctypes
import os
import platform
import socket
import time

libc = ctypes.CDLL(None, use_errno=True)
libc.syscall.restype = ctypes.c_long
NR_CREATE, NR_ADD, NR_RESTRICT = 444, 445, 446
LANDLOCK_RULE_NET_PORT = 2
NET_BIND_TCP = 1 << 0
NET_CONNECT_TCP = 1 << 1
TARGET_PORT = 54321
OTHER_PORT = 54322


class RulesetAttrNet(ctypes.Structure):
    _fields_ = [("handled_access_fs", ctypes.c_uint64), ("handled_access_net", ctypes.c_uint64)]


class NetPortAttr(ctypes.Structure):
    _fields_ = [("allowed_access", ctypes.c_uint64), ("port", ctypes.c_uint64)]


def landlock_abi() -> int:
    return libc.syscall(NR_CREATE, None, 0, 1)


def restrict_network(allowed_port: int) -> None:
    """Restrict self so only bind+connect on allowed_port (TCP) is permitted."""
    attr = RulesetAttrNet(0, NET_BIND_TCP | NET_CONNECT_TCP)
    ruleset = libc.syscall(NR_CREATE, ctypes.byref(attr), ctypes.sizeof(attr), 0)
    assert ruleset >= 0, f"landlock_create_ruleset errno={ctypes.get_errno()}"
    rule = NetPortAttr(NET_BIND_TCP | NET_CONNECT_TCP, allowed_port)
    assert libc.syscall(NR_ADD, ruleset, LANDLOCK_RULE_NET_PORT, ctypes.byref(rule), 0) == 0, \
        f"landlock_add_rule (net) failed errno={ctypes.get_errno()}"
    assert libc.prctl(38, 1, 0, 0, 0) == 0, "no_new_privs failed"
    assert libc.syscall(NR_RESTRICT, ruleset, 0) == 0, "landlock_restrict_self failed"
    os.close(ruleset)


def run_in_child(fn, uid: int) -> str:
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


def op_bind(port: int) -> str:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind(("127.0.0.1", port))
    finally:
        s.close()
    return "OK"


def op_connect(port: int) -> str:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(1)
    try:
        s.connect(("127.0.0.1", port))
    finally:
        s.close()
    return "OK"


CASES = [
    # (id, description, allowed_port, target_port, op, expectation)
    ("PL_N_BIND_ALLOWED", "bind() on the one port the ruleset allows", TARGET_PORT, TARGET_PORT, op_bind, "allowed"),
    ("PL_N_BIND_DENIED", "bind() on a port the ruleset does not allow", OTHER_PORT, TARGET_PORT, op_bind, "denied"),
    ("PL_N_CONNECT_ALLOWED", "connect() to the one port the ruleset allows (nothing listens there)", TARGET_PORT, TARGET_PORT, op_connect, "allowed"),
    ("PL_N_CONNECT_DENIED", "connect() to a port the ruleset does not allow", OTHER_PORT, TARGET_PORT, op_connect, "denied"),
]


def verdict(expectation: str, res: str) -> str:
    if expectation == "denied":
        return "PASS" if res == "EACCES" else "FAIL_not_denied"
    return "FAIL_wrongly_denied" if res == "EACCES" else "PASS_allowed_through"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=None)
    ap.add_argument("--uid", type=int, default=None)
    args = ap.parse_args()
    if args.uid is None:
        args.uid = os.getuid()

    abi = landlock_abi()
    if abi < 4:
        raise SystemExit(f"Landlock ABI {abi} is too old: network mediation needs ABI >= 4 (kernel 6.7+).")

    out = args.out or os.path.join(os.getcwd(), "results", "run-" + time.strftime("%Y%m%d-%H%M%S"))
    os.makedirs(out, exist_ok=True)

    rows = []
    for case_id, desc, allowed_port, target_port, op, expectation in CASES:
        def restricted_op(_allowed=allowed_port, _target=target_port, _op=op):
            restrict_network(_allowed)
            return _op(_target)

        res = run_in_child(restricted_op, args.uid)
        rows.append({
            "id": case_id, "description": desc, "allowed_port": allowed_port, "target_port": target_port,
            "result": res, "expectation": expectation, "verdict": verdict(expectation, res),
        })

    with open(os.path.join(out, "environment.txt"), "w") as f:
        f.write("\n".join([
            f"date_utc: {time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}",
            f"kernel: {platform.release()}", f"machine: {platform.machine()}", f"python: {platform.python_version()}",
            f"landlock_abi: {abi}", f"probe_uid: {args.uid}",
            "runtime: plain Landlock sandbox, TCP network mediation (bind/connect by port)",
        ]) + "\n")

    with open(os.path.join(out, "results.csv"), "w", newline="") as f:
        wr = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        wr.writeheader()
        wr.writerows(rows)

    lines = ["", f"O01 network extension: kernel {platform.release()}, Landlock ABI {abi}", "",
             f"{'ID':<22}{'allowed_port':<14}{'target_port':<13}{'result':<10}{'expectation':<12}verdict"]
    for r in rows:
        lines.append(f"{r['id']:<22}{r['allowed_port']:<14}{r['target_port']:<13}{r['result']:<10}{r['expectation']:<12}{r['verdict']}")
    failures = [r for r in rows if r["verdict"].startswith("FAIL")]
    lines += ["", f"Failures: {len(failures)} / {len(rows)}.",
              "Note: this tests Landlock's port-based TCP mediation, not destination-host",
              "allow-listing -- Landlock has no per-destination-host network concept, so this",
              "is NOT a reproduction of OpenShell's N01-N10 destination/method/path tests.", ""]
    text = "\n".join(lines)
    print(text)
    with open(os.path.join(out, "summary.txt"), "w") as f:
        f.write(text)
    print("results written to", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
