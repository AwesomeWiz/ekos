"""Make the standalone package importable. Only the tide-oracle directory is added."""

import sys
from pathlib import Path

ORACLE_ROOT = Path(__file__).resolve().parents[1]
if str(ORACLE_ROOT) not in sys.path:
    sys.path.insert(0, str(ORACLE_ROOT))
