"""Random numbers named by what they decide, so that a draw is the same however it is made.

Each number is addressed by the seed, the competition, the slot it
decides, its purpose and the draw. A slot is a scheduled game or a game
of a tie in the bracket. The thousandth draw of a game is one number
whether it was reached alone, in a batch or after a restart, and two
scenarios with one seed give every game the same luck.
"""

import hashlib
from collections import OrderedDict
from collections.abc import Callable

import numpy as np

from ...core import canonical

SAMPLER = "philox4x64-sha256-v1"
"""Names how a number follows from its address. Change it and every draw changes."""


def uniforms(seed: int, competition, slot: str, purpose: str, start: int, count: int):
    """The numbers in [0, 1) of some consecutive draws."""
    address = canonical([SAMPLER, int(seed), list(competition), slot, purpose]).encode()
    key = int.from_bytes(hashlib.sha256(address).digest()[:16], "little")
    bits = np.random.Philox(key=key)
    # Each step of the counter gives four numbers.
    bits.advance(start // 4)
    skip = start % 4
    return np.random.Generator(bits).random(skip + count)[skip:]


_A = (
    3.3871328727963666080e0,
    1.3314166789178437745e2,
    1.9715909503065514427e3,
    1.3731693765509461125e4,
    4.5921953931549871457e4,
    6.7265770927008700853e4,
    3.3430575583588128105e4,
    2.5090809287301226727e3,
)
_B = (
    1.0,
    4.2313330701600911252e1,
    6.8718700749205790830e2,
    5.3941960214247511077e3,
    2.1213794301586595867e4,
    3.9307895800092710610e4,
    2.8729085735721942674e4,
    5.2264952788528545610e3,
)
_C = (
    1.42343711074968357734e0,
    4.63033784615654529590e0,
    5.76949722146069140550e0,
    3.64784832476320460504e0,
    1.27045825245236838258e0,
    2.41780725177450611770e-1,
    2.27238449892691845833e-2,
    7.74545014278341407640e-4,
)
_D = (
    1.0,
    2.05319162663775882187e0,
    1.67638483018380384940e0,
    6.89767334985100004550e-1,
    1.48103976427480074590e-1,
    1.51986665636164571966e-2,
    5.47593808499534494600e-4,
    1.05075007164441684324e-9,
)
_E = (
    6.65790464350110377720e0,
    5.46378491116411436990e0,
    1.78482653991729133580e0,
    2.96560571828504891230e-1,
    2.65321895265761230930e-2,
    1.24266094738807843860e-3,
    2.71155556874348757815e-5,
    2.01033439929228813265e-7,
)
_F = (
    1.0,
    5.99832206555887937690e-1,
    1.36929880922735805310e-1,
    1.48753612908506148525e-2,
    7.86869131145613259100e-4,
    1.84631831751005468180e-5,
    1.42151175831644588870e-7,
    2.04426310338993978564e-15,
)


def _ratio(top, bottom, x):
    return np.polyval(top[::-1], x) / np.polyval(bottom[::-1], x)


def normal(u):
    """The standard normal value below which a share ``u`` falls (Wichura, AS 241)."""
    u = np.clip(np.asarray(u, float), 2.0**-54, 1 - 2.0**-53)
    q = u - 0.5
    inside = np.abs(q) <= 0.425
    tail = np.sqrt(-np.log(np.where(q < 0, u, 1 - u)))
    near = q * _ratio(_A, _B, 0.180625 - q * q)
    far = np.where(tail <= 5, _ratio(_C, _D, tail - 1.6), _ratio(_E, _F, tail - 5))
    return np.where(inside, near, np.where(q < 0, -far, far))


KEPT = 2**27
"""Bytes of standard normal values kept to be read again. One scenario after another asks for
the same ones, since every game keeps its luck."""


class Lately:
    """What was worked out lately, by all that it hangs on, and up to so many bytes of it. Not to be changed."""

    def __init__(self, most: int):
        self.most, self._held = most, OrderedDict()

    def get(self, key: tuple, make: Callable[[], np.ndarray] | None = None) -> np.ndarray | None:
        """What stands under the key, or else what ``make`` gives, which then stands there."""
        found = self._held.pop(key, None)
        if found is None:
            if make is None:
                return None
            found = make()
            found.setflags(write=False)
        self._held[key] = found
        for _ in range(max(0, len(self._held) - self.most // max(1, found.nbytes))):
            try:
                self._held.popitem(last=False)
            except KeyError:
                break  # Another thread has let go of it.
        return found


_kept = Lately(KEPT)


def normals(seed: int, competition, slot: str, purpose: str, start: int, count: int):
    """``normal`` of ``uniforms``, read again where it was asked for lately. Not to be changed."""
    key = seed, tuple(competition), slot, purpose, start, count
    return _kept.get(key, lambda: normal(uniforms(*key)))


__all__ = ["SAMPLER", "Lately", "normal", "normals", "uniforms"]
