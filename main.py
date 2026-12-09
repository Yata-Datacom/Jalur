"""Jalur 启动入口（薄壳）：真实实现见 src/jalur/。"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "src"))

from jalur.app import main  # noqa: E402

if __name__ == "__main__":
    main()
