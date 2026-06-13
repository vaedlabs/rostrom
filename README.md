# Rostrom — V0.0.1

Persistent, cross-session, proactively surfaced memory. Running entirely locally.

---

## What This Is

Rostrom is a local AI assistant built around one core thesis: **memory should persist and surface itself without being asked.** V0.0.1 is the first demonstrable slice — the minimum build that proves the thesis works.

The demo scenario:
- Session 1: tell Rostrom something — a decision, a concern, a goal.
- Session 2 (days later): start a new conversation on a different topic. Rostrom surfaces what you said in session 1 without being asked, because it is relevant now.

Nothing in this build leaves the local machine.

---

## Architecture

Three components. Each is a simplified version of its full-vision counterpart.

```
User
  ↕ HTTP (browser)
Janus          — single-page HTML frontend served by FastAPI
  ↕ async function calls
Mimir          — reasoning layer (Ollama, two prompt roles)
  ↕ async query / write
Mnemosyne      — persistent memory store (Qdrant + SQLite)

All on local machine. Ollama at localhost:11434.
Qdrant at ~/.rostrom/memory/. SQLite at ~/.rostrom/audit.db.
```

### Mnemosyne
Persistent local memory store. Writes memories during a session. Executes compression at session close when Mimir determines the threshold is met. Serves retrieval queries. Maintains the audit trail.

- Memory store: Qdrant (in-process), collection `rostrom_memory`, persistent to `~/.rostrom/memory/`
- Audit trail: SQLite at `~/.rostrom/audit.db` (source of truth) + `rostrom_audit` Qdrant collection (async vector search index)
- Three tiers: `working` (active session), `episodic` (compressed at session close or retained below threshold), `archived` (originals after compression — never deleted)
- Five memory types: `explicit`, `observed`, `inferred`, `validated`, `derived` — V0.0.1 writes `explicit` (standard path) and `validated` (user correction) only
- Thin reasoning layer: same Llama model as Mimir, distinct system prompt — handles quality gate, memory type classification, and base memory determination
- Retrieval: vector similarity using `nomic-embed-text-v1.5` embeddings — called directly via the `nomic[local]` Python library (GPT4All backend, no Ollama involvement)

### Mimir
Reasoning layer. Before every response, retrieves relevant memories from Mnemosyne and includes them in prompt context. Rates confidence on every output. Surfaces past context proactively on every turn when retrieval confidence clears the threshold. Evaluates working memory volume at session close and triggers compression when the 1,000-token threshold is met.

- Model: `llama3.1:8b` via Ollama
- Proactive surface: `relevance_score > 0.6` AND memory from a different session — checked every turn
- Confidence: `[confidence: high|medium|low]` appended to every response, stripped before surface

### Janus
Text interface. Single-page HTML served by FastAPI. Receives user input. Opens and closes sessions. Streams Mimir's response via SSE. Renders proactive surfaces as visually distinct. Exposes an audit trail view.

---

## Project Structure

```
rostrom/
├── README.md
├── CLAUDE.md
├── requirements.txt
├── pyproject.toml
├── src/
│   ├── mnemosyne/
│   │   ├── client.py       # Qdrant singleton, collection init, SQLite init, emergency write, log_audit_event()
│   │   ├── memory.py       # write_memory(), retrieve_memories(), get_base_memories()
│   │   └── session.py      # open_session(), close_session()
│   ├── mimir/
│   │   ├── embeddings.py   # embed() — nomic-embed-text-v1.5 via nomic[local]
│   │   ├── prompts.py      # MIMIR_SYSTEM, MNEMOSYNE_SYSTEM
│   │   └── reasoning.py    # mimir_turn(), mimir_turn_stream(), compress_to_episodic(), mnemosyne_correction_sequence()
│   └── janus/
│       ├── app.py          # FastAPI app and routes
│       └── index.html      # single-page frontend
├── tests/
│   ├── storage/            # unit tests (no Ollama/nomic required)
│   └── llm/                # integration tests (requires Ollama + nomic running)
```

---

## Stack

| Component | Tool | Notes |
|---|---|---|
| Language | Python 3.11+ | |
| Environment | Conda | `conda activate rostrom-v0.0.1` |
| Local LLM inference | Ollama | Serves at `localhost:11434` |
| Reasoning model | `llama3.1:8b` via Ollama | Two prompt roles: Mimir (reasoning) and Mnemosyne (memory integrity) |
| Embedding model | `nomic-embed-text-v1.5` via `nomic[local]` | Python library — GPT4All backend, called directly, no Ollama involvement |
| Vector storage | Qdrant 1.16.2 | In-process local client, cosine distance, no server required |
| Audit trail | SQLite + Qdrant | SQLite is append-only source of truth; Qdrant collection for async vector search |
| Interface | FastAPI + single-page HTML | SSE streaming, no frontend framework |

---

## Setup

**1. Activate environment**

```bash
conda activate rostrom-v0.0.1
```

**2. Install dependencies**

```bash
pip install -r requirements.txt
```

**3. Verify Ollama**

```bash
ollama list          # confirm llama3.1:8b is present
ollama pull llama3.1:8b   # run this if it is not
```

`nomic-embed-text-v1.5` weights download automatically on the first request — no pull needed.

**4. Run**

```bash
uvicorn src.janus.app:app --reload --port 8000
# Open http://localhost:8000
```
---

## Success Criteria Set

V0.0.1 is working when:
- A user can have a conversation, close the session, return days later, and Rostrom surfaces relevant past context without being asked
- Memory corrections persist across sessions
- Everything runs on local hardware with zero external API calls
- The demo is comprehensible to someone unfamiliar with the project

V0.0.1 is not working if:
- Memory retrieval is slow enough to break conversational flow
- Past context does not surface in clearly relevant situations
- Any data leaves the local machine
- Proactive surface feels random rather than contextually grounded

---

## Known Constraints (V0.0.1)

These are expected. Document when they are hit; do not try to fix them in V0.0.1.

- Memory quality degrades at high write volume — note the threshold
- Episodic compression is lossy — note which content compresses poorly
- Proactive threshold (0.6) is empirically calibrated for nomic-embed-text-v1.5 cosine scores — may need tuning per domain
- Correcting a memory does not propagate to other memories influenced by the original
- Session detection is manual — user must explicitly close session

---

## What V0.0.1 Is Not

Chiron (values layer), Heimdall (guardrails), Gaia (ecosystem), Tier B/C reasoning, multi-user, voice/gesture/spatial modalities, proactive actions, memory supersession, and shorthand expansion are all out of scope in V0.0.1. Image and document input is planned before V0.0.5. V0.0.1 is pre-release — development and demonstration only.

---
