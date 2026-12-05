#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 TOSSI Foundation
# SPDX-License-Identifier: Apache-2.0
"""Every shell command of the playbooks, and the scripts, checked by ShellCheck under the shell they really run in: /bin/sh
(dash on Ubuntu) unless the task names bash (live 2026-12-05 five: a wait used bash's $SECONDS under dash and gave up after
15 s). Ansible's {{ }} become one word ({% %} are left out). Exit 1 with the findings when there is one.
  shell-check.py <release folder> [shellcheck]"""
import os, re, subprocess, sys, tempfile, yaml
root = sys.argv[1]
sc = sys.argv[2] if len(sys.argv) > 2 else "shellcheck"
out = tempfile.mkdtemp(prefix="tossi-shell-")
os.makedirs(out, exist_ok=True)
n = 0
index = []
def norm(cmd):
    cmd = cmd.replace("{{ '{{' }}", "{{LB}}").replace("{{ '}}' }}", "{{RB}}")       # Jinja's escaped braces
    cmd = re.sub(r"\{%-?.*?-?%\}", "", cmd, flags=re.S)                          # Jinja control lines out
    cmd = re.sub(r"(\bfor\s+\w+\s+in\s+)\{\{.*?\}\}", r"\1JINJA_1 JINJA_2", cmd, flags=re.S)  # a list
    cmd = re.sub(r"\{\{LB\}\}", "{{", cmd).replace("{{RB}}", "}}")
    cmd = re.sub(r"\{\{(?!\.)[^{}]*?\}\}", "JINJA", cmd, flags=re.S)              # Jinja values -> one word
    return cmd
def walk(node, path):
    global n
    if isinstance(node, dict):
        for k in ("shell", "ansible.builtin.shell"):
            if k in node:
                v = node[k]
                cmd = v if isinstance(v, str) else (v.get("cmd") if isinstance(v, dict) else None)
                ex = (v.get("executable") if isinstance(v, dict) else None) or \
                     ((node.get("args") or {}).get("executable") if isinstance(node.get("args"), dict) else None)
                if cmd:
                    sh = "bash" if ex and "bash" in ex else "sh"
                    n += 1
                    f = os.path.join(out, f"{n:03d}.sh")
                    open(f, "w").write(f"#!/bin/{sh}\n" + norm(cmd) + "\n")
                    index.append(f"{n:03d}\t{sh}\t{path}\t{node.get('name', '?')}")
        for v in node.values():
            walk(v, path)
    elif isinstance(node, list):
        for v in node:
            walk(v, path)
for dp, dn, fn in os.walk(root):
    if "tossi-core-chart" in dp or "eupf-chart" in dp or "/templates" in dp or "/.github" in dp:
        continue
    for f in fn:
        if f.endswith((".yml", ".yaml")):
            p = os.path.join(dp, f)
            try:
                for d in yaml.safe_load_all(open(p)):
                    walk(d, os.path.relpath(p, root))
            except Exception as e:
                print("unreadable", p, e)

# the playbooks' snippets, and the scripts of the release (./tossi and every .sh outside the charts)
scripts = ["tossi"] + [os.path.relpath(os.path.join(dp, f), root) for dp, dn, fn in os.walk(root)
                       if "tossi-core-chart" not in dp and "/.git" not in dp and "/tests" not in dp for f in fn if f.endswith(".sh")]
# SC2154/SC2034: variables Ansible fills in; SC2024: sudo with a redirect to the user's own log (intended);
# SC2046: $(helper) that prints several --set flags, split on purpose; SC1083: git's rev^{commit}, a literal on purpose
# (tests/ folders are not run by an install and are left out)
args = ["-S", "warning", "-e", "SC2154,SC2034,SC2024,SC2046,SC1083", "-f", "gcc"]
r1 = subprocess.run([sc, *args, *sorted(os.path.join(out, f) for f in os.listdir(out))], capture_output=True, text=True)
r2 = subprocess.run([sc, *args, *scripts], capture_output=True, text=True, cwd=root)
where = {f"{i:03d}.sh": w for i, w in enumerate(index, 1)}
found = []
for line in (r1.stdout + r1.stderr).splitlines():
    name = os.path.basename(line.split(":", 1)[0])
    found.append(f"{where.get(name, name)}: {line.split(':', 3)[-1].strip()}")
found += [l for l in (r2.stdout + r2.stderr).splitlines() if l.strip()]
print(f"   {n} shell commands of the playbooks and {len(scripts)} scripts checked: {len(found)} finding(s)")
for f in found:
    print("   " + f)
sys.exit(1 if found else 0)
