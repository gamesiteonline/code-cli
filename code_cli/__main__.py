"""Entry point for `python -m code_cli`.

Equivalent to running the `faliz` console script.
"""
from __future__ import annotations

import sys

from .app import main as _main


if __name__ == "__main__":
    sys.exit(_main())