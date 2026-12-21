"""The H1s3 starting policy with Stage 4 rules and its plan checker."""

import hashlib
import json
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
    def test_oldest_closing_release_by_weight_then_ids(self):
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
            up("d1", "plain", "p", "3.0.0"),     # weight 10: one per pair
            up("d2", "plain", "p", "3.0.0")])    # shared slot choice from H1s3
        self.assertEqual(plan_upgrades(0, 2, view), [
            up("d3", "plain", "p", "3.0.0"), up("d1", "plain", "p", "3.0.0")])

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

    def test_one_slot_upgrades_every_deployment_it_closes_something_for(self):
        view = heron_fleet(4)
        view["deployments"]["d4"]["packages"][("heron", "libz")] = key("heron", "1.5")
        view["advisories"]["B"] = {**view["advisories"]["A"], "ranges": [(None, key("heron", "2.1"))]}
        view["exposures"][3] = {"deployment_id": "d4", "advisory_id": "B", "fix_by": 99}
        got = plan_upgrades(0, 1, view)
        # H1s3 chooses 2.1, which closes every exposure with the same shared slot.
        self.assertEqual(got, [up(f"d{i}", "heron", "libz", "2.1") for i in (1, 2, 3, 4)])
        self.assertEqual(slots_taken([("heron", "libz", key("heron", u["version"])) for u in got]), 1)
        self.assertEqual(check_plan(0, 1, view, got), [])

    def test_walk_uses_exposure_order_not_aggregate_group_weight(self):
        deployments = {f"w{i}": (2, [0], False, {("wren", "libz"): "1.0.0"}) for i in (1, 2, 3)}
        deployments["p1"] = (5, [0], False, {("plain", "p"): "1.0.0"})
        view = make_view(
            deployments,
            {("wren", "libz"): ["1.0.0", "2.0.0"], ("plain", "p"): ["1.0.0", "2.0.0"]},
            {"W": ("wren", "libz", [(None, "2.0.0")], 20, None),      # 3 x 2 x 20 = 120
             "P": ("plain", "p", [(None, "2.0.0")], 30, None)},       # 1 x 5 x 30 = 150? no: 150
            [("w1", "W", 99), ("w2", "W", 99), ("w3", "W", 99), ("p1", "P", 99)])
        self.assertEqual([u["deployment_id"] for u in plan_upgrades(0, 1, view)], ["p1"])
        view["advisories"]["W"]["severity"] = 30                       # 3 x 2 x 30 = 180
        self.assertEqual([u["deployment_id"] for u in plan_upgrades(0, 1, view)],
                         ["w1", "w2", "w3"])

    def test_a_deployment_the_chosen_release_closes_nothing_for_is_not_upgraded(self):
        view = heron_fleet(2)
        view["advisories"]["B"] = {**view["advisories"]["A"], "ranges": [(key("heron", "1.5"), key("heron", "2.0"))]}
        view["exposures"][1] = {"deployment_id": "d2", "advisory_id": "B", "fix_by": 99}
        view["deployments"]["d2"]["packages"][("heron", "libz")] = key("heron", "1.5")
        got = plan_upgrades(0, 5, view)
        self.assertEqual(sorted(u["deployment_id"] for u in got), ["d1", "d2"])
        self.assertEqual(check_plan(0, 5, view, got), [])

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
        # d1 takes the only slot at 2.0. B needs 1.5, which would take another slot.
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

    def test_random_views_pass_the_checker_and_are_deterministic(self):
        rng = random.Random(23)
        for case in range(400):
            view = self.view(rng)
            day, slots = rng.randrange(14), rng.randint(0, 6)
            got = plan_upgrades(day, slots, view)
            self.assertEqual(got, plan_upgrades(day, slots, view))
            self.assertEqual(check_plan(day, slots, view, got), [], (case, view, got))

    def test_randomized_outputs_match_h1s4_golden(self):
        """Pin exact plans over seeded randomized views."""
        rng = random.Random(20351221)
        rows = []
        for _ in range(64):
            view = self.view(rng)
            day, slots = rng.randrange(14), rng.randint(0, 6)
            rows.append({
                "day": day,
                "slots": slots,
                "plan": plan_upgrades(day, slots, view),
            })
        encoded = json.dumps(rows, sort_keys=True, separators=(",", ":")).encode()
        self.assertEqual(
            hashlib.sha256(encoded).hexdigest(),
            "88a5abb512bdf06f7913e554d33eefb86eb9a7fa20583565660efcdfb1fa3299",
        )

    def test_dependency_randomized_outputs_match_h3s4_golden(self):
        """Pin plans when random release requirements form components (closing sets, newest first)."""
        rng = random.Random(20351222)
        rows = []
        for _ in range(64):
            view = self.view(rng)
            requirements = {}
            for (ecosystem, package), releases in view["releases"].items():
                alternatives = [
                    name for name in view["releases"]
                    if name[0] == ecosystem and name != (ecosystem, package)
                ]
                if not alternatives:
                    continue
                for version, _text in releases:
                    if rng.random() >= 0.18:
                        continue
                    target = rng.choice(alternatives)
                    point = rng.choice([key for key, _text in view["releases"][target]])
                    version_range = (None, point) if rng.random() < 0.5 else (point, None)
                    requirements[(ecosystem, package, version)] = (
                        (target[1], version_range),
                    )
            view["requires_of"] = (
                lambda package, version, edges=requirements:
                edges.get((*package, version), ())
            )
            day, slots = rng.randrange(14), rng.randint(0, 6)
            rows.append({
                "day": day,
                "slots": slots,
                "plan": plan_upgrades(day, slots, view),
            })
        encoded = json.dumps(rows, sort_keys=True, separators=(",", ":")).encode()
        self.assertEqual(
            hashlib.sha256(encoded).hexdigest(),
            "42e59b23ba08a307cf2f2c8f6a97a58d8fa5a51d553917867785ff99c31cb66f",
        )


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
        wren = [up(f"d{i}", "wren", "libz", "2.0.0") for i in (1, 2, 3)]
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


class RuleAwareWalkTests(unittest.TestCase):
    def test_three_upgrade_closing_set_fits_three_slots_but_not_two(self):
        names = {name: ("heron", name) for name in ("api", "libz", "worker")}
        texts = {
            "api": ("1.0", "2.0"),
            "libz": ("1.0", "1.1", "2.0"),
            "worker": ("1.0", "2.0"),
        }
        view = make_view(
            {"d1": (1, [0], False, {names[name]: "1.0" for name in names})},
            {names[name]: list(values) for name, values in texts.items()},
            {"L": ("heron", "libz", [(None, "1.1")], 50, None)},
            [("d1", "L", 9)],
        )
        api1, api2 = (key("heron", text) for text in texts["api"])
        libz11 = key("heron", "1.1")
        worker1, worker2 = (key("heron", text) for text in texts["worker"])
        rules = {
            (names["api"], api1): [("libz", (None, libz11))],
            (names["api"], api2): [("libz", (libz11, None))],
            (names["worker"], worker1): [("libz", (None, libz11))],
            (names["worker"], worker2): [("libz", (libz11, key("heron", "2.0")))],
        }
        view["requires_of"] = lambda package, release: rules.get((package, release), ())

        plan = plan_upgrades(0, 3, view)
        self.assertEqual(plan, [
            up("d1", "heron", "api", "2.0"),
            up("d1", "heron", "libz", "1.1"),
            up("d1", "heron", "worker", "2.0"),
        ])
        self.assertEqual(check_plan(0, 3, view, plan), [])
        self.assertEqual(plan_upgrades(0, 2, view), [])
        self.assertEqual(check_plan(0, 2, view, []), [])

    def test_rule_four_accounts_for_zero_cost_shared_slots_and_new_versions(self):
        view = make_view(
            {"d1": (1, [0], False, {("wren", "libz"): "1.0.0"}),
             "d2": (1, [0], False, {("wren", "libz"): "1.0.0"})},
            {("wren", "libz"): ["1.0.0", "2.0.0"]},
            {"A": ("wren", "libz", [(None, "2.0.0")], 50, None)},
            [("d2", "A", 9)],
        )
        plan = [up("d1", "wren", "libz", "2.0.0")]
        self.assertTrue(any(v.startswith("R4:") for v in check_plan(0, 2, view, plan)))
        self.assertEqual(check_plan(0, 1, view, plan), [])

    def test_checker_enforces_changed_requirement_edges_only(self):
        packages = {
            ("heron", "api"): "1.0",
            ("heron", "libz"): "1.0",
            ("heron", "worker"): "1.0",
            ("heron", "legacy"): "1.0",
            ("heron", "unrelated"): "1.0",
            ("heron", "orphan"): "1.0",
            ("heron", "never"): "1.0",
            ("heron", "unreleased"): "1.0",
        }
        view = make_view(
            {"d1": (1, [0], False, packages)},
            {
                ("heron", "api"): ["1.0", "2.0"],
                ("heron", "libz"): ["1.0", "1.1", "2.0"],
                ("heron", "worker"): ["1.0", "2.0"],
                ("heron", "legacy"): ["1.0", "2.0"],
                ("heron", "unrelated"): ["1.0", "2.0"],
                ("heron", "orphan"): ["1.0", "2.0"],
                ("heron", "never"): ["1.0", "2.0"],
            },
            {"A": ("heron", "api", [(None, "2.0")], 50, None)},
            [("d1", "A", 9)],
        )
        key_api1, key_api2 = key("heron", "1.0"), key("heron", "2.0")
        key_libz11, key_libz2 = key("heron", "1.1"), key("heron", "2.0")
        key_worker1, key_worker2 = key("heron", "1.0"), key("heron", "2.0")
        key_legacy1 = key("heron", "1.0")
        key_orphan2 = key("heron", "2.0")
        key_never2 = key("heron", "2.0")
        view["requires_of"] = lambda package, release: {
            (("heron", "api"), key_api1): [("libz", (None, key_libz11))],
            (("heron", "api"), key_api2): [("libz", (key_libz11, None))],
            (("heron", "worker"), key_worker1): [("libz", (None, key_libz2))],
            (("heron", "worker"), key_worker2): [("libz", (None, key_libz2))],
            (("heron", "legacy"), key_legacy1): [("missing", (None, None))],
            (("heron", "orphan"), key_orphan2): [("missing", (None, None))],
            (("heron", "never"), key_never2): [("unreleased", (None, None))],
        }.get((package, release), ())

        self.assertTrue(any(v.startswith("R3: dependency") for v in check_plan(
            0, 2, view, [up("d1", "heron", "orphan", "2.0")]
        )))
        self.assertTrue(any(v.startswith("R3: dependency") for v in check_plan(
            0, 2, view, [up("d1", "heron", "never", "2.0")]
        )))
        self.assertTrue(any(v.startswith("R3: dependency") for v in check_plan(
            0, 2, view,
            [up("d1", "heron", "libz", "2.0"), up("d1", "heron", "worker", "2.0")],
        )))
        self.assertTrue(any(v.startswith("R3: dependency") for v in check_plan(
            0, 2, view, [up("d1", "heron", "api", "2.0")]
        )))
        self.assertEqual(check_plan(
            0, 1, view, [up("d1", "heron", "unrelated", "2.0")]
        ), [])

    def test_equal_size_and_slot_sets_choose_the_newest_release(self):
        packages = {
            ("heron", "api"): "1.0",
            ("heron", "libz"): "1.0",
        }
        view = make_view(
            {"d1": (1, [0], False, packages)},
            {
                ("heron", "api"): ["1.0", "2.0"],
                ("heron", "libz"): ["1.0", "2.0", "3.0"],
            },
            {"A": ("heron", "libz", [(None, "2.0")], 50, None)},
            [("d1", "A", 9)],
        )
        api2 = key("heron", "2.0")
        libz2, libz3 = key("heron", "2.0"), key("heron", "3.0")
        view["requires_of"] = lambda package, release: (
            [("api", (api2, None))]
            if package == ("heron", "libz") and release in (libz2, libz3)
            else ()
        )

        plan = plan_upgrades(0, 2, view)
        self.assertEqual(plan, [               # libz 2.0 and 3.0 close the same: the newest
            up("d1", "heron", "api", "2.0"),
            up("d1", "heron", "libz", "3.0"),
        ])
        self.assertEqual(check_plan(0, 2, view, plan), [])


class ExposureWalkOrderTests(unittest.TestCase):
    """H1s3 doubles exposures due before the deployment's next window."""

    def fleet(self, fix_by_b, windows_b=(0, 3), day_windows=(0, 3)):
        deployments = {"a": (1, day_windows, False, {("plain", "p"): "1.0.0"}),
                       "b": (1, windows_b, False, {("plain", "q"): "1.0.0"})}
        return make_view(
            deployments,
            {("plain", "p"): ["1.0.0", "2.0.0"], ("plain", "q"): ["1.0.0", "2.0.0"]},
            {"PA": ("plain", "p", [(None, "2.0.0")], 100, None),      # weight 100
             "QB": ("plain", "q", [(None, "2.0.0")], 60, None)},      # weight 60
            [("a", "PA", 99), ("b", "QB", fix_by_b)])

    def test_deadline_before_the_next_window_is_boosted(self):
        self.assertEqual([u["deployment_id"] for u in plan_upgrades(0, 1, self.fleet(2))], ["b"])

    def test_the_deadline_on_the_next_window_day_is_not_boosted(self):
        self.assertEqual([u["deployment_id"] for u in plan_upgrades(0, 1, self.fleet(3))], ["a"])

    def test_a_distant_deadline_is_not_boosted(self):
        self.assertEqual([u["deployment_id"] for u in plan_upgrades(0, 1, self.fleet(30))], ["a"])

    def test_an_overdue_exposure_is_not_boosted_again(self):
        # on day 5 (window day) b is overdue since fix_by 2: its weight is already x5, no boost
        view = self.fleet(2, windows_b=(5,), day_windows=(5,))
        view["advisories"]["QB"]["severity"] = 10                     # 10 x 5 = 50 < 100
        self.assertEqual([u["deployment_id"] for u in plan_upgrades(5, 1, view)], ["a"])

    def test_the_boost_never_breaks_the_rules(self):
        for fix_by in (0, 1, 2, 3, 30):
            view = self.fleet(fix_by)
            for slots in (0, 1, 2):
                plan = plan_upgrades(0, slots, view)
                self.assertEqual(check_plan(0, slots, view, plan), [], (fix_by, slots))


class StageFourPolicyTests(unittest.TestCase):
    def test_accepted_on_plan_day_is_left_off_and_checker_ignores_it(self):
        view = heron_fleet(1)
        view["exposures"][0]["accepted_until"] = 4
        self.assertEqual(plan_upgrades(0, 1, view), [])
        self.assertEqual(check_plan(0, 1, view, []), [])

    def test_acceptance_expires_and_checker_has_a_negative_control(self):
        view = heron_fleet(1)
        view["deployments"]["d1"]["windows"] = {0}
        view["exposures"][0]["accepted_until"] = 0
        self.assertEqual(check_plan(0, 1, view, []), [])
        self.assertTrue(any(
            item.startswith("R4:") for item in check_plan(7, 1, view, [])
        ))
        self.assertTrue(any(
            item.startswith("R4:")
            for item in check_plan(0, 1, {**view, "exposures": [
                {**view["exposures"][0], "accepted_until": None}
            ]}, [])
        ))

    def test_acceptance_history_filters_only_the_days_it_covers(self):
        view = heron_fleet(1, windows=(0, 1))
        view["acceptances"] = [
            {"deployment_id": "d1", "advisory_id": "A", "from": 0, "until": 0}
        ]
        self.assertEqual(plan_upgrades(0, 1, view), [])
        self.assertEqual(plan_upgrades(1, 1, view), [up("d1", "heron", "libz", "2.1")])

    def test_withdrawn_advisory_cannot_be_planned_or_close_rule_four(self):
        view = heron_fleet(1)
        view["advisories"]["A"]["withdrawn_day"] = 0
        self.assertEqual(plan_upgrades(0, 1, view), [])
        self.assertEqual(check_plan(0, 1, view, []), [])

    def test_amendment_ranges_are_read_at_the_plan_moment(self):
        view = make_view(
            {"d1": (1, [0], False, {("heron", "libz"): "1.0"})},
            {("heron", "libz"): ["1.0", "2.0"]},
            {"A": ("heron", "libz", [(None, "2.0")], 50, None)},
            [("d1", "A", 99)],
        )
        base = view["advisories"]["A"]
        view["advisory_events"] = {"A": [
            {"op": "published", "day": 0, "seq": 0, **base},
            {"op": "amendment", "day": 0, "seq": 2, "ranges": [(None, None)]},
        ]}
        view["plan_moment"] = (0, 1)
        self.assertEqual(plan_upgrades(0, 1, view), [up("d1", "heron", "libz", "2.0")])
        self.assertTrue(any(
            item.startswith("R4:") for item in check_plan(0, 1, view, [])
        ))

        view["plan_moment"] = (0, 2)
        self.assertEqual(plan_upgrades(0, 1, view), [])
        self.assertEqual(check_plan(0, 1, view, []), [])

    def test_amended_severity_is_read_at_the_plan_moment(self):
        view = make_view(
            {"a": (5, [0], False, {("plain", "p"): "1.0.0"}),
             "b": (1, [0], False, {("plain", "q"): "1.0.0"})},
            {("plain", "p"): ["1.0.0", "2.0.0"],
             ("plain", "q"): ["1.0.0", "2.0.0"]},
            {"A": ("plain", "p", [(None, "2.0.0")], 20, None),
             "B": ("plain", "q", [(None, "2.0.0")], 90, None)},
            [("a", "A", 99), ("b", "B", 99)],
        )
        base = view["advisories"]["A"]
        view["advisory_events"] = {"A": [
            {"op": "published", "day": 0, "seq": 0, **base},
            {"op": "amendment", "day": 0, "seq": 2, "severity": 10},
        ]}
        view["plan_moment"] = (0, 1)
        self.assertEqual(plan_upgrades(0, 1, view), [up("a", "plain", "p", "2.0.0")])
        view["plan_moment"] = (0, 2)
        self.assertEqual(plan_upgrades(0, 1, view), [up("b", "plain", "q", "2.0.0")])

    def test_withdrawal_takes_effect_at_its_sequence_and_negative_control(self):
        view = heron_fleet(1)
        base = view["advisories"]["A"]
        view["advisory_events"] = {"A": [
            {"op": "published", "day": 0, "seq": 0, **base},
            {"op": "withdrawal", "day": 0, "seq": 2},
        ]}
        view["plan_moment"] = (0, 1)
        self.assertTrue(plan_upgrades(0, 1, view))
        self.assertTrue(any(
            item.startswith("R4:") for item in check_plan(0, 1, view, [])
        ))

        view["plan_moment"] = (0, 2)
        self.assertEqual(plan_upgrades(0, 1, view), [])
        self.assertEqual(check_plan(0, 1, view, []), [])


def with_requires(view, table):
    """Give a view release requirements: {(ecosystem, package, text): [(required, low, high)]}."""
    rules = {}
    for (ecosystem, package, text), required in table.items():
        rules[((ecosystem, package), key(ecosystem, text))] = [
            (name, (None if low is None else key(ecosystem, low),
                    None if high is None else key(ecosystem, high)))
            for name, low, high in required]
    view["requires_of"] = lambda package, release: rules.get((package, release), ())
    return view


def app_fleet(deployments=("d1",), app_releases=("1.0", "2.0"), libz_releases=("1.0", "2.0"),
              table=None, severity=50, criticality=1):
    """Heron `app` 1.0 with an advisory fixed in 2.0, on libz 1.0 (which app may require)."""
    view = make_view(
        {d: (criticality, [0], False, {("heron", "app"): "1.0", ("heron", "libz"): "1.0"})
         for d in deployments},
        {("heron", "app"): list(app_releases), ("heron", "libz"): list(libz_releases)},
        {"A": ("heron", "app", [(None, "2.0")], severity, None)},
        [(d, "A", 99) for d in deployments])
    return with_requires(view, table or {})


class RequirementAwareTests(unittest.TestCase):
    NEEDS_NEW_LIBZ = {("heron", "app", "2.0"): [("libz", "2.0", None)]}

    def test_a_release_that_keeps_requirements_true_is_taken_over_one_that_breaks_them(self):
        view = app_fleet(app_releases=("1.0", "2.0", "3.0"),
                         table={("heron", "app", "2.0"): [("libz", "2.0", None)],
                                ("heron", "app", "3.0"): [("libz", None, "2.0")]})
        plan = plan_upgrades(0, 1, view)
        self.assertEqual(plan, [up("d1", "heron", "app", "3.0")])
        self.assertEqual(check_plan(0, 1, view, plan), [])

    def test_a_closing_set_is_taken_when_no_single_upgrade_closes(self):
        view = app_fleet(table=self.NEEDS_NEW_LIBZ)
        plan = plan_upgrades(0, 2, view)
        self.assertEqual(plan, [up("d1", "heron", "app", "2.0"), up("d1", "heron", "libz", "2.0")])
        self.assertEqual(check_plan(0, 2, view, plan), [])
        self.assertEqual(plan_upgrades(0, 1, view), [])        # no set fits one slot
        self.assertEqual(check_plan(0, 1, view, []), [])

    def test_a_requirement_on_an_upgraded_package_pulls_its_requirer_along(self):
        view = make_view(
            {"d1": (1, [0], False, {("heron", "client"): "1.0", ("heron", "libz"): "1.0"})},
            {("heron", "client"): ["1.0", "2.0"], ("heron", "libz"): ["1.0", "2.0"]},
            {"L": ("heron", "libz", [(None, "2.0")], 50, None)},
            [("d1", "L", 99)])
        with_requires(view, {("heron", "client", "1.0"): [("libz", None, "2.0")],
                             ("heron", "client", "2.0"): [("libz", "2.0", None)]})
        plan = plan_upgrades(0, 2, view)
        self.assertEqual(plan, [up("d1", "heron", "client", "2.0"), up("d1", "heron", "libz", "2.0")])
        self.assertEqual(check_plan(0, 2, view, plan), [])
        self.assertEqual(plan_upgrades(0, 1, view), [])

    def test_deployments_needing_the_same_set_share_its_slots(self):
        view = app_fleet(deployments=("d1", "d2", "d3"), table=self.NEEDS_NEW_LIBZ)
        plan = plan_upgrades(0, 2, view)
        self.assertEqual(sorted((u["deployment_id"], u["package"]) for u in plan),
                         [(d, p) for d in ("d1", "d2", "d3") for p in ("app", "libz")])
        self.assertEqual(slots_taken([("heron", u["package"], key("heron", u["version"]))
                                      for u in plan]), 2)
        self.assertEqual(check_plan(0, 2, view, plan), [])

    def test_deployments_in_the_same_state_share_one_search_and_get_the_same_set(self):
        from unittest import mock
        from exposure import planner
        view = app_fleet(deployments=tuple(f"d{i:02}" for i in range(12)),
                         table=self.NEEDS_NEW_LIBZ)
        real = planner._Choice.solutions
        with mock.patch.object(planner._Choice, "solutions", autospec=True,
                               side_effect=real) as searched:
            plan = plan_upgrades(0, 2, view)
        self.assertLessEqual(searched.call_count, 2)           # not one search per deployment
        self.assertEqual(sorted({(u["package"], u["version"]) for u in plan}),
                         [("app", "2.0"), ("libz", "2.0")])
        self.assertEqual(len(plan), 24)
        self.assertEqual(check_plan(0, 2, view, plan), [])

    def test_a_set_competes_with_a_single_by_weight_per_slot(self):
        view = app_fleet(table=self.NEEDS_NEW_LIBZ, severity=100, criticality=5)   # worth 500
        view["deployments"]["d2"] = {"criticality": 1, "windows": {0}, "frozen": False,
                                     "packages": {("plain", "p"): key("plain", "1.0.0")}}
        view["releases"][("plain", "p")] = [(key("plain", "1.0.0"), "1.0.0"),
                                            (key("plain", "2.0.0"), "2.0.0")]
        view["advisories"]["P"] = {"ecosystem": "plain", "package": "p", "severity": 100,
                                   "exploited_day": None, "likelihood": 100, "published_day": 0,
                                   "ranges": [(None, key("plain", "2.0.0"))]}
        view["exposures"].append({"deployment_id": "d2", "advisory_id": "P", "fix_by": 99})
        # 100 for one slot is worth less than 500 for two slots (250 each): the set goes first.
        self.assertEqual(plan_upgrades(0, 3, view)[:2], [up("d1", "heron", "app", "2.0"),
                                                         up("d1", "heron", "libz", "2.0")])
        view["deployments"]["d2"]["criticality"] = 4                          # now 400 for one slot
        got = plan_upgrades(0, 2, view)
        self.assertEqual(got, [up("d2", "plain", "p", "2.0.0")])              # the set no longer fits
        self.assertEqual(check_plan(0, 2, view, got), [])


class RequirementFuzzTests(unittest.TestCase):
    """Random fleets whose releases require each other: every plan is allowed and rule 4 holds."""
    TEXTS = {"plain": ["1.0.0", "1.1.0", "1.2.0", "2.0.0"], "heron": ["1.0", "1.5", "2.0", "2.1"],
             "wren": ["1.0.0", "1.1.0", "2.0.0", "2.1.0"]}

    def view(self, rng):
        names = [(eco, f"p{i}") for eco in self.TEXTS for i in range(rng.randint(2, 4))]
        releases = {name: rng.sample(self.TEXTS[name[0]], rng.randint(2, 4)) for name in names}
        table = {}
        for index, name in enumerate(names):
            peers = [other for other in names[:index] if other[0] == name[0]]
            for text in releases[name]:
                if peers and rng.random() < .6:
                    required = []
                    for other in rng.sample(peers, rng.randint(1, min(2, len(peers)))):
                        ordered = sorted(releases[other], key=lambda t: key(name[0], t))
                        low, high = rng.choice([None, *ordered]), rng.choice([None, *ordered])
                        if low is not None and high is not None \
                                and key(name[0], low) >= key(name[0], high):
                            low = None
                        required.append((other[1], low, high))
                    table[(name[0], name[1], text)] = required
        deployments = {}
        for number in range(rng.randint(2, 5)):
            running = {name: rng.choice(releases[name]) for name in names if rng.random() < .8}
            deployments[f"d{number}"] = (rng.randint(1, 5), rng.sample(range(7), rng.randint(2, 7)),
                                         rng.random() < .1, running)
        advisories, exposures = {}, []
        for number in range(rng.randint(1, 6)):
            name = rng.choice(names)
            ordered = sorted(releases[name], key=lambda t: key(name[0], t))
            low, high = rng.choice([None, *ordered]), rng.choice([None, *ordered])
            if low is not None and high is not None and key(name[0], low) >= key(name[0], high):
                low = None
            advisories[f"A{number}"] = (name[0], name[1], [(low, high)], rng.randrange(101), None)
        for dep, (_, _, _, running) in deployments.items():
            for adv, (eco, package, ranges, *_rest) in advisories.items():
                if (eco, package) in running and inside(
                        key(eco, running[(eco, package)]),
                        [(None if lo is None else key(eco, lo), None if hi is None else key(eco, hi))
                         for lo, hi in ranges]):
                    exposures.append((dep, adv, rng.randrange(12)))
        return with_requires(make_view(deployments, releases, advisories, exposures), table)

    def test_random_fleets_with_requirements_pass_the_checker(self):
        rng = random.Random(41)
        for case in range(300):
            view = self.view(rng)
            day, slots = rng.randrange(14), rng.randint(0, 6)
            got = plan_upgrades(day, slots, view)
            self.assertEqual(got, plan_upgrades(day, slots, view))
            self.assertEqual(check_plan(day, slots, view, got), [], (case, got))


class SuccessEstimateTests(unittest.TestCase):
    """Candidates are priced by the chance their upgrade takes effect (H4s4); rule 4 is not
    touched: a candidate priced low is still planned when a slot is free."""

    def view(self, weights, teams=None):
        """Plain packages p0..: one deployment each, criticality = weight, one advisory each."""
        deployments, advisories, exposures, releases = {}, {}, [], {}
        for number, weight_ in enumerate(weights):
            package = ("plain", f"p{number}")
            deployments[f"d{number}"] = (weight_, [0], False, {package: "1.0.0"})
            releases[package] = ["1.0.0", "2.0.0"]
            advisories[f"A{number}"] = ("plain", f"p{number}", [(None, "2.0.0")], 10, None)
            exposures.append((f"d{number}", f"A{number}", 99))
        view = make_view(deployments, releases, advisories, exposures)
        for number in range(len(weights)):
            view["deployments"][f"d{number}"]["team"] = (teams or {}).get(number, "t0")
        return view

    @staticmethod
    def tried(dep, number, taken, day=2):
        return {dep: [(day, ("plain", f"p{number}"), key("plain", "2.0.0"), taken)]}

    def test_a_fresh_upgrade_beats_a_retry_of_slightly_more_weight(self):
        view = self.view([10, 7])                     # d0 weighs 100, d1 weighs 70
        self.assertEqual([u["deployment_id"] for u in plan_upgrades(7, 1, view)], ["d0"])
        view["attempts"] = self.tried("d0", 0, False)     # planned two days ago, not seen since
        self.assertEqual([u["deployment_id"] for u in plan_upgrades(7, 1, view)], ["d1"])
        view["attempts"] = self.tried("d0", 0, True)      # taken: nothing to retry
        self.assertEqual([u["deployment_id"] for u in plan_upgrades(7, 1, view)], ["d0"])

    def test_a_much_heavier_retry_is_still_planned_first(self):
        view = self.view([10, 3])
        view["attempts"] = self.tried("d0", 0, False)
        self.assertEqual([u["deployment_id"] for u in plan_upgrades(7, 1, view)], ["d0"])

    def test_a_team_whose_last_upgrades_did_not_show_is_cut(self):
        view = self.view([10, 10, 10, 10, 7], teams={0: "down", 1: "down", 2: "down"})
        view["attempts"] = {f"d{i}": [(2, ("plain", f"p{i}"), key("plain", "2.0.0"), False)]
                            for i in range(3)}
        planned = [u["deployment_id"] for u in plan_upgrades(7, 2, view)]
        self.assertEqual(sorted(planned), ["d3", "d4"])      # the three heavier ones wait
        view["attempts"]["d1"] = [(2, ("plain", "p1"), key("plain", "2.0.0"), True)]
        planned = [u["deployment_id"] for u in plan_upgrades(7, 2, view)]
        self.assertEqual(sorted(planned), ["d1", "d3"])      # 2 of 3 not taken: 67 % < 80 %

    def test_the_estimate_only_reorders_and_a_free_slot_is_still_used(self):
        view = self.view([10, 7, 4])
        view["attempts"] = self.tried("d0", 0, False)
        for slots in (0, 1, 2, 3, 5):
            plan = plan_upgrades(7, slots, view)
            self.assertEqual(check_plan(7, slots, view, plan), [], slots)
        self.assertEqual(len(plan_upgrades(7, 3, view)), 3)

    def test_a_view_without_attempts_or_teams_is_planned_as_before(self):
        view = heron_fleet(4)
        self.assertEqual(len(plan_upgrades(0, 3, view)), 4)


class AttemptFuzzTests(unittest.TestCase):
    """Random recent attempts and teams only reorder: every plan still passes the checker."""

    def test_random_attempts_never_break_the_rules_and_are_deterministic(self):
        fuzz = RequirementFuzzTests()
        rng = random.Random(77)
        for case in range(300):
            view = fuzz.view(rng)
            for number, record in view["deployments"].items():
                record["team"] = f"t{rng.randrange(3)}"
            view["attempts"] = {
                dep: [(rng.randrange(0, 5), name, rng.choice(view["releases"][name])[0],
                       rng.random() < .5)
                      for name in rng.sample(list(record["packages"]), min(2, len(record["packages"])))]
                for dep, record in view["deployments"].items() if rng.random() < .7}
            day, slots = rng.randrange(14), rng.randint(0, 6)
            got = plan_upgrades(day, slots, view)
            self.assertEqual(got, plan_upgrades(day, slots, view))
            self.assertEqual(check_plan(day, slots, view, got), [], case)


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
            self.assertLess(elapsed, 0.5, f"{ecosystem}: planner took {elapsed:.3f}s")


if __name__ == "__main__":
    unittest.main()
