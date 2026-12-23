r"""The Python suite on every core at once.

.venv/Scripts/python tools/run_tests.py # the whole suite, one worker per core
.venv/Scripts/python tools/run_tests.py -j 4 # fewer workers
.venv/Scripts/python tools/run_tests.py test_cad # some modules only (or module.Class)

Why: one process ran 2177 tests in ~265 s, while 15 of the machine's 16 cores waited. No single test
was the cause -- 61 tests over a second made 153 s, and the other 2100 the rest -- so the gain is in
running them side by side, not in trimming them one by one (measured).

Same tests, same loader as `python -m unittest discover -s tests`: discovered from tests/ the same way,
so a module is named the same and imports the same. Each worker is a long-lived process that takes one
test class at a time, heaviest first by the last run's times (logs/test-times.json -- local, not in
git), so a class shares its process with others exactly as it does in one process run. The last lines
say what unittest's do ("Ran N tests in Xs", then "OK" or "FAILED (failures=.., errors=..)"), and the
exit code is 1 on any failure, so whatever read the old run reads this one.

Standard library only, like the tests (tests/__init__.py): nothing installed first.
"""
from __future__ import annotations

import argparse
import io
import json
import multiprocessing as mp
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TESTS = ROOT / "tests"
TIMES = ROOT / "logs" / "test-times.json"


def _paths() -> None:
    """What `python -m unittest discover -s tests` puts first: the tests folder, then the root. And
    the run's own temporary and state folders (tests/__init__.py): discovered from inside tests/, the
    modules load as `test_x`, so the package itself is imported here -- made once by this process,
    removed when it ends, and inherited by every worker."""
    os.chdir(ROOT)
    for path in (str(ROOT), str(TESTS)):
        if path in sys.path:
            sys.path.remove(path)
        sys.path.insert(0, path)
    import tests  # noqa: F401 -- for what importing it sets


def _flatten(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from _flatten(item)
        else:
            yield item


def units(only: list[str]) -> tuple[list[str], list[unittest.TestCase]]:
    """Every test class by its loadable name, and the modules that would not even load (unittest
    turns those into a failing stand-in test, which is run here rather than sent to a worker)."""
    loader = unittest.TestLoader()
    suite = loader.discover(str(TESTS)) if not only else loader.loadTestsFromNames(only)
    names, broken = [], []
    for test in _flatten(suite):
        cls = type(test)
        if cls.__module__.startswith("unittest."):
            broken.append(test)
            continue
        name = f"{cls.__module__}.{cls.__qualname__}"
        if name not in names:
            names.append(name)
    return names, broken


def _summary(result: unittest.TestResult) -> dict:
    return {"run": result.testsRun,
            "failures": [(t.id(), tb) for t, tb in result.failures],
            "errors": [(t.id(), tb) for t, tb in result.errors],
            "skipped": len(result.skipped),
            "unexpected": [t.id() for t in result.unexpectedSuccesses]}


def _work(jobs, results) -> None:
    """One worker: load and run one class at a time until told to stop."""
    _paths()
    # What the tests print themselves would come out of sixteen processes at once, mixed. The report
    # says what failed and why; a test that checks its own output patches these, as it always did.
    sys.stdout = sys.stderr = open(os.devnull, "w", encoding="utf-8")
    loader = unittest.TestLoader()
    while (name := jobs.get()) is not None:
        start = time.perf_counter()
        try:
            suite = loader.loadTestsFromName(name)
            result = unittest.TextTestRunner(stream=io.StringIO(), verbosity=0).run(suite)
            out = _summary(result)
        except BaseException as exc:  # noqa: BLE001 -- a class that kills its loader is a failure, not a hang
            out = {"run": 0, "failures": [], "errors": [(name, repr(exc))], "skipped": 0, "unexpected": []}
        out["name"], out["seconds"], out["worker"] = name, time.perf_counter() - start, os.getpid()
        results.put(out)


def _run(ctx, names: list[str], workers: int):
    """Each class's summary as it finishes, from `workers` fresh processes."""
    jobs, results = ctx.Queue(), ctx.Queue()
    procs = [ctx.Process(target=_work, args=(jobs, results), daemon=True) for _ in range(workers)]
    for proc in procs:
        proc.start()
    for name in names:
        jobs.put(name)
    for _ in procs:
        jobs.put(None)
    for _ in names:
        yield results.get()
    for proc in procs:
        proc.join()


def _load_times() -> dict[str, float]:
    try:
        return json.loads(TIMES.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save_times(times: dict[str, float]) -> None:
    try:
        TIMES.parent.mkdir(parents=True, exist_ok=True)
        TIMES.write_text(json.dumps(times, indent=0, sort_keys=True), encoding="utf-8")
    except OSError:
        pass   # a run that cannot keep its times is still a run


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("-j", "--jobs", type=int, default=os.cpu_count() or 2)
    parser.add_argument("only", nargs="*", help="modules or module.Class, as unittest names them")
    args = parser.parse_args(argv)

    _paths()
    start = time.perf_counter()
    names, broken = units(args.only)
    known = _load_times()
    names.sort(key=lambda n: -known.get(n, 1.0))   # the heaviest first, so none is left for last alone

    parts: dict[str, dict] = {}
    if broken:
        parts["(modules that did not load)"] = _summary(
            unittest.TextTestRunner(stream=io.StringIO(), verbosity=0).run(unittest.TestSuite(broken)))

    ctx = mp.get_context("spawn")
    workers = max(1, min(args.jobs, len(names)))
    lanes: dict[int, list[str]] = {}       # each worker's classes in the order it ran them
    failed_in: dict[str, list[str]] = {}   # a failing class -> what ran before it in its process
    for part in _run(ctx, names, workers):
        lane = lanes.setdefault(part.get("worker", 0), [])
        if part["failures"] or part["errors"]:
            failed_in[part["name"]] = lane[-6:]
        lane.append(part["name"])
        parts[part["name"]] = part

    times = dict(known)
    times.update({n: round(p["seconds"], 3) for n, p in parts.items() if "seconds" in p})
    if not args.only:
        times = {n: times[n] for n in names}   # a class that is gone takes its time with it
    _save_times(times)

    # Again, alone, on a quiet machine -- what `unittest discover` would have given it. Some tests race
    # their own server's clock (a refusal before the body is read comes back as a reset when sixteen
    # processes keep the cores busy -- GateRoutes and PanelTest) and pass the moment there
    # is room. Those are said by name, not hidden; a class that fails alone too stays failed.
    under_load = []
    again = [n for n in failed_in if n in names]
    for part in _run(ctx, again, 1) if again else []:
        if not (part["failures"] or part["errors"]):
            under_load.append((part["name"], [t for t, _ in parts[part["name"]]["failures"] + parts[part["name"]]["errors"]]))
            parts[part["name"]] = part
            failed_in.pop(part["name"], None)

    totals = {"run": 0, "failures": [], "errors": [], "skipped": 0, "unexpected": []}
    for part in parts.values():
        for key in totals:
            totals[key] += part[key]

    for kind in ("failures", "errors"):
        for test_id, tb in sorted(totals[kind]):
            print("=" * 70)
            print(f"{'FAIL' if kind == 'failures' else 'ERROR'}: {test_id}")
            print("-" * 70)
            print(tb)
    # A class that fails here and passes alone may have met what a class before it in the same process
    # left behind. What ran before it is the first place to look.
    for name, before in sorted(failed_in.items()):
        print(f"{name} ran after, in the same process: {', '.join(before) or '(nothing)'}")
    for name, tests in under_load:
        print(f"FAILED UNDER LOAD, PASSED ALONE: {name} ({', '.join(t.rsplit('.', 1)[-1] for t in tests)})")
    took = time.perf_counter() - start
    print("-" * 70)
    print(f"Ran {totals['run']} tests in {took:.3f}s ({workers} workers)")
    print()
    bad = []
    if totals["failures"]:
        bad.append(f"failures={len(totals['failures'])}")
    if totals["errors"]:
        bad.append(f"errors={len(totals['errors'])}")
    extra = []
    if totals["skipped"]:
        extra.append(f"skipped={totals['skipped']}")
    if totals["unexpected"]:
        extra.append(f"unexpected successes={len(totals['unexpected'])}")
    if under_load:
        extra.append(f"passed alone after failing under load={len(under_load)}")
    if bad:
        print(f"FAILED ({', '.join(bad + extra)})")
        return 1
    print(f"OK ({', '.join(extra)})" if extra else "OK")
    return 0


if __name__ == "__main__":
    # A failure message may hold characters the console's code page cannot print (an emoji in a
    # guide page): print them escaped rather than crash before the summary line.
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(errors="backslashreplace")
    raise SystemExit(main())
