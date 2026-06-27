#!/usr/bin/env python3
"""Legacy shim — `python app.py` still works, but `faliz` is the canonical
binary (installed by `pip install .` from pyproject.toml's [project.scripts]).

The real implementation lives in the `code_cli` package. The shim exists so
existing users who clone the repo and run `python app.py` keep working.

When the package is installed (pip install .), use the `faliz` console script
(or `python -m code_cli`) instead.
"""
from __future__ import annotations

import sys

from code_cli.app import main


if __name__ == "__main__":
    sys.exit(main())