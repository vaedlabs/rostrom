# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Commands

```bash
# Setup
conda activate rostrom-v0.0.1
pip install -r requirements.txt

# Verify Ollama is ready before any run
ollama list   # confirm llama3.1:8b is pulled (confirmed model for this environment)
# nomic-embed-text-v1.5 model weights download automatically on first embed() call — no ollama pull needed

# Run the server
uvicorn src.janus.app:app --reload --port 8000
# Then open http://localhost:8000 in a browser

# Tests
pytest tests/
pytest tests/storage/test_memory_write.py::test_write_returns_uuid   # single test
pytest -v -s tests/llm/test_mimir_reasoning.py                       # verbose with stdout
pytest -m integration tests/                              # requires Ollama running + nomic[local] + qdrant-client installed
```

## Architecture

Three components with direct async function-call interfaces — no message queue, no orchestration bus. Async-first across the entire project.

**Data flow on every user input:**
```
Janus → Mimir:
  1. Gate: does this turn need retrieval? (skip for trivial turns)
  2. If yes → emit SSE working event ("Checking memory...")
  3. Mnemosyne retrieval:
       - Two-pool Qdrant query (domain tag / non-domain tag)
       - Decay ranking: relevance_score = cosine × decay_score (field name in returned dict)
       - Sufficiency check → if insufficient, second pass with include_archived=True
  4. Generate response → stream tokens via SSE
       - Check proactive surface: relevance_score > 0.60 AND session_id ≠ current
  5. Strip confidence tag → response + confidence + proactive_surface → Janus
  6. Async: Mnemosyne write sequence (quality gate → classify → write to Qdrant)
  7. Async: audit trail logged
```

**Session close flow:**
```
Janus signals close → Mimir counts tokens across working-tier memories:
  if token count < 1,000:
    → working memories promoted to episodic as-is (full fidelity)
  if token count ≥ 1,000:
    → Mimir generates compressed episodic text
    → Mnemosyne writes as single episodic-tier memory
    → Mnemosyne marks originals tier="archived", valid_until=null
    → audit trail logs session.compress + memory.tier.change events
  is_permanent memories always promoted to episodic — excluded from token count, never archived
```

**Two LLM prompt roles** (same Llama model via Ollama, different system prompts):
- **Mimir** — reasoning with the user: retrieves memories, generates response, rates confidence, decides compression
- **Mnemosyne** — memory integrity: quality gate, type classification, base memory determination

**Memory record shape** (Qdrant `rostrom_memory` collection — point payload):
```python
{
  "memory_id": str,           # UUID — also the Qdrant point ID
  "session_id": str,
  "type": str,                # explicit | observed | inferred | validated | derived
                              # V0.0.1 writes: explicit (standard path), validated (correction flow)
  "source": str,              # user_input | user_correction
  "confidence": float,        # 0.0–1.0
  "created_at": str,          # ISO datetime UTC — immutable
  "tier": str,                # working | episodic | archived
  "is_base": bool,            # episodic-tier only — always-inject into session context; False on archive
  "is_permanent": bool,       # never compressed, never archived; default False
  "category": str,            # decay governor — see category taxonomy; default "observation"
  "tags": list[str],          # domain/context labels; default []
  "access_count": int,        # temporal plane retrieval count; default 0
  "last_accessed_at": str,    # ISO datetime UTC, nullable; updated on temporal retrieval
  "event_date": str,          # ISO date UTC, nullable; when the described event occurred
  "valid_until": str,         # ISO datetime UTC, nullable; null = currently valid
  "superseded_from": str,     # UUID, nullable; memory_id of the record this supersedes
}
```

**Audit trail:** SQLite at `~/.rostrom/audit.db` is the append-only source of truth. A second Qdrant collection `rostrom_audit` indexes event descriptions asynchronously for vector search. See `V0.0.1 - Data Model.md` for full event taxonomy.

**Proactive surface** is rendered by Janus as visually distinct (different colour/prefix). Format: `From [date]: [memory content]`. Runs every turn.

**Mimir confidence** is the last line of every LLM response: `[confidence: high|medium|low]`. Strip it before passing to Janus — never expose the raw tag.

## Library Versions and API Notes

| Package | Version | Notes |
|---|---|---|
| `qdrant-client` | 1.16.2 | `QdrantClient(path=os.path.expanduser("~/.rostrom/memory/"))` — in-process, no server. Collections created with `VectorParams(size=768, distance=Distance.COSINE)`. Scores returned directly in [0, 1] for cosine — no conversion needed. Payload updates via `client.set_payload(collection_name=..., payload={field: val}, points=[point_id])`. |
| `ollama` | 0.6.2 | Chat (reasoning roles only): `ollama.AsyncClient().chat(model="llama3.1:8b", messages=[...], stream=True)` → yield each chunk's `message.content`. Model constant: `_MODEL = "llama3.1:8b"` in `src/mimir/reasoning.py`. Embeddings do NOT use ollama. |
| `nomic[local]` | 3.9.0 | Text embeddings: `from nomic import embed as nomic_embed; result = nomic_embed.text(texts=[text], model="nomic-embed-text-v1.5", task_type=task_type, inference_mode="local"); result["embeddings"][0]`. Use `task_type="search_document"` for memory writes, `task_type="search_query"` for retrieval queries. `inference_mode="local"` is required — omitting it calls the cloud API and fails without an API key. |
| `fastapi` | 0.136.1 | `app = FastAPI()`. SSE streaming via `StreamingResponse` with `media_type="text/event-stream"`. |
| `uvicorn` | 0.46.0 | `uvicorn src.janus.app:app --reload --port 8000` for development. |
| `rich` | 15.0.0 | Used for test output and development logging only — not for user-facing rendering (that is handled by the HTML frontend). |

**Embedding model:** `nomic-embed-text-v1.5` via `nomic[local]`. Uses GPT4All for local inference — no Ollama involvement. `task_type="search_document"` for writes; `task_type="search_query"` for retrieval. Never use the reasoning model for embeddings.

**Qdrant relevance score:** returned directly as `result.score` in [0, 1] range for cosine collections. No conversion needed. Access via `results.points[i].score` from `client.query_points()`.

**Qdrant filtering:** use `Filter(must=[...])` with `FieldCondition`, `IsNullCondition`, and `DatetimeRange` from `qdrant_client.models`. Key patterns:
- Active memories: `IsNullCondition(is_null=PayloadField(key="valid_until"))`
- Tier filter: `FieldCondition(key="tier", match=MatchValue(value="episodic"))`
- Datetime range: `FieldCondition(key="event_date", range=DatetimeRange(gte="2023-01-01T00:00:00Z"))`
- Tag membership: `FieldCondition(key="tags", match=MatchAny(any=["development"]))`

See `documentation/doc_reference_links.md` for Qdrant filter docs.

## Build Sequence

Nine steps, ordered. Step 7 is the demo milestone. Do not skip ahead.

1. Local model setup — Ollama responds in <10s, `embed()` returns a float list
2. Storage layer — Qdrant + SQLite both persist across restarts
3. `write_memory()` — all metadata fields correct and persist
4. `retrieve_memories()` — correct top result, `exclude_session` and `memory_tiers` filters work
5. Session management — 1,000-token threshold check; close → episodic memory if threshold met, originals archived
6. Mimir Tier A — two prompt roles wired; past memory surfaces in new session
7. **Proactive surface** — relevance threshold + cross-session check on every turn
8. Janus (FastAPI + HTML) — SSE streaming, full route set, audit view
9. Full demo run

## Storage Paths

```
~/.rostrom/memory/       Qdrant — rostrom_memory + rostrom_audit collections
~/.rostrom/audit.db      SQLite — append-only audit trail source of truth
~/.rostrom/emergency/    Plain-text fallback for Qdrant write failures
~/.rostrom/mimir_notes.json  Mimir salience notes (TBD — scope not yet finalised)
```

## Scope Constraints

V0.0.1 excludes: Chiron (values layer), Heimdall (guardrails), Gaia (ecosystem), Tier B/C reasoning, multi-user, voice/gesture, proactive actions, memory supersession, shorthand expansion, mimir_note implementation (scope TBD).

When hitting known edges (confidence threshold miscalibration, compression signal loss, correction propagation gaps), document the observation in the discussion log — do not attempt to fix in V0.0.1.
