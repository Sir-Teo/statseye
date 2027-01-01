"""Run every check on this computer. Nothing is sent anywhere and no CI is started.

    python -m tools.check              # linter, page scripts and all tests
    python -m tools.check --quick      # the tests that pull requests run
    python -m tools.check -j 2         # on two processes

Test files are handed out in small groups to one process per core. Browser tests run where
STATSEYE_BROWSER is set and Playwright for Python is installed, and are skipped otherwise.
"""

import argparse
import os
import re
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
PAGE = "src/statseye/gui/page"
SCRIPTS = ("site/site.js", "web/engine.js", "web/worker.js", *(f"{PAGE}/{name}.js" for name in ("app", "picture", "spread")))
GROUP = 4


def quick():
    """The tests named for pull requests, so that the list is kept in one place."""
    text = (ROOT / ".github/workflows/checks.yml").read_text("utf-8")
    job = text[text.index("  forecasts:") : text.index("  python311:")]
    return sorted(set(re.findall(r"(?:tests|research)/[\w/]+\.py(?:::\w+)?", job)))


def everything():
    found = [p for d in ("tests", "research") for p in (ROOT / d).rglob("test_*.py")]
    return sorted(str(p.relative_to(ROOT)) for p in found)


def environment():
    env = os.environ | dict(OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1", PYTHONUTF8="1")
    if env.get("STATSEYE_BROWSER") and find_spec("playwright") is None:
        print("Playwright for Python is missing, so browser tests are skipped")
        del env["STATSEYE_BROWSER"]
    return env


def run(command, env):
    done = subprocess.run(command, cwd=ROOT, env=env, capture_output=True, text=True)
    return done.returncode, done.stdout + done.stderr


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--quick", action="store_true")
    parser.add_argument("-j", type=int, default=os.cpu_count() or 1, metavar="PROCESSES")
    args = parser.parse_args(argv)
    began, env, failed = time.monotonic(), environment(), 0
    jobs = [("ruff", [sys.executable, "-m", "ruff", "check", "."])]
    if shutil.which("node"):
        jobs += [(name, ["node", "--check", name]) for name in SCRIPTS]
    else:
        print("Node is missing, so the page scripts are not checked")
    tests = quick() if args.quick else everything()
    counts = dict(passed=0, skipped=0, failed=0, error=0)
    with TemporaryDirectory() as temp, ThreadPoolExecutor(max(1, args.j)) as pool:
        for i in range(0, len(tests), GROUP):
            base = f"--basetemp={temp}/{i}"
            command = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", base]
            jobs.append((" ".join(tests[i : i + GROUP]), command + tests[i : i + GROUP]))
        waiting = {pool.submit(run, command, env): (name, command) for name, command in jobs}
        for n, job in enumerate(as_completed(waiting), 1):
            status, said = job.result()
            name, command = waiting[job]
            for number, what in re.findall(r"(\d+) (passed|skipped|failed|error)", said[-300:]):
                counts[what] += int(number)
            # Pytest says 5 where a group has no test to run.
            if status and not (status == 5 and "pytest" in command):
                failed += 1
                print(f"\nFAILED {name}\n{said}", flush=True)
            if n % 10 == 0 or n == len(jobs):
                print(f"{n}/{len(jobs)} groups, {time.monotonic() - began:.0f} s", flush=True)
    print(", ".join(f"{v} {k}" for k, v in counts.items()))
    print("All checks passed" if not failed else f"{failed} group(s) failed")
    return bool(failed)


if __name__ == "__main__":
    raise SystemExit(main())
