#!/usr/bin/env python3
"""Stage-4 delivery probe for X18: stage-4/ is self-contained, stdlib only, with its own provenance.

Static checks on a stage-4 folder (no server, no machine load):
  (a) Dockerfile and RUN.md exist, and the package sits in exposure/ with tests/
  (b) no dependency or vendoring file: requirements*.txt, pyproject.toml, setup.py, Pipfile,
      poetry.lock, or any site-packages / vendor directory
  (c) every import in exposure/ and tests/ is standard library or local to the package
  (d) the Dockerfile installs nothing (no pip, apt or RUN beyond mkdir)
  (e) no source file refers to another stage's folder (stage-1, stage-2, stage-3) or to a path above it
The headless-Chrome dashboard check (T24 / new fields) is a machine run and is not here.

Usage: probe_s4_delivery.py <stage-4 folder>. Exit 0 only if every check passes.
"""
import ast
import os
import re
import sys

STDLIB = set(sys.stdlib_module_names)
LOCAL = {"exposure", "tests"}
BANNED_FILES = ("requirements", "pyproject.toml", "setup.py", "setup.cfg", "Pipfile", "poetry.lock")
BANNED_DIRS = ("site-packages", "vendor", "third_party")


def py_files(root, sub):
    for dirpath, _, names in os.walk(os.path.join(root, sub)):
        for n in names:
            if n.endswith(".py"):
                yield os.path.join(dirpath, n)


def imports(path):
    tree = ast.parse(open(path, encoding="utf-8").read(), path)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                yield a.name.split(".")[0]
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            yield node.module.split(".")[0]


def main():
    root = os.path.abspath(sys.argv[1])
    results = []

    def check(name, ok, detail=""):
        results.append(ok)
        print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  [{detail}]"))

    present = {n for n in os.listdir(root)}
    check("(a) Dockerfile and RUN.md present", {"Dockerfile", "RUN.md"} <= present, str(sorted(present)))
    check("(a) exposure/ and tests/ present", {"exposure", "tests"} <= present, str(sorted(present)))

    banned = [n for n in present if n.startswith(BANNED_FILES) or n in BANNED_FILES]
    for dirpath, dirs, _ in os.walk(root):
        banned += [os.path.join(dirpath, d) for d in dirs if d in BANNED_DIRS]
    check("(b) no dependency or vendoring file", not banned, str(banned))

    local = LOCAL | {os.path.splitext(n)[0] for n in os.listdir(os.path.join(root, "tests")) if n.endswith(".py")}
    bad = []
    for sub in ("exposure", "tests"):
        for f in py_files(root, sub):
            for mod in imports(f):
                if mod not in STDLIB and mod not in local:
                    bad.append(f"{os.path.relpath(f, root)} imports {mod}")
    check("(c) imports are stdlib or local only", not bad, "; ".join(bad[:10]))

    docker = open(os.path.join(root, "Dockerfile"), encoding="utf-8").read()
    runs = [l.strip() for l in docker.splitlines() if l.strip().startswith("RUN ")]
    installs = [l for l in runs if re.search(r"pip|apt|install|curl|wget", l)]
    check("(d) Dockerfile installs nothing", not installs, str(installs))

    refs = []
    for sub in ("exposure", "tests"):
        for f in py_files(root, sub):
            text = open(f, encoding="utf-8").read()
            for m in re.finditer(r"(\.\./|stage-[123]/|/stage-[123]\b|open\([^)]*stage-[123])", text):
                refs.append(f"{os.path.relpath(f, root)}: {m.group(0)}")
    check("(e) no reference to another stage's folder", not refs, "; ".join(refs[:10]))

    ok = all(results)
    print(f"DELIVERY {'PASS' if ok else 'FAIL'} {sum(results)}/{len(results)}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
