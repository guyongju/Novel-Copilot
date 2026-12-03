from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.extraction import extract_chapter, is_probably_fiction
from app.services.demo import DEMO_TEXT
from app.text import split_chapters

ML_TEXT = """
机器学习是人工智能的一个重要分支。我们经常使用模型、算法和数据来训练系统。
谢谢大家的支持，今天来请教几个问题。电商网站的推荐功能，主要还是归功于特征工程。
那就事半功倍了。Python 和 R 是常用的开发语言，有这两种语言的经验会很有帮助。
"""

if __name__ == "__main__":
    print("ML fiction?", is_probably_fiction(ML_TEXT))
    ml = extract_chapter(1, 1, "机器学习", ML_TEXT)
    print("ML entities:", ml["entities"])
    ch = split_chapters(DEMO_TEXT)[0]
    demo = extract_chapter(1, 1, ch["title"], ch["text"])
    print("demo fiction?", demo.get("fiction"), "chars:", demo["characters"])
    print("demo entities:", [(e["type"], e["name"]) for e in demo["entities"]])
