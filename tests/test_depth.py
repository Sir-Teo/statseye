import pytest
from hypothesis import given
from hypothesis import strategies as st

from statseye_lab.depth import PRICE, Book, Level, price_ticks


def test_mirror_and_fractional_display():
    book = Book.from_bids([("0.55", 10)], [("0.4", "1.41"), ("0.41", "0.75")])
    assert book.two_sided
    assert book.no == (Level(4500, 1000),)
    assert book.walk(0, 1, 5899).mean is None
    assert book.walk(0, 1, 5900).quantity == 75
    w = book.walk(0, 1, 6000)
    assert w.full and w.mean == 0.5925
    assert book.walk(0, 3).quantity == 216
    assert not book.walk(0, 3).full
    assert book.walk(1, 10).full
    assert price_ticks("0.1234000") == 1234


@pytest.mark.parametrize(
    "bad", [0, True, None, -1, "nan", "inf", {}, "1e-9999", "0.123400000000000000000000000000001"]
)
def test_invalid_scalars(bad):
    with pytest.raises(ValueError):
        Book.from_bids([[bad, "1"]], [])
    with pytest.raises(ValueError):
        Book.from_bids([], [["0.25", bad]])


def test_invalid_books_and_orders():
    for rows in (None, ["21"], [[1, 1]], [[0.5, 1], [0.5, 2]], [[0.5, 0.001]], [[0.501, 2]]):
        with pytest.raises(ValueError):
            Book.from_bids([[0.5, 2]], rows)
    book = Book.from_bids([], [[0.1, 2]])
    assert not book.two_sided and book.walk(1, 1).quantity == 0
    for args in [(0, 0), (2, 1), (True, 1), (0, 1, 0), (0, 1, 0.5)]:
        with pytest.raises(ValueError):
            book.walk(*args)


@given(
    st.dictionaries(st.integers(1, 9999), st.integers(1, 10000)),
    st.integers(1, 10000),
    st.integers(1, 10000),
)
def test_capacity_conservation(levels, limit, size):
    bids = [(p / PRICE, q / 100) for p, q in levels.items()]
    a = Book.from_bids(bids, []).walk(1, size / 100, limit)
    b = Book.from_bids([], bids).walk(0, size / 100, limit)
    assert a == b and a.notional <= limit * a.quantity
    eligible = sum(q for p, q in levels.items() if PRICE - p <= limit)
    assert a.quantity == min(size, eligible)
    assert a.full == (eligible >= size)
