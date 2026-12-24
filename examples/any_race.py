"""Any race from a file of its results. It is the command ``statseye race``, told in statseye.any_race."""

import sys

from statseye.any_race import invented, main, read

__all__ = ["invented", "main", "read"]

if __name__ == "__main__":
    main(*sys.argv[1:])
