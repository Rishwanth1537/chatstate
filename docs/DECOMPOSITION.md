# Decomposition

Commit this file on its own before any code. Write plainly. If you use AI to help you think, that's fine, but the final text must be what *you* understand. We will ask you about it.

---

## 1. The problem in my own words

I need to build a program that reads a WhatsApp group chat file — a messy mix of English and Hinglish — and answers questions about it. The tricky part is that the chat is not a clean database: people change their minds, make promises they don't keep, relay second-hand information, and talk in informal language. My system has to track all of that honestly: who currently owns each task, what was actually decided (and what got overridden), what deadlines are set and whether they moved, and what the chat simply doesn't tell us. It must work on any chat in this format, not just the one I practiced on, so I can't bake in names or project details — the program has to figure everything out from the messages themselves.

---

## 2. What I noticed in the data

I read all 107 lines of `data/team_chat.txt`. Here are the specific things that would trip up a simple system:

| # | What I noticed (quote + timestamp) | Why it makes answering hard |
|---|---|---|
| 1 | **Payment method decided twice, with "final" said both times.** `20/10/26, 8:16 PM - Aarav: "agreed. final decision: no Razorpay, UPI QR manual"` — then overridden: `02/11/26, 8:49 PM - Aarav: "haan. Razorpay test mode final. QR wala scrap."` | The word "final" appears in both messages. A system that just looks for the most recent mention of "final" near the payment topic, or picks the first confirmed statement, will get the current state wrong. It needs to track the whole timeline and know the later decision wins. |
| 2 | **Search task dropped by its owner, then declined by everyone asked.** `19/10/26, 6:16 PM - Kabir: "chat main kar lunga. search koi aur le lo please"` — `19/10/26, 6:22 PM - Priya: "meri UI pe kaam chal raha hai, I'm full"` — `10/11/26, 9:16 PM - Priya: "search mere liye mushkil hoga"` — `10/11/26, 9:18 PM - Rohan: "main schema + tests mein hoon. search Saturday ko discuss karte hain"` | The original task split (5 Oct) assigns search to Kabir. By the end of the chat, search has never been accepted by anyone else. A system that only reads the original task split will say Kabir owns search. The correct answer is: nobody owns it. |
| 3 | **Demo date moved three times, with a typo in the middle.** `12/10/26, 7:30 PM - Meera: "Demo day 4 Dec so report 1 Dec"` → `05/11/26, 6:10 PM - Aarav: "college ne demo day prepone kar diya. ab 27 Nov (Friday)"` → `09/11/26, 5:30 PM - Priya: "Correction. Sir se baat hui. Demo day 26 Nov (Thursday), 27 nahi. Notice mein typo tha"` | There are three dates: 4 Dec, 27 Nov (from a faulty notice), and 26 Nov (corrected). The source for 26 Nov is Priya relaying what "sir" said — it's second-hand. A naive system might pick 27 Nov (the last URGENT announcement) or 4 Dec (the original). And it might miss that the 26 Nov info came from "sir", not directly from anyone in the chat. |
| 4 | **Tests promised three times, never done.** `12/10/26, 7:35 PM - Rohan: "auth kal tak khatam. promise"` — `06/11/26, 11:06 PM - Rohan: "tests kal raat tak kar dunga"` — `07/11/26, 11:50 PM - Rohan: "sorry yaar, tests nahi ho paye. kal pakka"` — `09/11/26, 5:40 PM - Rohan: "tests ab bhi pending hain, I'll do by this Sunday"` | Each promise sounds like progress. "Kal pakka" (definitely tomorrow), "this Sunday" — but every deadline passed without evidence of completion. A system that reads a promise and marks a task "done" or "in progress" will be wrong. The only honest answer is: promised repeatedly, never confirmed done in the chat. |
| 5 | **Deleted and edited messages hide information.** `16/10/26, 9:51 PM - Aarav: <Media omitted>` (the domain purchase receipt) — `16/10/26, 9:55 PM - Aarav: This message was deleted` — `16/10/26, 9:07 PM - Meera: "Rs 800 theek hai. 5 log hain, split kar lenge <This message was edited>"` | We know a receipt was shared but can't read it. We know a message was deleted right after the domain purchase — maybe it contained the cost-split plan — but we can't know. Meera's edited message might have had different content originally. Any system that claims to know the cost split or what the deleted message said is making something up. |
| 6 | **Hinglish words carry certainty meaning.** `05/11/26, 6:14 PM - Aarav: "haan shayad"` (= "yeah maybe") vs `07/11/26, 11:50 PM - Rohan: "kal pakka"` (= "tomorrow for sure") | "Shayad" means maybe — it makes a statement tentative. "Pakka" means firm. "Dekhte hain" (let's see) is non-committal. "Main" means "I" in Hindi/Hinglish, not "main" as in "primary". A system reading English only will misread these or treat them all as equivalent promises. |

---

## 3. The simplest thing that could work, and how it would fail

**Dumbest approach:** dump the entire chat into an LLM as a single blob and say "answer this question". No structure, no extraction, no verification — just raw chat in, answer out.

This would actually do okay on easy questions. But here are three questions from this exact chat where it would get the answer wrong:

**Question 1: "Who is working on search?"**
A blob-based approach would almost certainly say "Kabir" because the 5 Oct task split explicitly assigns him search and that text is prominent. It won't notice that Kabir dropped search on 19 Oct, that everyone else declined it, and that by the end of the chat nobody has taken it. The correct answer is *nobody*. The LLM tends to anchor on the first explicit assignment.

**Question 2: "What is the demo date?"**
The LLM might say 27 Nov because it was announced as URGENT and that word stands out. It might miss that this was corrected on 9 Nov to 26 Nov (Thursday) with an explicit "Notice mein typo tha" (typo in the notice). The correct answer is 26 Nov. This requires noticing that the later message is a correction of the earlier one, not just an additional piece of info.

**Question 3: "Did Kabir finish payments?"**
Kabir's 2 Nov message says "checkout chal raha hai" (checkout is working) and 10 Nov says "payments webhook bacha hai" (webhook is still pending). An LLM reading the whole blob might say "yes, Kabir did payments" because he did a lot and his 2 Nov message sounds celebratory. But the webhook was pending at the last message. The correct answer is: partially — checkout works as of 2 Nov, webhook is still pending as of 10 Nov. The LLM tends to conflate partial progress with completion.

---

## 4. Break it into sub-problems

Here is each piece of the system, what goes in, what comes out, and how I know it's working:

**Sub-problem 1: Parse the chat file into clean records**
- Input: raw `.txt` file from WhatsApp
- Output: a list of message objects — each with an ID, line number, timestamp, sender name, text, and a label (normal text, system message, media placeholder, deleted message, edited flag)
- How I'll know it's working: I write tests with fake chat snippets in every format variant (12h vs 24h time, day/month vs month/day dates, iOS bracket format, multi-line messages). Every test message gets parsed with the right sender, timestamp, and label. For ambiguous dates, the parser must report "unresolved" rather than guess.

**Sub-problem 2: Extract events from messages using an LLM**
- Input: batches of parsed messages (about 15 at a time, with 10 previous messages as background context)
- Output: a list of events, each saying: what type of thing happened (decision, task assignment, deadline, etc.), who said it, how certain it is (proposed / tentative / promised / confirmed / reported done), an exact quote from the message, and a one-line plain-language meaning
- How I'll know it's working: I hand-read a sample of extracted events and check them against the original messages. Every event must include a valid quote from the message it came from.

**Sub-problem 3: Group events into topics and track threads**
- Input: list of extracted events
- Output: events grouped by broad topic (e.g. "Payments", "Demo day"), and within each topic, separate threads for decisions, task assignments, and deadlines — so decisions and tasks don't get mixed up
- How I'll know it's working: the payments topic should contain a decision thread (UPI QR → Razorpay test mode) and a task thread (originally Meera → Kabir). They should not be merged together.

**Sub-problem 4: Reduce to current state (deterministic rules)**
- Input: grouped event threads
- Output: for each thread, the current state — e.g. who owns a task right now, what the current decision is, what the current deadline is — with the full history of overridden states kept alongside
- How I'll know it's working: I write unit tests with hand-crafted event lists (no LLM) and check: a later confirmed decision beats an earlier one; a relinquished task with no taker becomes unassigned; a promise does not count as completion.

**Sub-problem 5: Produce the state-of-project view**
- Input: current state from sub-problem 4
- Output: a readable summary printed to the terminal and saved as `state.md`, showing: current decisions with what they replaced, who owns what and their current status, all deadlines, and open items (unassigned tasks, slipped promises, things the chat never resolved)
- How I'll know it's working: I compare the output against the known ground truth in the methodology doc for this specific chat.

**Sub-problem 6: Answer questions**
- Input: a question typed by the user, plus the full state view and the full numbered transcript
- Output: an answer in the same language as the question (English or Hinglish), broken into individual claims, each with a citation showing line number, date, and sender
- How I'll know it's working: I run the 10+ gold questions and check whether the answers match what I worked out by hand.

**Sub-problem 7: Verify claims and abstain when needed**
- Input: each claim from sub-problem 6, plus the messages it cites
- Output: a filtered set of claims where each one is actually supported by its cited messages; if nothing survives verification, the answer is "The chat doesn't say."
- How I'll know it's working: for the abstention test questions (deleted message content, meeting outcome, deployment status), the system must answer "The chat doesn't say" and not invent details.

**How the pieces connect (ASCII diagram):**

```
chat.txt
  │
  ▼
[1] Parser
  → message records (ID, line, ts, sender, text, kind)
  │
  ▼
[2] Extractor  (LLM, windowed batches)
  → events (type, actor, certainty, quote, meaning)
  │
  ▼
[3] Tracks
  → grouped topics → facet threads (decision / task / deadline / meeting)
  │
  ▼
[4] Reducer  (deterministic rules, no LLM)
  → current state per thread + full history + unknowns list
  │
  ▼
[5] View
  → state.md printed + saved
  │
  ▼
[6] Q&A  (LLM, with state + full transcript in context)
  → atomic claims with citations
  │
  ▼
[7] Verifier  (code checks + LLM judge)
  → supported claims only → final answer, or "The chat doesn't say"
```

---

## 5. What I don't know yet

| What I don't know | How I plan to find out |
|---|---|
| Whether Gemini's structured output mode (returning JSON to a schema) is reliable enough to use for extraction | I'll test it on a few messages manually before wiring up the full extractor. If it fails often, I'll fall back to asking for JSON in the prompt and parsing it myself. |
| Whether 15 messages per extraction window is too big or too small | I'll extract on the real chat and look at how many events come back per window. If the LLM misses things or makes up events at the edges, I'll adjust the window size and overlap. |
| Exactly how to detect date format (DD/MM vs MM/DD) when all dates are small numbers | The methodology describes a resolution ladder. I'll implement it step by step and write an ambiguous-date test file to make sure it outputs "unresolved" rather than guessing. |
| How to handle the judge prompt calling the same model (when only one key is set) without the model just agreeing with its own previous output | I'll make the judge prompt explicitly adversarial — it only sees the claim and the cited messages, not the previous answer, and its job is to find reasons the claim might be wrong. |

---

## 6. Build order

**First slice (smallest thing that works end-to-end):** parser → extractor → one-line answer. Even if the state tracking is not done yet, I want `python run.py --chat data/team_chat.txt --ask "who owns auth?"` to return something with a citation, however rough. This confirms the whole pipe is connected before I invest in the harder parts.

**Then:** add the reducer and state view. The state view is what most of the grading depends on — I need to know it works correctly before I build QA on top of it.

**Then:** proper Q&A with the verifier and abstention.

**Then:** test suite on the gold questions, fixes, synthetic chat, cleanup.

**Why this order:** if the parser is broken, nothing downstream works. If the extractor misreads events, the state will be wrong. I want to find those problems early, before I've built seven layers on top of them. Building the smallest end-to-end version first also gives me a demo at every stage rather than a half-built thing I can't show.

---

## 7. Where I'll use AI, and where I won't

**Where I'll use AI:**

- **Event extraction (Step 2):** reading messages in informal Hinglish and deciding what kind of event they represent — decision, assignment, promise, etc. — is exactly what an LLM is good at. I'll use it here with a carefully written prompt.
- **Grouping subject labels into topics (Step 3):** asking the LLM to cluster ~50 subject labels into broader entity groups. I'll check the output by hand for the sample chat.
- **Answering questions in natural language (Step 6):** generating a coherent answer from structured state data. The LLM writes the prose; the structure it draws from is mine.
- **Claim-level verification judge (Step 7):** a separate LLM prompt (possibly the same model) that reads one claim and its cited messages and decides if the claim is actually supported.

**Where I won't use AI:**

- **Parser (Step 1):** format detection and timestamp parsing are deterministic. Using an LLM to parse timestamps would be unpredictable and slow. I'll write regular expressions and explicit rules.
- **State reduction (Step 4):** the rules for who wins when two decisions conflict, or what makes a task "unassigned", are explicit and need to be auditable. If I let an LLM decide, I can't guarantee the answer will be consistent or traceable. Code makes the rules; LLM just supplies the events.
- **Citation checking (Step 7, Layer 1):** checking that a quoted line actually exists in the file at the right line number is a string lookup, not a language task. Code is cheaper, faster, and 100% reliable here.
- **Test scoring:** I'll compute pass/fail by keyword matching, not by asking an LLM if the answer sounds right. That would be circular.
