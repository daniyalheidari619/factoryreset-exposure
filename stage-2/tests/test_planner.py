import random
import time
import unittest
from types import SimpleNamespace

from exposure.planner import plan_upgrades
from plan_rules import check_plan


def _view():
    return {
        "deployments": {
            "d1": {
                "criticality": 2,
                "windows": {0, 1},
                "packages": {"lib": (1, 0, 0), "tool": (1, 0, 0)},
            },
            "d2": {
                "criticality": 5,
                "windows": {0, 1},
                "packages": {"lib": (1, 0, 0)},
            },
        },
        "releases": {
            "lib": [(1, 0, 0), (1, 1, 0), (2, 0, 0)],
            "tool": [(1, 0, 0), (1, 1, 0)],
        },
        "advisories": {
            "A1": {
                "package": "lib",
                "ranges": [((1, 0, 0), (1, 1, 0))],
                "severity": 70,
                "exploited_day": None,
            },
            "A2": {
                "package": "lib",
                "ranges": [((1, 0, 0), (2, 0, 0))],
                "severity": 90,
                "exploited_day": 0,
            },
            "A3": {
                "package": "tool",
                "ranges": [((1, 0, 0), None)],
                "severity": 100,
                "exploited_day": None,
            },
        },
        "exposures": [
            {"deployment_id": "d1", "advisory_id": "A1", "fix_by": 30},
            {"deployment_id": "d1", "advisory_id": "A2", "fix_by": 7},
            {"deployment_id": "d1", "advisory_id": "A3", "fix_by": 7},
            {"deployment_id": "d2", "advisory_id": "A1", "fix_by": 30},
        ],
    }


class PlannerTests(unittest.TestCase):
    def test_day_windows_package_scope_newer_release_and_closure(self):
        view = _view()
        result = plan_upgrades(7, 5, view)
        self.assertEqual(
            result,
            [
                {"deployment_id": "d1", "package": "lib", "version": "2.0.0"},
                {"deployment_id": "d2", "package": "lib", "version": "2.0.0"},
            ],
        )
        self.assertNotIn("tool", [upgrade["package"] for upgrade in result])

    def test_only_deployments_with_a_window_for_the_plan_day_are_eligible(self):
        view = _view()
        view["deployments"]["d2"]["windows"] = {1}
        result = plan_upgrades(7, 5, view)
        self.assertEqual(
            result,
            [{"deployment_id": "d1", "package": "lib", "version": "2.0.0"}],
        )

    def test_slots_zero_and_limits_plan_size(self):
        view = _view()
        self.assertEqual(plan_upgrades(7, 0, view), [])
        self.assertEqual(len(plan_upgrades(7, 1, view)), 1)

    def test_requires_a_newer_released_version(self):
        view = _view()
        view["releases"]["lib"] = [(1, 0, 0)]
        self.assertEqual(plan_upgrades(7, 5, view), [])

    def test_accepts_attribute_backed_view(self):
        view = _view()
        expected = plan_upgrades(7, 5, view)
        self.assertEqual(
            plan_upgrades(7, 5, SimpleNamespace(**view)),
            expected,
        )

    def test_one_upgrade_per_deployment_and_package(self):
        view = _view()
        result = plan_upgrades(7, 10, view)
        pairs = [(row["deployment_id"], row["package"]) for row in result]
        self.assertEqual(len(pairs), len(set(pairs)))
        self.assertEqual(len(result), 2)

    def test_selects_a_release_outside_every_known_range_of_the_package(self):
        view = _view()
        result = plan_upgrades(7, 2, view)
        # 1.1.0 closes A1 for d2 but lies inside A2's range; 2.0.0 lies inside none.
        self.assertEqual(result[1]["version"], "2.0.0")

    def test_skips_exposures_without_any_closing_release(self):
        view = _view()
        view["releases"]["tool"].append((2, 0, 0))
        self.assertEqual(
            plan_upgrades(7, 10, view),
            [
                {"deployment_id": "d1", "package": "lib", "version": "2.0.0"},
                {"deployment_id": "d2", "package": "lib", "version": "2.0.0"},
            ],
        )

    def test_weight_then_identifier_tie_breaks_and_output_is_deterministic(self):
        view = _view()
        expected = plan_upgrades(7, 10, view)
        self.assertEqual(expected[0]["deployment_id"], "d1")
        shuffled = dict(view)
        shuffled["exposures"] = list(reversed(view["exposures"]))
        self.assertEqual(plan_upgrades(7, 10, shuffled), expected)

        # With equal weights, deployment ID and then advisory ID determine order.
        tie_view = {
            "deployments": {
                "d2": {"criticality": 1, "windows": {0}, "packages": {"p": (1, 0, 0)}},
                "d1": {"criticality": 1, "windows": {0}, "packages": {"p": (1, 0, 0)}},
            },
            "releases": {"p": [(1, 0, 0), (2, 0, 0), (3, 0, 0)]},
            "advisories": {
                "B": {"package": "p", "ranges": [((1, 0, 0), (2, 0, 0))],
                      "severity": 1, "exploited_day": None},
                "A": {"package": "p", "ranges": [((1, 0, 0), (3, 0, 0))],
                      "severity": 1, "exploited_day": None},
            },
            "exposures": [
                {"deployment_id": "d2", "advisory_id": "B", "fix_by": 10},
                {"deployment_id": "d1", "advisory_id": "B", "fix_by": 10},
                {"deployment_id": "d1", "advisory_id": "A", "fix_by": 10},
            ],
        }
        self.assertEqual(
            plan_upgrades(0, 10, tie_view),
            [
                {"deployment_id": "d1", "package": "p", "version": "3.0.0"},
                {"deployment_id": "d2", "package": "p", "version": "3.0.0"},
            ],
        )

    def test_uses_the_newest_version_after_multiple_ranges(self):
        view = {
            "deployments": {
                "d": {"criticality": 1, "windows": {0}, "packages": {"p": (1, 0, 0)}}
            },
            "releases": {"p": [(1, 0, 0), (1, 1, 0), (1, 2, 0), (2, 0, 0)]},
            "advisories": {
                "A": {
                    "package": "p",
                    "ranges": [((1, 0, 0), (1, 1, 0)), ((1, 1, 0), (1, 2, 0))],
                    "severity": 1,
                    "exploited_day": None,
                }
            },
            "exposures": [{"deployment_id": "d", "advisory_id": "A", "fix_by": 9}],
        }
        self.assertEqual(
            plan_upgrades(0, 1, view),
            [{"deployment_id": "d", "package": "p", "version": "2.0.0"}],
        )

    def test_rule_checker_accepts_the_baseline_plan(self):
        view = _view()
        plan = plan_upgrades(7, 10, view)
        self.assertEqual(check_plan(7, 10, view, plan), [])

    def test_rule_four_flags_an_underfilled_plan_with_a_closable_open_exposure(self):
        view = _view()
        plan = [{"deployment_id": "d1", "package": "lib", "version": "2.0.0"}]
        violations = check_plan(7, 3, view, plan)
        self.assertEqual(len(violations), 1)
        self.assertTrue(violations[0].startswith("R4:"))

    def test_rule_four_allows_a_full_plan_and_does_not_require_nonclosing_upgrades(self):
        view = _view()
        # A non-closing upgrade is still R3-allowed; filling the only slot is
        # sufficient even though another deployment remains exposed.
        plan = [{"deployment_id": "d1", "package": "lib", "version": "1.1.0"}]
        self.assertEqual(check_plan(7, 1, view, plan), [])

    def test_rule_four_allows_an_underfilled_plan_when_no_closure_is_released(self):
        view = _view()
        view["releases"]["lib"] = [(1, 0, 0)]
        self.assertEqual(check_plan(7, 10, view, []), [])

    def test_rule_checker_reports_rule_three_violations(self):
        view = _view()
        invalid_plan = [
            {"deployment_id": "d1", "package": "lib", "version": "1.0.0"},
            {"deployment_id": "d1", "package": "lib", "version": "1.1.0"},
        ]
        violations = check_plan(7, 1, view, invalid_plan)
        self.assertTrue(any("exceeding slots" in item for item in violations))
        self.assertTrue(any("duplicate upgrade" in item for item in violations))
        self.assertTrue(any("not newer" in item for item in violations))

    def test_rule_three_checks_window_package_and_release_constraints(self):
        view = _view()
        view["deployments"]["d2"]["windows"] = {1}
        violations = check_plan(
            7,
            10,
            view,
            [
                {"deployment_id": "d2", "package": "lib", "version": "1.1.0"},
                {"deployment_id": "d1", "package": "missing", "version": "1.1.0"},
                {"deployment_id": "d1", "package": "lib", "version": "9.9.9"},
            ],
        )
        self.assertTrue(any("no window" in item for item in violations))
        self.assertTrue(any("does not run package missing" in item for item in violations))
        self.assertTrue(any("is not released" in item for item in violations))

    def test_maximum_volume_finishes_within_budget(self):
        # 300 deployments x one package x 600 advisories = 180,000 open rows.
        releases = [(1, 0, index) for index in range(3000)]
        releases[-1] = (2, 0, 0)
        deployments = {
            f"d{index:03}": {
                "criticality": index % 5 + 1,
                "windows": {0},
                "packages": {"p": (1, 0, 0)},
            }
            for index in range(300)
        }
        advisories = {
            f"A{index:03}": {
                "package": "p",
                "ranges": [((1, 0, 0), (1, 0, 1))],
                "severity": index % 101,
                "exploited_day": None,
            }
            for index in range(600)
        }
        exposures = [
            {"deployment_id": deployment_id, "advisory_id": advisory_id, "fix_by": 100}
            for deployment_id in deployments
            for advisory_id in advisories
        ]
        random.Random(1).shuffle(exposures)
        view = {
            "deployments": deployments,
            "releases": {"p": releases},
            "advisories": advisories,
            "exposures": exposures,
        }

        started = time.perf_counter()
        result = plan_upgrades(0, 1000, view)
        elapsed = time.perf_counter() - started

        self.assertEqual(len(result), 300)
        self.assertLessEqual(elapsed, 0.3, f"planner took {elapsed:.3f}s")


def _single(releases, advisories, current=(1, 0, 0), criticality=1):
    """One deployment `d` running `current` of package `p`, exposed to every advisory in `advisories`."""
    return {
        "deployments": {"d": {"criticality": criticality, "windows": {0},
                              "packages": {"p": current}}},
        "releases": {"p": releases},
        "advisories": {
            name: {"package": "p", "ranges": ranges, "severity": severity,
                   "exploited_day": None}
            for name, (ranges, severity) in advisories.items()},
        "exposures": [{"deployment_id": "d", "advisory_id": name, "fix_by": 99}
                      for name in advisories],
    }


def _brute_best(view, pair, day):
    """The (closed weight, -still open, -index) best of a pair by direct enumeration."""
    from exposure.domain import inside, weight
    deployment_id, package = pair
    deployment = view["deployments"][deployment_id]
    releases = view["releases"][package]
    held = [e for e in view["exposures"]
            if e["deployment_id"] == deployment_id
            and view["advisories"][e["advisory_id"]]["package"] == package]
    best = None
    for index, version in enumerate(releases):
        if version <= deployment["packages"][package]:
            continue
        closed = [e for e in held
                  if not inside(version, view["advisories"][e["advisory_id"]]["ranges"])]
        if not closed:
            continue
        score = sum(weight(deployment["criticality"],
                           view["advisories"][e["advisory_id"]]["severity"],
                           view["advisories"][e["advisory_id"]]["exploited_day"],
                           e["fix_by"], day) for e in closed)
        known = any(inside(version, a["ranges"]) for a in view["advisories"].values()
                    if a["package"] == package)
        key = (score, not known, len(closed), index)
        if best is None or key > best[0]:
            best = (key, version)
    return best


class ClosedWeightTests(unittest.TestCase):
    def test_picks_the_version_that_closes_several_advisories(self):
        view = _single(
            [(1, 0, 0), (1, 1, 0), (1, 2, 0), (2, 0, 0)],
            {"X": ([((1, 0, 0), (1, 1, 0))], 90), "Y": ([((1, 0, 0), (1, 2, 0))], 40)})
        self.assertEqual(plan_upgrades(0, 1, view),
                         [{"deployment_id": "d", "package": "p", "version": "2.0.0"}])
        # 1.1.0 would close only X (weight 90 < 130): never chosen over a version closing both.
        view["releases"]["p"].remove((2, 0, 0))
        self.assertEqual(plan_upgrades(0, 1, view)[0]["version"], "1.2.0")

    def test_prefers_the_larger_closed_weight_over_the_oldest_closing_version(self):
        # 1.1.0 closes X (weight 50); 1.2.0 reopens nothing but closes only Y; Y is heavier.
        view = _single(
            [(1, 0, 0), (1, 1, 0), (1, 2, 0)],
            {"X": ([((1, 0, 0), (1, 1, 0))], 50),
             "Y": ([((1, 0, 0), (1, 1, 0)), ((1, 1, 0), (1, 2, 0))], 80)})
        self.assertEqual(plan_upgrades(0, 1, view)[0]["version"], "1.2.0")

    def test_equal_weight_prefers_fewer_open_advisories_then_the_newest_version(self):
        view = _single(
            [(1, 0, 0), (1, 1, 0), (1, 2, 0), (1, 3, 0)],
            {"X": ([((1, 0, 0), (1, 1, 0))], 10),
             "Z": ([((1, 1, 0), (1, 2, 0))], 0)})
        # 1.1.0 closes X (weight 10) and lies inside Z; 1.2.0 and 1.3.0 close X and Z: the newest.
        self.assertEqual(plan_upgrades(0, 1, view)[0]["version"], "1.3.0")
        view = _single([(1, 0, 0), (1, 1, 0), (1, 2, 0)],
                       {"X": ([((1, 0, 0), (1, 1, 0))], 10)})
        self.assertEqual(plan_upgrades(0, 1, view)[0]["version"], "1.2.0")

    def test_avoids_versions_inside_a_known_range_that_is_not_open_on_the_pair(self):
        view = _single(
            [(1, 0, 0), (1, 1, 0), (1, 2, 0), (1, 3, 0)],
            {"X": ([((1, 0, 0), (1, 1, 0))], 50), "Later": ([((1, 3, 0), None)], 90)})
        # Only X is open (the pair runs 1.0.0); 1.3.0 would reopen exposure to Later.
        view["exposures"] = [e for e in view["exposures"] if e["advisory_id"] == "X"]
        self.assertEqual(plan_upgrades(0, 1, view)[0]["version"], "1.2.0")

    def test_a_version_that_closes_nothing_is_never_planned(self):
        view = _single([(1, 0, 0), (1, 1, 0)], {"X": ([((1, 0, 0), None)], 90)})
        self.assertEqual(plan_upgrades(0, 5, view), [])

    def test_a_zero_weight_closing_upgrade_still_fills_a_free_slot(self):
        view = _single([(1, 0, 0), (1, 1, 0)], {"X": ([((1, 0, 0), (1, 1, 0))], 0)})
        plan = plan_upgrades(0, 3, view)
        self.assertEqual(plan, [{"deployment_id": "d", "package": "p", "version": "1.1.0"}])
        self.assertEqual(check_plan(0, 3, view, plan), [])

    def test_pairs_rank_by_closed_weight_then_ids(self):
        view = {
            "deployments": {
                "b": {"criticality": 1, "windows": {0}, "packages": {"p": (1, 0, 0)}},
                "a": {"criticality": 1, "windows": {0}, "packages": {"p": (1, 0, 0)}},
                "c": {"criticality": 3, "windows": {0}, "packages": {"p": (1, 0, 0)}},
            },
            "releases": {"p": [(1, 0, 0), (1, 1, 0)]},
            "advisories": {"X": {"package": "p", "ranges": [((1, 0, 0), (1, 1, 0))],
                                 "severity": 10, "exploited_day": None}},
            "exposures": [{"deployment_id": d, "advisory_id": "X", "fix_by": 9}
                          for d in ("b", "a", "c")],
        }
        self.assertEqual([u["deployment_id"] for u in plan_upgrades(0, 3, view)], ["c", "a", "b"])
        self.assertEqual([u["deployment_id"] for u in plan_upgrades(0, 2, view)], ["c", "a"])

    def test_random_views_match_direct_enumeration_and_satisfy_rules_three_and_four(self):
        rng = random.Random(7)
        for case in range(300):
            releases = sorted({(1, rng.randrange(6), rng.randrange(3)) for _ in range(rng.randrange(1, 9))})
            advisories = {}
            for number in range(rng.randrange(1, 5)):
                ranges = []
                for _ in range(rng.randrange(1, 3)):
                    low = rng.choice([None, *releases])
                    high = rng.choice([None, *releases, (1, 9, 9)])
                    if low is not None and high is not None and low >= high:
                        low = None
                    ranges.append((low, high))
                advisories[f"A{number}"] = (ranges, rng.randrange(0, 101))
            view = _single(releases, advisories, current=rng.choice(releases),
                           criticality=rng.randrange(1, 6))
            day = 0
            plan = plan_upgrades(day, 3, view)
            self.assertEqual(plan, plan_upgrades(day, 3, view))
            self.assertEqual(check_plan(day, 3, view, plan), [], (case, view, plan))
            best = _brute_best(view, ("d", "p"), day)
            expected = [] if best is None else [{
                "deployment_id": "d", "package": "p",
                "version": ".".join(map(str, best[1]))}]
            self.assertEqual(plan, expected, (case, view))


class RuleCleanTests(unittest.TestCase):
    def test_random_plans_stay_rule_clean_and_deterministic(self):
        rng = random.Random(11)
        for case in range(200):
            releases = sorted({(1, rng.randrange(5), rng.randrange(3)) for _ in range(rng.randrange(2, 8))})
            deployments, exposures, advisories = {}, [], {}
            for number in range(rng.randrange(1, 4)):
                low = rng.choice([None, *releases[:-1]])
                high = rng.choice([None, *releases[1:]])
                if low is not None and high is not None and low >= high:
                    low = None
                advisories[f"A{number}"] = {
                    "package": "p", "ranges": [(low, high)], "severity": rng.randrange(101),
                    "exploited_day": rng.choice([None, rng.randrange(10)])}
            for name in ("d1", "d2", "d3"):
                deployments[name] = {
                    "criticality": rng.randint(1, 5),
                    "windows": set(rng.sample(range(7), rng.randint(1, 7))),
                    "packages": {"p": rng.choice(releases)}}
                exposures += [{"deployment_id": name, "advisory_id": a, "fix_by": rng.randrange(15)}
                              for a in advisories]
            view = {"deployments": deployments, "releases": {"p": releases},
                    "advisories": advisories, "exposures": exposures}
            day, slots = rng.randrange(14), rng.randrange(0, 5)
            plan = plan_upgrades(day, slots, view)
            self.assertEqual(plan, plan_upgrades(day, slots, view))
            self.assertEqual(check_plan(day, slots, view, plan), [], (case, view, plan))


if __name__ == "__main__":
    unittest.main()
