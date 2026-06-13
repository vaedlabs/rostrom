from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel
from qdrant_client.models import FieldCondition, Filter, MatchAny, MatchValue

from src.mimir.reasoning import mimir_turn_stream, mnemosyne_correction_sequence
from src.mnemosyne.client import _get_client, get_audit_db, get_memory_collection, init_storage
from src.mnemosyne.session import close_session, open_session

_HERE = Path(__file__).parent


@asynccontextmanager
async def _lifespan(app: FastAPI):
    init_storage()
    yield


app = FastAPI(lifespan=_lifespan)


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@app.get("/")
async def index():
    return FileResponse(_HERE / "index.html")


@app.post("/session/open")
async def session_open():
    return {"session_id": open_session()}


class _CloseRequest(BaseModel):
    session_id: str


@app.post("/session/close")
async def session_close(req: _CloseRequest):
    episodic_id = await close_session(req.session_id)
    return {"status": "ok", "episodic_id": episodic_id}


class _ChatRequest(BaseModel):
    message: str
    session_id: str
    domain_tag: str | None = None


@app.post("/chat")
async def chat(req: _ChatRequest):
    async def _generate():
        async for chunk in mimir_turn_stream(req.message, req.session_id, req.domain_tag):
            yield chunk

    return StreamingResponse(_generate(), media_type="text/event-stream")


@app.get("/memory/list")
async def memory_list(session_id: str):
    client = _get_client()
    points, _ = client.scroll(
        collection_name=get_memory_collection(),
        scroll_filter=Filter(must=[
            FieldCondition(key="session_id", match=MatchValue(value=session_id)),
            FieldCondition(key="tier", match=MatchAny(any=["working", "episodic"])),
        ]),
        limit=200,
        with_payload=True,
    )
    return {"memories": [p.payload for p in points]}


class _CorrectRequest(BaseModel):
    content: str
    session_id: str
    supersedes: str | None = None


@app.post("/memory/correct")
async def memory_correct(req: _CorrectRequest):
    memory_id = await mnemosyne_correction_sequence(
        content=req.content,
        session_id=req.session_id,
        supersedes=req.supersedes,
    )
    return {"memory_id": memory_id}


@app.get("/audit")
async def audit(limit: int = 20):
    conn = get_audit_db()
    rows = conn.execute(
        "SELECT * FROM audit_events ORDER BY timestamp DESC LIMIT ?",
        (limit,),
    ).fetchall()
    conn.close()
    return {"events": [dict(r) for r in rows]}
