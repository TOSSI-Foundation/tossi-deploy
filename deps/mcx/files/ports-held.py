#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 TOSSI Foundation
# SPDX-License-Identifier: Apache-2.0
"""ports-held.py <proto/port>... : the processes OUTSIDE Kubernetes that hold these ports on this server.
TOSSI Core MCX's pod takes them on the host's network: one started by hand that still holds one would make the pod fail
to bind. Prints "held: <proto/port> pid <n> <name>" per such holder (none: prints nothing). A process inside a pod
(the MCX pod of an earlier deploy) is not a holder: Recreate stops it before the new pod binds.
"""
import re
import subprocess
import sys


def holders(proto: str) -> dict[int, list[tuple[int, str]]]:
    flag = "-ltnpH" if proto == "tcp" else "-lunpH"
    out = subprocess.run(["ss", flag], capture_output=True, text=True, check=True).stdout
    found: dict[int, list[tuple[int, str]]] = {}
    for line in out.splitlines():
        cols = line.split()
        if len(cols) < 5:
            continue
        port = cols[3].rsplit(":", 1)[-1]
        if not port.isdigit():
            continue
        for name, pid in re.findall(r'\("([^"]+)",pid=(\d+)', line):
            found.setdefault(int(port), []).append((int(pid), name))
    return found


def in_pod(pid: int) -> bool:
    try:
        with open(f"/proc/{pid}/cgroup") as fh:
            return "kubepods" in fh.read()
    except OSError:
        return False


def main(args: list[str]) -> int:
    table = {p: holders(p) for p in ("tcp", "udp")}
    for arg in args:
        proto, port = arg.split("/")
        for pid, name in table[proto].get(int(port), []):
            if not in_pod(pid):
                print(f"held: {arg} pid {pid} {name}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
