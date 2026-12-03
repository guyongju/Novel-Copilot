from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.getenv("DATA_DIR") or (BASE_DIR / "data"))
DATA_DIR.mkdir(parents=True, exist_ok=True)

_default_db = DATA_DIR / "novel_copilot.db"


class Settings:
    app_name = "Novel Copilot"
    version = "0.1.0"

    db_path = str(Path(os.getenv("DB_PATH") or _default_db))

    siliconflow_api_key = (os.getenv("SILICONFLOW_API_KEY") or "").strip()
    siliconflow_base_url = (os.getenv("SILICONFLOW_BASE_URL") or "https://api.siliconflow.cn/v1").rstrip("/")

    llm_model = os.getenv("LLM_MODEL") or "Qwen/Qwen3-8B"
    llm_small_model = os.getenv("LLM_SMALL_MODEL") or llm_model
    embed_model = os.getenv("EMBED_MODEL") or "BAAI/bge-m3"
    rerank_model = os.getenv("RERANK_MODEL") or "BAAI/bge-reranker-v2-m3"

    # auto / 1 / 0
    use_mock = (os.getenv("USE_MOCK") or "auto").strip().lower()

    thread_overdue_after = int(os.getenv("THREAD_OVERDUE_AFTER") or "3")
    max_drafts = int(os.getenv("MAX_DRAFTS") or "2")
    prewrite_threshold = float(os.getenv("PREWRITE_THRESHOLD") or "75")
    request_timeout = float(os.getenv("REQUEST_TIMEOUT") or "90")

    @property
    def llm_enabled(self) -> bool:
        if self.use_mock in {"1", "true", "yes", "on"}:
            return False
        if not self.siliconflow_api_key:
            return False
        return True

    @property
    def mode(self) -> str:
        return "siliconflow" if self.llm_enabled else "mock"


settings = Settings()
