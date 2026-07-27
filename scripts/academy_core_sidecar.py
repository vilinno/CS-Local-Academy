"""PyInstaller 目录式 Sidecar 的最小入口。"""

import os

os.environ["ACADEMY_PACKAGED_ENTRY"] = "1"

from academy_core.main import run


if __name__ == "__main__":
    run()
