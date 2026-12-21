"""The stage-2 starting policy (spec "A starting policy") and the slot-counting plan checker."""

import random
import time
import unittest
from types import SimpleNamespace

from exposure import versions
from exposure.domain import inside, weight
from exposure.planner import plan_upgrades
from plan_rules import check_plan, slots_taken


def key(ecosystem, text):
    return versions.key(ecosystem, text)


def make_view(deployments, releases, advisories, exposures):
    """A planner view from readable parts.

    deployments: {id: (criticality, windows, frozen, {(eco, pkg): text})}
    releases: {(eco, pkg): [texts]}; advisories: {id: (eco, pkg, [(intro, fixed)], severity,
    exploited_day)}; exposures: [(deployment, advisory, fix_by)]
    """
    return {
        "deployments": {
            dep: {"criticality": c, "windows": set(w), "frozen": frozen,
                  "packages": {name: key(name[0], text) for name, text in running.items()}}
            for dep, (c, w, frozen, running) in deployments.items()},
        "releases": {name: sorted((key(name[0], t), t) for t in texts)
                     for name, texts in releases.items()},
        "advisories": {
            adv: {"ecosystem": e, "package": p, "severity": sev, "exploited_day": exploited,
                  "likelihood": 100, "published_day": 0,
                  "ranges": [(None if lo is None else key(e, lo), None if hi is None else key(e, hi))
                             for lo, hi in ranges]}
            for adv, (e, p, ranges, sev, exploited) in advisories.items()},
        "exposures": [{"deployment_id": d, "advisory_id": a, "fix_by": f} for d, a, f in exposures],
    }


def up(dep, eco, package, text):
    return {"deployment_id": dep, "ecosystem": eco, "package": package, "version": text}


def heron_fleet(count=4, running="1.0", fixed="2.0", releases=("1.0", "1.5", "2.0", "2.1"),
                severity=50, windows=(0,)):
    deployments = {f"d{i}": (1, windows, False, {("heron", "libz"): running})
                   for i in range(1, count + 1)}
    return make_view(deployments, {("heron", "libz"): list(releases)},
                     {"A": ("heron", "libz", [(None, fixed)], severity, None)},
                     [(f"d{i}", "A", 99) for i in range(1, count + 1)])


class PolicyTests(unittest.TestCase):
    def test_highest_weight_then_safe_newest_release_by_pair_order(self):
        view = make_view(
            {"d2": (1, [0], False, {("plain", "p"): "1.0.0"}),
             "d1": (1, [0], False, {("plain", "p"): "1.0.0"}),
             "d3": (5, [0], False, {("plain", "p"): "1.0.0"})},
            {("plain", "p"): ["1.0.0", "2.0.0", "3.0.0"]},
            {"B": ("plain", "p", [("1.0.0", "2.0.0")], 10, None),
             "A": ("plain", "p", [("1.0.0", "3.0.0")], 10, None)},
            [("d2", "B", 9), ("d1", "B", 9), ("d1", "A", 9), ("d3", "A", 9)])
        self.assertEqual(plan_upgrades(0, 10, view), [
            up("d3", "plain", "p", "3.0.0"),     # weight 50 first
            up("d1", "plain", "p", "3.0.0"),     # aggregate weight across A and B
            up("d2", "plain", "p", "3.0.0")])
        self.assertEqual(plan_upgrades(0, 2, view), [
            up("d3", "plain", "p", "3.0.0"), up("d1", "plain", "p", "3.0.0")])

    def test_yanked_running_version_can_upgrade_to_a_safe_release(self):
        view = heron_fleet(1, running="1.5")
        view["releases"][("heron", "libz")] = [
            row for row in view["releases"][("heron", "libz")] if row[1] != "1.5"
        ]
        self.assertEqual(plan_upgrades(0, 1, view), [up("d1", "heron", "libz", "2.1")])

    def test_windows_and_freezes(self):
        view = heron_fleet(3)
        view["deployments"]["d2"]["windows"] = {1}
        view["deployments"]["d3"]["frozen"] = True
        self.assertEqual(plan_upgrades(7, 5, view), [up("d1", "heron", "libz", "2.1")])
        self.assertEqual(plan_upgrades(8, 5, view), [up("d2", "heron", "libz", "2.1")])
        self.assertEqual(plan_upgrades(0, 0, view), [])

    def test_an_upgrade_names_the_release_as_released(self):
        view = heron_fleet(1, releases=("1.0", "2.0.0"), fixed="2.0")
        self.assertEqual(plan_upgrades(0, 1, view), [up("d1", "heron", "libz", "2.0.0")])

    def test_each_package_in_its_ecosystem_with_its_order(self):
        view = make_view(
            {"d1": (1, [0], False, {("wren", "libz"): "1.0.0", ("crane", "libz"): "1.0-1",
                                    ("heron", "libz"): "9.0"})},
            {("wren", "libz"): ["1.0.0", "1.1.0-rc.1", "1.1.0"],
             ("crane", "libz"): ["1.0-1", "1.0~rc1-1", "1.0-2"],
             ("heron", "libz"): ["9.0", "1!0.1"]},
            {"W": ("wren", "libz", [(None, "1.1.0-rc.1")], 40, None),
             "C": ("crane", "libz", [(None, "1.0-2")], 30, None),
             "H": ("heron", "libz", [(None, "1!0.1")], 20, None)},
            [("d1", "W", 9), ("d1", "C", 9), ("d1", "H", 9)])
        self.assertEqual(plan_upgrades(0, 9, view), [
            up("d1", "wren", "libz", "1.1.0"), up("d1", "crane", "libz", "1.0-2"),
            up("d1", "heron", "libz", "1!0.1")])

    def test_upgrades_of_one_package_to_one_version_share_a_slot(self):
        view = heron_fleet(4)
        view["deployments"]["d4"]["packages"][("heron", "libz")] = key("heron", "1.5")
        view["advisories"]["B"] = {**view["advisories"]["A"], "ranges": [(None, key("heron", "2.1"))]}
        view["exposures"][3] = {"deployment_id": "d4", "advisory_id": "B", "fix_by": 99}
        got = plan_upgrades(0, 2, view)
        self.assertEqual(sorted((u["deployment_id"], u["version"]) for u in got),
                         [("d1", "2.1"), ("d2", "2.1"), ("d3", "2.1"), ("d4", "2.1")])
        self.assertEqual(slots_taken([("heron", "libz", key("heron", u["version"])) for u in got]), 1)
        self.assertEqual(len(plan_upgrades(0, 1, view)), 4)     # all four upgrades share 2.1

    def test_plain_upgrades_each_take_a_slot_and_ecosystems_do_not_share(self):
        plain = make_view({f"d{i}": (1, [0], False, {("plain", "p"): "1.0.0"}) for i in (1, 2, 3)},
                          {("plain", "p"): ["1.0.0", "2.0.0"]},
                          {"A": ("plain", "p", [(None, "2.0.0")], 50, None)},
                          [(f"d{i}", "A", 9) for i in (1, 2, 3)])
        self.assertEqual(len(plan_upgrades(0, 2, plain)), 2)
        both = make_view({"d1": (1, [0], False, {("wren", "libz"): "1.0.0", ("crane", "libz"): "1.0"}),
                          "d2": (1, [0], False, {("wren", "libz"): "1.0.0", ("crane", "libz"): "1.0"})},
                         {("wren", "libz"): ["1.0.0", "2.0.0"], ("crane", "libz"): ["1.0", "2.0"]},
                         {"W": ("wren", "libz", [(None, "2.0.0")], 50, None),
                          "C": ("crane", "libz", [(None, "2.0")], 40, None)},
                         [("d1", "W", 9), ("d2", "W", 9), ("d1", "C", 9), ("d2", "C", 9)])
        self.assertEqual(len(plan_upgrades(0, 2, both)), 4)
        self.assertEqual(len(plan_upgrades(0, 1, both)), 2)       # only wren fits one slot

    def test_a_later_exposure_may_join_a_full_plan_and_others_are_passed_over(self):
        view = make_view(
            {"d1": (5, [0], False, {("heron", "libz"): "1.0"}),
             "d2": (3, [0], False, {("heron", "libz"): "1.0"}),
             "d3": (1, [0], False, {("heron", "other"): "1.0"}),
             "d4": (1, [0], False, {("heron", "libz"): "1.0"})},
            {("heron", "libz"): ["1.0", "1.5", "2.0"], ("heron", "other"): ["1.0", "2.0"]},
            {"A": ("heron", "libz", [(None, "2.0")], 50, None),
             "B": ("heron", "libz", [(None, "1.5")], 50, None),
             "O": ("heron", "other", [(None, "2.0")], 99, None)},
            [("d1", "A", 9), ("d2", "B", 9), ("d3", "O", 9), ("d4", "B", 9)])
        # d1 takes the only slot (libz 2.0). d2's oldest closing release 1.5 would need another
        # slot, but 2.0 joins d1's; d3 (other package) is passed over; d4 joins as well.
        self.assertEqual(plan_upgrades(0, 1, view), [
            up("d1", "heron", "libz", "2.0"), up("d2", "heron", "libz", "2.0"),
            up("d4", "heron", "libz", "2.0")])

    def test_exposures_no_release_closes_are_not_listed(self):
        view = heron_fleet(2, releases=("1.0", "1.5"), fixed="2.0")
        self.assertEqual(plan_upgrades(0, 5, view), [])

    def test_output_is_deterministic_and_accepts_attribute_views(self):
        view = heron_fleet(4)
        expected = plan_upgrades(0, 3, view)
        shuffled = {**view, "exposures": list(reversed(view["exposures"]))}
        self.assertEqual(plan_upgrades(0, 3, shuffled), expected)
        self.assertEqual(plan_upgrades(0, 3, SimpleNamespace(**view)), expected)


def _naive(day, slots, view):
    """Brute-force H1/H4b oracle, recounting every version and slot from scratch."""
    pairs = {}
    for exposure in view["exposures"]:
        deployment = view["deployments"][exposure["deployment_id"]]
        advisory = view["advisories"][exposure["advisory_id"]]
        name = (advisory["ecosystem"], advisory["package"])
        if deployment["frozen"] or day % 7 not in deployment["windows"] \
                or name not in deployment["packages"]:
            continue
        pairs.setdefault((exposure["deployment_id"], *name), []).append(
            (advisory, weight(deployment["criticality"], advisory["severity"],
                              advisory["exploited_day"], exposure["fix_by"], day))
        )

    known = {}
    for advisory in view["advisories"].values():
        name = (advisory["ecosystem"], advisory["package"])
        known.setdefault(name, []).append(advisory["ranges"])

    candidates = []
    for (dep, ecosystem, package), items in pairs.items():
        name = (ecosystem, package)
        running = view["deployments"][dep]["packages"][name]
        releases = [(key, text) for key, text in view["releases"].get(name, ())
                    if key > running]
        ranked = []
        for key, text in releases:
            closed = [(advisory, item_weight) for advisory, item_weight in items
                      if not inside(key, advisory["ranges"])]
            if not closed:
                continue
            closed_weight = sum(item_weight for _, item_weight in closed)
            outside_known = all(
                not inside(key, advisory_ranges)
                for advisory_ranges in known.get(name, ())
            )
            ranked.append(((closed_weight, outside_known, -len(items) + len(closed), key),
                           key, text))
        if ranked:
            ranked.sort(reverse=True)
            candidates.append((-ranked[0][0][0], dep, ecosystem, package, ranked))
    candidates.sort(key=lambda row: row[:4])

    plan, entries = [], []
    for _, dep, ecosystem, package, ranked in candidates:
        name = (ecosystem, package)
        if any(u["deployment_id"] == dep and (u["ecosystem"], u["package"]) == name for u in plan):
            continue
        shared_keys = {key for eco, pkg, key in entries
                       if eco == ecosystem and pkg == package and ecosystem != "plain"}
        available = [row for row in ranked if slots_taken(entries + [(ecosystem, package, row[1])])
                     <= slots]
        if slots_taken(entries) >= slots:
            available = [row for row in ranked if row[1] in shared_keys]
        if not available:
            continue
        best_score = max(row[0][0] for row in available)
        tied = [row for row in available if row[0][0] == best_score]
        tied.sort(key=lambda row: (
            row[1] in shared_keys,
            row[0][1],
            row[0][2],
            row[1],
        ), reverse=True)
        key, text = tied[0][1], tied[0][2]
        plan.append(up(dep, ecosystem, package, text))
        entries.append((ecosystem, package, key))
    return plan


class FuzzTests(unittest.TestCase):
    TEXTS = {"plain": ["1.0.0", "1.1.0", "1.2.0", "2.0.0", "10.0.0"],
             "wren": ["1.0.0", "1.1.0-rc.1", "1.1.0-rc.2", "1.1.0", "1.1.0+b", "2.0.0"],
             "heron": ["1.0", "1.0.1", "1.1a1", "1.1", "1.1.post1", "2.0", "1!0.1"],
             "crane": ["1.0-1", "1.0-2", "1.0~rc1-1", "1.1", "2:0.1", "1.10"]}

    def view(self, rng):
        releases, running_choices = {}, {}
        for eco, texts in self.TEXTS.items():
            for package in ("a", "b"):
                chosen, seen, unique = rng.sample(texts, rng.randint(2, len(texts))), set(), []
                for text in chosen:
                    if key(eco, text) not in seen:
                        seen.add(key(eco, text))
                        unique.append(text)
                releases[(eco, package)] = unique
        deployments = {}
        for number in range(rng.randint(2, 7)):
            running = {name: rng.choice(texts) for name, texts in releases.items() if rng.random() < .6}
            deployments[f"d{number}"] = (rng.randint(1, 5), rng.sample(range(7), rng.randint(1, 7)),
                                         rng.random() < .2, running)
        advisories, exposures = {}, []
        for number in range(rng.randint(1, 8)):
            name = rng.choice(list(releases))
            texts = releases[name]
            ordered = sorted(texts, key=lambda t: key(name[0], t))
            low, high = rng.choice([None, *ordered]), rng.choice([None, *ordered])
            if low is not None and high is not None and key(name[0], low) >= key(name[0], high):
                low = None
            advisories[f"A{number}"] = (name[0], name[1], [(low, high)], rng.randrange(101),
                                        rng.choice([None, rng.randrange(8)]))
        for dep, (_, _, _, running) in deployments.items():
            for adv, (eco, package, ranges, *_rest) in advisories.items():
                if (eco, package) in running and inside(key(eco, running[(eco, package)]),
                        [(None if lo is None else key(eco, lo), None if hi is None else key(eco, hi))
                         for lo, hi in ranges]):
                    exposures.append((dep, adv, rng.randrange(12)))
        return make_view(deployments, releases, advisories, exposures)

    def test_random_views_match_h1_h4b_oracle_and_pass_the_checker(self):
        rng = random.Random(23)
        for case in range(400):
            view = self.view(rng)
            day, slots = rng.randrange(14), rng.randint(0, 6)
            got = plan_upgrades(day, slots, view)
            self.assertEqual(got, _naive(day, slots, view), (case, view))
            self.assertEqual(check_plan(day, slots, view, got), [], (case, view, got))


class CheckPlanTests(unittest.TestCase):
    """Rule 3 and rule 4, each with a plan that must be flagged (negative controls)."""

    def fleet(self):
        view = heron_fleet(3, windows=(0, 1))
        view["deployments"]["d3"]["frozen"] = True
        return view

    def flagged(self, upgrades, prefix, slots=5, day=0, view=None):
        got = check_plan(day, slots, view or self.fleet(), upgrades)
        self.assertTrue(any(v.startswith(prefix) for v in got), (prefix, got))
        return got

    def test_the_policy_plan_is_clean_and_a_shared_slot_costs_nothing(self):
        view = heron_fleet(3)
        plan = plan_upgrades(0, 1, view)
        self.assertEqual(len(plan), 3)
        self.assertEqual(check_plan(0, 1, view, plan), [])

    def test_rule_three_violations(self):
        ok = up("d1", "heron", "libz", "2.0")
        self.assertEqual(check_plan(0, 5, self.fleet(), [ok, up("d2", "heron", "libz", "2.0")]), [])
        self.flagged([ok, ok], "R3: duplicate")
        self.flagged([up("d3", "heron", "libz", "2.0")], "R3: deployment d3 is frozen")
        self.flagged([ok], "R3: deployment d1 has no window", day=2)
        self.flagged([up("d9", "heron", "libz", "2.0")], "R3: deployment d9 does not exist")
        self.flagged([up("d1", "wren", "libz", "2.0.0")], "R3: deployment d1 does not run")
        self.flagged([up("d1", "heron", "libz", "9.9")], "R3: version 9.9 is not released")
        self.flagged([up("d1", "heron", "libz", "2.0.0")], "R3: version 2.0.0 must be named as released")
        self.flagged([up("d1", "heron", "libz", "1.0")], "R3: version 1.0 is not newer")
        self.flagged([up("d1", "heron", "libz", "x!")], "R3: upgrade 0 has an invalid version")
        self.flagged([up("d1", "pip", "libz", "2.0")], "R3: upgrade 0 has an unknown ecosystem")
        self.flagged([{"deployment_id": "d1"}], "R3: upgrade 0 needs string")
        self.flagged("nope", "R3: upgrades must be a list")

    def test_a_yanked_release_is_not_released(self):
        view = self.fleet()
        view["releases"][("heron", "libz")] = [(k, t) for k, t in view["releases"][("heron", "libz")]
                                               if t != "2.0"]
        self.flagged([up("d1", "heron", "libz", "2.0")], "R3: version 2.0 is not released",
                     view=view)

    def test_rule_three_counts_slots(self):
        plain = make_view({f"d{i}": (1, [0], False, {("plain", "p"): "1.0.0"}) for i in (1, 2)},
                          {("plain", "p"): ["1.0.0", "2.0.0"]},
                          {"A": ("plain", "p", [(None, "2.0.0")], 5, None)},
                          [("d1", "A", 9), ("d2", "A", 9)])
        two = [up("d1", "plain", "p", "2.0.0"), up("d2", "plain", "p", "2.0.0")]
        self.flagged(two, "R3: plan takes 2 slots, exceeding slots 1", slots=1, view=plain)
        self.assertEqual(check_plan(0, 2, plain, two), [])
        many = heron_fleet(3)
        self.assertEqual(check_plan(0, 1, many, [up(f"d{i}", "heron", "libz", "2.0") for i in (1, 2, 3)]), [])
        mixed = heron_fleet(3)
        self.flagged([up("d1", "heron", "libz", "2.0"), up("d2", "heron", "libz", "2.1")],
                     "R3: plan takes 2 slots, exceeding slots 1", slots=1, view=mixed)

    def test_rule_four_underfill(self):
        view = heron_fleet(2)
        self.flagged([], "R4:", view=view)
        self.flagged([up("d1", "heron", "libz", "2.0")], "R4:", slots=2, view=view)
        self.assertEqual(check_plan(0, 2, view, [up("d1", "heron", "libz", "2.0"),
                                                 up("d2", "heron", "libz", "2.0")]), [])

    def test_rule_four_allows_underfill_when_nothing_further_closes(self):
        view = heron_fleet(2, releases=("1.0", "1.5"))
        self.assertEqual(check_plan(0, 5, view, []), [])               # no closing release
        frozen = heron_fleet(2)
        for dep in frozen["deployments"].values():
            dep["frozen"] = True
        self.assertEqual(check_plan(0, 5, frozen, []), [])             # frozen
        outside = heron_fleet(2)
        self.assertEqual(check_plan(3, 5, outside, []), [])            # no window on day 3
        one = heron_fleet(1)
        self.assertEqual(check_plan(0, 5, one, [up("d1", "heron", "libz", "2.0")]), [])  # pair planned


class SlotIdentityAndControlsTests(unittest.TestCase):
    """T25: slot identity per (ecosystem, package, same version) and the positive controls."""

    def two_ecosystems(self):
        deployments = {d: (1, [0], False, {("wren", "libz"): "1.0.0", ("crane", "libz"): "1.0",
                                           ("plain", "libz"): "1.0.0"})
                       for d in ("d1", "d2", "d3")}
        return make_view(
            deployments,
            {("wren", "libz"): ["1.0.0", "2.0.0"], ("crane", "libz"): ["1.0", "2.0"],
             ("plain", "libz"): ["1.0.0", "2.0.0"]},
            {"W": ("wren", "libz", [(None, "2.0.0")], 5, None),
             "C": ("crane", "libz", [(None, "2.0")], 5, None),
             "P": ("plain", "libz", [(None, "2.0.0")], 5, None)},
            [(d, a, 9) for d in deployments for a in "WCP"])

    def test_wren_on_two_deployments_is_one_slot_crane_another_plain_one_each(self):
        view = self.two_ecosystems()
        wren = [up("d1", "wren", "libz", "2.0.0"), up("d2", "wren", "libz", "2.0.0")]
        crane = [up("d3", "crane", "libz", "2.0")]
        plain = [up("d1", "plain", "libz", "2.0.0"), up("d2", "plain", "libz", "2.0.0")]
        entry = lambda u: (u["ecosystem"], u["package"], key(u["ecosystem"], u["version"]))
        self.assertEqual(slots_taken([entry(u) for u in wren]), 1)
        self.assertEqual(slots_taken([entry(u) for u in wren + crane]), 2)
        self.assertEqual(slots_taken([entry(u) for u in plain]), 2)
        self.assertEqual(slots_taken([entry(u) for u in wren + crane + plain]), 4)
        self.assertEqual(check_plan(0, 1, view, wren), [])
        got = check_plan(0, 1, view, wren + crane)
        self.assertTrue(any("R3: plan takes 2 slots, exceeding slots 1" in v for v in got), got)
        got = check_plan(0, 1, view, plain)
        self.assertTrue(any("R3: plan takes 2 slots, exceeding slots 1" in v for v in got), got)
        self.assertEqual(check_plan(0, 2, view, plain + [up("d3", "plain", "libz", "2.0.0")][:0]), [])

    def test_the_same_version_written_another_way_is_not_the_released_text(self):
        view = heron_fleet(1, releases=("1.0", "2.0"), fixed="2.0")
        got = check_plan(0, 5, view, [up("d1", "heron", "libz", "2.0.0")])
        self.assertTrue(any("must be named as released" in v for v in got), got)

    def test_any_valid_closing_version_is_accepted(self):
        view = heron_fleet(1, releases=("1.0", "1.5", "2.0", "2.1", "3.0"), fixed="2.0")
        for version in ("2.0", "2.1", "3.0"):
            self.assertEqual(check_plan(0, 5, view, [up("d1", "heron", "libz", version)]), [])
        # a non-closing newer release is allowed by rule 3 too, and fills the only slot
        self.assertEqual(check_plan(0, 1, view, [up("d1", "heron", "libz", "1.5")]), [])

    def test_underfill_is_valid_when_only_yanked_or_nonexistent_closures_remain(self):
        view = heron_fleet(2)
        view["releases"][("heron", "libz")] = [(k, t) for k, t in view["releases"][("heron", "libz")]
                                               if t not in ("2.0", "2.1")]      # both closers yanked
        self.assertEqual(check_plan(0, 5, view, []), [])
        nothing = heron_fleet(2, releases=("1.0", "1.5"))
        self.assertEqual(check_plan(0, 5, nothing, []), [])                       # none exists
        self.assertEqual(plan_upgrades(0, 5, view), [])
        self.assertEqual(plan_upgrades(0, 5, nothing), [])

    def test_a_closure_only_a_frozen_deployment_has_never_forces_an_upgrade(self):
        view = heron_fleet(2)
        view["deployments"]["d1"]["frozen"] = True
        plan = plan_upgrades(0, 5, view)
        self.assertEqual([u["deployment_id"] for u in plan], ["d2"])        # nothing for d1
        self.assertIn(plan[0]["version"], ("2.0", "2.1"))                    # a release that closes A
        self.assertEqual(check_plan(0, 5, view, plan), [])
        view["deployments"]["d2"]["frozen"] = True
        self.assertEqual(plan_upgrades(0, 5, view), [])
        self.assertEqual(check_plan(0, 5, view, []), [])

    def test_a_yanked_release_is_never_planned_and_the_plan_still_closes(self):
        view = heron_fleet(1, releases=("1.0", "2.0", "2.1"))
        plan = plan_upgrades(0, 1, view)
        self.assertIn(plan[0]["version"], ("2.0", "2.1"))
        self.assertEqual(check_plan(0, 1, view, plan), [])
        view["releases"][("heron", "libz")] = [(k, t) for k, t in view["releases"][("heron", "libz")]
                                               if t != "2.0"]                # 2.0 yanked
        plan = plan_upgrades(0, 1, view)
        self.assertEqual(plan, [up("d1", "heron", "libz", "2.1")])          # the only closer left
        self.assertEqual(check_plan(0, 1, view, plan), [])
        view["releases"][("heron", "libz")] = [(k, t) for k, t in view["releases"][("heron", "libz")]
                                               if t != "2.1"]                # both closers yanked
        self.assertEqual(plan_upgrades(0, 1, view), [])
        self.assertEqual(check_plan(0, 1, view, []), [])


class BudgetTests(unittest.TestCase):
    def test_maximum_volume_finishes_within_budget(self):
        for ecosystem, first, newest in (("plain", "1.0.0", "2.0.0"), ("heron", "1.0", "2.0")):
            texts = [f"1.0.{i}" if ecosystem == "plain" else f"1.0.{i}" for i in range(1, 3000)]
            releases = [(key(ecosystem, first), first)] + [(key(ecosystem, t), t) for t in texts] \
                + [(key(ecosystem, newest), newest)]
            deployments = {f"d{i:03}": {"criticality": i % 5 + 1, "windows": {0}, "frozen": False,
                                        "packages": {(ecosystem, "p"): releases[0][0]}}
                           for i in range(300)}
            advisories = {f"A{i:03}": {"ecosystem": ecosystem, "package": "p",
                                       "ranges": [(releases[0][0], releases[1 + i % 50][0])],
                                       "severity": i % 101, "exploited_day": i if i % 3 == 0 else None,
                                       "likelihood": 5, "published_day": 0}
                          for i in range(600)}
            exposures = [{"deployment_id": d, "advisory_id": a, "fix_by": 100}
                         for d in deployments for a in advisories]
            random.Random(1).shuffle(exposures)
            view = {"deployments": deployments, "releases": {(ecosystem, "p"): releases},
                    "advisories": advisories, "exposures": exposures}
            elapsed = float("inf")
            for _ in range(3):      # best of three: a busy machine must not fail the budget
                started = time.process_time()
                got = plan_upgrades(0, 1000, view)
                elapsed = min(elapsed, time.process_time() - started)
            self.assertEqual(len(got), 300)
            self.assertEqual(check_plan(0, 1000, view, got), [])
            self.assertLessEqual(elapsed, 0.3, f"{ecosystem}: planner took {elapsed:.3f}s")


if __name__ == "__main__":
    unittest.main()
