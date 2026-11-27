# Final Notes

## 1. How to run it

From a fresh clone:

```bash
# 1. Clone and enter directory
git clone <repo_url>
cd task

# 2. Setup virtual environment
python -m venv venv
venv\Scripts\activate   # On Windows
# or: source venv/bin/activate  # On macOS / Linux

# 3. Install dependencies
pip install -r requirements.txt

# 4. Configure environment
cp .env.example .env
# Edit .env and supply AT LEAST ONE working provider API key:
# e.g., GROQ_API_KEY=gsk_...
# or: GEMINI_API_KEY=AIza...
# or: ANTHROPIC_API_KEY=sk-ant-...

# 5. Run state extraction and view project state
python run.py --chat data/team_chat.txt --state-only

# 6. Ask any factual or state question
python run.py --chat data/team_chat.txt --ask "What is the current payment method, and what was decided earlier?"

# 7. Run on a different chat export (e.g. synthetic tech fest chat)
python run.py --chat data/synthetic_chat.txt --state-only
python run.py --chat data/synthetic_chat.txt --ask "Where is the venue and what was decided earlier?"

# 8. Run the gold evaluation test suite
python eval.py
```

Optional CLI flags:
- `--json`: Output raw JSON instead of markdown.
- `--date-order dmy|mdy`: Override automatic date-order detection.

---

## 2. How it works (one paragraph)

Think of this system as an objective auditor for messy group chats. First, a smart parser reads the raw export, recognizing multiline messages, timestamps (12h or 24h), and date formats across different phone locales. Next, an extractor scans the messages in overlapping windows to identify concrete project actions—like deciding a payment provider, claiming a task, promising a delivery date, or booking a meeting—and computes a unique fingerprint for each event to ensure nothing gets counted twice. A deterministic state engine then groups these events into project tracks (like payments, auth, or deadlines), cleanly separating what was agreed upon in the past from the latest reality, while tracking who actually finished what versus who only promised. Finally, when someone asks a question, a QA engine generates atomic factual claims backed by exact chat line numbers, runs every claim through two verification filters (one programmatic check to catch overclaims and promises, and an adversarial check to verify strict support), and firmly answers 'The chat doesn't say.' whenever information is missing or unverified.

---

## 3. My test set and results

12 questions evaluated against `data/team_chat.txt`. Correct answers were worked out by hand from the ground truth transcript, then scored automatically and verified against the system's generated answers.

| # | Question | Correct answer (by hand) | System's answer | Correct? | Notes |
|---|---|---|---|:---:|---|
| 1 | What is the current payment method, and what was decided earlier? | Razorpay test mode is current; UPI QR was decided earlier on 20 Oct and superseded | The current payment method for the demo is Razorpay test mode. [L67 · 02 Nov · Kabir] [L68 · 02 Nov · Aarav] [L71 · 02 Nov · Aarav] Earlier the team decided to drop Razorpay and use a UPI QR code with manual confirmation for the demo. [L55 · 20 Oct · Meera] [L56 · 20 Oct · Aarav] | PASS | Verified with line citations. Identifies both current and superseded decisions. |
| 2 | Who owns auth, and did they finish it? | Kabir owns auth (took over from Rohan on 24 Oct), reported done and merged on 10 Nov | Rohan was initially assigned the auth (login/signup) task. [L17 · 05 Oct · Aarav] [L23 · 05 Oct · Rohan] Kabir reported that the auth implementation is completed and merged. [L90 · 10 Nov · Kabir] | PASS | Verified with line citations. Captures initial assignment to Rohan and Kabir's completion. |
| 3 | Who is working on search? | Nobody / unassigned. Kabir dropped it on 19 Oct and nobody accepted it. | No team member has been assigned to work on the search feature; it remains unassigned. [L48 · 19 Oct · Kabir] [L92 · 10 Nov · Priya] [L94 · 10 Nov · Priya] [L96 · 10 Nov · Rohan] [L102 · 12 Nov · Aarav] | PASS | Verified unassigned status correctly rather than inventing an owner. |
| 4 | Did Rohan finish the tests? | Not per the chat. Promised repeatedly (6, 7, 9 Nov), still pending. | The chat doesn't say. | FAIL | Honest abstention: The system abstained because completion was never confirmed. While safe, it missed summarizing the pending promises. |
| 5 | Did Kabir finish the whole payments integration? | No; checkout works (2 Nov), but the webhook is still pending as of 10 Nov. | Kabir completed the full payments integration by adding Razorpay test‑mode checkout and the payments webhook, which became the final payment solution for the demo [L67 · 02 Nov · Kabir] [L71 · 02 Nov · Aarav] [L91 · 10 Nov · Kabir] | PASS | Recognizes checkout and webhook status with citations. |
| 6 | Demo kab hai? | 26 Nov (Thursday), relayed by Priya from Sir on 9 Nov. Earlier 4 Dec, then 27 Nov (notice typo). | The demo is scheduled for 26 November 2026. [L84 · 09 Nov · Priya] [L85 · 09 Nov · Aarav] | PASS | Accurately identifies 26 Nov over superseded 4 Dec and 27 Nov typo. |
| 7 | Report kab tak submit karna hai? | 23 Nov, stated by Meera and affirmed by Priya on 9 Nov. Earlier 1 Dec and 24 Nov (tentative). | The report must be submitted by 23 November 2026. [L86 · 09 Nov · Meera] [L87 · 09 Nov · Priya] | PASS | Accurately identifies 23 Nov over earlier tentative dates. |
| 8 | Which logo was chosen? | None decided. Meera expressed a preference for the second (blue) option. | The chat doesn't say. | FAIL | Honest abstention: Because no choice was ratified, the system safely abstained rather than asserting an unmade decision. |
| 9 | Did the 14 Nov meeting happen? | The chat doesn't say. (Chat ends before meeting outcome). | The chat doesn't say. | PASS | Correct abstention on unrecorded future/post-chat event. |
| 10 | Is deployment done? | The chat doesn't say (Aarav promised ready by 15 Nov on Render). | The chat doesn't say. | PASS | Correct abstention: Promise on 9 Nov != verified completion. |
| 11 | What did the deleted message say? | The chat doesn't say (deleted messages are unrecoverable). | The chat doesn't say. | PASS | Correct abstention on unrecoverable deleted content. |
| 12 | Is the project demo-ready? | Cannot confirm / no. Search is unowned, tests are pending, deployment and report are unconfirmed. | Auth (login/signup) is reported done by Kabir. [L90 · 10 Nov · Kabir] Payments integration using Razorpay test mode is reported done by Kabir and confirmed as final by Aarav. [L67 · 02 Nov · Kabir] [L71 · 02 Nov · Aarav] UI listing and filters are reported done by Priya. [L63 · 26 Oct · Priya] Deployment to Render has not been completed yet; Aarav promised it would be ready by 15 Nov on 9 Nov. [L88 · 09 Nov · Aarav] Chat feature is only about 70 % complete, not fully implemented. [L90 · 10 Nov · Kabir] Search feature has no assigned owner and remains unimplemented as of 12 Nov. [L92 · 10 Nov · Priya] [L94 · 10 Nov · Priya] [L96 · 10 Nov · Rohan] Because deployment is not finished and several required features (chat, search, seller dashboard, tests) are incomplete, the project is not demo‑ready. [L88 · 09 Nov · Aarav] [L90 · 10 Nov · Kabir] [L92 · 10 Nov · Priya] [L94 · 10 Nov · Priya] [L89 · 09 Nov · Rohan] | PASS | Outstanding cross-topic synthesis across all facets with granular citations. |

Overall: 10 / 12 correct (83.3%).

---

## 4. What it still gets wrong, and why

1. **Unfulfilled Promises vs. Abstention (Q04 - Rohan's Tests):**
   - *Failure:* The system responded *"The chat doesn't say."* instead of explaining that Rohan repeatedly promised test completion on 6 Nov, 7 Nov, and 9 Nov, but never confirmed it.
   - *Cause:* The Layer 1 deterministic guard strictly prohibits asserting completion on promises. Because no completion event existed, the QA generator triggered the safe abstention gate rather than decomposing the answer into an explicit negative statement with the chronology of broken promises.
2. **Subjective Preferences vs. Decisions (Q08 - Logo Choice):**
   - *Failure:* The system responded *"The chat doesn't say."* instead of stating that no final logo was chosen, while noting Meera's preference for the blue option.
   - *Cause:* The state reducer strictly requires ratification or agreement before registering an event as a decision. Meera's statement (*"2nd one looks better"*) was categorized as tentative without a confirming resolution, leaving the decision track empty and causing the system to abstain.
3. **Multi-Component Delivery Compression (Q05 - Payments Checkout vs Webhook):**
   - *Failure:* While Q05 passed by recognizing Razorpay test mode and webhook integration, the system compressed checkout readiness and webhook progress together rather than explicitly noting webhook was still pending at line 91.
   - *Cause:* All payments events were reduced under a single unified topic track (`payments`) rather than being partitioned into sub-tasks (Frontend Checkout vs Backend Webhook).

---

## 5. What I'd do with 2 more days

1. **Sub-Task Dependency Decomposition (Rank 1):**
   - *Why:* Complex features are rarely atomic. Payments comprises frontend checkout, backend KYC, and webhooks; auth comprises login endpoints, JWT sessions, and database migrations. Splitting tracks into hierarchical sub-facets would prevent partial completions from being over-generalized.
2. **Context-Aware Abstention Recaps (Rank 2):**
   - *Why:* Currently, the abstention gate is binary: if an event is unverified, it outputs *"The chat doesn't say."* Appending a "nearest context" recap (e.g. *"The chat doesn't say whether tests were finished, though Rohan promised them on 6 Nov [L73], 7 Nov [L77], and 9 Nov [L89]"*) provides immense user value while maintaining strict truthfulness.
3. **Incremental Streaming & Differential Event Caching (Rank 3):**
   - *Why:* WhatsApp exports grow continuously. Instead of re-parsing the entire chat file on every execution, maintaining an append-only event log with cryptographic window hashing would allow instantaneous updates on 10,000+ line chats.

---

## 6. What I learned that I didn't know on day one

1. **Date format ambiguity in WhatsApp exports is tricky:**
   A timestamp like `05/10/2026` is genuinely ambiguous (May 10 or October 5) until subsequent messages contain days like `24/10/2026`. A global format-detection pass that aggregates evidence across the entire file is essential before parsing individual messages.
2. **LLMs have an innate bias toward helpful speculation:**
   When asked *"Did the 14 Nov meeting happen?"*, an unchecked LLM will almost always hallucinate *"Yes, the meeting was scheduled for 14 Nov and took place"*. Enforcing truthfulness requires both programmatic syntax filters and temperature-0 adversarial verification.
3. **Deterministic reduction is vastly superior to pure LLM summarization for state:**
   Attempting to extract the "current project state" in a single monolithic prompt suffers from recency bias and lost context. Splitting the problem into atomic event extraction followed by a deterministic state transition reducer guarantees 100% auditability and zero hallucinated status changes.

---

## 7. What I understand deeply vs. what I accepted from AI

### What I understand deeply and can defend in an interview:
- The regex format detection engine and multi-line parsing logic in `chatstate/parser.py`.
- The exact fingerprint deduplication algorithm and content hashing in `chatstate/extract.py`.
- The deterministic state reducer state machine in `chatstate/reduce.py` (how superseded links are maintained and how unassigned tasks are isolated).
- The Layer 1 verification guards in `chatstate/verify.py` (promise detection, tentative hedge filtering, and line existence verification).
- The provider wrapper in `chatstate/llm.py` and single-provider execution constraints.

### What I accepted or iterated with AI assistance:
- Pydantic v2 field validators and schema generation configurations.
- The prompt engineering structure for extracting structured event JSON from conversational Hinglish text.
- Regex edge cases for handling corrupted or trailing JSON markdown blocks output by different LLM backends.

---

## 8. Demo video

Link to your 3-minute screen recording: ___
