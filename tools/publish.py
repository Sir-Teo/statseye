"""Build the site from what is on the main branch and put it up.

    python -m tools.publish            # build, look over and push to gh-pages
    python -m tools.publish --dry-run  # the same without the push

There is no schedule and no workflow: somebody runs this after a change. It fetches today's scores, locks
the forecasts of the games to come and pushes the lock to the main branch, where everybody can see that it
was there before they began. See :mod:`tools.track`. Then it builds the whole site, which ends with an error
where something is wrong or private in it, and replaces the branch ``gh-pages`` by one commit that holds
nothing but the site. So old builds do not pile up. A dry run locks nothing. GitHub
shows that branch where Settings, Pages, Source is "Deploy from a branch", gh-pages, / (root).
"""

import argparse
import os
import subprocess
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from . import build_site, leagues, track

ROOT = Path(__file__).resolve().parents[1]
BRANCH = "gh-pages"
ADDRESS = "https://teozeng.dev/statseye"
SOURCE = "https://github.com/Sir-Teo/statseye"


def git(*args: str, **env: str) -> str:
    done = subprocess.run(["git", "-C", str(ROOT), *args], check=True, text=True,
                          stdout=subprocess.PIPE, env=os.environ | env)  # fmt: skip
    return done.stdout.strip()


def ready(main: str = "origin/main") -> str:
    """The commit that is put up. What is not on the main branch cannot be."""
    if git("status", "--porcelain"):
        raise SystemExit("Commit the changes first")
    head = git("rev-parse", "HEAD")
    if head != git("rev-parse", main):
        raise SystemExit(f"Push to {main} first, so that the site shows what is there")
    return head


def commit(site: Path, head: str) -> str:
    """One commit without a past that holds the site, made without touching the working tree."""
    with tempfile.TemporaryDirectory() as temp:
        env = dict(GIT_INDEX_FILE=f"{temp}/index", GIT_WORK_TREE=str(site))
        git("add", "--all", "--force", ".", **env)
        tree = git("write-tree", **env)
    return git("commit-tree", tree, "-m", f"The site as of {head[:12]}")


def locked(real: Path) -> str:
    """Lock the forecasts and push them. Gives the commit that holds them."""
    name = track.add(real, f"{datetime.now(UTC):{track.WHEN}}")
    git("add", "--", str(track.FOLDER))
    git("commit", "--quiet", "-m", f"Lock the forecasts of {name}", "--", str(track.FOLDER))
    git("push", "--quiet", "origin", "HEAD:main")
    print(f"Locked {name}")
    return git("rev-parse", "HEAD")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    git("fetch", "--quiet", "origin", "main")
    head = ready()
    with tempfile.TemporaryDirectory() as temp:
        real, site = Path(temp) / "leagues", Path(temp) / "site"
        leagues.main(["--into", str(real)])
        if not args.dry_run:
            head = locked(real)
        if build_site.main(["--into", str(site), "--address", ADDRESS, "--source", SOURCE,
                            "--app", "--leagues", str(real)]):  # fmt: skip
            raise SystemExit("The site has faults and was not put up")
        (site / ".nojekyll").touch()  # Files are shown as they are.
        made = commit(site, head)
    if not args.dry_run:
        git("push", "--force", "origin", f"{made}:refs/heads/{BRANCH}")
    print(f"{'Built' if args.dry_run else 'Pushed'} {made[:12]} from {head[:12]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
