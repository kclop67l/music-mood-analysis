"""项目运行入口：python lib/main.py ...（核心代码在 lib/mood/）"""

import os
import sys

LIB = os.path.dirname(os.path.abspath(__file__))
if LIB not in sys.path:
    sys.path.insert(0, LIB)

from mood.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
