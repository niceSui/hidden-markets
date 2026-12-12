"""Preserve raw candidates; conservative triage only. Never sum contract values."""
import collections, datetime as dt, json, pathlib, re
from collect_contracts import dedup
root=pathlib.Path("history-input")
out=pathlib.Path("history-review");out.mkdir(exist_ok=True)
expected={str(dt.date(2026,9,12)+dt.timedelta(days=7*i)) for i in range(12)}
summaries=[];rows=[];complete=set();errors=[]
for d in sorted(root.glob("contracts-*")):
    try:
        s=json.loads((d/"summary.json").read_text());r=json.loads((d/"candidates.json").read_text())
        name=d.name.removeprefix("contracts-")
        assert name in expected and s["from_date"][:10]==name
        assert len(r)==s["candidate_count"]
        assert all(isinstance(x["amount_gbp"],(int,float)) and x["amount_gbp"]>0 for x in r)
        summaries.append(s)
        if not s["error"] and s["pagination_exhausted"] and s["unique_release_count"]>0:
            complete.add(name);rows.extend(r)
        else:errors.append(name+": incomplete")
    except Exception as e:errors.append(d.name+": "+str(e))
rows=dedup(rows)
counts=collections.Counter((r["ocid"],r["amount_gbp"]) for r in rows)
def flags(r):
    f=[]
    if re.search(r"\bframework\b|\bdynamic purchasing system\b|\bdynamic market\b",r["title"],re.I):f.append("framework_or_umbrella_title")
    if counts[(r["ocid"],r["amount_gbp"])]>1:f.append("repeated_amount_same_ocid")
    if r["amount_gbp"]>=10_000_000:f.append("large_amount_requires_manual_check")
    if not re.search(r"\b(software|saas|platform|application|database|licen[cs]e|subscription|transcription|system)\b",r["title"],re.I):f.append("weak_title_match")
    return f
for r in rows:r["review_flags"]=flags(r)
# Review queue keeps one example per OCID/title/buyer, not a definitive dedup of contracts.
queue={}
for r in rows:
    if any(f in r["review_flags"] for f in ("framework_or_umbrella_title","repeated_amount_same_ocid")):continue
    k=(r["ocid"],r["title"].casefold(),r["buyer"].casefold())
    if k not in queue or str(r["release_date"])>str(queue[k]["release_date"]):queue[k]=r
review=sorted(queue.values(),key=lambda r:(r["title"].casefold(),r["buyer"].casefold()))
summary={"expected_windows":sorted(expected),"complete_windows":sorted(complete),"missing_or_incomplete":sorted(expected-complete),"errors":errors,"source_update_counts_sum_not_deduplicated_across_windows":sum(s["unique_release_count"] for s in summaries if s["from_date"][:10] in complete),"deduplicated_candidate_rows":len(rows),"review_queue_rows":len(review),"flag_counts":dict(collections.Counter(f for r in rows for f in r["review_flags"])),"limits":["Historical 12 weeks only; the previously completed Dec 5–11 week remains separate.","No market-size or spend totals. Review flags are heuristic, not validated classification. Unflagged records can still contain framework values, hardware or reissues.","Only complete source windows included in the queue; raw per-window artifacts retained."]}
for name,obj in [("summary.json",summary),("all_candidates.json",rows),("review_queue.json",review),("window_summaries.json",summaries)]:
    (out/name).write_text(json.dumps(obj,ensure_ascii=False,indent=2)+"\n")
print(json.dumps(summary,ensure_ascii=False))
if complete!=expected:raise SystemExit("Historical coverage incomplete; do not claim full window.")
