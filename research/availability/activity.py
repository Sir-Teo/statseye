"""W263–265. Add only player candles that closed before the input boundary."""

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.flow.archive import SEEN, VOL
from research.flow.features import mid, quotes, width
from research.lateprops.quotes import inputs

from .data import HERE, ROOT, load
from .models import design, grade, replay


def current():
    d = load()
    mask = d["year"] == 2027
    return {k: v[mask] for k, v in d.items()}


def paths(a):
    tab = load("contracts")
    all_rows = load()
    pos = np.full(len(all_rows["year"]), -1, int)
    pos[all_rows["year"] == 2027] = np.arange(len(a["year"]))
    ref, book, late = inputs()
    eligible = ref["known"]
    ticks = ref["ticker"][eligible]
    mapping = {k: i for i, k in enumerate(tab["ticker"])}
    z = np.array([mapping[k] for k in ticks])
    i = pos[tab["index"][z]]
    require((i >= 0).all() and len(set(ticks)) == len(i) == 81478, "player join")
    for name, key in (
        ("pid", "pid"),
        ("event", "event"),
        ("cut", "t30"),
        ("prior30", "p30"),
        ("prior15", "p15"),
    ):
        np.testing.assert_array_equal(a[name][i], ref[key][eligible])
    np.testing.assert_array_equal(tab["strike"][z], ref["strike"][eligible])
    old = book["bars"][ref["i"][eligible], ref["j"][eligible]]
    bars = np.concatenate((old, late[eligible, 1:16]), axis=1)
    # Eligibility cannot depend on future bar activity or later contract settlement.
    opened = tab["opened"][z] - a["cut"][i]
    require((opened <= 0).all(), "late listing")
    require(
        not ((bars[..., SEEN] == 1) & ((np.arange(-10, 16) * 60) < opened[:, None])).any(),
        "before listing",
    )
    return i, bars


def activity(i, bars, n, lead):
    end = 40 - lead
    require(6 <= end < bars.shape[1], "need at least seven minute bars")
    window = bars[:, : end + 1]
    raw = window[:, None, -8:]
    book, ages = quotes(raw)
    last = book[:, 0, -1]
    initial = book[:, 0, -6]
    seen = (window[..., SEEN] == 1).any(1)
    quoted = np.isfinite(mid(last))
    good = quoted & (width(last) <= 0.050000001)
    tight = quoted & (width(last) <= 0.010000001)
    fresh = quoted & (ages[:, 0, -1] == 0)
    previous = np.isfinite(mid(initial))
    both = quoted & previous
    change = np.where(both, mid(last) - mid(initial), 0)
    trade = np.nan_to_num(window[:, -5:, VOL]).sum(1)

    def total(v):
        return np.bincount(i, weights=v, minlength=n)

    def ratio(x, y):
        return total(x) / np.maximum(total(y), 1)

    present = total(seen) > 0
    info = np.column_stack(
        [
            present,
            np.log1p(total(seen)) / 3,
            total(quoted) > 0,
            total(good) > 0,
            total(tight) > 0,
            ratio(good, seen),
            ratio(tight, seen),
            ratio(fresh, seen),
            ratio(quoted & ~good, seen),
            np.log1p(total(trade)) / 8,
            ratio(trade > 0, seen),
            ratio(quoted & (abs(mid(last) - 0.5) < 0.05), seen),
        ]
    )
    change_info = np.column_stack(
        [
            ratio(previous & ~quoted, seen),
            ratio(quoted & ~previous, seen),
            ratio(previous & ~good, seen),
            ratio(abs(change), both) * 10,
            ratio(change, both) * 10,
        ]
    )
    require(np.isfinite(info).all() and np.isfinite(change_info).all(), "invalid summary")
    return info, change_info


def run():
    a = current()
    i, bars = paths(a)
    output = {}
    saved = {}
    for lead in (32, 30, 15):
        prior, x, uncertain = design(a, lead)
        for lag in (0, 2):
            h = lead + lag
            # T−34 has only seven minutes, so do not invent a two-minute carry at T−39.
            info, delta = activity(i, bars, len(prior), h)
            alt = bars.copy()
            alt[:, 41 - h :, :] = [0.71, 0.30, 0.7, 50, 1]
            for v, u in zip((info, delta), activity(i, alt, len(prior), h), strict=True):
                np.testing.assert_array_equal(v, u)
            present = info[:, 0] > 0

            def join(z, x=x, uncertain=uncertain, prior=prior):
                return np.column_stack([x, z, z * uncertain[:, None], z * prior[:, None]])

            arms = dict(
                sports=x,
                seen=join(info[:, :1]),
                activity=join(info),
                change=join(np.column_stack([info, delta])),
            )
            for delay in (0, 48):
                p, audit = replay(a, lead, prior, arms, 14, delay)
                result = grade(a, lead, p, uncertain, dict(visible=present, invisible=~present))[
                    "2027"
                ]
                name = f"{lead}_{lag}_{delay}"
                output[name] = dict(scores=result, audit=audit)
                print(name, result["all"]["means"], result["passed"], flush=True)
                for k, v in p.items():
                    if delay == 0:
                        saved[f"{lead}_{lag}_{k}"] = v
    path = ROOT / "activity.npz"
    np.savez_compressed(path, **saved)
    write(
        ROOT / "activity.json",
        dict(
            results=output,
            source=checksum(HERE / "data.json"),
            prices=checksum(HERE.parent / "lateprops/archive.json"),
            file=checksum(path),
        ),
    )


if __name__ == "__main__":
    run()
