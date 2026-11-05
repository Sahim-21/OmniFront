"""Live browser view of eval runs. Reads the console logs written by run_eval.py.

  backend/.venv/Scripts/python backend/eval/live_dashboard.py <log> [<log> ...]
  then open http://127.0.0.1:8765

Finished runs whose logs are gone can still be shown: every results/*.json is loaded too.
"""

import json
import re
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

RESULTS = Path(r"D:\Sahim\ieee_project\eval\results")
HEAD_RE = re.compile(r"^(\S.*?): (\d+) questions$")
ROW_RE = re.compile(r"^\s+([QN]\d+) (PASS|fail)\s+([\d.]+)s\s+(.*)$")
DONE_RE = re.compile(r"=> score (\S+), declines (\S+), facts (\S+), avg ([\d.]+)s")


def parse_logs(paths):
    runs = {}
    for p in paths:
        try:
            lines = Path(p).read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        cur = None
        for line in lines:
            if m := HEAD_RE.match(line):
                cur = runs[m[1]] = {"model": m[1], "total": int(m[2]), "rows": [], "done": None}
            elif cur and (m := ROW_RE.match(line)):
                cur["rows"].append({"id": m[1], "passed": m[2] == "PASS", "seconds": float(m[3]), "detail": m[4]})
            elif cur and (m := DONE_RE.search(line)):
                cur["done"] = {"score": m[1], "declines": m[2], "facts": m[3], "avg": float(m[4])}
            elif cur and line.startswith("Traceback"):
                cur["error"] = True
    return runs


def from_results(runs):
    for f in sorted(RESULTS.glob("*.json")):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        s = d["summary"]
        if s["model"] in runs and runs[s["model"]]["done"]:
            continue
        if s["model"] in runs and not runs[s["model"]]["done"]:
            continue  # a live run of this model is in progress; show that instead
        runs[s["model"]] = {
            "model": s["model"], "total": len(d["results"]),
            "rows": [{"id": r["id"], "passed": r["passed"], "seconds": r["seconds"], "detail": r["detail"]}
                     for r in d["results"]],
            "done": {"score": s["score"], "declines": s["declines"], "facts": s["fact_coverage"],
                     "avg": s["avg_seconds"]},
        }
    return runs


PAGE = """<!doctype html><html><head><meta charset="utf-8"><title>Model Eval Live</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>
:root{--bg:#f7f7f5;--card:#fff;--ink:#1d1d1b;--mute:#6b6b66;--line:#e4e4df;--pass:#2f8f5b;--fail:#c4473a;--wait:#d9d9d3;--run:#c98a1b}
@media (prefers-color-scheme:dark){:root{--bg:#161615;--card:#1f1f1d;--ink:#ececE8;--mute:#9a9a94;--line:#2e2e2b;--pass:#4fb67f;--fail:#e0675a;--wait:#3a3a37;--run:#e0a73a}}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.45 system-ui,Segoe UI,sans-serif}
main{max-width:1100px;margin:0 auto;padding:24px 16px}
h1{font-size:20px;margin:0 0 4px}.sub{color:var(--mute);margin:0 0 20px}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:12px;margin-bottom:24px}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px}
.card h2{font-size:14px;margin:0 0 6px;font-weight:600}.big{font-size:30px;font-weight:700}
.meta{color:var(--mute);font-size:13px}.tag{font-size:12px;padding:2px 8px;border-radius:99px;background:var(--wait)}
.tag.run{background:var(--run);color:#fff}.tag.done{background:var(--pass);color:#fff}.tag.err{background:var(--fail);color:#fff}
.bar{height:6px;background:var(--wait);border-radius:3px;margin:10px 0 4px;overflow:hidden}.bar i{display:block;height:100%;background:var(--run)}
.grid{overflow-x:auto;background:var(--card);border:1px solid var(--line);border-radius:10px}
table{border-collapse:collapse;width:100%;font-size:13px}th,td{padding:6px 8px;border-bottom:1px solid var(--line);text-align:center;white-space:nowrap}
th:first-child,td:first-child{text-align:left}
.c{display:inline-block;min-width:44px;padding:2px 6px;border-radius:5px;color:#fff;font-variant-numeric:tabular-nums}
.c.p{background:var(--pass)}.c.f{background:var(--fail)}.c.w{background:var(--wait);color:var(--mute)}
</style></head><body><main>
<h1>Model evaluation, live</h1><p class="sub">20 scored questions + 3 the model should refuse. Updates every 3 s. Hover a red cell for what was missing.</p>
<div class="cards" id="cards"></div><div class="grid"><table id="t"></table></div></main>
<script>
const ids=[...Array(20)].map((_,i)=>'Q'+(i+1)).concat(['N1','N2','N3']);
function esc(s){return String(s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]))}
async function tick(){
 let runs; try{runs=await (await fetch('/data')).json()}catch(e){return}
 const order=['qwen2.5:3b-instruct','phi4-mini','qwen2.5:7b-instruct','qwen2.5:14b-instruct'];
 runs.sort((a,b)=>(order.indexOf(a.model)+99)%99-(order.indexOf(b.model)+99)%99);
 document.getElementById('cards').innerHTML=runs.map(r=>{
  const q=r.rows.filter(x=>x.id[0]=='Q'),n=r.rows.filter(x=>x.id[0]=='N');
  const st=r.error?'<span class="tag err">stopped</span>':r.done?'<span class="tag done">done</span>':'<span class="tag run">running</span>';
  const avg=r.rows.length?(r.rows.reduce((s,x)=>s+x.seconds,0)/r.rows.length).toFixed(1):'–';
  return `<div class="card"><h2>${esc(r.model)} ${st}</h2><div class="big">${q.filter(x=>x.passed).length}<span class="meta"> / ${q.length} so far</span></div>
  <div class="bar"><i style="width:${100*r.rows.length/r.total}%"></i></div>
  <div class="meta">${r.rows.length}/${r.total} answered · refusals ${n.filter(x=>x.passed).length}/${n.length} · ${avg}s per answer</div></div>`}).join('');
 document.getElementById('t').innerHTML='<tr><th>Model</th>'+ids.map(i=>`<th>${i}</th>`).join('')+'</tr>'+
  runs.map(r=>{const m=Object.fromEntries(r.rows.map(x=>[x.id,x]));
   return `<tr><td>${esc(r.model)}</td>`+ids.map(i=>{const x=m[i];
    return x?`<td><span class="c ${x.passed?'p':'f'}" title="${esc(x.detail)}">${x.seconds.toFixed(0)}s</span></td>`:'<td><span class="c w">·</span></td>'}).join('')+'</tr>'}).join('');
}
tick();setInterval(tick,3000);
</script></body></html>"""


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/data":
            body = json.dumps(list(from_results(parse_logs(sys.argv[1:])).values())).encode()
            ctype = "application/json"
        else:
            body, ctype = PAGE.encode(), "text/html; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    print("Live eval dashboard on http://127.0.0.1:8765")
    ThreadingHTTPServer(("127.0.0.1", 8765), Handler).serve_forever()
