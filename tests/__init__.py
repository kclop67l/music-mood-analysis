import os
import sys

# 核心包在 <项目根>/lib/mood；测试通过 -t . 从项目根运行，这里把 lib 放进 sys.path
_LIB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lib")
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)
