# Team Chat Understanding: Finalized Methodology (Revision 2)

Take-home task: read a WhatsApp export (English + Hinglish), answer questions with evidence, abstain when the chat doesn't say, and produce a "state of the project" view. It must run on any chat in this format with one command.

Revision 2 applies the six review points (see section 12) and corrects two errors in Revision 1.

---

## 1. Goals and constraints

| Requirement from the task | How this design meets it |
|---|---|
| Runs on any chat in this format | Deterministic, format-detecting parser. No project-specific facts anywhere in code or prompts. |
| English + Hinglish questions, with evidence | Answers are written in the question's language and cite `[L<line> · <date> · <sender>]`. |
| Says "the chat doesn't say" | A two-layer verifier and abstention gate sit after answer generation. |
| State-of-project view | A deterministic reducer builds decisions, owners, deadlines and open items from the event history. |
| One command | `python run.py --chat path/to/chat.txt` |

**Scale assumption:** the chat is small (~120 messages, ~5 weeks). The design favors **accuracy and auditability over infrastructure**. The whole numbered transcript fits in one LLM context.

---

## 2. Design principles

1. **Original messages are immutable evidence.** Summaries, normalizations and events never overwrite them.
2. **History and current state are separate.** Superseded decisions are marked, never deleted.
3. **The LLM interprets. Code decides state.** Extraction is LLM-based. State transitions, citation checks and abstention are deterministic or constrained.
4. **Preserve certainty levels.** A proposal, tentative remark, promise, confirmation and completion are different things. They are never silently converted into each other.
5. **Everything is "as of the last message".** The system never uses the current system date as if it were chat time.
6. **No hardcoding.** No fixed topics, names, task lists or number of groups.
7. **Never silently guess** formats, dates or meanings. Mark them unresolved.
8. **A confident wrong answer is worse than no answer.**

---

## 3. What this chat tests (ground truth for evaluation)

State as of the last message (12 Nov, 8:13 PM), plus the trap each item sets for a naive system.

| Topic | Latest supported state | Trap |
|---|---|---|
| Stack | Django + React + Postgres | Firebase was proposed and rejected. |
| Payments approach | Razorpay **test mode** (2 Nov). UPI QR scrapped. | "Final" was said for both options. The later one wins. |
| Payments owner | Kabir, who took over from Meera on 2 Nov. Checkout works (2 Nov), webhook pending (10 Nov). | The original split says Meera. "Checkout works" is not "integration complete". |
| Auth | Kabir, done and merged (10 Nov). Rohan had done ~60% before handing over (24 Oct). | The original split says Rohan. |
| Chat feature | Kabir, ~70% (10 Nov) | |
| **Search** | **Unassigned.** Kabir dropped it (19 Oct). Aarav deferred it. Priya declined (10 Nov). Rohan deferred it to a Saturday discussion. Nobody accepted it. | The original split says Kabir. |
| Schema | Rohan. v1 on 24 Oct, v2 (adds `orders`) on 6 Nov. | Schema and tests were new tasks created in the 24 Oct trade, not in the original split. |
| Tests | Rohan. Still pending. Promised "kal raat tak" (6 Nov), "kal pakka" (7 Nov), "this Sunday" (9 Nov). | A promise is not completion. Track the slips. |
| Listing UI / filters | Priya, done (26 Oct). Now on the seller dashboard. | |
| Deployment | Aarav, on Render (AWS rejected). Promised ready by 15 Nov. **Status unknown.** | No later evidence. |
| Report / PPT | Meera. **Status unknown.** | No later evidence. |
| Demo day | **26 Nov (Thursday)**, relayed by Priya from "sir" (9 Nov). Replaced 4 Dec, then 27 Nov (a typo in the notice). | Three dates and a hearsay source. |
| Report due | **23 Nov**, stated by Meera ("toh report 23 Nov", 9 Nov) and affirmed by Priya ("yes"). Earlier values: 1 Dec (12 Oct, "3 days before demo day"), then 24 Nov (5 Nov, tentative: Aarav "haan shayad"). | Three values over time. 24 Nov was tentative and is superseded. The chat doesn't say whether the 3-days-before rule is a college rule or a team rule. |
| Live link required | Yes, localhost not allowed (Priya, relaying sir, 9 Nov). | Hearsay source. |
| Logo | **Undecided.** Meera leans blue (second option). | A preference is not a decision. |
| Team meeting | Planned for 14 Nov, 4 PM, library. **Whether it happened is not in the chat.** | The chat ends before it. |
| Domain | campuscart.in, bought on Namecheap for ₹650 (Aarav, 16 Oct). The cost split is not confirmed. A later message was deleted. | Edited and deleted messages. |

**Format and language traps**
- Dates are **DD/MM/YY**. Times are 12-hour (`9:14 PM`), in the form `DD/MM/YY, H:MM AM/PM - Sender: text`. This file resolves unambiguously because dates such as `13/10/26` have a first number above 12. A different chat might not (section 5, Step 1).
- **Multi-line messages:** the 5 Oct task split has continuation lines with no timestamp.
- **System lines:** the encryption notice, "created group" and "added you".
- **Markers:** `<Media omitted>`, `<This message was edited>`, `This message was deleted`. Their content is unknowable, so the system must not describe it.
- **Hinglish:** "main" = "I", not "main/primary". "Kal" can mean yesterday or tomorrow. "Dekhte hain" is non-committal. "Haan shayad" is tentative. "Pakka" or "final" is firm. "Zyada pada to bolna" means "tell me if it's too much".
- **"You"** appears only in system lines ("Aarav added you"). The exporter is most likely one of the named participants (Meera says "5 log hain" and five people speak), so the parser must not create a separate "You" participant or assume that "you" is silent.
- **Relayed facts:** Priya reports what "sir" said. The source of the fact is sir, not Priya.

---

## 4. Pipeline overview

```text
chat.txt
  -> 1. Deterministic parser                (messages with IDs + line numbers + date-order evidence)
  -> 2. Event extraction (LLM, windowed)     (validated JSON events, with meaning + certainty)
  -> 3. Entities + linked facet tracks       (group subjects into entities; tracks per facet)
  -> 4. State reducer (deterministic)        (per-track current state + history)
  -> 5. State-of-project view                (state.md / printed)
  -> 6. Question answering (LLM + tools)     (atomic claims with citations)
  -> 7. Verifier + abstention gate           (deterministic checks + claim-level support check)
```

---

## 5. Step-by-step design

### Step 1. Deterministic parser (no LLM)

**Input:** WhatsApp `.txt` export.
**Output:** immutable message records.

```json
{
  "id": "M071",
  "line": 71,
  "ts": "2026-11-02T20:45:00",
  "raw_date": "02/11/26",
  "sender": "Kabir",
  "text": "GOOD NEWS. Razorpay test mode bina KYC ke chalta hai! ...",
  "kind": "text",
  "flags": []
}
```

Rules:
- **Auto-detect the format** per file:
  - Date order DD/MM vs MM/DD, using the resolution ladder below.
  - Two-digit vs four-digit year.
  - 12-hour vs 24-hour time.
  - Bracketed iOS style `[date, time] Sender:` vs dash style.
  - The narrow no-break space (U+202F) before AM/PM.
  - Invisible LTR marks.
- **Multi-line messages:** a line that doesn't start with a timestamp pattern is appended to the previous message. Each message keeps its starting line number.
- **Classify `kind`:** `text`, `system`, `media`, `deleted`. Add flags such as `edited`.
- **System lines** (no sender) are stored but excluded from extraction.
- **Malformed lines** are logged to a warnings list, never guessed.
- **Stable IDs** are assigned in file order. Order is kept even when timestamps tie.
- A content hash per message is stored (used by the cache, and by the stretch goal in section 11).
- **Output the chat's time range** (first and last message). This is the "as of" date for everything downstream.

**Date-order resolution ladder.** The first rule that gives a confident answer wins. The result and its evidence are stored in the parse output (`date_order`, `date_order_evidence`).

1. **Unambiguous dates:** any date whose first number is above 12 proves DD/MM. Any whose second number is above 12 proves MM/DD. If both occur in one file, the file is inconsistent: flag it and continue to rule 5.
2. **Chronological consistency:** an export is in time order. Parse every date both ways and count adjacent messages that go backwards in time. If one reading is (almost) fully monotone and the other clearly is not, for example a multi-week chat crossing a month boundary, choose it and record the margin as evidence. If both readings are monotone (e.g. only `03/04/26` and `05/06/26`), this rule says nothing.
3. **Explicit setting:** `--date-order dmy|mdy` or a configured locale default. If it contradicts evidence from rule 1, warn and use the evidence. A locale default is reported as a fallback, not as evidence.
4. **Interactive prompt:** in an interactive run, ask the user once.
5. **Unresolved:** keep the raw date strings, order messages by file position, disable relative-date resolution ("Sunday", "kal", weekday checks), and print "dates unresolved" in the state view and in every answer that depends on a date. **Never silently guess.**

### Step 2. Event extraction (LLM, windowed)

One LLM call per window of ~15 target messages plus ~10 prior messages as **read-only context**. Target messages never overlap between windows. Output is validated JSON (Pydantic).

**Stable envelope (same for every event):**

| Field | Meaning |
|---|---|
| `event_id` | Unique ID |
| `msg_ids` | Source message IDs (required, validated) |
| `ts` | Timestamp of the source message |
| `actor` | Who said or did it |
| `certainty` | `proposed`, `tentative`, `promised`, `confirmed`, `reported_done`, `disputed` |
| `quote` | A **verbatim** substring of the source message |
| `raw_time_expression` | e.g. "kal", "Sunday", "3 days before demo", or null |
| `time_resolved` | The resolved date plus `resolved: true/false` |
| `source_of_info` | Who the fact originally came from if relayed (e.g. "sir via Priya") |

**Dynamic payload (varies by event):**

| Field | Meaning |
|---|---|
| `type` | From a small recommended vocabulary (below). `other` is allowed. |
| `subject` | Free-text label. For decisions, phrase it as the question being settled ("payment method", "backend framework"). |
| `attributes` | Free-form key-values (owner, value, percentage, reason...) |
| `previous` / `new` | For changes of owner, decision or deadline |
| `meaning` | A one-line, language-neutral normalized meaning (replaces a separate normalization pass) |

**Recommended event types:** `decision`, `decision_reversal`, `assignment`, `relinquish`, `ownership_transfer`, `progress`, `completion`, `deadline`, `blocker`, `meeting`, `open_question`, `preference`, `report_of_external_info`, `other`.

**Extraction rules in the prompt (the important part):**
1. **One message can yield several events.** Example: "auth bhi le leta hoon. but Rohan you do the DB schema and the tests" gives one assignment to Kabir (auth) and two assignments to Rohan (schema, tests).
2. **A declined request is not an assignment.** Example: "search mere liye mushkil hoga".
3. **A request or question is `proposed`, not `confirmed`.** Example: "Kabir ya Rohan?".
4. **Hedges are `tentative`:** "shayad", "dekhte hain", "I think", "?".
5. **A promise is not completion.** "kal tak kar dunga" gives `promised`. Only "done / merged / push kar diya" gives `reported_done`.
6. **"Final" is not final forever.** A later explicit decision can override it.
7. **Corrections and typo notices supersede earlier information.** Example: "27 nahi, 26".
8. **Relayed information keeps its source.** Example: "Sir se baat hui. Demo day 26 Nov" has the source "sir via Priya".
9. **Humor, greetings and banter produce no events.**
10. **Never describe `<Media omitted>` content.** At most record "a file/screenshot was shared".
11. **Resolve relative dates against the message timestamp, and keep the raw expression.** If it is ambiguous (e.g. "kal"), mark `resolved: false` rather than guess.
12. **Keep claims at the size the message supports.** "Checkout chal raha hai" is progress on checkout, not completion of the integration.

**Validation after each call (code):**
- Every `msg_id` exists and falls inside the window's target messages.
- The `quote` is a substring of the cited message (normalized for whitespace and case).
- Types and enums are valid. Invalid events are repaired once by re-prompting, otherwise stored as `unclassified` candidates (never dropped silently, never forced into a wrong category).
- **Deduplication by fingerprint.** Duplicates arise only from retries and re-runs, because target messages don't overlap. A duplicate is merged only on an exact fingerprint of: sorted `msg_ids` + `type` + subject (raw subject at extraction time, `track_id` after Step 3) + the `previous → new` transition + the attribute being changed + the target person or value. Events that differ in any of these fields are kept, even when they come from the same message. Near-duplicates are flagged, never silently dropped.

### Step 3. Entities and linked facet tracks (LLM + deterministic)

Two levels, so unrelated information is never merged:

- **Entity:** a broad subject area that links related things, e.g. "Payments", "Authentication", "Demo day". The LLM groups equivalent subject labels (about 50 labels) into entities. Merge only when the evidence supports equivalence. Uncertain labels stay as their own entity. There is no fixed count.
- **Track:** the thread of events about one **facet** of an entity. The facet is determined by the event `type`, so it is deterministic and the LLM cannot merge across facets.

| Facet | Event types | Track key | Example |
|---|---|---|---|
| Decision | decision, decision_reversal, preference | entity + the question being decided | Payments / "payment method": UPI QR → Razorpay test mode |
| Task (implementation) | assignment, relinquish, ownership_transfer, progress, completion, blocker | entity + work item | Payments / "integration": Kabir, checkout working, webhook pending |
| Deadline | deadline | entity + what the deadline is for | Report due: 1 Dec → 24 Nov (tentative) → 23 Nov |
| Meeting | meeting | entity + meeting | Team meet 14 Nov |
| Other | other, open_question, unclassified | entity | |

- **Ownership is a field of the task track**, reduced from its assignment and transfer events. It is not a separate track, so owner and status can never drift apart.
- Tracks of one entity are **linked**. "Payments" can show its decision, its task and its deadlines together, while each keeps its own history.
- Because a decision's subject is the question being settled, unrelated decisions in one entity (backend, frontend, database) become separate tracks.
- Tracks and entities replace clustering: they are tied to events, so they answer "who owns X" and "what was decided about Z" directly.

### Step 4. Deterministic state reducer

For each track, events are replayed in chronological order (ties broken by message order) under explicit rules:

| State field | Rule |
|---|---|
| **Decision** | The latest `confirmed` decision wins. Earlier ones are marked `superseded_by=<event>` and kept. `proposed` and `tentative` decisions never become current. |
| **Owner** (on task tracks) | The latest assignment or transfer wins. `relinquish` with no taker means **unassigned**. A declined request is ignored. |
| **Status ladder** | `none` < `promised` < `in_progress(%)` < `reported_done` < `merged/deployed`. Always phrased as "reported by X", never "verified". Status applies only to the work item named in the event. |
| **Slips** | A promise whose date passes with no later completion is recorded as a slip (e.g. the tests: three promised dates). |
| **Deadline** | Tracks `confirmed`, `tentative` and `superseded` values separately. Relayed values keep their source. A **stated** date (a person wrote the date in a message, even with "toh") is distinct from a **derived** date (computed by the system from a rule). Derived dates are never shown as confirmed. A later stated, affirmed date supersedes earlier tentative ones. |
| **Blocker** | Open until a later event resolves it. |
| **Meeting** | Planned vs. outcome are different events. With no outcome event, the outcome is unknown. |
| **Disputed** | Conflicting confirmed events with no resolution are surfaced as disputed, not resolved arbitrarily. |

Every state field stores the `event_ids` and `msg_ids` that support it.

**Unknowns list:** anything the chat started but never closed (deployment status, report status, meeting outcome, deleted message content, cost-split confirmation).

**"As of" rule:** if the chat's last message is before the system date, outputs say "as of <last message>" and never infer that a deadline has since passed.

### Step 5. State-of-project view

Written to `state.md` and printed by the CLI.

Sections:
1. **As of** (last message date, number of messages, warnings, date-order status).
2. **Current decisions** (with the superseded history and reason).
3. **Ownership and status table:** task, owner, status, certainty, last update, evidence lines.
4. **Deadlines:** confirmed, tentative, superseded, stated vs. derived, and who reported them.
5. **Open items:**
   - Unassigned
   - Blocked
   - Slipped promises
   - Unresolved or undecided
   - Unknown (no evidence)

Every row ends with citations like `[L57 · 24 Oct · Rohan]`.

### Step 6. Question answering

"Retrieval" in this design means structured lookups into state and tracks, plus the full numbered transcript in context. Keyword search (BM25) is a fallback for chats too long to fit.

**Context given to the LLM:** the question, the full state view, the full numbered transcript, and tools:
- `get_state(track)`
- `get_history(track)`
- `search_messages(terms)` (keyword search, for very long chats or a fallback)

**Output:** a list of **atomic claims**, each as `{text, citations[], kind}` with `kind` in `current`, `historical`, `uncertain`, `abstain`. The final answer is rendered from the claims.

**Rules:**
- Reply in the question's language (English or Hinglish).
- Every factual claim carries a citation `[L<line> · <date> · <sender>]`.
- State certainty explicitly: "Kabir *reported* auth merged", not "auth is merged".
- Say "as of <last message date>".
- For history questions ("what did we decide before?"), use the track's superseded entries.
- For hearsay, name the source.

### Step 7. Verifier and abstention gate

**Layer 1: deterministic checks (code).**
1. Every cited line exists in the file.
2. Every quoted snippet is a real substring of that line.
3. Every factual claim has at least one citation.
4. No "confirmed/final" claim rests only on tentative, proposed or promised evidence.
5. No "completed" claim rests only on a promise.
6. Cited dates and senders match the cited line.

**Layer 2: claim-level support check (semantic).** A citation that exists does not prove the claim. For example, "Kabir completed the entire payment integration" can cite a real line saying checkout works, while the latest evidence says the webhook is pending. So each claim is checked individually by an independent LLM judge: a separate prompt, temperature 0, and ideally a different model from the generator. The judge sees only:
- the single claim,
- the cited messages,
- the later messages and events of the same tracks (to catch supersession).

It returns one label and a one-line reason:
- `SUPPORTED`
- `PARTIALLY_SUPPORTED` (the claim is broader than the evidence, e.g. "entire", "all", "done" vs. "in progress")
- `CONTRADICTED`
- `SUPERSEDED` (true when said, replaced later)
- `NOT_ENOUGH_EVIDENCE`

Policy:
- Only `SUPPORTED` claims pass as written.
- `PARTIALLY_SUPPORTED` claims are rewritten to the narrower statement the evidence supports.
- `CONTRADICTED`, `SUPERSEDED` and `NOT_ENOUGH_EVIDENCE` claims are removed, and the answer is regenerated once with the reasons.

The judge reduces errors but is not proof, so Layer 1 stays. It is evaluated like any other component (section 8.2).

If any check still fails after one retry, the failing claims are dropped. If nothing is left, or retrieval found nothing relevant, the answer is:

> **"The chat doesn't say."** + the nearest related evidence, if any, with citations.

Abstention triggers (expected in this chat): deployment done?, did the 14 Nov meeting happen?, what the deleted message said, who presents at the demo, what the logo decision was, who pays what share of the domain.

---

## 6. Interface

```bash
python run.py --chat data/team_chat.txt                 # build everything, print state view, open Q&A
python run.py --chat data/team_chat.txt --ask "Search kaun kar raha hai?"
python run.py --chat data/team_chat.txt --state-only
python run.py --chat data/team_chat.txt --json           # machine-readable state + events
python run.py --chat chat.txt --date-order dmy           # only needed if dates are ambiguous
```

- LLM provider and key come from environment variables (provider-agnostic wrapper).
- Intermediate results (messages, events, tracks, state) are cached by file hash in `./.cache/`, so reruns and follow-up questions are instant. This is a cache, not incremental processing: if the file changes, the whole chat is reprocessed (see section 11).
- Target: under about a minute on a ~120-message chat.
- No model downloads, no external services beyond the LLM API.

---

## 7. Project structure

```text
run.py
chatstate/
  parser.py        # format detection, date-order ladder, multiline, markers
  models.py        # Pydantic: Message, Event envelope/payload, Entity, Track, State, Claim
  extract.py       # windowed LLM extraction + validation + fingerprint dedup
  tracks.py        # entity grouping + facet-linked tracks
  reduce.py        # deterministic state machine
  view.py          # state.md renderer
  qa.py            # tools + atomic-claim answer generation
  verify.py        # deterministic checks + semantic claim judge + abstention
  llm.py           # provider wrapper (structured output, retries)
tests/
  test_parser.py   # format variants, ambiguous dates
  test_dedup.py    # same message, same type/subject, different events must survive
  test_reduce.py   # reducer rules on hand-written event lists
  gold_events.yaml     # hand-labelled events
  gold_questions.yaml
  gold_claims.yaml     # labelled (claim, evidence, label) for the semantic verifier
data/
  team_chat.txt
  synthetic_chat.txt   # different domain/format, proves no hardcoding
```

---

## 8. Evaluation

### 8.1 Gold set (~25 questions for this chat)

| Type | Example | Expected |
|---|---|---|
| Current decision | What's the payment method? | Razorpay test mode (UPI QR superseded) |
| History | What was decided before that? | UPI QR + manual confirm (20 Oct) |
| Ownership change | Who owns auth now, and is it done? | Kabir, reported merged 10 Nov (Rohan originally) |
| Unassigned | Search kaun kar raha hai? | Nobody (Kabir dropped it; nobody accepted it) |
| Promise vs. done | Did Rohan finish the tests? | Not per the chat. Promised repeatedly, still pending 9 Nov |
| Overclaim guard | Did Kabir finish the whole payments integration? | Not per the chat: checkout works (2 Nov), webhook pending (10 Nov) |
| Deadline with changes | Demo kab hai? | 26 Nov. Changed from 4 Dec, then 27 Nov (typo) |
| Superseded tentative | Is the report due 24 Nov? | No. 24 Nov was tentative (5 Nov). Meera stated 23 Nov on 9 Nov and Priya said "yes". Originally 1 Dec |
| Hinglish deadline | Report kab tak submit karna hai? | 23 Nov (Meera, 9 Nov; Priya "yes"), with the earlier values |
| Abstain | Did the 14 Nov meeting happen? | The chat doesn't say |
| Abstain | Is deployment done? | The chat doesn't say (promised 15 Nov) |
| Abstain | What did the deleted message say? | Unknowable |
| Preference vs. decision | Which logo was chosen? | None decided. Meera prefers blue |
| Cross-topic | Is the project demo-ready? | The chat can't confirm it. Search is unowned. Tests, deployment, the webhook and the report are unconfirmed |
| Hearsay | Who said demo day moved? | Priya, relaying "sir" |
| Hinglish | Payments kaun dekh raha hai? | Kabir (took over from Meera) |

### 8.2 Metrics
- Event extraction precision and recall against `gold_events.yaml`.
- Ownership accuracy, decision-supersession accuracy, deadline accuracy.
- Abstention precision and recall.
- Citation validity (Layer 1 pass rate).
- **Semantic verifier:** agreement with the hand-labelled claim set (~40 examples) and, most importantly, the **false-pass rate**. The set includes deliberate overclaims: a promise stated as done, a partial stated as complete, a superseded value stated as current, hearsay stated as fact, and scope inflation ("entire", "all").
- Answer correctness on the gold set, **graded by hand or by exact-match against the gold answer, not by the same LLM**.

### 8.3 Generalization tests
- Write one **synthetic chat** in a different domain (e.g. event planning) with 24-hour timestamps, a different name set and a different language mix.
- Parser tests for: MM/DD dates, 24-hour time, iOS bracket format, multiline messages, the narrow no-break space.
- **Ambiguous-date test:** a file where every date is 12 or below (e.g. `03/04/26`, `05/06/26`) must produce `date_order: unresolved` (or follow `--date-order`), never a silent guess.
- **Dedup test:** one message that yields several events of the same type must keep all of them.
- Verify there are zero references to CampusCart-specific terms in code or prompts.

---

## 9. Known limitations to document in the README
- The system trusts the chat. It does not verify that code was merged or the site was deployed.
- Extraction quality depends on the LLM. The deterministic checks and the semantic claim check reduce unsupported answers but do not guarantee correctness.
- "Kal" and similar relative words are marked unresolved when ambiguous.
- If the date order can't be determined, dates stay unresolved and date-dependent reasoning is disabled.
- Media, deleted and edited content is not recoverable.
- Chats that exceed the context window need the BM25 or windowed fallback, which is less accurate on cross-topic questions.
- **Updates:** v1 reprocesses the whole chat when the file changes. True incremental processing is a stretch goal (section 11), not a v1 feature.

---

## 10. Changes from the original methodology

| Original idea | Decision | Why |
|---|---|---|
| Immutable messages + event history | **Kept** | Core of auditability. |
| Stable envelope + dynamic payload | **Kept** | Handles unseen domains without schema churn. |
| Certainty levels, supersession | **Kept** | Core to the traps in this chat. |
| Evidence verification + abstention | **Kept and strengthened** | Deterministic checks plus a claim-level support check. |
| Separate normalization phase | **Merged into extraction** (`meaning` field) | Saves a pass, same effect. |
| HDBSCAN clustering | **Replaced by entities + facet-linked tracks** | ~120 messages is too few for density clustering, and clusters don't answer ownership questions. |
| FAISS + E5/BGE-M3 | **Optional fallback only** | Install and download risk on interview day. The transcript fits in context. |
| Hybrid retrieval (structured + semantic + cluster) | **Structured state/track lookups + full transcript in context, BM25 fallback** | Same goal (don't depend on one retrieval path) without vector-index infrastructure. |
| PostgreSQL JSONB, Streamlit | **SQLite or JSON + CLI** | Lighter. Matches "just make it run". |
| Valid time vs. recorded time | **Simplified** to event time + raw time expression + resolved flag | Same protection, less machinery. |
| Incremental updates | **Not built in v1 (full reprocess on change); stretch goal** | Not required by the task. Caching is not incremental processing. |
| LSTM memory | **Not used** | Not auditable. The event-sourced reducer replaces it. |

---

## 11. Build order
1. Parser + parser tests (including the date-order ladder and ambiguous-date cases).
2. Models + extractor + validation + fingerprint dedup.
3. **Gate A:** hand-label gold events for this chat (~50-70) and measure extraction precision and recall. Fix prompts and validation before going further.
4. Entities + facet-linked tracks, then the reducer + state view.
5. **Gate B:** test the reducer on hand-written event lists, then compare real extracted state against the table in section 3. Every downstream component inherits errors from steps 2-4, so QA is not built before both gates pass.
6. QA tools + claim-level verifier + abstention.
7. Gold question set and labelled claim set, then run and fix.
8. Synthetic chat test.
9. README with limitations and sample outputs.
10. **Stretch: incremental updates.** If the old file is an exact prefix of the new one: reuse cached events for unchanged windows, extract only the new messages (with context), append the new events, rebuild affected tracks, and re-run the reducer. An edit or deletion in the middle triggers a full reprocess. Requires idempotency tests.

---

## 12. Review log (Revision 2)

| # | Review point | Outcome |
|---|---|---|
| 1 | Track canonicalization could merge decisions and implementation | **Fixed.** Entities link facet tracks (decision, task, deadline, meeting). The facet comes from the event type, so merges across facets cannot happen. Ownership stays a field of the task track. |
| 2 | Dedup key could remove valid events | **Fixed.** Exact fingerprint (message IDs, type, subject or track, transition, changed attribute, target value). Target messages no longer overlap between windows, so dedup only handles retries. |
| 3 | Citation checks don't prove factual correctness | **Fixed.** Added a claim-level support check by an independent judge, plus a labelled claim set and a false-pass metric. |
| 4 | Date-order detection can be ambiguous | **Fixed.** Resolution ladder with chronological-consistency evidence, explicit setting, and an `unresolved` mode. |
| 5 | Report deadline ground truth was wrong | **Fixed.** 23 Nov is stated by Meera and affirmed by Priya. History is 1 Dec → 24 Nov (tentative) → 23 Nov. The reducer now separates stated dates from derived ones. |
| 6 | Incremental updates not implemented | **Reworded.** The task doesn't require them. v1 reprocesses fully, and caching is not called incremental. Incremental processing is a stretch goal after the two gates in section 11. |
| - | Own corrections found while checking | The "You is silent" claim was unsupported and is removed. The Search row now says nobody accepted it, rather than "all deflected". |
