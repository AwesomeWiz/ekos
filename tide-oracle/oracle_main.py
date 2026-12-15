"""Standalone entry point for the AT01 independent-oracle lane.

The AT01 harness runs this file as ``python -I oracle_main.py``. Isolated mode
does not put the script's directory on ``sys.path``, so the package directory is
added explicitly here. Nothing else is added: the oracle must never resolve the
TIDE research package or AEKOS backend modules.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from tide_oracle.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
