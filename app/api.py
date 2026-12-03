from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from . import repo
from .config import settings
from .db import init_db
from .graphs.health_graph import run_health
from .graphs.ingest_graph import run_ingest
from .graphs.prewrite_graph import resume_prewrite, start_prewrite
from .graphs.qa_graph import run_qa
from .graphs.supervisor import run_agent
from .jobs import get_job, start_ingest
from .models import AgentRequest, BookCreate, OutlineCreate, PrewriteRequest, QARequest, ResumeRequest
from .services.demo import seed_demo
from .services.ingest import create_book_from_text

STATIC_DIR = Path(__file__).resolve().parent / "static"


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(title=settings.app_name, version=settings.version, lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


def _book_or_404(book_id: int) -> dict:
    book = repo.get_book(book_id)
    if not book:
        raise HTTPException(status_code=404, detail="book not found")
    return book


@app.get("/")
def index():
    return FileResponse(str(STATIC_DIR / "index.html"))


@app.get("/api/health")
def health():
    return {"ok": True, "mode": settings.mode, "app": settings.app_name, "version": settings.version}


# ------------------------------------------------------------------ books
@app.get("/api/books")
def list_books():
    return repo.list_books()


@app.post("/api/books")
def create_book(payload: BookCreate):
    try:
        created = create_book_from_text(payload.title, payload.author, payload.text, payload.genre)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return created


def _decode_text(raw: bytes) -> str:
    for enc in ("utf-8-sig", "utf-8", "gb18030", "gbk", "utf-16"):
        try:
            text = raw.decode(enc)
            if text and text.count("\ufffd") <= max(2, len(text) // 1000):
                return text
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="ignore")


@app.post("/api/books/upload")
async def upload_book(
    file: UploadFile = File(...),
    title: str = Form(""),
    author: str = Form(""),
    genre: str = Form("网文"),
):
    raw = await file.read()
    if not raw:
        raise HTTPException(status_code=400, detail="文件为空")
    if len(raw) > 50 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="文件超过 50MB")
    text = _decode_text(raw)
    if not text.strip():
        raise HTTPException(status_code=400, detail="文件内容为空或编码无法识别")
    name = (title or Path(file.filename or "未命名").stem or "未命名").strip()
    try:
        created = create_book_from_text(name, author, text, genre)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return created


@app.get("/api/books/{book_id}")
def get_book(book_id: int):
    _book_or_404(book_id)
    return repo.overview(book_id)


@app.get("/api/books/{book_id}/chapters")
def list_chapters(book_id: int):
    _book_or_404(book_id)
    return repo.list_chapters(book_id)


@app.post("/api/books/{book_id}/ingest")
def ingest(book_id: int, background: bool = True):
    _book_or_404(book_id)
    if background and settings.llm_enabled:
        return {"status": "running", "job_id": start_ingest(book_id), "book_id": book_id}
    stats = run_ingest(book_id)
    return {"status": "done", "stats": stats, "overview": repo.overview(book_id)}


@app.get("/api/jobs/{job_id}")
def job_status(job_id: str):
    job = get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="job not found")
    if job.get("status") == "done":
        job["overview"] = repo.overview(int(job["book_id"]))
    return job


# ------------------------------------------------------------------ knowledge
@app.get("/api/books/{book_id}/entities")
def list_entities(book_id: int, type: str | None = None):
    _book_or_404(book_id)
    return repo.list_entities(book_id, type)


@app.get("/api/books/{book_id}/relations")
def list_relations(book_id: int):
    _book_or_404(book_id)
    return repo.list_relations(book_id)


@app.get("/api/books/{book_id}/threads")
def list_threads(book_id: int, status: str | None = None):
    _book_or_404(book_id)
    return repo.list_threads(book_id, status)


@app.get("/api/books/{book_id}/issues")
def list_issues(book_id: int):
    _book_or_404(book_id)
    return repo.list_issues(book_id)


@app.get("/api/books/{book_id}/outline")
def list_outline(book_id: int):
    _book_or_404(book_id)
    return repo.list_outline(book_id)


@app.post("/api/books/{book_id}/outline")
def create_outline(book_id: int, payload: OutlineCreate):
    _book_or_404(book_id)
    oid = repo.create_outline(
        book_id,
        payload.chapter_idx,
        title=payload.title,
        goal=payload.goal,
        conflict=payload.conflict,
        turn=payload.turn,
        hook=payload.hook,
    )
    return {"id": oid, "outline": repo.list_outline(book_id)}


# ------------------------------------------------------------------ qa / health
@app.post("/api/books/{book_id}/qa")
def qa(book_id: int, payload: QARequest):
    _book_or_404(book_id)
    result = run_qa(book_id, payload.question)
    return {
        "question": payload.question,
        "route": result.get("route"),
        "answer": result.get("answer"),
        "citations": result.get("citations") or [],
        "retrieved": result.get("retrieved") or [],
    }


@app.post("/api/books/{book_id}/health")
def health_check(book_id: int):
    _book_or_404(book_id)
    return run_health(book_id)


# ------------------------------------------------------------------ prewrite
def _interrupt_payload(result: dict):
    raw = result.get("__interrupt__")
    if not raw:
        return None
    first = raw[0]
    return getattr(first, "value", first)


@app.post("/api/books/{book_id}/prewrite")
def prewrite(book_id: int, payload: PrewriteRequest):
    _book_or_404(book_id)
    result, thread_id = start_prewrite(
        book_id,
        chapter_idx=payload.chapter_idx,
        intent=payload.intent,
        constraints=payload.constraints,
    )
    payload_out = _interrupt_payload(result)
    if payload_out is not None:
        return {
            "status": "awaiting_review",
            "thread_id": thread_id,
            "book_id": book_id,
            "chapter_idx": result.get("chapter_idx"),
            "payload": payload_out,
        }
    return {
        "status": "completed",
        "thread_id": thread_id,
        "book_id": book_id,
        "chapter_idx": result.get("chapter_idx"),
        "final_draft_id": result.get("final_draft_id"),
        "result": result,
    }


@app.post("/api/prewrite/{thread_id}/resume")
def prewrite_resume(thread_id: str, payload: ResumeRequest):
    result = resume_prewrite(thread_id, payload.approved, payload.edited_content)
    return {
        "status": "approved" if payload.approved else "rejected",
        "thread_id": thread_id,
        "book_id": result.get("book_id"),
        "chapter_idx": result.get("chapter_idx"),
        "final_draft_id": result.get("final_draft_id"),
        "score": result.get("score"),
    }


@app.get("/api/books/{book_id}/drafts")
def list_drafts(book_id: int):
    _book_or_404(book_id)
    return repo.list_drafts(book_id)


# ------------------------------------------------------------------ demo / agent
@app.post("/api/demo")
def demo(background: bool = True):
    book = seed_demo(force=True)
    if background and settings.llm_enabled:
        return {
            "book": repo.get_book(book["id"]),
            "status": "running",
            "job_id": start_ingest(book["id"]),
        }
    stats = run_ingest(book["id"])
    return {"book": repo.get_book(book["id"]), "status": "done", "stats": stats, "overview": repo.overview(book["id"])}


@app.post("/api/agent/run")
def agent_run(payload: AgentRequest):
    _book_or_404(payload.book_id)
    return run_agent(payload.task, payload.book_id, payload.payload)
