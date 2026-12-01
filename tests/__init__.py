"""测试包。所有测试模块之间使用相对 import。"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
