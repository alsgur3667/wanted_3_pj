"""시험이 scripts/project_board.py 를 import 할 수 있게 scripts/ 를 경로에 넣는다."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
