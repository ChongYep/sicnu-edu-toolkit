"""无控制台入口：双击这个文件或桌面快捷方式即可启动小窗。"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app import main

if __name__ == "__main__":
    main()
