"""Paired quote and activity features at fixed pregame decision times."""

import json

import numpy as np

from research.arena.data import checksum, require

from .archive import HERE, MEAN, NO, OFFSETS, ROOT, SEEN, VOL, YES

LEADS = np.arange(75, 9, -5)


def quotes(bars):
    """Carry through missing minutes only. A one-sided book clears a quote."""
    grid = np.arange(bars.shape[2])[None, None, :]
    index = np.maximum.accumulate(np.where(bars[..., SEEN] == 1, grid, -1), axis=2)
    age = grid - index
    price = np.take_along_axis(bars[..., :2], np.maximum(index, 0)[..., None], axis=2)
    valid = (age <= 2) & (index >= 0) & np.isfinite(price).all(axis=-1)
    return np.where(valid[..., None], price, np.nan), np.where(valid, age, np.nan)


def mid(price):
    return 0.5 * (1 + price[..., YES] - price[..., NO])


def width(price):
    return price[..., YES] + price[..., NO] - 1.0


def activity(bars):
    """Locally scale each minute at its own closing quotes, then aggregate."""
    w = width(bars)
    vol = np.nan_to_num(bars[..., VOL])
    traded = bars[..., MEAN]
    ok = np.isfinite(traded) & (w > 1e-9) & (vol > 0)
    loc = np.divide(2 * (traded - mid(bars)), w, out=np.zeros_like(w), where=ok)
    return np.stack([vol, vol * ok, vol * np.clip(loc, -1, 1)], axis=-1)


def panel(data, delay=0):
    bars = data["bars"]
    prices, ages = quotes(bars)
    ref = -int(OFFSETS[0])
    require(delay in (0, 1), "input latency")
    np.testing.assert_allclose(
        mid(prices[:, 0, ref]), data["lead"][:, 2, 0], equal_nan=True, rtol=0, atol=1e-12
    )
    game = np.repeat(np.arange(len(bars)), len(LEADS))
    lead = np.tile(LEADS, len(bars))
    grid = ref + 30 - lead
    anchor = grid - delay
    offers = prices[game, :, anchor]
    now = mid(offers)
    good = np.isfinite(now).all(1)
    ix = game[good]
    a = anchor[good]
    offers = offers[good]
    m = now[good]
    mean = m.mean(1)
    spread = width(offers)
    age = ages[ix, :, a]
    gap = m[:, 0] - m[:, 1]
    movement = [mean, lead[good], gap, spread, age]
    for j in (1, 5, 10):
        prev = mid(prices[ix, :, a - j])
        movement.extend([np.nan_to_num(m - prev), np.isnan(prev)])
    flow = []
    volume = activity(bars)
    for j in (1, 5, 10):
        v, observed, pressure = np.moveaxis(sum(volume[ix, :, a - i] for i in range(j)), 2, 0)
        location = pressure / np.maximum(observed, 0.01)
        flow.extend(
            [
                np.log1p(v),
                location,
                location * np.log1p(observed),
                (v[:, 0] - v[:, 1]) / (1 + v.sum(axis=1)),
            ]
        )
    x = np.column_stack(movement)
    z = np.column_stack([x] + flow)
    full = np.column_stack([z, gap[:, None] * z[:, 3:]])
    require(np.isfinite(full).all(), "nonfinite input")
    at = grid[good]
    future = mid(prices[ix, :, at + 5])
    return dict(
        game=ix,
        lead=lead[good],
        event=data["event"][ix],
        season=data["year"][ix],
        time=data["cut"][ix] + 60 * (30 - lead[good]),
        release=data["cut"][ix] + 45000,
        m=m,
        mean=mean,
        gap=gap,
        age=age,
        spread=spread,
        offers=offers,
        paid=data["paid"][ix],
        movement=x,
        pressure=z,
        interactions=full,
        future=np.column_stack((future, future.mean(axis=1))),
        delayed=np.stack([bars[ix, :, at + j, :2] for j in (1, 3, 5)], axis=1),
    )


def sample(delay=0):
    require(
        checksum(ROOT / "pair.npz") == json.loads((HERE / "archive.json").read_text())["panel"],
        "different pair data",
    )
    return panel(dict(np.load(ROOT / "pair.npz")), delay)
