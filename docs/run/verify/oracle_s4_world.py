#!/usr/bin/env python3
"""Stage-4 content oracle (X5-X7, X11): plays small world_4 quarters against a live service and
runs world_4.audit, which checks exposures, as_of, known and accepted weight against the simulator.

Usage: oracle_s4_world.py <base> <test-dir> <seed> <profile> [<profile> ...]
Each profile is a fresh quarter with the same seed; the service is reset by the quarter itself.
Stdlib only, runs in-process against the test dir of the exposure challenge.
"""
import os
import sys
import time

base, test_dir, seed = sys.argv[1], sys.argv[2], int(sys.argv[3])
profiles = sys.argv[4:]
sys.path.insert(0, test_dir)
import world_4 as sim  # noqa: E402

failed = 0
for profile in profiles:
    service = sim.Http(base)
    started = time.time()
    try:
        quarter = sim.make_quarter(seed, deployments=24, teams=3, packages=14, advisories=50,
                                   days=28, profile=profile)
        played = sim.World(quarter, service, stage=4)
        played.play()
        sim.audit(played, days="all")
        print(f"PASS world_4 {profile} seed {seed}: audit ok, calls {service.calls}, "
              f"slowest {round(service.slowest, 3)} s, {round(time.time() - started, 1)} s")
    except Exception as error:  # pylint: disable=broad-exception-caught
        failed += 1
        print(f"FAIL world_4 {profile} seed {seed}: {type(error).__name__}: {str(error)[:400]}")
    finally:
        service.close()
print(f"ORACLE {'PASS' if not failed else 'FAIL'} {len(profiles) - failed}/{len(profiles)}")
sys.exit(1 if failed else 0)
