"""Builds the model evaluation report (HTML, then PDF via Microsoft Edge) from saved eval results.

  backend/.venv/Scripts/python backend/eval/make_report.py [--results DIR] [--pdf FILE]

Scores come from the results/*.json files written by run_eval.py. Memory, size and licence
figures, and the two runs that were stopped early, were measured by hand on the test PC
(3 Nov 2026) and are listed below; update them if the models are re-measured.
"""

import argparse
import ast
import html
import json
import re
import subprocess
import sys
from pathlib import Path

DEFAULT_RESULTS = Path(r"D:\Sahim\ieee_project\eval\results")
DEFAULT_PDF = Path(r"D:\Sahim\ieee_project\eval\OmniFront_model_evaluation_2026-11-03.pdf")

# (display name, tier, result label in the JSON, which run if several: 0 first, -1 latest)
MAIN = [
    ("Qwen 2.5 14B", "High", "qwen2.5:14b-instruct", -1),
    ("Qwen 2.5 7B", "Medium", "qwen2.5:7b-instruct", -1),
    ("Ministral 3 3B", "Low (chosen)", "ministral-3:3b", -1),
    ("Phi-4-mini", "Low (alternative)", "phi4-mini", -1),
    ("Llama 3.2 3B", "Low candidate", "llama3.2:3b", -1),
    ("Granite 3.3 2B", "Low candidate", "granite3.3:2b", -1),
    ("Qwen 2.5 3B", "Low (replaced)", "qwen2.5:3b-instruct", 0),
]
SHOW_MISSES = {"Qwen 2.5 14B", "Qwen 2.5 7B", "Phi-4-mini", "Ministral 3 3B", "Llama 3.2 3B"}

# name, parameters, download GB, memory while answering GB (8,192 context, measured), licence, can be sold
SIZES = [
    ("Qwen 2.5 3B", "3.1 B", "1.9", "2.4", "Qwen Research Licence", "No (non-commercial only)"),
    ("Granite 3.3 2B", "2.5 B", "1.5", "2.4", "Apache 2.0", "Yes"),
    ("Llama 3.2 3B", "3.2 B", "2.0", "3.1", "Llama 3.2 Community", "Yes, with conditions*"),
    ("Ministral 3 3B", "3.8 B", "3.0", "3.3", "Apache 2.0", "Yes"),
    ("Phi-4-mini", "3.8 B", "2.5", "3.7", "MIT", "Yes"),
    ("Qwen 2.5 7B", "7.6 B", "4.7", "5.5", "Apache 2.0", "Yes"),
    ("Qwen 2.5 14B", "14.8 B", "9.0", "10", "Apache 2.0", "Yes"),
]

# Shrinking experiments. Score is a result label, or fixed text for runs stopped early.
SHRINK = [
    ("Phi-4-mini 4-bit (as shipped by Ollama)", "3.74", "phi4-mini", None),
    ("Phi-4-mini 3-bit (Q3_K_M)", "3.36", "Phi-4-mini 3-bit", None),
    ("Phi-4-mini 3-bit + compressed memory", "2.86", None, ("8 of 17 before stopping", "~33")),
    ("Ministral 3 3B 4-bit (as shipped by Ollama)", "3.27", "ministral-3:3b", None),
    ("Ministral 3 3B 3-bit text-only + compressed memory", "2.44", None, ("10 of 10 before stopping", "~39")),
    ("Qwen 2.5 3B, for reference", "2.42", "qwen2.5:3b-instruct", None),
]

CSS = """
@page { size: A4; margin: 16mm 14mm; }
body { font: 10.5pt/1.45 "Segoe UI", Arial, sans-serif; color:#1d1d1b; margin:0 }
h1 { font-size: 21pt; margin: 0 0 2px } h2 { font-size: 13.5pt; margin: 22px 0 8px; border-bottom: 2px solid #1d1d1b; padding-bottom: 3px }
.sub { color:#666; margin: 0 0 14px }
.box { background:#f3f6f1; border-left: 4px solid #2f8f5b; padding: 10px 14px; margin: 10px 0 }
.warn { background:#fbf1ef; border-left-color:#c4473a }
table { border-collapse: collapse; width: 100%; margin: 6px 0; page-break-inside: avoid }
th, td { border-bottom: 1px solid #ddd; padding: 5px 7px; text-align: left; vertical-align: top }
th { background:#f2f2ef; font-weight: 600; font-size: 9.5pt }
.num { text-align: right; white-space: nowrap }
.bar { height: 5px; background:#e6e6e1; border-radius: 3px; margin-top: 3px } .bar i { display:block; height:100%; background:#2f8f5b; border-radius:3px }
.ok { color:#2f8f5b; font-weight:600 } .bad { color:#c4473a; font-weight:600 }
.mx td, .mx th { text-align:center; padding: 3px 2px; font-size: 8.5pt } .mx td.lbl { text-align:left; white-space:nowrap; font-weight:600 }
.mx td.p { background:#dff0e5; color:#2f8f5b } .mx td.f { background:#f8dfdb; color:#c4473a; font-weight:700 }
.small { font-size: 9pt; color:#555 } code { background:#f2f2ef; padding:1px 4px; border-radius:3px }
ul { margin: 4px 0; padding-left: 20px } .pb { page-break-before: always }
tr.chosen td { background:#f3f6f1 }
"""


def e(s):
    return html.escape(str(s))


def plain(pattern):
    """A fact regex as readable words: first alternative, regex syntax removed."""
    first = pattern.split("|")[0]
    first = first.replace("\\b", "").replace("\\s*", " ").replace("\\s?", " ").replace("\\.", ".")
    first = re.sub(r"\[[^\]]*\]", lambda m: m[0][1], first)
    first = re.sub(r"[()?:\\]|,\?", "", first)
    return re.sub(r"\s+", " ", first).strip()


def readable(detail):
    if detail.startswith("missing: "):
        return "Left out: " + ", ".join(plain(p) for p in ast.literal_eval(detail[len("missing: "):]))
    if detail == "declined":
        return "Said the papers don't contain enough evidence"
    return detail


def build(results_dir, questions):
    runs = [json.loads(f.read_text(encoding="utf-8")) for f in sorted(results_dir.glob("*.json"))]

    def find(label, idx=-1):
        return [r for r in runs if r["summary"]["model"] == label][idx]

    main = [(n, t, find(label, i)) for n, t, label, i in MAIN]

    rows_main = ""
    for name, tier, d in main:
        s = d["summary"]
        sc, tot = map(int, s["score"].split("/"))
        rows_main += (f"<tr class='{'chosen' if 'chosen' in tier else ''}'><td><b>{e(name)}</b></td><td>{e(tier)}</td>"
                      f"<td class='num'><b>{sc}/{tot}</b><div class='bar'><i style='width:{100*sc/tot:.0f}%'></i></div></td>"
                      f"<td class='num'>{e(s['declines'])}</td><td class='num'>{e(s['fact_coverage'])}</td>"
                      f"<td class='num'>{e(s['papers_cited'])}</td><td class='num'>{s['avg_seconds']:.0f} s</td></tr>")

    rows_size = "".join(
        f"<tr class='{'chosen' if n == 'Ministral 3 3B' else ''}'><td><b>{e(n)}</b></td><td class='num'>{p}</td>"
        f"<td class='num'>{dl} GB</td><td class='num'>{ram} GB</td><td>{e(lic)}</td>"
        f"<td class='{'ok' if ok.startswith('Yes') else 'bad'}'>{e(ok)}</td></tr>"
        for n, p, dl, ram, lic, ok in SIZES)

    rows_shrink = ""
    for name, mem, label, fixed in SHRINK:
        if label:
            s = find(label, 0 if label == "qwen2.5:3b-instruct" else -1)["summary"]
            score, secs = f"{s['score']} (trick Qs {s['declines']})", f"{s['avg_seconds']:.0f}"
        else:
            score, secs = fixed
        rows_shrink += f"<tr><td>{e(name)}</td><td class='num'>{mem} GB</td><td class='num'>{e(score)}</td><td class='num'>{secs} s</td></tr>"

    ids = [q["id"] for q in questions]
    matrix = ""
    for name, _tier, d in main:
        byid = {r["id"]: r for r in d["results"]}
        matrix += f"<tr><td class='lbl'>{e(name)}</td>" + "".join(
            f"<td class='{'p' if byid[i]['passed'] else 'f'}'>{'✓' if byid[i]['passed'] else '✗'}</td>" for i in ids) + "</tr>"

    three_b = [r for r in runs if r["summary"]["model"].startswith("qwen2.5:3b")]
    rows_3b = ""
    for n, d in enumerate(three_b, 1):
        s, o = d["summary"], d["summary"]["options"]
        short = sum(1 for r in d["results"] if not r["id"].startswith("N") and len(r["answer"].strip()) < 40)
        rows_3b += (f"<tr><td>Run {n}</td><td class='num'>{o['temperature']}</td><td class='num'>{o['seed']}</td>"
                    f"<td class='num'><b>{e(s['score'])}</b></td><td class='num'>{short}/20</td><td class='num'>{e(s['declines'])}</td></tr>")
    sample = next(r for r in three_b[0]["results"] if r["id"] == "Q1")["answer"]

    misses = "".join(
        f"<tr><td>{e(name)}</td><td>{e(r['id'])}</td><td>{e(readable(r['detail']))}</td></tr>"
        for name, _t, d in main if name in SHOW_MISSES for r in d["results"] if not r["passed"])

    qlist = "".join(f"<tr><td><b>{e(q['id'])}</b></td><td>{e(q['level'])}</td><td>{e(q['question'])}</td></tr>"
                    for q in questions)

    return f"""<!doctype html><html><head><meta charset="utf-8"><title>OmniFront Model Evaluation</title><style>{CSS}</style></head><body>
<h1>OmniFront model evaluation</h1>
<p class="sub">Phase 6 · 3 November 2026 · test PC with 63 GB RAM, CPU only · 20-question IEEE check set + 3 unanswerable questions</p>

<div class="box"><b>Decision:</b> the low tier is now <b>Ministral 3 3B (4-bit)</b>, replacing Qwen 2.5 3B. Ministral scored 18/20, refused
every trick question, answers in about 18 seconds, uses 3.3 GB of memory and is Apache 2.0-licensed. It was chosen over Phi-4-mini
(17/20, ~15 s, 3.7 GB, MIT) mainly for its lower memory use on 8 GB laptops; Phi-4-mini remains the tested alternative. Qwen 2.5 3B scored
2–7/20 and its licence allows non-commercial use only. Medium (Qwen 2.5 7B) and high (Qwen 2.5 14B) are unchanged.</div>

<h2>Low tier: Ministral 3 3B vs Phi-4-mini</h2>
<table><tr><th></th><th class="num">Ministral 3 3B (chosen)</th><th class="num">Phi-4-mini</th></tr>
<tr><td>Score · easy / medium / hard</td><td class="num">18/20 · 5/5 · 9/10 · 4/5</td><td class="num">17/20 · 5/5 · 8/10 · 4/5</td></tr>
<tr><td>Trick questions refused · facts found</td><td class="num">3/3 · 54/59</td><td class="num">3/3 · 53/59</td></tr>
<tr><td>Time per answer (typical · slowest)</td><td class="num">18 s · 35 s</td><td class="num">14 s · 26 s</td></tr>
<tr><td>Average answer length</td><td class="num">~750 characters</td><td class="num">~500 characters</td></tr>
<tr><td>Memory while answering · download</td><td class="num"><b>3.27 GB</b> · 3.0 GB</td><td class="num">3.74 GB · 2.5 GB</td></tr>
<tr><td>Answers that broke the app's format</td><td class="num">1 (Q20)</td><td class="num">0</td></tr>
<tr><td>Licence</td><td class="num">Apache 2.0</td><td class="num">MIT</td></tr></table>
<p class="small">Questions missed: Ministral Q10 (left out the alarm) and Q20; Phi-4-mini Q6 (left out recovery), Q11 (left out 25 electrons) and Q20.
On Q20, Ministral put "INSUFFICIENT_EVIDENCE" at the end of its reply instead of the start, so the app showed that text with a "no citations"
warning. Fixed in the app the same day: an uncited reply whose last line gives the code now shows the clean "not enough evidence" message.
One run each; a one-question difference is within normal variation.</p>

<h2>1. Results</h2>
<table><tr><th>Model</th><th>Tier</th><th class="num">Score (of 20)</th><th class="num">Refused trick Qs</th><th class="num">Facts found</th><th class="num">Cited right paper</th><th class="num">Time / answer</th></tr>
{rows_main}</table>
<p class="small">Score: an answer passes when it contains every expected fact (number, model name, etc.). Trick questions (N1–N3) ask about things the papers
don't contain; the model passes by declining. "Cited right paper": the answer cites every paper the question is about. Times are on this PC's CPU.</p>

<h2>2. Size, memory and licence</h2>
<table><tr><th>Model</th><th class="num">Parameters</th><th class="num">Download</th><th class="num">Memory while answering</th><th>Licence</th><th>Can be sold</th></tr>
{rows_size}</table>
<p class="small">All are 4-bit (Q4_K_M) builds from Ollama; memory measured with the app's 8,192-token context. The search model (nomic-embed-text,
0.39 GB in memory) runs alongside any of them. * Llama 3.2: commercial use allowed, but the product must show "Built with Llama" and follow Meta's
acceptable-use policy.</p>

<h2>3. Question by question</h2>
<table class="mx"><tr><th></th>{''.join(f'<th>{i}</th>' for i in ids)}</tr>{matrix}</table>
<p class="small">✓ pass · ✗ fail. Q1–Q5 easy, Q6–Q15 medium, Q16–Q20 hard (two papers), N1–N3 unanswerable.</p>

<h2 class="pb">4. Can the low tier be made smaller?</h2>
<p>Two ways to cut memory were tried: 3-bit weights instead of 4-bit, and Ollama's compressed working memory (KV cache stored at 8 bits).</p>
<table><tr><th>Build</th><th class="num">Memory</th><th class="num">Score</th><th class="num">Time / answer</th></tr>{rows_shrink}</table>
<div class="box warn">Neither is worth it. 3-bit Phi-4-mini saved 0.4 GB but fell from 17/20 to 9/20: it wrongly said the evidence was missing and put
its refusal code where the app can't detect it. Compressed working memory saved another 0.5 GB but roughly doubled the time per answer on a CPU.
Two runs were stopped early once the trend was clear.</div>

<h2>5. Why Qwen 2.5 3B was replaced</h2>
<p>The 3B was run four times, including two runs with different randomness settings, to make sure the low score was not bad luck.</p>
<table><tr><th>Run</th><th class="num">Temperature</th><th class="num">Seed</th><th class="num">Score</th><th class="num">Citation-only replies</th><th class="num">Refused trick Qs</th></tr>{rows_3b}</table>
<div class="box warn">In every run, 10–14 of 20 answers were only a citation tag with no answer, e.g. Q1 → <code>{e(sample)}</code>.
Its licence (Qwen Research Licence) also allows non-commercial use only.</div>

<h2>6. What the better models missed</h2>
<table><tr><th>Model</th><th>Question</th><th>Problem</th></tr>{misses}</table>
<p class="small">Q20 is mostly a search issue: the search does not find the chest X-ray paper for this two-paper question. Llama 3.2 3B's N3 failure is
serious: asked which hospital's records trained the femtocell traffic model (none did), it named a hospital from a different paper. Granite 3.3 2B
is not listed: it replied "not enough evidence" on 17 of 23 questions.</p>

<h2>7. How the test was run</h2>
<ul>
<li>Same pipeline the app uses: search all 73 papers (hybrid search, top 6 passages, max 3 per paper, abstracts), the app's answer prompt,
temperature 0, seed 42, 8,192-token context. No paper pre-selection ("open" mode).</li>
<li>Code, index and questions are identical to the colleagues' <code>ieee_project</code> (checked file by file). Their own open-mode result for the 7B
was 16/20 with 3/3 refusals, the same as this run. Their published 17/20 was with papers pre-selected.</li>
<li>Scripts: <code>backend/eval/run_eval.py</code> (eval), <code>live_dashboard.py</code> (live view), <code>make_report.py</code> (this report).
Full answers: <code>D:\\Sahim\\ieee_project\\eval\\results\\</code>.</li>
<li>Limits: string matching checks that key facts are present, not that the whole answer is right; read the saved answers for detail.
Speeds are CPU-only on a fast PC; a budget 8 GB laptop may be 2–3× slower.</li>
</ul>

<h2>Appendix: the questions</h2>
<table>{qlist}</table>
</body></html>"""


def find_edge():
    for p in (Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
              Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe")):
        if p.is_file():
            return p
    return None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--results", type=Path, default=DEFAULT_RESULTS)
    ap.add_argument("--questions", type=Path, default=DEFAULT_RESULTS.parent / "questions_v1.json")
    ap.add_argument("--pdf", type=Path, default=DEFAULT_PDF)
    args = ap.parse_args()

    questions = json.loads(args.questions.read_text(encoding="utf-8"))["questions"]
    page = build(args.results, questions)
    html_path = args.pdf.with_suffix(".html")
    html_path.write_text(page, encoding="utf-8")
    print("wrote", html_path)

    edge = find_edge()
    if not edge:
        sys.exit("Microsoft Edge not found; open the HTML file and print it to PDF instead.")
    subprocess.run([str(edge), "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
                    f"--print-to-pdf={args.pdf}", html_path.resolve().as_uri()], check=True, capture_output=True)
    print("wrote", args.pdf)


if __name__ == "__main__":
    main()
