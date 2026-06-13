# Rostrom V0.0.1 — Architecture Discussion Log

This file tracks the architecture discussion between Ved and Claude Code. Entries are append-only. No deletions.

---

## Session: 2026-05-06 — Architecture Gaps Review

Started from 11 architecture questions raised after reviewing the V0.0.1 Architecture doc. The following records the discussion progress, what has been resolved, what has been partially resolved, and what remains open.

PRD sources consulted:
- `/Users/vga/Developer/02Rostrom/phoenix/Mnemosyne - Memory Architecture.md`
- `/Users/vga/Developer/02Rostrom/phoenix/Mimir - Cognition and Structured Reasoning.md`
- `/Users/vga/Developer/02Rostrom/phoenix/Janus - Interaction Model.md`

---

## A — Compression Ownership and Logic

### The Contradiction (resolved)

The V0.0.1 Architecture doc incorrectly assigned compression to Mnemosyne. The PRD docs clarify the split cleanly:

- **Mimir decides** — monitors context window utilization, determines what to compress, what to offload, what to deprioritize
- **Mnemosyne executes** — receives the decision and performs the storage operation
- Neither acts unilaterally. It is a decision-execution split, not a shared ownership.

*Source: Mimir PRD Component 6 (Context Window Manager); Mnemosyne PRD Component 1 (Context Window Management)*

### Two Compression Triggers for V0.0.1

1. **Context window pressure** — Mimir triggers when utilization reaches a defined threshold (~80% per PRD; exact value empirical). For V0.0.1, this trigger is deferred — context window monitoring requires runtime instrumentation not yet in scope.

2. **Session close** — The primary V0.0.1 trigger. When user issues `rostrom close`, Mimir decides whether and how to compress the session's working memories.

### The Short Conversation Problem (open — needs decision)

Not every session close warrants compression. A session where the user stated a single fact does not need the same compression as a multi-hour working session. The question of what defines "short enough to skip compression" is unresolved.

**Discussion (2026-05-06):** The focal point for this decision is the content, not the length. Three candidate signals:
- Number of working memory writes in the session (low count = likely no compression needed)
- Total token volume across working memories (low volume = skip)
- Whether any memories are of type `explicit` with `confidence >= 0.8` (explicit statements may be worth keeping as-is, no compression)

Open question: Is a count-based heuristic sufficient for V0.0.1 (e.g., < 3 working memories = skip compression), or does Mimir evaluate the content to decide?

**Tentative V0.0.1 decision (pending confirmation):** If working memory count for the session is fewer than a defined threshold (suggest: 3 turns), skip compression and keep memories as working-tier rather than creating an episodic record. If count >= threshold, compress. The threshold should be configurable.

---

## B — Quality Gate and Memory Superseding

### PRD Clarification

The PRD confirms Mnemosyne runs a quality gate before any write. The sensibility bar is explicitly lower when memory is sparse (early stage) and rises with memory density. Nothing is deleted — everything is versioned.

*Source: Mnemosyne PRD Component 3 (Ingestion and Quality Gate); Component 5 (Temporal Engine)*

### V0.0.1 Basic Gating Approach (agreed direction)

For V0.0.1, the gating is minimal. When a new explicit memory is written, Mnemosyne checks it against existing memories of the same type using semantic similarity. If a sufficiently similar memory already exists, it is marked `superseded` and the new one is written as the current record.

**Agreed in discussion:** The superseded memory remains retrievable at any time if explicitly queried. It is never deleted. The superseding event is logged in the audit trail.

**Open questions:**
1. What semantic similarity threshold triggers a supersession check? (candidate: cosine similarity > 0.85 between new content and existing memories of the same type)
2. What reasoning logic determines that a match is a genuine contradiction vs. a related-but-different fact? For V0.0.1, the simpler read: recency wins for explicitly stated facts of the same type. No LLM reasoning needed for basic supersession — the similarity check is the gate.
3. Can Mimir flag a potential contradiction and defer to the user, rather than Mnemosyne automatically superseding? This would be cleaner but adds a confirmation step. Defer to a later version unless the automatic approach causes problems.

---

## C — Memory Type Classification: Mimir Suggests, Mnemosyne Validates

### PRD Clarification

The PRD defines five memory types (not three as in the V0.0.1 Architecture doc):
- `explicit` / `user_defined` — directly stated. Highest trust.
- `observed` — detected from behaviour or pattern.
- `inferred` — conclusion from combining facts.
- `validated` / `user_validated` — explicitly confirmed by user. Highest trust regardless of origin.
- `derived` — second-order inference from combining inferences. Lowest trust, highest scrutiny.

*Source: Mnemosyne PRD Component 3 (Memory Type Tagging)*

### Agreed Design for V0.0.1

Mimir provides a suggested type alongside the write request. Mnemosyne can override it. This gives Mnemosyne authority over the memory store's integrity while keeping Mimir's reasoning context usable.

Mimir also provides a short description as reasoning alongside the type suggestion. Example: "Type: inferred. Reasoning: user said they are stressed about the deadline and have mentioned sleep issues twice — inferring work-related stress pattern."

**Open question (from discussion):** Should Mimir's reasoning description be stored as part of the memory record (in the audit_log), or as a separate field? Keeping it in the audit_log is simpler for V0.0.1 — it stays queryable without adding a new schema field.

**Scope question (from discussion):** Handling reasoning at the override level — where Mnemosyne disagrees with Mimir's type suggestion — is a later-version concern. For V0.0.1, Mnemosyne either accepts the suggestion or applies a simple rule-based override (e.g., if source is `user_input` and content is a direct first-person statement, type = `explicit` regardless of Mimir's suggestion).

**V0.0.1 type subset:** Only `explicit` and `observed` are written automatically in V0.0.1. `inferred` and `derived` are deferred (see section D). `validated` is written only through user correction flow.

---

## D — Inference Writes for V0.0.1

### Agreed decision

**No automatic inference writes in V0.0.1.** Only `explicit` (user-stated) and `observed` (detected from behaviour) memories are written automatically. Inference is deferred to V0.1 when there is enough session history to validate whether inferences are accurate or introduce noise.

Rationale: the V0.0.1 demo proves that memory surfaces correctly. Bad inferences at low memory density would corrupt the demo. Clean explicit memories are sufficient to demonstrate the thesis.

---

## E — Relevance Validation and the Reason Field

### PRD Clarification

The PRD describes two retrieval paths:
- **Fast path** — vector similarity + graph traversal. No LLM enrichment. Used when query is clear and confidence is high.
- **Enriched path** — LLM-assisted query expansion before retrieval. Used when query is ambiguous or context is sparse.

V0.0.1 uses fast path only.

*Source: Mnemosyne PRD Component 7 (Retrieval Engine)*

### The Bank Problem

Semantic similarity returns memories that share vector proximity — but proximity is not relevance. A memory about a river bank surfaces for a query about a financial bank. The reason field exists to gate what actually surfaces to the user.

### Agreed Design Direction (open on placement)

The reason field is Mimir's responsibility in V0.0.1 (not Mnemosyne's), because Mnemosyne in V0.0.1 uses fast path only — no LLM call on the retrieval path. Mimir receives the top-k candidates from Mnemosyne and performs a lightweight relevance check before deciding what to include in the proactive surface.

**Open question:** Is Mimir's relevance check a second LLM call, or does it use the prompt context to reason about relevance inline? A second call adds latency. Inline reasoning uses the same generation window. For V0.0.1, inline reasoning is preferred — Mimir receives the candidates and reasons about them as part of the same prompt that generates the response. The reason field is extracted from that reasoning.

**Implication for the interface:** The reason field in the Mimir → Janus response is generated by Mimir's reasoning layer, not by Mnemosyne. The Architecture doc's retrieval response does not need to include a reason field. The reason only appears in the proactive_surface section of Mimir's response to Janus.

---

## F — Session State Persistence and Janus Interface (V0.0.1)

### PRD Clarification

The Janus PRD confirms shorthand expansion is a text interface feature, using session context from Mnemosyne. The V0.0.1 Scope doc explicitly includes shorthand expansion as a V0.0.1 Janus feature. This was missing from the V0.0.1 Architecture doc — it needs a data flow added.

### Session State Decision (open — choosing between two approaches)

**Option 1: CLI with state file.** Session ID stored in `~/.rostrom/session.json`. Written on `rostrom start`, read on `rostrom chat`, deleted on `rostrom close`. Simple, functional, fragile if file goes missing.

**Option 2: Minimal frontend.** A lightweight local web UI that holds session state natively in the browser session. Cleaner demo surface. Solves the persistence problem without a state file. Adds frontend setup complexity.

**Discussion (2026-05-06):** User is leaning toward a minimal frontend. This is a V0.0.1 scope decision — if the frontend makes the demo significantly cleaner and the session state problem naturally disappears, the added complexity is justified. The CLI commands (`rostrom start`, `rostrom close`) could still exist as CLI hooks that open/operate the frontend.

**Pending decision:** Confirm frontend vs. CLI-with-state-file before updating the Architecture doc. This affects the Janus section significantly.

---

## G — Base Memory and Proactive Surfacing

### PRD Clarification

The concept the user calls "base memory" maps directly to two tiers in the full PRD:
- **Semantic Memory** — "highly distilled, stable facts about the user. No narrative, no context — just facts."
- **Identity Memory** — "core personality, long-term direction, hard constraints, and validated beliefs. Permanent unless explicitly amended."

V0.0.1 only implements working and episodic tiers. Base memory needs to fit within that constraint or be explicitly introduced as a third tier for V0.0.1.

*Source: Mnemosyne PRD Component 1 (Memory Tiers)*

### Proactive Surfacing Frequency (agreed)

Proactive surfacing happens every session, not just on the first message. Base memories (user facts that are always relevant) should be available every session. Context-specific memories surface when relevant to the current query.

### Open Questions

1. **Is base memory a separate ChromaDB tier, or a flag on episodic memories?**
   - A flag (`is_base: bool` in metadata) is simpler for V0.0.1 and avoids adding a third collection structure.
   - A separate tier is architecturally cleaner but adds collection management overhead.
   - For V0.0.1, a flag on episodic memories is preferred.

2. **Who promotes a memory to base?**
   - Automatic: Mnemosyne promotes after a fact has been confirmed or referenced across N sessions (e.g., N=2 for V0.0.1).
   - Manual: User explicitly flags a memory as base through `rostrom memory promote ID`.
   - Both could apply. Manual promotion is simpler to implement first; automatic promotion follows in V0.1.

3. **How are base memories included in every session?**
   - On session open, Mimir queries Mnemosyne for all base-flagged memories and injects them into the system prompt context directly — not as retrieval candidates, but as standing context.
   - This means base memories do not compete with relevance-scored memories for the top-k slots. They are always present.
   - For V0.0.1, this is the cleanest approach given the absence of a semantic tier.

---

## H — Error Paths (resolved)

Agreed principle: graceful failure at every stage. No silent drops.

### H-1: Ollama Unreachable (locked)
Three retry attempts with brief delay between each. If all three fail, surface a clear failure message to the user. No crash, no blank screen. Session state is preserved so the user can try again once Ollama is running.

### H-2: ChromaDB Write Failure (locked for V0.0.1, roadmapped for V0.1+)

**V0.0.1 behaviour:**
- Surface the failure to the user immediately (do not silently swallow it)
- Write the failed memory content to a plain-text emergency folder: `~/.rostrom/emergency/`
- Format: timestamped `.txt` file per failed write, containing the memory content and metadata in readable form
- Nothing is lost. The conversation continues.

**V0.1+ behaviour:**
- A recovery pipeline processes the emergency folder and pushes saved content through the standard ChromaDB write pipeline
- Emergency folder entries are cleared once successfully ingested
- Keeps the emergency store from growing out of context indefinitely

### H-3: Empty or Malformed Model Response (deferred — research question)
Handling malformed context is a research question that can only be reasoned about after experimentation with the model's actual failure modes. Deferred. For V0.0.1: log the raw output to the audit trail, surface a neutral message to the user ("I wasn't able to form a response — please try again"). Do not attempt to parse or display the malformed output.

---

## Session: 2026-05-07 — Clarifications on Significant Findings

### 1. "Mimir decides, Mnemosyne executes" — Pipeline Not Yet Defined

The jurisdiction split is now clear, but the execution flow is not locked in. Even with ownership established, the following is still open:

- What exactly does Mimir communicate to Mnemosyne when it decides to compress? (a trigger signal? a structured decision payload?)
- Does Mnemosyne confirm back to Mimir when compression is complete, or is it fire-and-forget?
- In the context window pressure scenario (deferred to post-V0.0.1), how does Mimir monitor utilization in real-time and at what granularity?

This pipeline needs a dedicated data flow in the Architecture doc before it can be implemented. Keeping this open for discussion.

### 2. V0.0.1 Memory Write Scope — Explicit Only (scope decision, locked)

To avoid scope creep: **V0.0.1 auto-writes explicit memories only.** `observed`, `inferred`, `validated`, and `derived` are all deferred to a later version.

Impact on the V0.0.1 Architecture doc and Scope doc:
- The memory type tagging section should list all five types from the PRD (for schema completeness) but clearly state that only `explicit` is written automatically in V0.0.1.
- The Scope doc exclusions table needs a new row: "Auto memory type classification (observed, inferred, derived) — deferred to V0.1, scope creep risk in V0.0.1."

### 3. Shorthand Expansion — Moved Out of V0.0.1 Scope (scope decision, locked)

Shorthand expansion is a Janus feature confirmed in the PRD, but it adds a retrieval-and-expansion flow that is not needed to prove the memory thesis. Moving it to the next version.

Impact:
- Remove shorthand expansion from the V0.0.1 Scope doc's Janus section.
- Add it to the exclusions table with reason: "Adds interaction complexity not needed for the core memory demo."
- No data flow needed in the V0.0.1 Architecture doc.

---

## Items Resolved for Architecture Doc Update

The following changes need to be reflected in the V0.0.1 Architecture doc:

1. **Compression ownership** — Mimir decides, Mnemosyne executes. Remove the current language that implies Mnemosyne performs compression autonomously.

2. **Compression trigger logic** — Two triggers (context window pressure and session close) with session close as the V0.0.1 primary. Add the short-conversation skip logic once threshold is confirmed.

3. **Memory type set** — Update from 3 types to the full set from the PRD: explicit, observed, inferred, validated, derived. Note that V0.0.1 auto-writes only explicit and observed.

4. **Type classification flow** — Add: Mimir suggests type + reasoning description; Mnemosyne validates and can override. Describe the simple V0.0.1 rule-based override logic.

5. **Reason field placement** — Clarify that the reason field lives in Mimir → Janus response only (in `proactive_surface`), generated by Mimir's inline reasoning. Mnemosyne's retrieval response does not include a reason.

6. **Shorthand expansion** — Add a data flow for shorthand expansion (currently absent from the Architecture doc despite being in V0.0.1 scope).

7. **Base memory** — Define as a metadata flag on episodic memories (`is_base: bool`). Add the session-open flow where base memories are injected into standing context.

8. **Proactive surfacing frequency** — Update from "first message only" to "every turn".

9. **Memory tiers field** — Update `memory_tiers` in the retrieval interface to reflect valid V0.0.1 values: `["working", "episodic"]`. Remove the `"semantic"` reference and the `"not working"` annotation.

10. **Superseded tier** — Add `superseded` as a valid tier value in the storage structure, alongside `working`, `episodic`, and `archived`.

---

## Session: 2026-05-07 — Six Decisions Discussion

### A — Compression Threshold: Token Count, Not Turn Count (direction agreed)

Turn count fails as a compression signal. A 3-turn session that offloads a PDF has far more to compress than a 10-turn session of brief exchanges. Token volume of working memory is the correct signal.

V0.0.1 application: at session close, sum the token count across all working-tier memories for the session. If below threshold → skip compression, retain as working-tier. If at or above threshold → Mimir compresses to episodic.

**Open: what is the starting token threshold for V0.0.1?** Needs a practical starting number based on Llama 3.2's context window. The PRD suggests ~80% of context window as the mid-session trigger — the session-close threshold should likely be lower (compression makes sense earlier than "nearly full").

Future version note: Mimir makes this decision independently using a blend of deterministic (token count) and non-deterministic (content evaluation) signals. For V0.0.1, deterministic only.

### B — Supersession Pipeline: Defer to Next Version (scope decision)

The proposed supersession pipeline — Mnemosyne queries Mimir, Mimir reasons, surfaces to user if unresolved — is the right design but is complex enough to risk scope creep in V0.0.1. Decision: **defer supersession entirely to V0.1.**

V0.0.1 behavior: all explicit memory writes stack. No supersession check. Retrieval handles relevance through confidence scoring and recency. If a user states something contradictory, both versions exist in the store and retrieval returns the most recent/highest-confidence one. The audit trail preserves the full history.

Impact on Architecture doc: remove supersession from V0.0.1 scope. Add to the exclusions table with reason: "Supersession requires Mnemosyne-Mimir reasoning pipeline not yet designed; deferred to V0.1 to avoid scope creep."

### C — Mimir Note: Separate Structure with Audit Log Cross-Reference (design agreed)

A `mimir_note` is a distinct metadata record per Mimir reasoning event. The audit_log entry for the same event references the mimir_note by ID — not duplicating the content.

Proposed `mimir_note` schema:
```
{
  mimir_note_id: str,     // UUID
  memory_id: str,         // which memory this note is about
  session_id: str,
  suggested_type: str,    // Mimir's type suggestion
  reasoning: str,         // short description of why
  timestamp: str          // ISO datetime
}
```

The audit_log entry for a write event would contain: `{"event": "write", "timestamp": ..., "source": ..., "mimir_note_id": "..."}`. No content duplication. Auditing is bi-directional: memory → audit_log → mimir_note, or mimir_note → memory directly via memory_id.

**Open: Where is the mimir_note stored in V0.0.1?** Options:
- A separate ChromaDB collection (`rostrom_mimir_notes`)
- A separate JSON file on disk (`~/.rostrom/mimir_notes.json`)
- Embedded as a stringified JSON value in the memory record's existing metadata (simpler, less clean)

For V0.0.1, the JSON file approach is the simplest without adding a second collection. Decision pending.

### E — Relevance Check: Toggle Idea, But Both Modes May Be Scope Creep

The toggle concept — user chooses per session whether relevance validation is inline or a separate call — is the right long-term design. The frontend toggle logging to the audit trail is also correct.

**Scope concern:** Building two fully functional retrieval modes (inline + separate call) in V0.0.1 is likely scope creep. The toggle could exist in the frontend UI as a placeholder that only activates inline mode for V0.0.1, with the separate-call path stubbed and wired in V0.1.

V0.0.1 decision: implement inline relevance validation only. Add the toggle to the frontend with the separate-call option visually present but marked as "coming in V0.1" or simply disabled. The audit log records which mode was used per session (even if only one is available in V0.0.1, the logging pattern is established).

**Open: Does the user want the non-functional toggle in the V0.0.1 frontend, or just ship inline-only with no toggle UI yet?**

### F — Janus Interface: Single-Page HTML (decided)

Not Streamlit. Single-page HTML served by the Python process. Lightweight, full UI control, no framework overhead. When UI focus comes in a later version, UX will be designed properly — V0.0.1 HTML is functional, not polished.

**Open: what Python serving mechanism?** Options:
- Flask (minimal, already common in the Python ML ecosystem)
- Python's built-in `http.server` (zero dependencies, more manual)
- FastAPI (modern, but heavier than needed for a local single-page app)

For V0.0.1, Flask is the pragmatic choice. One route serves the HTML, one route handles the API calls from the frontend. Adds `flask` to requirements.

### G — Base Memory Promotion: Mnemosyne's Thin LLM (design direction agreed)

Base memory classification is part of memory type classification — the same judgment by Mnemosyne's thin reasoning layer. When Mnemosyne classifies a memory, it determines simultaneously:
1. What type it is (explicit, observed, etc.)
2. Whether it is a base fact about the user

The type of fact is what determines base status — not repetition, not manual flagging. A name stated once is base memory. A one-time meeting note is not. The thin LLM understands the semantic category of the fact.

Example prompt reasoning: "User explicitly stated their name. This is a user attribute fact. Type: explicit. Base: true. Reason: user-stated identity attribute."

This unifies G with C — the mimir_note for a base memory write would include `is_base: true` and the reasoning for it. The audit trail captures the classification reasoning.

**Open: What is the thin LLM client for Mnemosyne?** Is it the same Llama 3.2 model via Ollama (simpler, no second model needed) but with a different system prompt role? Or a smaller/different model? For V0.0.1, using the same model with a distinct Mnemosyne-scoped prompt is simplest — one Ollama instance, two distinct prompt roles (Mimir = reasoning with user; Mnemosyne thin client = memory integrity judgments).

---

## Session: 2026-05-07 — Final Sub-Question Answers

### A — Compression Token Threshold: 1000 tokens (locked)

Starting threshold for V0.0.1: **1000 tokens** of working memory at session close triggers compression. Below 1000 → skip, retain working-tier memories as-is. At or above 1000 → Mimir compresses to episodic.

Note on context window performance: Llama 3.2's nominal 128K window does not mean it performs well at that size. Optimal usable context is smaller and will be determined through experimentation. The 1000-token compression threshold is a testing starting point — not tied to a percentage of context window for V0.0.1.

Future version path: test with 2000 tokens, then a percentage-based approach as context window performance data accumulates.

### C — Mimir Note Storage: JSON File on Disk (locked)

`~/.rostrom/mimir_notes.json`. No second ChromaDB collection. The audit_log entry references `mimir_note_id`. Bi-directional auditing is preserved. Migrate to a proper indexed store in V0.1 if needed.

### E — Relevance Check: Inline Only, No Toggle in V0.0.1 (locked)

V0.0.1 ships inline relevance validation only. No toggle UI.

**V0.1 note (for future reference):** Add a per-session toggle between inline and separate-call relevance validation. The separate-call path is a distinct code path — approximately 2–3 hours of implementation work beyond inline — but introduces a second path to maintain and test. Defer to V0.1 when the tradeoff is worth it. Log which mode was active per session in the audit trail (the logging pattern can be established in V0.0.1 even with only one mode available).

### G — Mnemosyne Thin LLM: Same Model, Distinct System Prompt (locked)

Llama 3.2 via Ollama, with a Mnemosyne-scoped system prompt. No second model for V0.0.1. Experimentation matters more than early model commitment — this keeps optionality open while avoiding unnecessary complexity.

Two distinct prompt roles in V0.0.1:
- **Mimir prompt role**: reasoning with the user, surfacing context, confidence rating
- **Mnemosyne prompt role**: memory integrity judgments — type classification, base memory determination, compression decisions

Same Ollama instance, same model. Different system prompts.

Future version path: evaluate whether a smaller/lighter model (e.g., `llama3.2:1b`) performs adequately for Mnemosyne's narrower classification tasks. If yes, switch to reduce compute per write.

---

## Remaining Open Decisions (require confirmation before Architecture doc is updated)

| Item | Status | Decision needed |
|---|---|---|
| A — Compression token threshold | **Locked: 1000 tokens** | — |
| B — Supersession | **Deferred to V0.1** | — |
| C — Mimir note storage location | **Locked: JSON file on disk** | — |
| E — Relevance toggle | **Locked: inline only, no toggle in V0.0.1** | — |
| F — Python serving mechanism | **Locked: FastAPI** | — |
| G — Mnemosyne thin LLM model | **Locked: same model, distinct prompt** | — |
| H-1 — Ollama unreachable | **Locked: 3 retries then failure message** | — |
| H-2 — ChromaDB write failure | **Locked: surface + emergency folder (V0.0.1); pipeline recovery (V0.1+)** | — |
| H-3 — Malformed model response | **Deferred: research question** | — |

---

## Session: 2026-05-07 — Audit Trail and Mimir Note Discussion

### Audit Trail — Full Scope Clarified

**Origin of the current design (to be discarded):** The `audit_log` as a JSON string field inside ChromaDB memory records came from the original V0.0.1 Architecture doc (storage structure section). This design is incorrect for two reasons: audit events are not owned by any one memory record, and embedding audit data inside memory records violates immutability (memory records can be updated; the audit trail must not be).

**Correct scope (from discussion):**

The audit trail is not memory-defined. It is a system-wide, immutable, append-only event log that captures everything — from session open to session close and everything in between:
- All interactions between components (Mimir ↔ Mnemosyne ↔ Janus)
- All interactions with Rostrom (user input, user corrections, session commands)
- Quality gate rejections and their reasoning
- Memory writes (successful and failed), tier changes, corrections
- Retrieval queries and what was returned
- Salience flags from either Mimir or Mnemosyne
- Error events (Ollama failures, ChromaDB failures, emergency folder writes)

**Immutability requirement:** The audit trail must be append-only. Nothing in it is ever modified or deleted.

**Vector searchability requirement:** The audit trail's contents should be vector-searchable — not just queryable by metadata filters.

**Storage efficiency concern:** Logging everything at full fidelity will fill storage fast. The schema must minimize redundancy — events reference other records by ID rather than duplicating their content.

**Open: Audit trail storage design**

Given immutability + vector searchability + efficiency, three candidate approaches:

1. **Separate ChromaDB collection** (`rostrom_audit`) — each event is a document. The embedded text is a human-readable description. Metadata holds event type, session ID, actor, timestamp, and a JSON payload of IDs/references (no content duplication). Append-only by convention — no update or delete calls on this collection.

2. **Append-only log file + separate vector index** — structured JSON lines written to `~/.rostrom/audit.log`, with a separate periodic indexing job that embeds new entries into a vector store. Simpler writes, but adds indexing complexity.

3. **SQLite for structure + ChromaDB for search** — events written to SQLite (queryable, structured, well-suited to relational event data), with a subset of events embedded in ChromaDB for semantic search. More infrastructure, cleaner separation.

For V0.0.1, option 1 (single additional ChromaDB collection) is the pragmatic path — one storage system, append-only by design, vector-searchable from day one. Option 3 is architecturally cleaner but adds complexity not needed at V0.0.1 scale.

**Proposed event schema (for discussion):**
```
{
  event_id: str,       // UUID — immutable identifier
  event_type: str,     // taxonomy: session.open, memory.write.success, retrieval.query, etc.
  timestamp: str,      // ISO datetime
  session_id: str,     // which session this event belongs to
  actor: str,          // "mimir" | "mnemosyne" | "janus" | "user"
  description: str,    // human-readable plain text — this is what ChromaDB embeds and indexes
  payload: str         // JSON string — IDs and references only, no content duplication
}
```

**Proposed event type taxonomy (for discussion):**
- `session.open`, `session.close`
- `memory.write.success`, `memory.write.rejected` (quality gate), `memory.write.failed` (ChromaDB error → emergency folder)
- `memory.tier.change` (working → episodic, working → archived)
- `memory.correction` (user correction flow)
- `retrieval.query` (what was queried, path used, top-k returned)
- `reasoning.input` (Mimir received user input)
- `reasoning.output` (Mimir produced response + confidence level)
- `salience.flagged.mimir` (Mimir determined a memory is worth permanent storage)
- `salience.flagged.mnemosyne` (Mnemosyne classified a memory as base on its own)
- `mimir_note.created` (a mimir_note was created and linked to a memory)
- `error.ollama`, `error.chromadb`, `error.emergency_write`

**Storage decision (locked):**

- **V0.0.1:** SQLite (structured event storage, source of truth) + ChromaDB second collection (vector search index over event descriptions)
- **V0.1 / near future:** Evaluate LanceDB as a single-store replacement — embedded, columnar, native vector search, designed for ML use cases
- **Later version (when Rostrom orchestrates its own setup):** PostgreSQL + pgvector — production-grade, single store, full relational + vector. User never touches setup.

SQLite is the append-only source of truth. ChromaDB audit collection is the search index. Every audit write goes to SQLite first; description is indexed into ChromaDB. If ChromaDB indexing fails, SQLite preserves the event.

**Audit trail design — all decisions locked:**

**Event taxonomy (final for V0.0.1):**
- `session.open`, `session.close`
- `user.query` — the user's raw input to Rostrom
- `rostrom.response` — Rostrom's response to the user (content + confidence)
- `memory.write.success`, `memory.write.rejected` (quality gate), `memory.write.failed` (ChromaDB error → emergency folder)
- `memory.tier.change` (working → episodic, working → archived)
- `memory.correction` (user correction flow)
- `retrieval.query` (query text, path used, top-k returned as IDs)
- `reasoning.input` (Mimir received input payload)
- `reasoning.output` (Mimir produced response + confidence + proactive surface IDs)
- `salience.flagged.mimir`, `salience.flagged.mnemosyne`
- `mimir_note.created`
- `error.ollama`, `error.chromadb`, `error.emergency_write`

**User visibility:** Audit trail is accessible from the V0.0.1 frontend as an expandable peek — intentionally styled as a terminal interface. Read-only. User expands it if they want to inspect what the system has been doing. Not surfaced by default.

**Sync strategy:** Async. SQLite write is synchronous (instant, source of truth). ChromaDB indexing of the event description happens asynchronously in the background. Small lag before new events are semantically searchable — acceptable for a diagnostic tool.

**Project-wide architectural principle (locked):**
Async-first across the entire project from V0.0.1 forward. No blocking operations in the interaction path where async is viable. This applies to: audit trail indexing, ChromaDB writes where possible, Mnemosyne operations triggered by Mimir, and any background processing (tier changes, emergency folder writes, salience checks). The user-facing interaction path should never wait on non-critical background work.

---

### Mimir Note — Two Salience Paths Clarified

Two distinct instances of a memory becoming salient:

**Path 1 — Mnemosyne-initiated:** Mnemosyne's thin reasoning layer, during the write process, classifies a memory as a base fact (user attribute, permanent identity fact). This is Mnemosyne's own judgment. It saves the memory with a salience classification and the reasoning behind it. A `salience.flagged.mnemosyne` event is written to the audit trail.

**Path 2 — Mimir-initiated:** Mimir, during reasoning with the user, determines that a certain memory is worth permanent/salient storage. Mimir creates a `mimir_note` — a structured record of its reasoning for why this memory should be salient. The mimir_note triggers Mnemosyne to cross-check. Mnemosyne validates (using its own thin reasoning layer) and, if confirmed, saves the memory as salient with the reason attached. A `mimir_note.created` and `salience.flagged.mimir` event are written to the audit trail.

**Naming clarification:**
- `mimir_note` = specifically a Mimir-initiated salience flag, because Mnemosyne still cross-checks (division of responsibility is maintained)
- Mnemosyne's own salience judgment has no separate "note" — it is part of the classification record on the memory itself
- The `reason` field in `proactive_surface` (Mimir → Janus response) is a different concept: it explains why a memory was surfaced in *this moment*, not why it is permanently salient

**Mimir note design — decisions locked:**

**Immutability approach (locked):** The mimir_note is written once and never modified. Mnemosyne's cross-check decision is recorded as a separate `salience.mnemosyne.decision` audit event in SQLite that references `mimir_note_id`. The final salience state of a memory is derived from the audit trail — not from a mutable status field. No status field on the mimir_note itself.

**Final mimir_note schema:**
```
{
  mimir_note_id: str,    // UUID
  memory_id: str,        // which memory Mimir flagged
  session_id: str,
  reasoning: str,        // Mimir's explanation for why this memory is salient
  timestamp: str         // ISO datetime — immutable, written once
}
```

**Mnemosyne cross-check methodology (deferred — research item):** Whether the cross-check uses the same thin LLM prompt as base memory classification, or a different prompt tailored to evaluating Mimir's reasoning, needs evaluation through different methodologies. Not decided for V0.0.1 — needs experimentation.

**Salience acceptance/rejection rate evaluation (deferred — research item):** How to measure whether the reject/acceptance rate is correct requires data first. Approach: preserve every step in the audit trail (already designed), then re-run use cases against the accumulated data when enough exists — A/B style evaluation of outcomes. The audit trail's immutable, comprehensive event log is precisely what makes this future evaluation possible. Needs exploration in V0.1+.

**Rejection recording (partially locked):** A rejected Mimir salience flag is recorded as a `salience.mnemosyne.decision` audit event with outcome `rejected`, referencing the `mimir_note_id`. The memory is not promoted. The mimir_note stays in the audit trail unchanged — immutability holds.

**New audit event type added to taxonomy:**
- `salience.mnemosyne.decision` — Mnemosyne's response to a mimir_note (outcome: confirmed | rejected, references mimir_note_id)

---

## Session: 2026-05-14 — Memory Schema Refinement

### Memory Type vs. Tier — Functional Distinction Clarified

Two axes of differentiation:

**Memory type** (explicit, validated, observed, inferred, derived) — epistemological strength. How was it formed and how much should it be trusted? `explicit` and `validated` are high-trust. `observed`, `inferred`, `derived` are progressively lower-trust — system-assembled rather than user-stated.

**Memory tier** (working, episodic, archived) — access cost. Working is zero cost (already in context). Episodic requires retrieval (vector search + context window slot). Archived is cold storage.

The tier determines whether a memory is reachable. The type determines how much weight it carries when it is.

---

### `is_base` — Refined Definition

`is_base` is reserved for truly universal facts — name, core identity — relevant in every session regardless of topic. Not "important" — universally relevant. Very few memories qualify.

Previously conflated with salience. Salience (memory is strong and worth keeping) is distinct from universal relevance (memory belongs in every session's context). A memory can be highly salient without being universally relevant.

---

### Two New Schema Fields

**`is_permanent: bool`**
- Never compressed, never archived, never lost
- Excluded from the session close token count
- Cannot be moved to `archived` tier
- Independent from `is_base` — a memory can be permanent without being always-injected, and vice versa

**`tags: str`** (comma-separated string — ChromaDB `$contains` compatible)
- Domain/context labels, e.g. `"development,python"`
- Assigned async by Mnemosyne's reasoning layer after the write
- Memories with empty tags fall back to top-k similarity only until tagged
- Enables context-matched retrieval (future version capability — schema supports it now)

---

### Retrieval Layers — Three-Layer Model

1. **Always inject** — `is_base = True` memories. Injected before retrieval, unconditionally. Context window cost paid regardless of session topic.
2. **Context-matched inject** — memories whose tags match the current session's domain. Future capability — schema supports it now.
3. **Top-k similarity** — standard vector search over episodic tier.

---

### `archived` — Corrected Definition

Two correct purposes:
1. **Superseded memories** — when a fact is overwritten (e.g. project name changed from V0.01 to V0.0.1), the old version is archived, not deleted.
2. **Genuinely old memories** — low recency, rarely relevant, demoted from active retrieval.

**Incorrect prior use:** the original design marked compressed session originals as `archived`. This is wrong — compressed originals are neither superseded nor genuinely old. They are a distinct category. See R-002 in research_findings.md.

---

### Compressed Session Originals — Decision

**Current decision (Option 2):** Compressed originals are kept in ChromaDB under a `compressed_original` tier. They remain semantically searchable if explicitly queried — not part of the standard retrieval path.

**Deferred decision (Option 1):** Remove compressed originals from ChromaDB entirely and keep them in SQLite audit trail only. Deferred pending empirical testing — see R-002.

---

## Session: 2026-05-14 — Memory Schema Open Questions

The following questions were surfaced during the memory schema brainstorm. Memory aging deferred to a future release. Everything below is open — to be resolved one at a time.

---

### Q1 — Quality Gate: Two Distinct Contexts

The quality gate has two separate jobs that should not be conflated:

**Context A — Retrieval screening:** When ChromaDB returns top-k results to surface to Mimir, should Mnemosyne screen them before passing? The question is whether this is Mnemosyne's responsibility or Mimir's. Mimir has full conversation context; Mnemosyne only has query + results. Current lean: Mimir is better placed (already agreed — inline relevance check). Mnemosyne's job at retrieval is clean execution, not interpretation. **Open: is there a role for Mnemosyne to pre-screen obvious mismatches before results even reach Mimir?**

**Context B — Salient/permanent write gate:** Before committing a memory as `is_permanent` or `is_base`, a quality check matters. Is it well-formed? Is it actually a fact vs. a passing statement? Does it conflict with something already permanent? This gate belongs to Mnemosyne. **Direction agreed. Details of the gate logic not yet defined.**

---

### Q2 — `is_base` and `is_permanent` Triggers

Who decides, when, and triggered by what? Currently unsettled.

`is_base` leans toward Mnemosyne-at-write-time — content like a name or core identity fact is classifiable without Mimir's input. Mnemosyne's thin LLM prompt already determines base status as part of type classification (from Session G discussion).

`is_permanent` is a stronger commitment. Candidate path: Mimir flags via mimir_note, Mnemosyne cross-checks before committing. This would route through the existing two-path salience model. **Open — not decided.**

---

### Q3 — Tag Assignment Process

Tags (`"development,python"`, `"health"`, etc.) need to be stamped on memories for context-matched retrieval to work.

**Agreed direction:** Mimir classifies the session domain from the first few messages of a session. That session-level classification propagates to all memories written within the session — Mnemosyne stamps the tag on each write based on what Mimir has declared. No per-memory LLM classification needed.

**Open questions:**
- When exactly does Mimir emit the session classification? After the first message? After N messages? At a confidence threshold?
- What happens to memories written before Mimir has classified the session (first 1–2 messages)?
- Can a session's tag change mid-session if the topic shifts?

---

### Q4 — Correction Flow

Deferred. Needs more thought before a design is locked. The core tension: a `validated` memory correcting an existing one implies supersession of the old record, but supersession is deferred to V0.1.

---

### Q5 — `compressed_original` Retrieval Path

Compressed originals sit in a separate tier, outside the standard retrieval path. Access is Mimir-driven — Mimir decides when to reach into that tier based on the nature of the current query.

**Agreed direction:** Mimir reaches for `compressed_original` tier when it detects the query warrants full-fidelity detail — explicit session references, high-specificity queries (dates, names, numbers), or low-confidence episodic results where the summary feels insufficient. Mnemosyne executes the retrieval when Mimir requests that tier.

**Open: what does Mimir's detection logic look like? Intent classification inline, or a separate signal?**

---

### Q6 — `is_permanent` + Supersession Conflict

`is_permanent` means a memory can never be archived. Supersession (V0.1) normally archives the old record when a fact is contradicted. Conflict: if a permanent memory gets contradicted, what happens?

Two candidate resolutions:
1. User must explicitly remove permanent status before supersession can proceed.
2. A new permanent memory can supersede an old permanent one — both carry the flag, the old one gets archived despite it.

Option 1 is safer but adds user friction. Option 2 weakens the meaning of `is_permanent`.

**Deferred to V0.1** (supersession is out of scope for V0.0.1). Schema should carry a note that this conflict needs resolution before V0.1 ships.

---

## Open Item: Mimir Note — When Does It Fire?

During the Scope doc edits, the audit trail line referencing mimir_note was rejected. Clarification received: the mimir_note is not for every memory write. It fires specifically when a memory is being pushed for **salient or permanent saving** — not for generic working-tier writes, not for episodic compression.

This changes the mimir_note scope significantly from what was discussed earlier. Previously C assumed a mimir_note per write event. The correct scope appears to be:
- mimir_note fires when Mnemosyne determines a memory is worth permanent/salient storage
- This connects to base memory classification — a base memory write would generate a mimir_note
- Generic working-tier writes do not generate a mimir_note
- Episodic compression does not generate a mimir_note

**Questions that need answering before mimir_note is documented in the Architecture or Scope doc:**
1. What exactly qualifies a save as "salient/permanent" vs. ordinary? Is this the same as the base memory classification decision?
2. Does the mimir_note capture the reasoning for why a memory crossed the salience threshold?
3. Is the mimir_note purely a Mnemosyne judgment, or does Mimir initiate it with a signal?

This item was excluded from the V0.0.1 Scope doc update. It needs its own discussion before it can be placed correctly in either the Scope or Architecture doc.

---

## Session: 2026-05-16 — Memory Model: Three Planes, Decay, and Ownership

### Context

Discussion focused on building a complete conceptual model of memory before touching the schema. Starting point: significance × time as the core axes. The session produced a full conceptual model, confirmed ownership boundaries, and locked several schema additions.

---

### The Three-Plane Memory Model

Memory significance exists across three planes simultaneously. Every memory has a position on each plane. The planes are independent — a memory can score high on one and zero on another.

| Plane | What it measures | Mechanism | Decays? |
|---|---|---|---|
| **Universal** | Relevant regardless of session, topic, or time | Always injected into context (`is_base`) | Near-zero |
| **Contextual** | Relevant when a specific domain is active | Tag activation / deactivation | No — dormant, not dead |
| **Temporal** | Relevance that time passage erodes | Category-driven mathematical decay | Yes |

Examples:
- "My name is Ved" — high universal, always contextual, no temporal decay
- "I'm worried about retrieval speed" — zero universal, high contextual (engineering sessions), moderate temporal decay
- "I have a meeting Friday" — zero universal, low contextual, very fast temporal decay

The current schema handles Universal adequately (`is_base`). Contextual is partially handled (`tags`). Temporal is addressed by the new decay model below.

---

### Memory Categories — The Decay Governors

Decay rate is a property of the **category of fact**, not the individual memory. Mnemosyne assigns `category` at write time using its thin LLM reasoning layer.

Important: the same surface content can belong to different categories based on intent. "I prefer working in the morning" is Preference (slow decay). "I prefer working in the morning this week while under deadline" is Transient (fast decay). Category classification requires reading intent — rule-based classification is insufficient.

Draft taxonomy:

| Category | Examples | Approximate half-life | Base-eligible? |
|---|---|---|---|
| Identity | Name, birthday, education details | Permanent | Yes |
| Preference | Working style, communication preference | Months → years | Rarely |
| Belief | Values, principles, stances | Months → years | Sometimes |
| Decision | Architectural choices, major commitments | Active while decision stands | No |
| Project / Goal | Active work context, current objectives | Duration of the project | No |
| Observation | Detected patterns in behaviour | Days → weeks | No |
| Event / Historical | Past occurrences, milestone references | Stable but low-access | No |
| Transient | Deadlines, reminders, one-time tasks | Hours → days | Never |

This taxonomy is a starting point. Empirical validation required — see R-003.

---

### Retrieval Layers — Mapped to the Three Planes

The three retrieval layers map directly to the three significance planes. Each layer answers a different question in sequence.

| Layer | Plane | Mechanism |
|---|---|---|
| 1 — Always inject | Universal | `is_base = True` → injected at session open, unconditionally, before any retrieval |
| 2 — Context-matched inject | Contextual | Tags match current session domain → injected (future capability — schema supports it now) |
| 3 — Top-k similarity | Temporal | Vector search, final score weighted by decay × semantic similarity |

Layers are sequential and non-competing. Layer 1 memories don't displace Layer 3 candidates. They draw from different pools.

---

### Decay Formula — Mathematical, Not LLM

Decay score is computed at retrieval time from stored fields. No LLM involvement on the retrieval path.

```
decay_score = e^(-λ_category × age_days / (1 + log(1 + access_count)))
```

| Input | Source | What it captures |
|---|---|---|
| `λ_category` | Derived from `category` field at query time | How fast this kind of memory naturally fades |
| `age_days` | Computed from `created_at` at query time (not stored) | How old the memory is |
| `access_count` | Stored field | Rehearsal effect — more accesses, slower decay |

The `log(1 + access_count)` term captures diminishing returns on rehearsal — a memory accessed 100 times does not decay 10× slower than one accessed 10 times.

Draft λ values per category (empirical starting points — all require tuning from real usage data):

| Category | λ | Approximate half-life |
|---|---|---|
| Identity | 0.001 | ~700 days |
| Preference | 0.005 | ~140 days |
| Belief | 0.005 | ~140 days |
| Decision | 0.02 | ~35 days |
| Project / Goal | 0.03 | ~23 days |
| Event / Historical | 0.008 | ~87 days |
| Observation | 0.05 | ~14 days |
| Transient | 0.5 | ~1.4 days |

Final retrieval score (multiplicative):

```
final_score = semantic_similarity × decay_score
```

Multiplicative — neither factor alone determines surfacing. Semantically irrelevant memories do not surface even if brand new. Highly relevant memories do not surface if aged and unaccessed. `confidence` weighting to be added in V0.1 once there is usage data to calibrate it.

The decay score is **never stored**. It is computed fresh at each retrieval from stored inputs.

---

### Retrieval Feedback Loop — New Schema Fields

Access history feeds the rehearsal term in the decay formula. This data cannot be backfilled — it must be collected from V0.0.1 onward.

Two new fields confirmed for V0.0.1:

- **`access_count`** (int, default `0`) — incremented each time this memory is retrieved
- **`last_accessed_at`** (str, nullable, default `null`) — ISO datetime of most recent retrieval

Both fields are updated asynchronously on each retrieval event. The interaction path does not wait on them.

---

### Ownership Boundaries — Confirmed

| Concept | Owner | Notes |
|---|---|---|
| Factual memory — three planes | Mnemosyne | |
| Goals | Mnemosyne | Project/Goal category — participates in all three planes normally |
| Persona (communication style, interaction style, expertise calibration) | Chiron | Both hard rules and soft calibration live in Chiron. V0.0.1 excludes Chiron entirely. |
| Reasoning over retrieved context | Mimir | |
| Active goals as relevance multiplier | Mimir | Mimir weights goal-related memories when a goal memory is present in retrieved context. Not a stored field — reasoning behavior only. |

Mnemosyne observes behavioural patterns (observed-type memories) and feeds those signals to Chiron for persona calibration over time. Mnemosyne does not own the calibration — it feeds the signals.

---

### Schema Additions — Locked for V0.0.1

Fields that cannot be backfilled — must be in from the start:

| Field | Type | Default | Reason |
|---|---|---|---|
| `category` | `str` | — | Governs decay — Mnemosyne classifies at write time; backfilling later requires LLM re-run over all stored memories |
| `access_count` | `int` | `0` | Retrieval feedback — V0.0.1 access history is permanently lost if not collected from day one |
| `last_accessed_at` | `str` (nullable) | `null` | Same reason |

Fields that can be added later via ChromaDB `update()`:

| Field | Type | Default | Deferred to |
|---|---|---|---|
| `user_id` | `str` | `"primary"` | Multi-user scope |
| `access_tag` | `str` | `"private"` | Chiron + multi-user scope |

---

### Open Items From This Session

1. **`event_date`** — bi-temporal timestamps not yet resolved. When the described event occurred vs. when the record was written (`created_at`). Same backfill problem as `category`. Needs a decision before the schema is finalised.

2. **Category taxonomy validation** — the draft taxonomy is a starting point. Correct granularity to be validated through V0.0.1 usage. See R-003.

3. **λ values per category** — all draft values are empirical starting points. Tuning requires real usage data. See R-003.

4. **Decay curve shape** — exponential is the starting assumption. Transient memories may better fit a step-function; Event/Historical memories may not decay at all but carry a low base relevance. Open research question — see R-003.

---

### Bi-Temporal Model — Decisions Locked

#### Two Mechanisms for a Memory Becoming Historical

Two distinct ways a memory becomes historical — governed by completely different mechanisms:

| Mechanism | Example | How handled |
|---|---|---|
| **Natural aging** | "I'm worried about retrieval speed" — relevance fades gradually | Decay formula — temporal plane |
| **Explicit supersession** | "My name is [maiden name]" — true until a known date, then not | `valid_until` set + tier → `archived` |

The decay formula handles gradual fading. `valid_until` handles sharp boundaries. A superseded memory doesn't decay — it was fully valid until a known date, then became historical. These must not be conflated.

---

#### `event_date` — Locked for V0.0.1

**Field:** `event_date` (str, nullable, default null)

**Decision:** Include from V0.0.1. Mnemosyne populates it only when a date or year is explicitly present in the memory content, as part of its write-time classification prompt — same LLM call, one additional extraction task. Ambiguous or current-state memories get null. Cannot be backfilled after memories are written without re-running LLM inference over every stored record.

**Impact on decay formula:** `age_days` uses `event_date` as the time base when present, falls back to `created_at` when null:

```
age_days = (now - event_date) if event_date is not null else (now - created_at)
```

A memory written today about a 2020 graduation carries a 2020-based age in the decay formula — not a today-based age. The formula reflects when the fact was true, not when it was recorded.

---

#### `valid_until` — Locked for V0.0.1

**Field:** `valid_until` (str, nullable, default null)

**Decision:** Include from V0.0.1, always null. Supersession is deferred to V0.1. The field is in the schema so that when supersession arrives, no migration is needed and the intent of every record is explicit: null `valid_until` means currently valid; populated `valid_until` means this fact has been superseded.

**Why it is the complement to `event_date`:** `event_date` records when a fact became true. `valid_until` records when it stopped being the current truth. Together they enable full bi-temporal querying:

- "What is currently true?" → `valid_until` is null
- "What was true at time T?" → `event_date ≤ T` AND (`valid_until > T` OR `valid_until` is null at time T)
- "When did this fact change?" → the `valid_until` date on the old record

---

#### Supersession Process — Design for V0.1

When a fact is superseded (V0.1 implementation — schema ready in V0.0.1):

1. **Old memory:** `valid_until` set to the date of the change. This is the only field modified. Content, `event_date`, `is_base`, `confidence` — all remain untouched. The record is a historical fact; the immutability principle holds.
2. **Old memory tier:** moves to `archived`. The tier gates retrieval. `valid_until` enables temporal queries. Both serve distinct purposes.
3. **New memory:** written fresh. `event_date` = date of the change. `valid_until` = null (currently valid).
4. **`is_base` inheritance:** if the old memory was `is_base = True`, the new memory is also `is_base = True`. The standing context slot passes to the successor automatically. The archived record's `is_base` flag becomes irrelevant once tier = `archived`.
5. **Audit trail:** logs the supersession — old memory_id, new memory_id, `valid_until` date set, tier change.

---

#### `is_permanent` Behaviour Under Supersession

For identity-class facts (e.g. name change after marriage): both old and new records carry `is_permanent = True` — neither should ever be lost. But only the new record carries `is_base = True`. The old record is permanently preserved for historical accuracy; it is not injected into standing context.

This confirms the `is_permanent` / `is_base` distinction holds cleanly under real-world identity change scenarios. A memory can be permanent without being always-surfaced.

---

## Session: 2026-05-20 — Storage Decision and Schema Tension Resolution

### Storage Decision — Locked

**Decision:** Qdrant embedded replaces ChromaDB everywhere. SQLite stays for the audit trail.

**Evaluation summary:**

Full market evaluation against verified current documentation. Seven storage options assessed: ChromaDB, LanceDB, DuckDB+VSS, Qdrant embedded, Milvus Lite, sqlite-vec, Weaviate embedded. Memory frameworks (Zep/Graphiti, Mem0, Supermemory, Letta, Cognee) evaluated separately — all operate at the memory management layer, not the storage layer. None implement the designed schema. No framework adopted.

**Eliminated:**
- **ChromaDB** — no native null handling, no date range queries, no atomic multi-field updates. Directly incompatible with the bi-temporal schema.
- **LanceDB** — two open bugs directly affecting the designed schema: Issue #3105 (nullable fields stored/retrieved as non-null with default values — PR #3118 unmerged at decision time); Issue #1636 (date filtering fails with FTS/hybrid search). `valid_until IS NULL` is a core retrieval query — a broken null check breaks the active/superseded distinction entirely.
- **DuckDB+VSS** — HNSW persistence requires `hnsw_enable_experimental_persistence` flag; official docs explicitly warn of data loss/corruption on crash. Unacceptable for a personal AI accumulating months of irreplaceable memories.
- **Milvus Lite** — maintainers explicitly state "not for production"; no roadmap item to change this.
- **sqlite-vec** — pre-v1 (v0.1.9, March 2026), explicit "expect breaking changes" warning.
- **Weaviate embedded** — spawns a binary subprocess (not in-process); marked experimental.

**Selected: Qdrant embedded**
- Truly in-process: `QdrantClient(path="~/.rostrom/memory/")` — no server process
- `is_null` condition confirmed in current filter docs
- Dedicated `datetime range` condition: RFC 3339 native, `gt/gte/lt/lte` — covers `event_date` and `valid_until` queries with no workarounds
- v1.16.2 released February 2026 — actively maintained
- Same API when scaling to server mode — no code changes needed if Rostrom scales

**Graph DB deferred to V0.1:** `superseded_from` is a UUID lookup field in V0.0.1, not a graph traversal. Causal relationship traversal (supersession chains, fact derivation networks) enters scope at V0.1 when Chiron comes online. Evaluate Kuzu or FalkorDB at that point.

**Storage architecture (locked):**

```
Qdrant embedded  (~/.rostrom/memory/)
  rostrom_memory   — all memory records across all tiers
  rostrom_audit    — semantic search index over audit event descriptions

SQLite  (~/.rostrom/audit.db)
  audit_events     — append-only source of truth — unchanged
```

---

### `compressed_original` vs `archived` Tier — Resolved

Session 2026-05-14 introduced `compressed_original` as a fourth tier for working-tier originals after session compression. This is resolved and eliminated.

**Resolution:** `archived` covers both use cases. The distinction is encoded in `valid_until`:
- `tier = archived`, `valid_until IS NULL` — compressed original (working memory superseded by episodic summary)
- `tier = archived`, `valid_until` set — superseded memory (fact overwritten by a newer version, V0.1+)

No fourth tier needed. The `compressed_original` designation is dropped. All references in earlier sessions and in R-002 are superseded by this entry.

---

### Five Schema Tensions — Resolved

Identified during the consolidated schema review. Held pending the storage decision. All resolved here.

**T1 — Linkage field (superseded → successor)**
Add `superseded_from` (str, nullable, default null) to the schema. Set on the *new* memory during supersession — holds the `memory_id` of the record it replaces. The old record gets `valid_until` set. Together these create a bidirectional link: `valid_until` on the old record, `superseded_from` on the new one. Always null in V0.0.1 (supersession deferred to V0.1), but present in the schema from the start — cannot be backfilled.

**T2 — `category` null fallback**
If Mnemosyne's thin LLM cannot classify, default to `observation` — do not reject the write. Rejection on classification failure silently loses memories and makes the system brittle. `observation` is the generic catch-all category. Log the fallback in the `memory.write.success` audit event payload so it is visible.

**T3 — `is_base` on archived records**
Set `is_base = False` when a memory is archived. An archived record is never injected into standing context regardless of its flag value — the flag is meaningless once tier = `archived`. Clearing it avoids false reads. The audit trail preserves what was once base via the tier change event, which references the memory_id.

**T4 — `access_count` increment scope**
Increment only on temporal plane retrieval (ANN vector search). Not incremented for: universal plane injection (`is_base` fetch at session open), contextual plane tag-match injection, explicit archived-tier queries, or audit collection searches. `access_count` feeds the decay formula's rehearsal term — it should reflect active retrieval signalling the memory was found relevant, not passive background injection.

**T5 — `event_date` on episodic compressed records**
Always null. A compressed episodic summary spans multiple working-tier memories, potentially covering multiple event dates. No single `event_date` is meaningful for the summary. The decay formula falls back to `created_at` — the summary's age is calculated from when it was written.

---

### Q1 Context A — Mnemosyne Retrieval Pre-Screening — Resolved

**Decision — 2026-05-20**

Mnemosyne applies a 4-filter mechanical pre-screen before results reach Mimir. The purpose is context window protection, not relevance judgment — semantic relevance judgment remains Mimir's responsibility with full conversation context. Mnemosyne never judges intent.

**Filter stack (ordered by application):**

1. **Tier filter** — gates the candidate pool structurally before any scoring. Only memories in the requested `memory_tiers` are included in the Qdrant query. Most impactful single filter; zero compute overhead.

2. **Domain tag filter** — excludes memories with confirmed non-matching domain tags using the session's active domain classification. Untagged memories (no tags set yet) pass through unconditionally to avoid dropping early-session content. This is the primary mechanism for surfacing the most contextually relevant memories — it ensures the right domain context reaches Mimir rather than cross-domain noise. Requires Mimir to have emitted a session domain classification (Q3 dependency) — before that point, this filter is bypassed and only filters 1, 3, and 4 are active.

3. **Score floor** — drops results with cosine similarity below ~0.35. Catches gross noise where vector proximity has broken down entirely. Not a relevance threshold — the 0.35–0.75 band still requires Mimir's judgment. Cosine is a vector proximity signal, not a contextual relevance signal; it misses false positives (bank problem) and associative connections that don't share vocabulary.

4. **Decay pre-filter** — computes `final_score = cosine × decay_score` in Python for each candidate. Drops results below a minimum final score threshold. Category governs decay rate implicitly — stale Transient memories won't survive this filter even if their cosine similarity is moderate.

**Scope note — valid through V0.0.5:** This filter stack applies through V0.0.5. The domain tag filter (filter 2) in particular is expected to evolve as the contextual plane (Layer 2 retrieval) matures beyond the schema-only support it has in V0.0.1. Filter thresholds, ordering, and domain tag handling are likely to be revised based on empirical evaluation of retrieval quality before V0.1.

---

### Q1 Context B and Q2 — `is_base` / `is_permanent` Write Gate and Trigger Ownership — Resolved

**Decision — 2026-05-20**

Q1 Context B (gate logic) and Q2 (trigger ownership) are resolved together — the gate questions are the same across all paths; what differs is the signal available to Mnemosyne when making the call.

**Ownership:** Mnemosyne owns both `is_base` and `is_permanent` decisions across all paths. Mimir's role is providing conversation context via mimir_note (Path 1 below) — not making the call.

---

#### Three paths to setting `is_base` and `is_permanent`

**Path 1 — Mimir-initiated (user-driven)**

Trigger: the user explicitly requests a memory write, or Mimir during reasoning identifies something worth flagging as permanent or salient.

Mimir creates a mimir_note capturing its reasoning and passes it to Mnemosyne alongside the write request. Mnemosyne evaluates both flags with the conversation context the note provides and makes the final call. Audit trail: `mimir_note.created` + `salience.flagged.mimir` (if confirmed) or `salience.mnemosyne.decision` with `outcome: rejected`.

**Path 2 — Mnemosyne-initiated (summarisation-driven)**

Trigger: session close, Mnemosyne processes working-tier memories in bulk to produce the episodic summary.

Viewing the full session picture together, something may stand out as permanently significant that would not have been obvious from the individual sentence at write time — a pattern, a commitment, a significant fact emerging from context. Mnemosyne sets the flag autonomously and logs its reasoning. Audit trail: `salience.flagged.mnemosyne`.

**Path 3 — Write-time obvious case**

Trigger: any routine write where the content alone unambiguously signals `is_base` or `is_permanent` — a name stated once, a stated allergy, a core identity fact.

Mnemosyne evaluates at write time as part of its standard classification call (same call that determines type, category, event_date). If the content clearly qualifies, the flag is set immediately. If ambiguous, defaults to False — the flag may be set later via Path 1 or Path 2 when more signal is available.

Path 3 fires on every write as a first-pass check. Paths 1 and 2 handle everything that requires broader context.

---

#### Gate questions (same across all paths)

For `is_base`:
- Is this fact universally relevant across every session type — coding, health, travel, anything?
- Would absent-mindedness about this fact in any session be a meaningful gap?
- Threshold is very high — almost nothing qualifies. Name, core identity facts only.

For `is_permanent`:
- Is this fact stable by its nature — will it remain true or relevant indefinitely, not just for this context?
- Would losing it be a meaningful loss to the user's experience months or years from now?
- Is the content well-formed enough to warrant permanent storage (not a fragment, not noise)?
- Category is the primary signal: Identity → almost always permanent. Safety-critical content (allergies, hard constraints) → permanent regardless of category. Major decisions → sometimes. Transient → never.

Conflict with an existing permanent memory: in V0.0.1, log the conflict in the audit trail and proceed with the write. Both records coexist. Resolution via supersession is V0.1.

---

#### `is_permanent` and tags are set together

When `is_permanent = True` is set by any path, the domain tags must also be correctly classified in the same operation. A permanent development decision gets `tags = ["development"]`; a permanent health fact gets `tags = ["health"]`. The domain confinement that prevents cross-domain pollution is entirely through tags — `is_permanent` is a storage guarantee only, not a surfacing guarantee. Surfacing remains governed by the three planes.

---

## Session: 2026-05-21 — Retrieval Architecture, Tag Assignment, and Version Boundaries

### Architectural Principle — Why Depth of Design Matters Now

V0.0.1 must be architecturally correct from the start, not just functionally demonstrable. The cost of getting foundational retrieval and storage design wrong is not technical debt that can be paid later — it is a rewrite of a system that has accumulated real, irreplaceable memories. Interfaces, schemas, and signal paths must be right from V0.0.1. Deferring optimisations is acceptable. Deferring correctness is not.

---

### Q1 Context A — Revised: Two-Pool Retrieval Model

*This entry supersedes the Q1 Context A section from Session 2026-05-20. The hard tag exclusion approach documented there was incorrect.*

**What was wrong**

The domain tag filter as originally documented applied tag exclusion at the Qdrant query level — memories with non-matching domain tags were blocked from retrieval entirely. This is too aggressive. A health memory can be legitimately relevant in a development session ("what was I stressed about last month?"). Hard exclusion at the query level would permanently block it.

**Corrected approach: two-query, two-pool retrieval**

Mnemosyne runs two Qdrant queries per retrieval call:

- **Query 1 (domain pool):** memories WITH the session domain tag — memories explicitly relevant to the current session domain
- **Query 2 (non-domain pool):** memories WITHOUT the session domain tag — other-domain tagged memories and untagged memories

The two pools are mutually exclusive by definition. Each is cosine-filtered independently in Python. Results are combined and ranked before passing to Mimir. The slot allocation between pools (e.g., 3 from domain pool, 2 from non-domain pool) is a configurable parameter — domain-relevant memories get more representation without monopolising the full candidate set.

This ensures domain-relevant memories compete fairly within their pool, and cross-domain memories have their own representation budget. Neither pool is crowded out by the other's volume.

**Decay as ranking signal, not gate**

Decay must never be a hard retrieval gate. The assumption "old = irrelevant" holds for contextual queries ("what am I working on?") but breaks entirely for historical queries ("what did I decide about X last month?"). Hard-gating on decay would block exactly what historical queries need.

Decay is applied in Python post-processing as a ranking multiplier:

```
final_score = cosine × decay_score
```

Memories with low decay rank lower but are not excluded. If a decayed memory is the most semantically relevant result available, it still surfaces — ranked lower than a fresher equivalent, but present. The only hard floor is gross cosine noise (below ~0.35).

**Revised filter stack:**

*Qdrant level (server-side, hard filters only):*
1. Tier filter — correct storage layer
2. Active filter — `valid_until IS NULL` on standard path

*Python post-processing (applied to combined two-pool results):*
3. Score floor — drop cosine < ~0.35
4. Decay ranking — compute `final_score = cosine × decay_score`; domain-pool memories receive a small final_score boost; results sorted by final_score; no hard cutoff on decay value
5. Return top_k to Mimir

**Top-k oversampling**

With decay and domain boost as ranking signals rather than hard filters, each pool must return more candidates than the final top_k to ensure enough survive post-processing. Each query fetches top_k × 2–3 candidates; Python ranking narrows to final top_k. Oversampling factor is configurable.

---

### Two-Pass Retrieval: Mimir Signal and Archived Tier Access

**Mimir → Mnemosyne signal for archived retrieval**

Standard retrieval excludes archived-tier memories. Some queries need them — historical queries, recall queries, pattern recognition across past sessions. The mechanism is a single field on the Mimir → Mnemosyne retrieval request:

```
include_archived: bool  (default: False)
```

Mimir sets this based on its inline judgment. Mnemosyne adjusts the Qdrant filter accordingly. No separate code path — just a filter change.

**Two-pass validation model**

Mimir cannot know whether standard results are sufficient before seeing them. Pre-classifying query type upfront is a guess. The correct model is post-validation:

1. Mnemosyne runs standard retrieval → passes full records to Mimir
2. Mimir evaluates inline — are these results sufficient for the query?
3. If sufficient: proceed to generation
4. If insufficient (low confidence, query explicitly historical, episodic results feel thin): Mimir sends a second retrieval request with `include_archived = True`
5. Mnemosyne runs archived retrieval → passes additional results to Mimir
6. Mimir incorporates and generates response

Judgment is based on actual evidence, not upfront assumptions. The cost is a second local function call — negligible since everything is in-process.

**Mnemosyne compaction — placement matters**

Compacting retrieved memories before Mimir's sufficiency evaluation degrades judgment quality. A compact version can hide exactly the detail Mimir needs to assess adequacy — risking false sufficiency, where Mimir decides standard results are enough when the full picture would have revealed gaps.

Correct placement: compaction happens after evaluation, before generation.

1. Mnemosyne retrieves → full records to Mimir for evaluation
2. Mimir evaluates sufficiency with full fidelity
3. Once Mimir is satisfied: Mnemosyne compacts records
4. Compacted version goes into Mimir's generation context
5. Mimir generates response

Evaluation uses full records. Generation uses compacted ones. The context window cost of the expensive step (generation) is reduced without compromising evaluation quality.

---

### Q3 — Tag Assignment Process — Resolved

**When Mimir emits session classification**

At a confidence threshold, not after a fixed number of turns. Mimir evaluates domain confidence inline after each exchange. If content is specific enough to classify confidently, it emits. If general or ambiguous, it waits. LLM interprets confidence naturally — same mechanism as Mimir's existing response confidence rating. No numeric scoring needed. Prevents premature classification when a user opens with a domain-specific question but the session is actually general.

**Early memories (before classification)**

Memories written before classification land with `tags = []`. When classification arrives, Mnemosyne queries Qdrant for `session_id = current AND tags = []` and back-fills those memories with the domain tag. No separate pending ID list needed — the query handles it directly.

If Mimir never reaches a confident domain classification across the full session, `tags = []` stays permanently. This is the classification — general conversation is encoded as absence of a domain tag, not as an explicit tag. The domain filter already treats `tags = []` as pass-through; no behaviour change needed.

**Mid-session topic shift: additive, not replacing**

`tags` is `list[str]` and is ordered: first tag = primary domain, subsequent tags = secondary. When Mimir detects a confident topic shift mid-session, it emits a secondary classification. Mnemosyne appends the new tag; memories written from that point carry the updated tag set. Memories already written under the primary classification keep their original tags — that classification was accurate for what was written at that point.

Back-fill of earlier memories when secondary tag is added: never automatic. Semantic similarity handles cross-domain surface naturally — if an earlier memory is genuinely relevant to the new domain, cosine proximity will find it. If the user explicitly wants earlier memories re-tagged, that is a user correction flow. Deferred to V0.1.

---

### V0.0.1 vs V0.1+ — Version Boundaries and Reasoning

The split below is not about what is easy vs. hard. It is about what must be correct from the first session to avoid corrupting accumulated data, vs. what can safely be added or tuned later without rework.

**Implemented correctly in V0.0.1 (foundational — cannot be deferred):**

| Decision | Why it cannot be deferred |
|---|---|
| Two-pool retrieval (domain + non-domain queries) | Retrieval quality is set from the first session. A wrong retrieval design means wrong memories surfacing from day one — and there is no retroactive fix to how past queries were handled. |
| Decay as ranking signal, not hard gate | Every retrieval call is affected. Hard-gating on decay permanently corrupts historical query results; accumulated memories cannot be re-ranked retroactively against past queries. |
| Mimir → Mnemosyne `include_archived` signal | The interface must exist from V0.0.1. Adding it later requires changing the retrieval interface across both components simultaneously, with existing session data in the store. |
| Two-pass validation model | The signal path must be wired from the start. Building a single-pass model first and replacing it in V0.1 is unnecessary rework of the core retrieval flow. |
| Compaction interface design | The Mnemosyne → Mimir interface must be designed so compaction can be inserted at the generation step later without restructuring the data flow. Getting the interface wrong now means refactoring under live data. |

**Schema and interface support only — not active in V0.0.1:**

| Decision | Why deferred |
|---|---|
| Contextual plane tag injection (Layer 2) | Schema has `tags`; the injection mechanism is V0.1. The schema is already correct; only the retrieval wiring is deferred. |
| Mnemosyne compaction for generation context | Interface accommodates it; optimisation is not needed until context window pressure is observed empirically. Premature optimisation here adds complexity without a known problem to solve. |
| Configurable pool split ratio (Query 1 / Query 2 slot allocation) | Starting ratio set for V0.0.1; tuning deferred until retrieval quality data from real sessions exists. |

**Genuinely deferred (requires empirical data before implementation):**

| Decision | Why it requires data first |
|---|---|
| Background archival routine (decay threshold) | Archival threshold cannot be meaningfully calibrated without real access patterns. Running it prematurely would archive memories that should remain active — and the damage is hard to reverse once memories are archived. |
| λ value tuning per category | Draft values are starting points for data collection. Correct values require observing surfacing behaviour and user feedback across real sessions. V0.0.1 is the instrument; V0.1 uses its readings. |

---

## Session: 2026-05-22 — Mimir Reasoning Loop, SSE Working Events, and Mnemosyne Write Sequence

### Retrieval Gating — Resolved

Mimir decides inline whether a given turn requires a memory retrieval call at all. Not every user message needs Mnemosyne. Conversational turns ("ok", "thanks", "tell me more") carry no meaningful query signal and would return irrelevant memories. The decision is inline in Mimir's reasoning — the same judgment step that rates confidence and decides proactive surface. When retrieval is skipped, `is_base` memories remain in standing context (injected at session open); they are not affected by retrieval gating.

No separate gate component. No async pre-check. Mimir holds the decision, and no Qdrant call is made when it decides retrieval is unnecessary.

---

### SSE Working Event Pattern — Resolved

The SSE stream is the channel for Mimir's complete response — including its working steps. A response is not: [retrieval completes] → [response starts]. It is a single continuous stream that may contain working events before response tokens.

When Mimir decides retrieval is needed, it emits a `working` event into the SSE stream before calling Mnemosyne. The user sees Mimir declaring what it is doing — "Checking memory..." — followed by the response that incorporates what was found. The `working` event and the response tokens are one response turn. No separate message; no competing first answer.

The pattern: (1) user query, (2) visible working step, (3) informed response — where 2 and 3 together constitute the response. The user never sees a blank gap; they see Mimir working.

**Multiple working events per response:**
A single response may contain multiple `working` events if Mimir determines at different points in its reasoning that additional context is needed. Each retrieval call is declared individually via its own `working` event. The user always has context for what Mimir is doing between response segments. Multiple retrievals per response are a V0.1+ capability; V0.0.1 emits at most one `working` event per turn.

**SSE event taxonomy:**

| Event type | V0.0.1 status | Description |
|---|---|---|
| `working` | Active | Mimir declaring a working step — currently: memory check only |
| `token` | Active | Response content chunks |
| `web_fetch` | Schema-only | External data retrieval — V0.1+ |
| `re_evaluate` | Schema-only | Mimir re-checking prior retrieval or reasoning — V0.1+ |
| `tool_use` | Schema-only | General future tool call — V0.1+ |

The taxonomy is defined in V0.0.1 even though only `working` and `token` are active. Same principle as data model fields: design the full shape now, implement what is needed now.

---

### Mimir Reasoning Loop — V0.0.1 Structure — Resolved

The complete sequence for one user turn. V0.0.1 implements single retrieval per turn. V0.1+ extends this to multi-retrieval. See R-004 in `research_findings.md` for the empirical question governing that transition.

```
1. Receive: user input + is_base memories (injected at session open)

2. Gate: does this turn need retrieval?
     No  → skip to step 5
     Yes → step 3

3. Emit working event: "Checking memory..."

4. Mnemosyne retrieval:
     - Two-pool query (with domain tag / without domain tag)
     - Decay scoring: final_score = cosine × decay_score
     - Python post-processing: score floor, ranking, top_k
     - Sufficiency check: if insufficient → second pass (include_archived: True)
     - Mnemosyne compacts result before handing to Mimir for generation

5. Generate response → stream tokens via SSE
     - Check proactive surface on each retrieved memory
       (relevance > 0.75 AND session_id ≠ current → surface distinctly via Janus)

6. Strip confidence tag → pass clean response + confidence + proactive_surface to Janus

7. Async post-response — Mnemosyne write sequence:
     a. Receive write request from Mimir (content, type, source, confidence, session_id)
     b. Quality gate: is this content worth storing?
          Trivial inputs → rejected → log memory.write.rejected → stop
     c. If passes quality gate:
          - Category classification → assigns λ decay rate
          - event_date extraction → explicit date present in content?
          - is_base check (Path 3 only: write-time obvious cases in V0.0.1)
          - is_permanent check (Path 3 only: write-time obvious cases in V0.0.1)
          - Tag assignment: confidence threshold met → assign domain tags; else tags = []
     d. Write to Qdrant via write_memory()
          Success → log memory.write.success
          Failure → emergency write to ~/.rostrom/emergency/ → log memory.write.failed
     e. If domain tags assigned and earlier session memories are untagged:
          Back-fill tags on prior memories (session_id = current AND tags = [])
```

**What V0.0.1 does not activate in this loop:**
- Multiple retrieval calls per turn — single retrieval only. The loop structure supports multiple iterations; the wiring does not activate them.
- Mnemosyne compaction at step 4 — interface accommodates it; not active until context window pressure is observed empirically.
- Web fetch or other non-memory tool use — `working` event taxonomy reserves these; no implementation in V0.0.1.

---

## Session: 2026-05-31 — Proactive Surface Threshold Calibration

### First Calibration: 0.75 → 0.6 (Step 7 observation)

**Observation:** The Build Plan specified a proactive surface threshold of `relevance_score > 0.75`. In Step 7 integration testing, using `nomic-embed-text-v1.5`, the memory "I am worried about memory retrieval speed" was correctly retrieved for both "What should I focus on today?" and "What concerns or worries should I be addressing?" — but neither query produced a `relevance_score` above 0.75. The memory passed the retrieval score floor (> 0.35) and appeared in `retrieved_memories`, but was blocked from `proactive_surface` by the threshold.

**Root cause:** `nomic-embed-text-v1.5` cosine scores for semantically related but non-identical sentences consistently land in the 0.5–0.7 range. The 0.75 threshold assumes a tighter vector space than this model produces for real conversational content.

**Decision:** Threshold lowered to 0.6 as first empirical calibration. This remains a starting point — 0.6 is not validated as correct, only as functional. The threshold is a configurable constant in `_proactive_surface_check()` in `src/mimir/reasoning.py`.

**What to observe when running the system:**
- Does the proactive surface fire for memories the user considers genuinely relevant? (threshold may still be too high)
- Does it surface memories the user considers noise? (threshold may be too low)
- Log every proactive surface event and whether the user engaged with it — this is the signal needed to tune further.

**To-do before V0.1:** Run the full Build Plan Step 7 scenario ("What should I focus on today?") with accumulated real session data and check whether 0.6 still holds, or whether the correct threshold differs by query type (general questions may need a lower threshold than specific queries).

---

## Session: 2026-05-31 — V0.0.1 Retrieval Quality Observations

### Observation 1 — Short session: memories promoted to episodic verbatim

Write-time compaction (session close compression) is implemented. It did not fire in the V0.0.1 demo session because the session was below the 1,000-token threshold — memories were promoted to episodic as-is.

These are two distinct things:
- **Session close compression** — implemented; fires when working memory token count ≥ 1,000; Mimir compresses the session into a single episodic summary, stripping conversational noise in the process
- **Per-memory content transformation at write time** — not implemented; each memory is written as the raw user input verbatim, regardless of session length or token count

Because the session was short, no compression fired, and raw inputs like `"Hi Rostrom, do you recall my name?"` were stored verbatim in the episodic tier. The embedding for that record carries the `"Hi Rostrom"` opener as a dominant signal.

For a longer session that crosses the threshold, the raw working memories would have been compressed into a distilled episodic summary — and the greeting noise would have been stripped naturally as part of that compression. The problem observed is specific to short sessions where compression never fires.

**Implication:** Retrieval quality for short-session memories is bounded by how clean the raw user inputs were. Conversational inputs are rarely clean — they contain greetings, names, and filler that inflate cosine similarity against future queries sharing the same surface text.

---

### Observation 2 — Mimir does not filter surfaced memories before generation

Mnemosyne surfaces candidates based on cosine + decay. All of them go directly into Mimir's prompt context — Mimir does not filter for relevance before generating. The proactive surface decision is a score threshold (`> 0.6`), not reasoning.

The result: a memory can land in the proactive surface and in Mimir's context purely because its vector was close to the query vector, not because it was actually useful for the current question.

**Correct flow (design intent, not yet implemented):**

1. Mnemosyne surfaces candidates
2. Mimir reasons inline: given what the user is asking, which of these are actually relevant?
3. Mimir generates from that filtered context
4. Mimir decides what to surface proactively — as a reasoning output, not a threshold gate

---

### Decision — Mimir-generated search query (next version)

**Problem:** Cosine similarity between raw user input and stored raw user input is a poor retrieval signal. Both sides carry conversational noise, causing vocabulary overlap to dominate over semantic relevance.

**Agreed direction for next version:** Before issuing a Qdrant query, Mimir generates a distilled search query — a clean semantic statement of what it is looking for — and that query is what gets embedded and sent to Qdrant.

Example:
- User input: `"Hi Rostrom, can you suggest a place to visit over the weekend?"`
- Mimir-generated search query: `"user location and weekend activity preferences"`
- Qdrant is queried with the distilled query embedding, not the raw input embedding

This separates the conversational surface from the retrieval signal. The memory `"Hi Rostrom, do you recall my name?"` would not match `"user location and weekend activity preferences"` — the bank problem is significantly reduced.

This maps to the "enriched path" described in Section E of this discussion:
> "Enriched path — LLM-assisted query expansion before retrieval. Used when query is ambiguous or context is sparse."

V0.0.1 uses fast path only (raw user input → embed → Qdrant). The enriched path (Mimir generates search query → embed → Qdrant) is the V0.1 target for the retrieval path.

**Scope:** Mimir generates the search query as a non-streamed LLM call before retrieval. One additional Ollama call per turn that requires retrieval. Latency cost is a known tradeoff — acceptable given the retrieval quality improvement.

---

## Session: 2026-05-31 — Post-Demo Fix List and V0.1 Design Decisions

### V0.0.1 Fixes

**Fix 1 — Retrieval gate: word count is not a proxy for intent**

Word count >= 4 was always a blunt heuristic. Two confirmed failure modes from the demo:
- `"Check my projects"` — 3 words, meaningful query intent, gate blocks retrieval incorrectly
- `"Hi Rostrom, how're you doing today?"` — 7 words, pure social filler, gate allows retrieval incorrectly

The real signal is query intent, not length. For V0.0.1: lower threshold to 3 words, expand the trivial phrases list to cover common social/greeting patterns, and strip greeting+name prefixes before checking (e.g. strip "Hi Rostrom," before evaluating what remains). Perfect intent detection is a V0.1 design problem — LLM-based intent classification inline before the retrieval decision.

**Fix 2 — System prompt: hallucination guardrail**

Observed in the first session: Mimir responded "In our previous conversation, you referred to me as Rostrom" when no previous conversation existed. The model filled a sparse-context gap with fabricated plausible detail.

Fix: add explicit instruction to `MIMIR_SYSTEM` in `src/mimir/prompts.py`:
- You have no knowledge of past interactions beyond what appears in the provided memories.
- If no memories are provided, you have not spoken with this user before.
- Never invent or assume prior conversations or facts not present in the provided context.

This is both a reactive fix for observed behaviour and a pre-emptive guardrail.

**Fix 3 — Race condition on session close + silent close audit event**

Two distinct problems:

*Race condition:* `mnemosyne_write_sequence` fires as a background task (`asyncio.create_task`) after the response is streamed. If the user closes the session before the task completes, the memory is written to `working` tier AFTER `close_session()` has already run — leaving it stranded in `working` permanently. Fix: `close_session()` runs a second scroll at the end to catch any `working` memories written concurrently during the close operation and promotes them.

*Silent close:* `close_session()` only logs `session.compress` when the 1,000-token threshold is exceeded. Below threshold, session close is completely silent in the audit trail — no record that a session ended. Fix: log `session.close` at the start of `close_session()` regardless of the compression path taken.

---

### V0.1 Design Decisions

**Item 4 — Episodic write compaction (per-memory)**

Session close compression operates on the full collection of working memories as a unit. When below the 1,000-token threshold, all memories are promoted verbatim — conversational noise included. A separate layer is needed: Mnemosyne applies a lightweight per-memory transformation before promoting to episodic, extracting semantic essence and stripping filler. This is not session compression — it is per-memory content cleaning, running on each record individually at promote time regardless of session length.

**Item 5 — Mimir inline filtering of surfaced memories**

Mnemosyne surfaces candidates (cosine + decay, mechanical). Currently all candidates go directly into Mimir's prompt context — Mimir does no filtering. The prompt should instruct Mimir explicitly: from the retrieved memories, assess which are relevant to the current question; use only relevant ones in the response; surface relevant cross-session memories proactively. No second LLM call — this is a prompt design change that gives Mimir the filtering responsibility it was designed to have. The proactive surface decision becomes a reasoning output, not a threshold gate.

**Item 6 — GraphDB for memory relationship traversal**

Cosine similarity finds vectors that are close in embedding space — it cannot follow typed relationships between memories. GraphDB enables traversal along typed edges (identity → location → travel preference) rather than relying on proximity alone. For the proactive surface problem, graph traversal would surface memories connected by relationship to the current query context, not just memories whose embeddings happen to be close. The discussion already flags GraphDB (Kuzu or FalkorDB) for V0.1 when supersession chains and fact derivation networks enter scope — proactive surface quality is an additional motivator. GraphDB complements item 7 (Mimir search query): item 7 improves the query going in; GraphDB improves the traversal path through the memory graph.

**Item 7 — Mimir-generated search query (enriched retrieval path)**
Already logged above in this session. V0.1 target. The enriched path replaces raw user input embedding with a Mimir-generated distilled search query before the Qdrant call.
