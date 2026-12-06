"""FastAPI backend: streams RAG answers (SSE) and serves the built React app.

    uvicorn server:app --port 8000
"""
from __future__ import annotations

import hmac
import json
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from rag import config as C
from rag import llm
from rag.pipeline import SAMPLE_QUESTIONS, RagPipeline

DIST = Path(__file__).parent / "web" / "dist"
state: dict = {}
RATE_LIMIT, RATE_WINDOW = 20, 60          # requests per IP per minute (protects the free Gemini quota)
_hits: dict[str, deque] = defaultdict(deque)


def _rate_limited(ip: str) -> bool:
    now, q = time.time(), _hits[ip]
    while q and now - q[0] > RATE_WINDOW:
        q.popleft()
    if len(q) >= RATE_LIMIT:
        return True
    q.append(now)
    if len(_hits) > 5000:                  # keep memory bounded
        for k in [k for k, v in _hits.items() if not v]:
            del _hits[k]
    return False


@asynccontextmanager
async def lifespan(_: FastAPI):
    state["rag"] = RagPipeline()
    state["rag"].retrieve("warm up")      # load the embedding model before the first user request
    yield


app = FastAPI(title="Revolut Help RAG", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173", *C.ALLOWED_ORIGINS],
                   allow_methods=["*"], allow_headers=["*"])


class Turn(BaseModel):
    role: str
    content: str = Field(max_length=4000)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=1000)
    history: list[Turn] = []


@app.get("/api/health")
def health():
    r = state["rag"].retriever
    return {"ok": True, "llm": llm.llm_available(), "llm_model": C.GEMINI_MODEL,
            "embedding_model": C.EMBED_MODEL, "chunks": len(r.chunks), "strategy": C.CHUNK_STRATEGY,
            "cache": state["rag"].cache.stats()}


@app.get("/api/samples")
def samples():
    return {"questions": SAMPLE_QUESTIONS}


@app.post("/api/chat")
def chat(req: ChatRequest, request: Request, x_access_code: str = Header(default="")):
    fwd = request.headers.get("cf-connecting-ip") or request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    # direct localhost use needs no code; anything arriving through a tunnel/proxy (forwarded headers) does
    local = not fwd and (request.client is None or request.client.host in ("127.0.0.1", "::1", "localhost"))
    if C.APP_PASSWORD and not local and not hmac.compare_digest(x_access_code, C.APP_PASSWORD):
        raise HTTPException(status_code=401, detail="Access code required")
    if _rate_limited(fwd or (request.client.host if request.client else "?")):
        raise HTTPException(status_code=429, detail="Too many requests - please wait a minute")
    history = [t.model_dump() for t in req.history][-8:]

    def gen():
        try:
            for ev in state["rag"].stream(req.message.strip(), history):
                yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"
        except Exception as e:  # never leave the client hanging
            yield f"data: {json.dumps({'type': 'error', 'text': str(e)[:300]})}\n\n"

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


if DIST.exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{path:path}")
    def spa(path: str):
        f = DIST / path
        return FileResponse(f if path and f.is_file() else DIST / "index.html")
