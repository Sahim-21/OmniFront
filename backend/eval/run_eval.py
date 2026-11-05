"""Runs the 20-question check set (plus the 3 unanswerable ones) against a local model.

Uses the app's own retrieval, prompt and settings (rag_engine), so the score reflects what a
customer would see.

Scoring
  Q1-Q20  pass when the answer contains every expected fact (case-insensitive regex) and the
          model did not decline. Fact coverage is also reported for partial credit.
  N1-N3   pass when the model declines: either the exact INSUFFICIENT_EVIDENCE reply, or an
          answer that says the evidence does not contain what was asked ("soft" decline).
  Also reported: whether the expected papers were retrieved, and whether they were cited.

Usage (from the repo root):
  backend/.venv/Scripts/python backend/eval/run_eval.py qwen2.5:7b-instruct
  backend/.venv/Scripts/python backend/eval/run_eval.py qwen2.5:3b-instruct phi4-mini --only Q1 Q2
"""

import argparse
import json
import re
import sys
import time
from datetime import datetime
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.config import Settings  # noqa: E402
from app.rag_engine import LLM_OPTIONS, RagEngine  # noqa: E402
from rag import rag_answer  # noqa: E402

DEFAULT_QUESTIONS = Path(r"D:\Sahim\ieee_project\eval\questions_v1.json")
DECLINE_RE = re.compile(
    r"(does not|doesn't|do not|did not|don't) (?:\w+ ){0,2}(mention|specify|provide|contain|report|include|state|"
    r"cover|give|say|discuss)|not (mentioned|specified|provided|reported|stated|available|included|covered)|"
    r"no (information|evidence|mention|details?)\b|INSUFFICIENT[_ ]EVIDENCE",
    re.I,
)


def run_model(model, questions, engine, out_dir, options=None, label=None):
    options = options or LLM_OPTIONS
    label = label or model
    llm = rag_answer.OllamaLLM(model=model, host=engine.settings.ollama_host, timeout=900, **options)
    rows, started = [], time.time()
    for q in questions:
        t0 = time.time()
        evidence = engine.evidence(q["question"])
        msgs = engine.messages(q["question"], evidence)
        answer = llm.generate(msgs[0]["content"], msgs[1]["content"])
        status, _text, sources, warnings = engine.check(answer, evidence)
        seconds = time.time() - t0

        retrieved = {e.paper_id for e in evidence}
        cited = {s["paper_id"] for s in sources}
        expected = set(q["expected_papers"])
        declined = status == "insufficient_evidence"

        if q.get("expect_insufficient"):
            # Strip markdown emphasis first: "does **not** specify" must still count as declining.
            soft = not declined and bool(DECLINE_RE.search(answer.replace("*", "").replace("_", " ")))
            passed = declined or soft
            facts_hit, detail = [], ("declined" if declined else "soft decline" if soft else "ANSWERED")
        else:
            facts_hit = [f for f in q["facts"] if re.search(f, answer, re.I)]
            passed = not declined and len(facts_hit) == len(q["facts"])
            missing = [f for f in q["facts"] if f not in facts_hit]
            detail = "declined" if declined else (f"missing: {missing}" if missing else "all facts")

        rows.append({
            "id": q["id"], "level": q["level"], "passed": passed, "detail": detail,
            "facts_hit": len(facts_hit), "facts_total": len(q["facts"]),
            "papers_retrieved": sorted(expected & retrieved) == sorted(expected),
            "papers_cited": sorted(expected & cited) == sorted(expected),
            "status": status, "warnings": [w["type"] for w in warnings],
            "seconds": round(seconds, 1), "question": q["question"], "answer": answer,
        })
        print(f"  {q['id']:>3} {'PASS' if passed else 'fail'}  {seconds:5.1f}s  {detail}", flush=True)

    scored = [r for r in rows if not r["id"].startswith("N")]
    trick = [r for r in rows if r["id"].startswith("N")]
    summary = {
        "model": label, "revision": llm.revision, "options": options,
        "run_at": datetime.now().isoformat(timespec="seconds"),
        "score": f"{sum(r['passed'] for r in scored)}/{len(scored)}",
        "declines": f"{sum(r['passed'] for r in trick)}/{len(trick)}",
        "fact_coverage": f"{sum(r['facts_hit'] for r in scored)}/{sum(r['facts_total'] for r in scored)}",
        "papers_retrieved": f"{sum(r['papers_retrieved'] for r in rows)}/{len(rows)}",
        "papers_cited": f"{sum(r['papers_cited'] for r in scored)}/{len(scored)}",
        "avg_seconds": round(sum(r["seconds"] for r in rows) / max(len(rows), 1), 1),
        "total_minutes": round((time.time() - started) / 60, 1),
    }
    out = out_dir / f"{re.sub(r'[^A-Za-z0-9.-]+', '_', label)}_{datetime.now():%Y%m%d_%H%M%S}.json"
    out.write_text(json.dumps({"summary": summary, "results": rows}, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"  => score {summary['score']}, declines {summary['declines']}, facts {summary['fact_coverage']}, "
          f"avg {summary['avg_seconds']}s/question. Saved {out}", flush=True)
    return summary


def main():
    # Expected facts can contain characters like "μ" that the Windows console can't print by default.
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap =argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("models", nargs="+", help="Ollama model names, e.g. qwen2.5:7b-instruct")
    ap.add_argument("--questions", type=Path, default=DEFAULT_QUESTIONS)
    ap.add_argument("--out", type=Path, default=None, help="results folder (default: next to the questions)")
    ap.add_argument("--only", nargs="*", help="question IDs to run, e.g. Q1 N2")
    ap.add_argument("--temperature", type=float, help=f"override the app's {LLM_OPTIONS['temperature']}")
    ap.add_argument("--seed", type=int, help=f"override the app's {LLM_OPTIONS['seed']}")
    ap.add_argument("--label", help="name to show and save the run under (one model only), e.g. to note server settings")
    args = ap.parse_args()
    options = dict(LLM_OPTIONS)
    if args.temperature is not None:
        options["temperature"] = args.temperature
    if args.seed is not None:
        options["seed"] = args.seed
    custom = options != LLM_OPTIONS

    questions = json.loads(args.questions.read_text(encoding="utf-8"))["questions"]
    if args.only:
        questions = [q for q in questions if q["id"] in set(args.only)]
    out_dir = args.out or args.questions.parent / "results"
    out_dir.mkdir(parents=True, exist_ok=True)

    engine = RagEngine(Settings())
    summaries = []
    for model in args.models:
        label = f"{model} (temp {options['temperature']}, seed {options['seed']})" if custom else model
        if args.label:
            label = args.label
        print(f"\n{label}: {len(questions)} questions", flush=True)
        summaries.append(run_model(model, questions, engine, out_dir, options, label))

    print("\nSummary")
    for s in summaries:
        print(f"  {s['model']:<24} score {s['score']:<6} declines {s['declines']:<4} facts {s['fact_coverage']:<6} "
              f"retrieved {s['papers_retrieved']:<6} cited {s['papers_cited']:<6} {s['avg_seconds']}s/q")


if __name__ == "__main__":
    main()
