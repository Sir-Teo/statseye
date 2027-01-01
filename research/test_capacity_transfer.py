from collections import defaultdict
from dataclasses import replace

import numpy as np

from research.capacity.transfer import Case, examples, metrics, predictions
from statseye_lab.depth import Book


def test_screen_only_from_first_snapshot_and_keep_missing():
    out = defaultdict(list)
    book = Book.from_bids([[0.44, 100]], [[0.55, 10]])
    later = Book.from_bids([[0.45, 5]], [[0.54, 500]])
    examples(out, "A", 0, 10, 51, 49, {"k": book}, {"k": later})
    assert [len(out[k]) for k in (1, 10, 100)] == [2, 2, 1]
    assert [r.survived for r in out[1]] == [False, True]
    assert not any(r.survived for r in out[10])
    examples(out, "B", 1, 20, 60, None, {"k": book}, {})
    assert not out[1][-1].observed and not out[1][-1].survived


def test_transfer_and_release_boundary():
    rows = [
        Case("A", j, t, t + 50, 30, (0, 1, 2), True, True)
        for j, t in enumerate([10, 20, 60, 100], -1)
    ]
    y, rolling = predictions(rows)
    _, frozen = predictions(rows, True)
    assert rolling[1, 0] == 0.5 and rolling[2, 0] == 2 / 3 and rolling[3, 0] == 0.75
    assert frozen[3, 0] == 2 / 3
    rows[1] = replace(rows[1], survived=False)
    np.testing.assert_array_equal(predictions(rows, True)[1], frozen)
    np.testing.assert_array_equal(predictions(rows)[1][:3], rolling[:3])
    summary = metrics(rows, y, rolling, np.ones(len(y), bool))
    assert summary["n"] == 4 and summary["certain_brier"] == 0
