"""仓库根 conftest：保证 `python -m pytest` 与 `pytest` 两种跑法都能 import app。"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
