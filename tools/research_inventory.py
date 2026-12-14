"""Inventory published development artifacts at a fixed Git revision."""

import json
import re
import subprocess
from collections import defaultdict

REVISION = "7b3a18ec268693ba599cded5f1b21f0a017cb0ef"


def git(*args):
    return subprocess.check_output(["git", *args], text=True)


def labels(text):
    result = set()
    for first, last in re.findall(r"\bW(\d{1,3})(?:[–-]W?(\d{1,3}))?\b", text):
        start = int(first)
        result.update(range(start, max(start, int(last or first)) + 1))
    return result


def ranges(values):
    spans = []
    for v in sorted(values):
        if not spans or v > spans[-1][1] + 1:
            spans.append([v, v])
        else:
            spans[-1][1] = v
    return [f"W{a}" if a == b else f"W{a}–{b}" for a, b in spans]


def inventory():
    files = git("ls-tree", "-r", "--name-only", REVISION, "--", "research").splitlines()
    groups = defaultdict(list)
    for path in files:
        parts = path.split("/")
        groups[parts[1] if len(parts) > 2 else "."].append(path)

    def counts(paths):
        return dict(
            markdown=sum(p.endswith(".md") for p in paths),
            plans=sum("plan" in p.split("/")[-1] and p.endswith(".md") for p in paths),
            json=sum(p.endswith(".json") for p in paths),
        )

    all_labels = set()
    folders = {}
    for group, paths in groups.items():
        seen = set()
        for path in paths:
            if path.endswith(".md"):
                seen.update(labels(git("show", f"{REVISION}:{path}")))
        folders[group] = dict(**counts(paths), mentions=ranges(seen))
        all_labels.update(seen)
    return dict(
        revision=REVISION,
        folders=folders,
        totals=dict(
            **counts(files),
            subdirectories=len(groups) - 1,
            numbered_labels=len(all_labels),
            mentions=ranges(all_labels),
        ),
    )


if __name__ == "__main__":
    print(json.dumps(inventory(), indent=2, sort_keys=True))
