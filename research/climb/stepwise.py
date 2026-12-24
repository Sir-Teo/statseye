"""How settings of races were looked for before W674: each number by itself. The studies of plans 69 and 70 were counted with it."""

from math import exp

ROUNDS = 2


def least(lost, start, beginning=0):
    """Each number is moved by itself, both ways, by less each time. ``front`` is moved as it is and the others in logs.
    The first round may begin at a later race, which plan 70 tried and which was not kept. The second looks at all."""
    def made(z):
        return {k: max(0.0, at + z[k] * wide) if k == "front" else at * exp(z[k] * wide) for k, (at, wide) in start.items()}

    def count(z):
        return lost(made(z), first) + sum(v * v for v in z.values()) / 2

    z, step, first = dict.fromkeys(start, 0.0), 1.0, beginning
    best = count(z)
    for i in range(ROUNDS):
        if i and first:
            first = 0
            best = count(z)
        for k in start:
            for way in (1, -1):
                other = z | {k: z[k] + way * step}
                if (now := count(other)) < best - 1e-9:
                    z, best = other, now
                    break
        step *= 0.6
    return made(z)
