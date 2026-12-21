#!/usr/bin/env python3
"""Independent reference for stage-2 version text and order, written from stage-2.md only.

Stdlib only. Not the service's code: used by probe_s2_versions.py to build expectations.
parse(eco, text) -> comparable key, or None when text is not a version of eco (or > 64 chars).
same(eco, a, b) and older(eco, a, b) use keys only.
Run `python3 oracle_s2.py` for self-tests against the spec examples.
"""
import re
import sys

ECOSYSTEMS = ("crane", "heron", "plain", "wren")
NUM = r"(?:0|[1-9][0-9]{0,8})"
IDENT_WREN = r"[0-9A-Za-z-]+"
PLAIN_RE = re.compile(rf"^({NUM})\.({NUM})\.({NUM})$")
WREN_RE = re.compile(
    rf"^({NUM})\.({NUM})\.({NUM})(?:-({IDENT_WREN}(?:\.{IDENT_WREN})*))?(?:\+({IDENT_WREN}(?:\.{IDENT_WREN})*))?$")
HERON_RE = re.compile(
    rf"^(?:({NUM})!)?({NUM}(?:\.{NUM}){{0,4}})(?:(a|b|rc)({NUM})|\.(post|dev)({NUM}))?$")
CRANE_RE = re.compile(rf"^(?:({NUM}):)?(\d[0-9A-Za-z.+~]*)(?:-([0-9A-Za-z.+~]+))?$")


def _digit_runs_ok(s):
    return all(len(r) <= 9 for r in re.findall(r"[0-9]+", s))


def _split_runs(s):
    """Alternating runs: (nondigit str, digit int), starting with a nondigit run (maybe empty)."""
    runs = []
    i = 0
    while i < len(s) or not runs:
        j = i
        while j < len(s) and not s[j].isdigit():
            j += 1
        k = j
        while k < len(s) and s[k].isdigit():
            k += 1
        runs.append((s[i:j], int(s[j:k]) if k > j else 0))
        i = k
        if i >= len(s):
            break
    return runs


def _char_key(c):
    if c == "~":
        return (0, "")
    if c == ".":
        return (3, "")
    if c == "+":
        return (4, "")
    return (2, c)


def _cmp_nondigit(a, b):
    n = max(len(a), len(b))
    for i in range(n):
        ka = _char_key(a[i]) if i < len(a) else (1, "")
        kb = _char_key(b[i]) if i < len(b) else (1, "")
        if ka != kb:
            return -1 if ka < kb else 1
    return 0


def _cmp_runs(a, b):
    n = max(len(a), len(b))
    for i in range(n):
        na, da = a[i] if i < len(a) else ("", 0)
        nb, db = b[i] if i < len(b) else ("", 0)
        c = _cmp_nondigit(na, nb)
        if c:
            return c
        if da != db:
            return -1 if da < db else 1
    return 0


class CraneKey:
    def __init__(self, epoch, upstream, rev):
        self.epoch, self.upstream, self.rev = epoch, upstream, rev

    def _cmp(self, other):
        if self.epoch != other.epoch:
            return -1 if self.epoch < other.epoch else 1
        c = _cmp_runs(_split_runs(self.upstream), _split_runs(other.upstream))
        if c:
            return c
        return _cmp_runs(_split_runs(self.rev), _split_runs(other.rev))

    def __lt__(self, other):
        return self._cmp(other) < 0

    def __eq__(self, other):
        return self._cmp(other) == 0


def _heron_key(m):
    epoch = int(m.group(1)) if m.group(1) is not None else 0
    rel = [int(x) for x in m.group(2).split(".")]
    while len(rel) > 1 and rel[-1] == 0:
        rel.pop()
    rank_map = {"dev": 0, "a": 1, "b": 2, "rc": 3, None: 4, "post": 5}
    if m.group(3):
        kind, num = m.group(3), int(m.group(4))
    elif m.group(5):
        kind, num = m.group(5), int(m.group(6))
    else:
        kind, num = None, 0
    return (epoch, tuple(rel), rank_map[kind], num)


def _wren_key(m):
    core = (int(m.group(1)), int(m.group(2)), int(m.group(3)))
    pre = m.group(4)
    if pre is None:
        return core + (1, ())
    ids = []
    for ident in pre.split("."):
        if ident.isdigit():
            if len(ident) > 1 and ident[0] == "0":
                return None
            ids.append((1, int(ident)))
        else:
            ids.append((0, ident))
    return core + (0, tuple(ids))


def parse(eco, text):
    if not isinstance(text, str) or len(text) > 64:
        return None
    if eco == "plain":
        m = PLAIN_RE.match(text)
        return tuple(int(x) for x in m.groups()) if m else None
    if eco == "wren":
        m = WREN_RE.match(text)
        if not m:
            return None
        for ident in (m.group(4) or "").split(".") + (m.group(5) or "").split("."):
            if ident and ident.isdigit() and len(ident) > 1 and ident[0] == "0":
                return None
        return _wren_key(m)
    if eco == "heron":
        m = HERON_RE.match(text)
        return _heron_key(m) if m else None
    if eco == "crane":
        m = CRANE_RE.match(text)
        if not m:
            return None
        upstream = m.group(2)
        rev = m.group(3) if m.group(3) is not None else "0"
        if not (_digit_runs_ok(upstream) and _digit_runs_ok(rev)):
            return None
        epoch = int(m.group(1)) if m.group(1) is not None else 0
        return CraneKey(epoch, upstream, rev)
    raise ValueError(eco)


def cmp(eco, a, b):
    ka, kb = parse(eco, a), parse(eco, b)
    if ka is None or kb is None:
        raise ValueError(f"not a {eco} version: {a!r} or {b!r}")
    return -1 if ka < kb else (1 if kb < ka else 0)


def same(eco, a, b):
    return cmp(eco, a, b) == 0


def older(eco, a, b):
    return cmp(eco, a, b) < 0


def _selftest():
    fails = []

    def ok(name, cond):
        if not cond:
            fails.append(name)

    for eco, good, bad in [
        ("plain", ["1.0.0", "0.0.0", "999999999.0.0"], ["1.0", "01.0.0", "1.0.0-rc.1", "1000000000.0.0", "v1.0.0"]),
        ("wren", ["1.4.0", "1.4.0-rc.2", "1.4.0+exp.7", "1.4.0-rc.2+exp.7", "1.0.0-1"],
         ["1.4", "01.4.0", "1.4.0-01", "1.4.0-", "1.4.0-rc..2", "1.4.0+", "1.4.0_x", "1.0.0-" + "a" * 60]),
        ("heron", ["2.0", "1.4.2", "1!0.3", "2.0rc1", "2.0.post3", "3.1.dev0", "2.0a1", "2.0b2", "0!1.0"],
         ["2.0rc", "2.0.post", "2.0rc1.post1", "1!!0.3", "01.0", "1.2.3.4.5.6", "2.0-1", "2.0 rc1", "a1.0", "1..0"]),
        ("crane", ["1.2", "1.2-3", "2:0.9~rc1-1", "1.10+dfsg.1", "1.0-0", "1.02", "0:1.0"],
         ["v1.2", "1.2-3-4", "1.2_3", "1.1234567890", "1.2-", ":1.0", "1:", "1.2 ~", "1234567890:1.0"]),
    ]:
        for t in good:
            ok(f"{eco} accepts {t!r}", parse(eco, t) is not None)
        for t in bad:
            ok(f"{eco} rejects {t!r}", parse(eco, t) is None)

    ok("wren numeric > alphanumeric", older("wren", "1.0.0-a", "1.0.0-1"))
    ok("wren no-pre > pre", older("wren", "1.0.0-rc.1", "1.0.0"))
    ok("wren shorter prefix older", older("wren", "1.0.0-alpha", "1.0.0-alpha.1"))
    ok("wren alpha.beta < alpha.1 (numeric is newer)", older("wren", "1.0.0-alpha.beta", "1.0.0-alpha.1"))
    ok("wren numeric ids as numbers", older("wren", "1.0.0-beta.2", "1.0.0-beta.11"))
    ok("wren build ignored", same("wren", "1.0.0+a", "1.0.0+b"))

    ok("heron 2.0 == 2.0.0", same("heron", "2.0", "2.0.0"))
    ok("heron dev < a", older("heron", "1.0.dev0", "1.0a1"))
    ok("heron a < b", older("heron", "1.0a1", "1.0b1"))
    ok("heron b < rc", older("heron", "1.0b1", "1.0rc1"))
    ok("heron rc < none", older("heron", "1.0rc1", "1.0"))
    ok("heron none < post", older("heron", "1.0", "1.0.post1"))
    ok("heron rc1 < rc2", older("heron", "1.0rc1", "1.0rc2"))
    ok("heron epoch wins", older("heron", "2.0", "1!0.1"))
    ok("heron 1.10 > 1.9", older("heron", "1.9", "1.10"))

    ok("crane 1.2 == 1.2-0", same("crane", "1.2", "1.2-0"))
    ok("crane 1.10 > 1.9", older("crane", "1.9", "1.10"))
    ok("crane 1.02 == 1.2", same("crane", "1.02", "1.2"))
    ok("crane ~ older than end", older("crane", "1.0~rc1", "1.0"))
    ok("crane end older than letter", older("crane", "1.0", "1.0a"))
    ok("crane letter older than dot", older("crane", "1.0a", "1.0.1"))
    ok("crane dot older than plus", older("crane", "1.0.", "1.0+"))
    ok("crane epoch wins", older("crane", "2.0", "1:0.1"))
    ok("crane revision 1 < 10", older("crane", "1.0-1", "1.0-10"))

    for f in fails:
        print("ORACLE FAIL", f)
    print("ORACLE SELFTEST", "PASS" if not fails else f"FAIL {len(fails)}")
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(_selftest())
