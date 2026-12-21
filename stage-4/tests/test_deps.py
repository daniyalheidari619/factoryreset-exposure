"""Requirement graph, simultaneous rule-3 checks, and complete closing-set search."""

import itertools
import random
import unittest

from exposure.deps import allowed, closing_sets, via
from exposure.versions import key


ECO = "plain"


def version(text):
    return key(ECO, text)


def node(name, ecosystem=ECO):
    return ecosystem, name


def requirements(entries):
    """Build the callable expected by deps.py from (source, version) -> edges."""
    return lambda package, release: entries.get((package, release), [])


def req(package, introduced=None, fixed=None):
    return package, (
        None if introduced is None else version(introduced),
        None if fixed is None else version(fixed),
    )


class ViaTests(unittest.TestCase):
    def test_roots_flow_through_a_diamond_but_unrooted_cycles_stay_empty(self):
        packages = {node(name): version("1.0.0") for name in
                    ("api", "app", "libz", "tool", "worker", "x", "y")}
        rules = {}
        for root in ("api", "app"):
            rules[(node(root), version("1.0.0"))] = [req("libz")]
        rules[(node("libz"), version("1.0.0"))] = [req("tool"), req("worker")]
        rules[(node("x"), version("1.0.0"))] = [req("y")]
        rules[(node("y"), version("1.0.0"))] = [req("x")]

        got = via(packages, requirements(rules))
        self.assertEqual(got[node("api")], ["api"])
        self.assertEqual(got[node("app")], ["app"])
        self.assertEqual(got[node("libz")], ["api", "app"])
        self.assertEqual(got[node("tool")], ["api", "app"])
        self.assertEqual(got[node("worker")], ["api", "app"])
        self.assertEqual(got[node("x")], [])
        self.assertEqual(got[node("y")], [])

    def test_missing_dependency_is_not_an_edge(self):
        packages = {node("app"): version("1.0.0")}
        rules = {(node("app"), version("1.0.0")): [req("not-installed")]}
        self.assertEqual(via(packages, requirements(rules)), {node("app"): ["app"]})

    def test_listed_requirement_creates_edge_even_when_running_range_is_unsatisfied(self):
        packages = {node("app"): version("1.0.0"), node("libz"): version("1.0.0")}
        rules = {(node("app"), version("1.0.0")): [
            req("libz", introduced="2.0.0")
        ]}
        self.assertEqual(via(packages, requirements(rules))[node("libz")], ["app"])


class AllowedTests(unittest.TestCase):
    def setUp(self):
        self.libz1 = version("1.0.0")
        self.libz11 = version("1.1.0")
        self.libz2 = version("2.0.0")
        self.api1 = version("1.0.0")
        self.api2 = version("2.0.0")
        self.worker1 = version("1.0.0")
        self.worker2 = version("2.0.0")
        self.packages = {
            node("libz"): self.libz1,
            node("api"): self.api1,
            node("worker"): self.worker1,
        }
        self.rules = {
            (node("api"), self.api1): [req("libz", fixed="1.1.0")],
            (node("api"), self.api2): [req("libz", introduced="1.1.0")],
            (node("worker"), self.worker1): [req("libz", fixed="1.1.0")],
            (node("worker"), self.worker2): [
                req("libz", introduced="1.1.0", fixed="2.0.0")
            ],
        }
        self.requires_of = requirements(self.rules)

    def test_simultaneous_client_and_library_upgrades_are_allowed(self):
        upgrades = {node("libz"): self.libz11, node("api"): self.api2,
                    node("worker"): self.worker2}
        self.assertTrue(allowed(self.packages, upgrades, self.requires_of))

    def test_incoming_requirements_are_checked_and_bad_library_target_rejected(self):
        self.assertFalse(allowed(self.packages, {node("libz"): self.libz11},
                                 self.requires_of))
        upgrades = {node("libz"): self.libz2, node("api"): self.api2,
                    node("worker"): self.worker2}
        self.assertFalse(allowed(self.packages, upgrades, self.requires_of))

    def test_unrelated_preexisting_broken_requirement_does_not_block(self):
        packages = {node("app"): version("1.0.0"), node("libz"): version("1.0.0"),
                    node("other"): version("1.0.0")}
        rules = {
            (node("app"), version("1.0.0")): [req("libz", introduced="2.0.0")],
        }
        self.assertTrue(allowed(packages, {node("other"): version("2.0.0")},
                                requirements(rules)))

    def test_upgraded_requirement_on_a_never_released_package_is_rejected(self):
        packages = {node("app"): version("1.0.0"), node("libz"): version("1.0.0")}
        rules = {(node("app"), version("2.0.0")): [req("libz")]}
        releases = {
            node("app"): [version("1.0.0"), version("2.0.0")],
            node("libz"): [],
        }
        self.assertFalse(allowed(
            packages, {node("app"): version("2.0.0")},
            requirements(rules), releases))


class ClosingSetTests(unittest.TestCase):
    def _spec_example(self):
        libz1, libz11, libz2 = map(version, ("1.0.0", "1.1.0", "2.0.0"))
        api1, api2 = map(version, ("1.0.0", "2.0.0"))
        worker1, worker2 = map(version, ("1.0.0", "2.0.0"))
        packages = {node("libz"): libz1, node("api"): api1, node("worker"): worker1}
        releases = {
            node("libz"): [libz1, libz11, libz2],
            node("api"): [api1, api2],
            node("worker"): [worker1, worker2],
        }
        rules = {
            (node("api"), api1): [req("libz", fixed="1.1.0")],
            (node("api"), api2): [req("libz", introduced="1.1.0")],
            (node("worker"), worker1): [req("libz", fixed="1.1.0")],
            (node("worker"), worker2): [
                req("libz", introduced="1.1.0", fixed="2.0.0")
            ],
        }
        return packages, releases, requirements(rules), libz11, libz2

    def test_spec_example_finds_three_upgrades_and_rejects_libz_2(self):
        packages, releases, requires_of, libz11, libz2 = self._spec_example()
        got = closing_sets(packages, node("libz"), [(None, libz11)],
                           releases, requires_of)
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0], {
            node("api"): version("2.0.0"),
            node("libz"): libz11,
            node("worker"): version("2.0.0"),
        })
        self.assertNotEqual(got[0][node("libz")], libz2)
        self.assertTrue(allowed(packages, got[0], requires_of))

    def test_remaining_slots_filter_complete_minimum_sets(self):
        packages, releases, requires_of, _, _ = self._spec_example()
        args = (packages, node("libz"), [(None, version("1.1.0"))],
                releases, requires_of)
        self.assertEqual(len(closing_sets(*args, remaining_slots=3)), 1)
        self.assertEqual(closing_sets(*args, remaining_slots=2), [])

    def test_shared_upgrade_can_join_a_plan_slot_at_zero_incremental_cost(self):
        packages = {
            node("libz", "wren"): version("1.0.0"),
            node("api", "wren"): version("1.0.0"),
            node("worker", "wren"): version("1.0.0"),
        }
        libz2 = version("2.0.0")
        api2 = version("2.0.0")
        worker2 = version("2.0.0")
        releases = {
            node("libz", "wren"): [version("1.0.0"), libz2],
            node("api", "wren"): [version("1.0.0"), api2],
            node("worker", "wren"): [version("1.0.0"), worker2],
        }
        rules = {
            (node("api", "wren"), version("1.0.0")): [("libz", (None, libz2))],
            (node("api", "wren"), api2): [("libz", (libz2, None))],
            (node("worker", "wren"), version("1.0.0")): [("libz", (None, libz2))],
            (node("worker", "wren"), worker2): [("libz", (libz2, None))],
        }
        result = closing_sets(
            packages, node("libz", "wren"), [(None, libz2)], releases,
            requirements(rules), remaining_slots=0,
            used_slots={
                ("wren", "libz", libz2), ("wren", "api", api2),
                ("wren", "worker", worker2),
            },
        )
        self.assertEqual(result, [{
            node("api", "wren"): api2,
            node("libz", "wren"): libz2,
            node("worker", "wren"): worker2,
        }])

    def test_equal_size_solutions_prefer_fewer_new_slots(self):
        packages = {
            node("libz", "wren"): version("1.0.0"),
            node("api", "wren"): version("1.0.0"),
            node("worker", "wren"): version("1.0.0"),
        }
        libz11, libz12 = version("1.1.0"), version("1.2.0")
        api2, worker2 = version("2.0.0"), version("2.0.0")
        releases = {
            node("libz", "wren"): [version("1.0.0"), libz11, libz12],
            node("api", "wren"): [version("1.0.0"), api2],
            node("worker", "wren"): [version("1.0.0"), worker2],
        }
        rules = {
            (node("api", "wren"), version("1.0.0")): [("libz", (None, libz11))],
            (node("api", "wren"), api2): [("libz", (libz11, None))],
            (node("worker", "wren"), version("1.0.0")): [("libz", (None, libz11))],
            (node("worker", "wren"), worker2): [("libz", (libz11, None))],
        }
        result = closing_sets(
            packages, node("libz", "wren"), [(None, libz11)],
            releases, requirements(rules),
            used_slots={
                ("wren", "libz", libz12), ("wren", "api", api2),
                ("wren", "worker", worker2),
            },
        )
        self.assertEqual(len(result), 2)
        self.assertEqual(result[0][node("libz", "wren")], libz12)
        self.assertEqual(result[1][node("libz", "wren")], libz11)

    def test_existing_deployment_upgrade_is_combined_and_not_duplicated(self):
        packages, releases, requires_of, libz11, _ = self._spec_example()
        planned = {node("api"): version("2.0.0")}
        result = closing_sets(
            packages, node("libz"), [(None, libz11)], releases, requires_of,
            planned_upgrades=planned, remaining_slots=2,
        )
        self.assertEqual(len(result), 1)
        self.assertNotIn(node("api"), result[0])
        self.assertTrue(allowed(packages, {**planned, **result[0]}, requires_of, releases))

    def test_existing_plan_upgrade_can_make_a_closing_set_invalid(self):
        packages = {
            node("libz"): version("1.0.0"),
            node("api"): version("1.0.0"),
            node("worker"): version("1.0.0"),
        }
        libz2 = version("2.0.0")
        api2 = version("2.0.0")
        worker15, worker2 = version("1.5.0"), version("2.0.0")
        releases = {
            node("libz"): [version("1.0.0"), version("1.1.0"), libz2],
            node("api"): [version("1.0.0"), api2],
            node("worker"): [version("1.0.0"), worker15, worker2],
        }
        rules = {
            (node("api"), version("1.0.0")): [req("libz", fixed="2.0.0")],
            (node("api"), api2): [req("libz", introduced="2.0.0")],
            (node("worker"), version("1.0.0")): [req("libz", fixed="2.0.0")],
            (node("worker"), worker15): [
                req("libz", introduced="2.0.0", fixed="3.0.0")
            ],
            (node("worker"), worker2): [req("libz", introduced="3.0.0")],
        }
        requires_of = requirements(rules)
        ranges = [(None, libz2)]
        self.assertTrue(closing_sets(
            packages, node("libz"), ranges, releases, requires_of))
        self.assertEqual(closing_sets(
            packages, node("libz"), ranges, releases, requires_of,
            planned_upgrades={node("worker"): worker2}, remaining_slots=2), [])

    def test_four_package_dependency_chain_needs_all_four(self):
        packages = {node(f"p{i}"): version("1.0.0") for i in range(4)}
        releases = {node(f"p{i}"): [version("1.0.0"), version("2.0.0")]
                    for i in range(4)}
        rules = {}
        for i in range(1, 4):
            rules[(node(f"p{i}"), version("1.0.0"))] = [
                req(f"p{i - 1}", fixed="2.0.0")
            ]
            rules[(node(f"p{i}"), version("2.0.0"))] = [
                req(f"p{i - 1}", introduced="2.0.0")
            ]
        got = closing_sets(packages, node("p0"), [(None, version("2.0.0"))],
                           releases, requirements(rules))
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0], {node(f"p{i}"): version("2.0.0") for i in range(4)})

    def test_no_solution_when_a_fixed_client_cannot_be_upgraded(self):
        packages = {node("libz"): version("1.0.0"), node("client"): version("1.0.0")}
        releases = {node("libz"): [version("1.0.0"), version("2.0.0")],
                    node("client"): [version("1.0.0")]}
        rules = {(node("client"), version("1.0.0")): [
            req("libz", fixed="2.0.0")
        ]}
        self.assertEqual(closing_sets(
            packages, node("libz"), [(None, version("2.0.0"))], releases,
            requirements(rules)), [])

    def test_accepts_stage_three_release_tuples(self):
        packages = {node("libz"): version("1.0.0")}
        releases = {node("libz"): [
            (version("1.0.0"), "1.0.0", []),
            (version("2.0.0"), "2.0.0", []),
        ]}
        self.assertEqual(closing_sets(
            packages, node("libz"), [(None, version("2.0.0"))], releases,
            requirements({})), [{node("libz"): version("2.0.0")}])

    @staticmethod
    def _brute_allowed(packages, upgrades, requires_of):
        final = dict(packages)
        final.update(upgrades)
        changed = set(upgrades)
        for source, source_version in final.items():
            for package_name, (introduced, fixed) in requires_of(source, source_version):
                target = (source[0], package_name)
                if source not in changed and target not in changed:
                    continue
                if target not in final:
                    return False
                version_key = final[target]
                if introduced is not None and version_key < introduced:
                    return False
                if fixed is not None and version_key >= fixed:
                    return False
        return True

    def test_random_small_graphs_match_exhaustive_brute_force(self):
        rng = random.Random(7319)
        for case in range(120):
            package_count = rng.randint(1, 5)
            version_count = rng.randint(2, 4)
            names = [node(f"p{i}") for i in range(package_count)]
            all_versions = [version(f"{i}.0.0") for i in range(version_count)]
            packages = {
                name: all_versions[rng.randrange(max(1, version_count - 1))]
                for name in names
            }
            releases = {name: list(all_versions) for name in names}
            rules = {}
            for source in names:
                targets = [name for name in names if name != source]
                for source_version in all_versions:
                    chosen = rng.sample(targets, rng.randint(0, min(2, len(targets))))
                    edges = []
                    for target in chosen:
                        lower_index = rng.randrange(version_count)
                        upper_index = rng.randrange(lower_index + 1, version_count + 1)
                        lower = None if rng.random() < 0.4 else all_versions[lower_index]
                        upper = None if upper_index == version_count else all_versions[upper_index]
                        edges.append((target[1], (lower, upper)))
                    rules[(source, source_version)] = edges
            requires_of = requirements(rules)
            target = rng.choice(names)
            running_index = all_versions.index(packages[target])
            ceiling = all_versions[running_index + 1]
            ranges = [(None, ceiling)]

            choices = {
                name: [packages[name], *[v for v in all_versions if v > packages[name]]]
                for name in names
            }
            exhaustive = []
            for assignment in itertools.product(*(choices[name] for name in names)):
                upgrades = {name: chosen for name, chosen in zip(names, assignment)
                            if chosen != packages[name]}
                if target not in upgrades:
                    continue
                if upgrades[target] < ceiling:  # still inside [None, ceiling)
                    continue
                if self._brute_allowed(packages, upgrades, requires_of):
                    exhaustive.append(upgrades)
            minimum = min((len(item) for item in exhaustive), default=None)
            expected = [] if minimum is None else [
                item for item in exhaustive if len(item) == minimum
            ]
            expected.sort(key=lambda solution: tuple(sorted(solution.items())))
            actual = closing_sets(packages, target, ranges, releases, requires_of)
            self.assertEqual(actual, expected, f"random graph {case}")


if __name__ == "__main__":
    unittest.main()
