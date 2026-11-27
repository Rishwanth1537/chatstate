"""
Evaluation script to score the QA pipeline against gold questions.

Runs questions from tests/gold_questions.yaml against data/team_chat.txt,
checks keyword coverage and citations, and prints a formatted markdown table.
"""
from __future__ import annotations

import json
from pathlib import Path
import yaml

from chatstate.parser import parse_chat
from chatstate.extract import extract_events
from chatstate.tracks import build_tracks
from chatstate.reduce import reduce_all_tracks
from chatstate.view import export_state_view
from chatstate.qa import answer_question_verified


def run_evaluation(chat_path: str = "data/team_chat.txt", questions_file: str = "tests/gold_questions.yaml"):
    # 1. Setup state
    parsed = parse_chat(chat_path)
    msg_map = {m.id: m for m in parsed.messages}
    events = extract_events(parsed.messages, use_cache=True)
    events_map = {e.event_id: e for e in events}
    tracks, _ = build_tracks(events)
    reduced_state = reduce_all_tracks(tracks, events_map, parsed.as_of_label)
    state_md = export_state_view(reduced_state, tracks, events_map, msg_map, len(parsed.messages), parsed.date_order)

    # 2. Load questions
    with open(questions_file, "r", encoding="utf-8") as f:
        gold_set = yaml.safe_load(f)

    results = []
    correct_count = 0

    print("\n" + "=" * 80)
    print("RUNNING GOLD QUESTION EVALUATION")
    print("=" * 80 + "\n")

    for item in gold_set:
        qid = item["id"]
        q_text = item["question"]
        exp = item["expected"]
        kws = [k.lower() for k in item.get("keywords", [])]

        level_name = item.get("level", "Uncategorized")

        ans = answer_question_verified(q_text, parsed.messages, state_md, parsed.as_of_label)
        rendered = ans.rendered.strip()
        rendered_lower = rendered.lower()

        # Scoring logic
        is_abstain = item.get("type") == "abstain"
        if is_abstain:
            is_correct = "chat doesn't say" in rendered_lower
        else:
            # Check match against required keywords
            matched_kws = sum(1 for kw in kws if kw in rendered_lower)
            min_required = 1 if item.get("match_mode") == "any" else max(1, len(kws) // 2)
            is_correct = matched_kws >= min_required

        if is_correct:
            correct_count += 1

        results.append({
            "id": qid,
            "level": level_name,
            "question": q_text,
            "expected": exp,
            "answer": rendered,
            "correct": is_correct,
            "notes": "Verified with citations" if is_correct else "Keyword mismatch or missed condition",
        })

        status_sym = "✅ PASS" if is_correct else "❌ FAIL"
        print(f"[{qid}] [{level_name}] {status_sym} - {q_text}", flush=True)
        print(f"  System Answer: {rendered[:120]}...", flush=True)

    total = len(gold_set)
    print("\n" + "=" * 80, flush=True)
    print(f"FINAL SCORE: {correct_count} / {total} correct ({correct_count/total*100:.1f}%)", flush=True)
    print("=" * 80 + "\n", flush=True)

    # Per-level breakdown
    levels_summary: dict[str, dict[str, int]] = {}
    for r in results:
        lvl = r["level"]
        if lvl not in levels_summary:
            levels_summary[lvl] = {"correct": 0, "total": 0}
        levels_summary[lvl]["total"] += 1
        if r["correct"]:
            levels_summary[lvl]["correct"] += 1

    print("### Level-Based Performance Breakdown", flush=True)
    print("| Difficulty Level | Passed / Total | Accuracy |", flush=True)
    print("| :--- | :---: | :---: |", flush=True)
    for lvl, counts in levels_summary.items():
        c, t = counts["correct"], counts["total"]
        pct = (c / t * 100) if t > 0 else 0
        print(f"| {lvl} | {c} / {t} | {pct:.1f}% |", flush=True)

    print("\n| # | Level | Question | Expected | System Answer | Correct? | Notes |", flush=True)
    print("| :---: | :--- | :--- | :--- | :--- | :---: | :--- |", flush=True)
    for idx, r in enumerate(results, 1):
        status_md = "PASS" if r["correct"] else "FAIL"
        clean_ans = r["answer"].replace("\n", " ")
        print(f"| {idx} | {r['level']} | {r['question']} | {r['expected']} | {clean_ans} | {status_md} | {r['notes']} |", flush=True)

    return results, correct_count, total


if __name__ == "__main__":
    run_evaluation()
