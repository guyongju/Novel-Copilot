from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import extraction, llm
from app.services.demo import DEMO_TEXT
from app.text import split_chapters

FAKE = {
    "summary": "林轩在青云山捡到令牌，苏婉认出是血魔教信物。",
    "characters": [
        {"name": "林轩", "aliases": [], "description": "外门弟子"},
        {"name": "苏婉", "aliases": [], "description": "内门师妹"},
    ],
    "factions": [{"name": "青云宗", "description": "名门正派"}],
    "locations": [{"name": "青云山", "description": "青云宗所在"}],
    "skills": [{"name": "青云剑法", "description": "基础剑法"}],
    "items": [{"name": "黑色令牌", "description": "血魔教信物"}],
    "relations": [{"src": "苏婉", "dst": "林轩", "type": "师妹"}],
    "events": [{"type": "chapter", "participants": ["林轩", "苏婉"], "location": "青云山", "description": "发现令牌"}],
    "threads": [{"title": "令牌身世", "type": "item", "note": "令牌刻着血字"}],
    "states": [{"name": "林轩", "realm": "炼气", "location": "青云山", "alive": True, "note": "外门弟子"}],
}

if __name__ == "__main__":
    llm.available = lambda: True  # type: ignore
    llm.chat_json = lambda *args, **kwargs: FAKE  # type: ignore
    ch = split_chapters(DEMO_TEXT)[0]
    result = extraction.extract_chapter(1, 1, ch["title"], ch["text"])
    print("fiction:", result.get("fiction"))
    print("entities:", [(e["type"], e["name"]) for e in result["entities"]])
    print("relations:", result["relations"])
    print("states:", result["states"])
    print("threads:", result["threads"])
