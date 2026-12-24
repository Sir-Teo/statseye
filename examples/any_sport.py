"""Any sport from a file of its scores. It is the command ``statseye sport``, told in statseye.any_sport."""

import sys

from statseye.any_sport import counted, invented, main, read

__all__ = ["counted", "invented", "main", "read"]

if __name__ == "__main__":
    main(*sys.argv[1:])
