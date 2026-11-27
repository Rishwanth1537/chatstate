# WhatsApp Chat State & Auditable QA System

An auditable project state extraction and factual Q&A engine for messy WhatsApp group chat exports in English and Hinglish.

It extracts verifiable actions, models superseding decisions, detects unassigned tasks, enforces honest abstentions (*"The chat doesn't say."*), and cites every claim with exact message line numbers, timestamps, and authors.

---

## Architecture Overview

```
Raw WhatsApp Export (.txt)
        │
        ▼
[ 1. Format-Detecting Parser ]
  • Auto-detects date order (DMY vs MDY) via whole-file constraint voting
  • Handles 12h/24h timestamps, multiline messages, and system notices
        │
        ▼
[ 2. Windowed LLM Event Extraction & Fingerprint Deduplication ]
  • Overlapping 20-message windows extract atomic candidate events
  • Deterministic SHA-256 fingerprinting guarantees zero double-counting
        │
        ▼
[ 3. Deterministic State Reducer ]
  • Pure state machine (no LLM in state transitions)
  • Maintains decision superseding chains (e.g. Razorpay -> UPI QR -> Razorpay Test Mode)
  • Explicitly surfaces UNASSIGNED tasks, deadlines, and unconfirmed promises
  • Outputs auditable `state.md` and `state.json`
        │
        ▼
[ 4. Two-Layer Verified QA & Abstention Gate ]
  • Layer 1 (Deterministic): Catches ungrounded citations, hedges, and unfulfilled promises
  • Layer 2 (Semantic Judge): Adversarial verification at temperature 0.0
  • Abstention Gate: Firmly outputs "The chat doesn't say." when unrecorded or absent
```

---

## Quick Start

### 1. Installation

```bash
# Clone the repository
git clone <repo_url>
cd task

# Create and activate virtual environment
python -m venv venv
venv\Scripts\activate      # Windows
# source venv/bin/activate # macOS / Linux

# Install dependencies
pip install -r requirements.txt
```

### 2. Configure Environment

The system runs with **ONLY ONE** provider API key set. You do not need multiple keys.

```bash
cp .env.example .env
```

Edit `.env` and set any one available key:
```env
# Supported providers (auto-detected):
GROQ_API_KEY=gsk_...
# or:
GEMINI_API_KEY=AIza...
# or:
ANTHROPIC_API_KEY=sk-ant-...
```

Optional model overrides:
```env
LLM_PROVIDER=groq
LLM_MODEL=openai/gpt-oss-120b
JUDGE_PROVIDER=groq
JUDGE_MODEL=openai/gpt-oss-120b
```

---

## Usage

### 1. Generate Project State View

Extract verifiable events and generate current decisions, task ownership, deadlines, and open items:

```bash
python run.py --chat data/team_chat.txt --state-only
```
Generates `state.md` and `state.json`.

### 2. Ask Questions with Auditable Evidence

```bash
python run.py --chat data/team_chat.txt --ask "What is the current payment method, and what was decided earlier?"
```
**Sample Output:**
```
Question: What is the current payment method, and what was decided earlier?
Answer: The current payment method for the demo is Razorpay test mode. [L67 · 02 Nov · Kabir] [L68 · 02 Nov · Aarav] [L71 · 02 Nov · Aarav] Earlier the team decided to drop Razorpay and use a UPI QR code with manual confirmation for the demo. [L55 · 20 Oct · Meera] [L56 · 20 Oct · Aarav]
```

### 3. Strict Abstention on Unrecorded Events

```bash
python run.py --chat data/team_chat.txt --ask "Did the 14 Nov meeting happen?"
```
**Sample Output:**
```
Question: Did the 14 Nov meeting happen?
Answer: The chat doesn't say.
```

### 4. Generalization: Run on Synthetic Tech Fest Chat

Proves domain neutrality and zero hardcoding:
```bash
python run.py --chat data/synthetic_chat.txt --state-only
python run.py --chat data/synthetic_chat.txt --ask "Where is the venue and what was decided earlier?"
```

### 5. Run the Automated Gold Test Suite

```bash
python eval.py
```
Evaluates 12 hand-curated gold questions spanning decisions, ownership, deadlines, unassigned work, promises, and abstentions.

---

## Test Results Summary

Full analysis documented in [docs/FINAL_NOTES.md](file:///c:/Users/rishw/OneDrive/Desktop/task/docs/FINAL_NOTES.md):

- **Automated Unit Tests:** 56 / 56 tests passed (100%)
  - `tests/test_parser.py`: 47 passing tests
  - `tests/test_dedup.py`: 4 passing tests
  - `tests/test_reduce.py`: 5 passing tests
- **Gold Question Evaluation:** 10 / 12 correct (83.3%)
  - Safe, honest abstentions on unrecorded meetings, deleted messages, and unconfirmed outcomes.
- **Domain Neutrality:** Verified 0 occurrences of domain terms in `chatstate/`.

---

## Submission Checklist

- [x] Public GitHub repo with structured milestone commit history
- [x] `docs/DECOMPOSITION.md` committed alone in Phase 0 (`3a8978e`)
- [x] Single CLI command `python run.py --chat ...` running on any export
- [x] Real-world gold question test set and honest scoring in `docs/FINAL_NOTES.md`
- [x] Synthetic second chat (`data/synthetic_chat.txt`) demonstrating zero hardcoding
- [x] Complete documentation in `docs/FINAL_NOTES.md` and `README.md`
- [x] `.env` gitignored and clean of committed secrets
