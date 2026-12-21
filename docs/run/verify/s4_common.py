"""Shared helpers for the stage-4 light probes (WI-4.5). Stdlib only.

Spec: challenges/exposure/spec/stage-4.md. Each probe resets the service itself.
"""
import json
import urllib.error
import urllib.request

FEED, SCAN, OPS, T1, T2 = "tok-feed", "tok-scan", "tok-ops", "tok-t1", "tok-t2"
RESET = {
    "teams": [{"team_id": "t1", "token": T1}, {"team_id": "t2", "token": T2}],
    "deployments": [
        {"deployment_id": "d1", "team_id": "t1", "criticality": 3, "windows": [0, 1, 2, 3, 4, 5, 6]},
        {"deployment_id": "d2", "team_id": "t2", "criticality": 2, "windows": [0, 1, 2, 3, 4, 5, 6]},
    ],
    "feed_token": FEED, "scanner_token": SCAN, "ops_token": OPS,
}


class Probe:
    def __init__(self, base):
        self.base = base.rstrip("/")
        self.results = []
        self.keys = 0

    def raw(self, method, path, token=None, body=None, key=None):
        headers = {"Content-Type": "application/json"}
        if token is not None:
            headers["Authorization"] = f"Bearer {token}"
        if key is not None:
            headers["Idempotency-Key"] = key
        data = None if body is None else json.dumps(body).encode()
        r = urllib.request.Request(self.base + path, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(r, timeout=10) as resp:
                raw = resp.read()
                return resp.status, (json.loads(raw) if raw else None), raw
        except urllib.error.HTTPError as e:
            raw = e.read()
            try:
                return e.code, json.loads(raw) if raw else None, raw
            except ValueError:
                return e.code, None, raw

    def newkey(self):
        self.keys += 1
        return f"s4-{self.keys}"

    def check(self, name, cond, detail=""):
        self.results.append(bool(cond))
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"  [{detail}]"))

    def reset(self):
        st, _, raw = self.raw("POST", "/_test/reset", body=RESET)
        self.check("reset 2xx", st in (200, 204), f"{st} {raw[:150]}")

    def release(self, pkg, ver, day, requires=None):
        body = {"package": pkg, "version": ver, "day": day}
        if requires is not None:
            body["requires"] = requires
        return self.raw("POST", "/releases", FEED, body, self.newkey())

    def advisory(self, adv, pkg, intro, fixed, day, severity=60):
        return self.raw("POST", "/advisories", FEED, {
            "advisory_id": adv, "package": pkg, "ranges": [{"introduced": intro, "fixed": fixed}],
            "severity": severity, "likelihood": 100, "day": day}, self.newkey())

    def flag(self, adv, body):
        return self.raw("POST", f"/advisories/{adv}/exploited", FEED, body, self.newkey())

    def scan(self, dep, day, pkgs, key=None):
        body = {"day": day, "packages": [{"package": p, "version": v} for p, v in pkgs]}
        return self.raw("POST", f"/deployments/{dep}/scans", SCAN, body, key or self.newkey())

    def finish(self, tag):
        n, total = sum(self.results), len(self.results)
        print(f"{tag} {'PASS' if n == total else 'FAIL'} {n}/{total}")
        return 0 if n == total else 1
