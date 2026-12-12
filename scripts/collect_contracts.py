"""Bounded FTS OCDS research pilot; no publication, no secrets, no paid APIs."""
import argparse, collections, datetime as dt, hashlib, json, math, pathlib, re, time
from urllib.parse import urlencode, urljoin, urlsplit
from urllib.request import Request, urlopen

BASE = "https://www.find-tender.service.gov.uk/api/1.0/ocdsReleasePackages"
GROUPS = {
 "cemetery": r"cemeter|cremator|bereavement",
 "tree-management": r"arboricultur|tree management|tree inventory|tree survey",
 "drainage": r"gully|gullies|drainage|flood risk",
 "playground-inspection": r"playground|play area",
 "building-safety": r"building safety|fire safety|asbestos",
 "social-care": r"social care|social work|childrens services|children.s services",
 "legal-case-management": r"legal (?:and hr )?case management|legal services case management",
 "voice-documentation": r"transcri|ambient voice|dictation|speech recognition",
 "museum-collections": r"museum|collections management|archive management",
 "waste-management": r"waste collection|waste management|recycling",
 "housing-inspection": r"housing inspection|housing management|property inspection",
 "parking": r"parking|traffic enforcement",
 "regulatory-licensing": r"licensing management|licensing system|licensing software|street naming|address management",
 "school-operations": r"school meal|school transport|send transport|holiday activity",
 "asset-inspection": r"asset management|asset inspection|fleet management|vehicle fuel management",
}
SOFTWARE = re.compile(r"\b(software|saas|platform|system|application|digital|database|licen[cs]e|subscription|transcription)\b", re.I)
def clean(x):
    return re.sub(r"\s+", " ", x).strip() if isinstance(x, str) else ""
def amount(obj):
    v = obj.get("value") or {}
    n = v.get("amount")
    if v.get("currency") == "GBP" and isinstance(n, (int,float)) and not isinstance(n,bool) and math.isfinite(n) and n > 0:
        return n
    return None
def codes(t):
    cs = [t.get("classification") or {}] + (t.get("additionalClassifications") or [])
    for item in t.get("items") or []:
        cs += [item.get("classification") or {}] + (item.get("additionalClassifications") or [])
    return sorted({str(c.get("id")) for c in cs if str(c.get("scheme","")).upper()=="CPV" and c.get("id")})
def parse(r):
    t = r.get("tender") or {}
    title = clean(t.get("title"))
    desc = clean(t.get("description"))
    cpv = codes(t)
    if not (SOFTWARE.search(title) or any(c.startswith(("48","7226","7221")) for c in cpv)): return []
    # Conservative, explicit text matches; these are leads, not verified market taxonomy.
    groups = [g for g,p in GROUPS.items() if re.search(p, title, re.I)]
    # Retain unclassified software candidates: known niches are not the discovery universe.
    rid, ocid = str(r.get("id","")), str(r.get("ocid",""))
    if not re.fullmatch(r"\d{6}-\d{4}",rid) or not ocid: return []
    parties = {str(p.get("id")):p for p in r.get("parties") or []}
    buyer = r.get("buyer") or {}
    buyer_name = clean(buyer.get("name")) or clean(parties.get(str(buyer.get("id")),{}).get("name"))
    if not buyer_name: return []
    awards = {str(a.get("id")):a for a in r.get("awards") or []}
    out = []
    def add(obj, aw, kind):
        n = amount(obj)
        suppliers = sorted({clean(s.get("name")) or clean(parties.get(str(s.get("id")),{}).get("name")) for s in aw.get("suppliers") or []} - {""})
        ident = str(obj.get("id",""))
        if n is None or not suppliers or not ident: return
        period = obj.get("period") or obj.get("contractPeriod") or {}
        out.append(dict(ocid=ocid,release_id=rid,release_date=r.get("date"),record_id=ident,
            award_id=str(aw.get("id","")),stage=kind,status=obj.get("status"),title=title,
            buyer=buyer_name,suppliers=suppliers,amount_gbp=n,vat_basis="not normalized",
            start=period.get("startDate"),end=period.get("endDate"),signed=obj.get("dateSigned"),
            method=t.get("procurementMethod"),method_detail=t.get("procurementMethodDetails"),
            cpv=cpv,market_hints=groups,source="https://www.find-tender.service.gov.uk/Notice/"+rid))
    for c in r.get("contracts") or []:
        if c.get("status") in ("active","terminated","complete") and c.get("dateSigned"):
            add(c,awards.get(str(c.get("awardID")),{}),"signed_contract")
    for aw in awards.values():
        if aw.get("status") == "active": add(aw,aw,"active_award")
    return out
def dedup(rows):
    latest={}
    for row in rows:
        key=(row["ocid"],row["stage"],row["record_id"])
        if key not in latest or str(row["release_date"]) > str(latest[key]["release_date"]):
            latest[key]=row
    signed={(r["ocid"],r["award_id"]) for r in latest.values() if r["stage"]=="signed_contract" and r["award_id"]}
    return sorted((r for r in latest.values() if r["stage"]!="active_award" or (r["ocid"],r["award_id"]) not in signed),key=lambda r:(r["ocid"],r["stage"],r["record_id"]))
def self_test():
    r={"id":"000001-2026","ocid":"test","date":"2026-12-10","buyer":{"name":"Council"},"tender":{"title":"Cemetery management software"},"awards":[{"id":"a","status":"active","value":{"amount":10,"currency":"GBP"},"suppliers":[{"name":"Vendor"}]}],"contracts":[{"id":"c","awardID":"a","status":"active","dateSigned":"2026-12-01","value":{"amount":12,"currency":"GBP"}}]}
    assert len(parse(r))==2
    assert len(dedup(parse(r)*2))==1 and dedup(parse(r))[0]["amount_gbp"]==12
    r["contracts"]=[];r["awards"][0]["status"]="pending"
    assert not parse(r)
    r["awards"][0]["status"]="active";r["awards"][0]["value"]["currency"]="USD"
    assert not parse(r)
    r["awards"][0]["value"]["currency"]="GBP";r["tender"]["title"]="Cemetery landscaping"
    assert not parse(r)
    r["tender"]["title"]="Legal Case Management System"
    assert parse(r)[0]["market_hints"]==["legal-case-management"]
    r["tender"]["title"]="OpenHR subscription"
    assert parse(r)[0]["market_hints"]==[]
    r["tender"]["title"]="Unknown specialist software"
    assert parse(r) and parse(r)[0]["market_hints"]==[]
    print("self-test passed: signed vs award, duplicate, pending, currency, non-software and false-category exclusions; retain unknown niches")
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--self-test",action="store_true")
    p.add_argument("--from-date",default="2026-12-05T00:00:00")
    p.add_argument("--to-date",default="2026-12-11T23:59:59")
    p.add_argument("--max-pages",type=int,default=40)
    p.add_argument("--out",default="research-output")
    args=p.parse_args()
    self_test()
    if args.self_test:return
    if not 1<=args.max_pages<=50: raise ValueError("bounded max pages 1..50")
    out=pathlib.Path(args.out);out.mkdir(exist_ok=True)
    url=BASE+"?"+urlencode(dict(updatedFrom=args.from_date,updatedTo=args.to_date,limit=100))
    seen_urls=set();seen_releases=set();rows=[];pages=[];error=None;exhausted=False
    for i in range(args.max_pages):
        try:
            u=urlsplit(url)
            if u.scheme!="https" or u.netloc!="www.find-tender.service.gov.uk" or u.path!="/api/1.0/ocdsReleasePackages" or url in seen_urls: raise ValueError("unexpected or repeated pagination URL")
            seen_urls.add(url)
            with urlopen(Request(url,headers={"Accept":"application/json","User-Agent":"HiddenMarketsResearch/0.1"}),timeout=35) as resp:
                raw=resp.read(25_000_001)
                if len(raw)>25_000_000:raise ValueError("response exceeds cap")
            pkg=json.loads(raw); releases=pkg.get("releases")
            if not isinstance(releases,list):raise ValueError("invalid release package")
            pages.append(dict(url=url,count=len(releases),sha256=hashlib.sha256(raw).hexdigest()))
            for r in releases:
                key=(r.get("ocid"),r.get("id"))
                if key in seen_releases:continue
                seen_releases.add(key);rows.extend(parse(r))
            print(f"page {i+1}: {len(releases)} releases, {len(rows)} candidate rows",flush=True)
            nxt=(pkg.get("links") or {}).get("next")
            if not nxt: exhausted=True;break
            url=urljoin(BASE,nxt);time.sleep(1.5)
        except Exception as e:
            error=type(e).__name__+": "+str(e)[:250];break
    candidates=dedup(rows)
    groups={}
    for g in GROUPS:
        subset=[r for r in candidates if g in r["market_hints"]]
        if subset:groups[g]={"candidate_records":len(subset),"distinct_reported_buyer_names":len({r["buyer"].casefold().strip() for r in subset})}
    summary=dict(source=BASE,from_date=args.from_date,to_date=args.to_date,time_filter="source update time; timezone not independently verified",retrieved_at=dt.datetime.now(dt.timezone.utc).isoformat(),pages=pages,unique_release_count=len(seen_releases),pagination_exhausted=exhausted,error=error,candidate_count=len(candidates),unclassified_count=sum(not r["market_hints"] for r in candidates),stage_counts=dict(collections.Counter(r["stage"] for r in candidates)),market_hints=groups,limitations=["Only a bounded source-update window; not complete market coverage.","Software-like titles or CPV match are broad candidates, including false positives. Market hints use title only; unclassified records retained. Award is not payment, amounts not VAT-normalized.","Buyer names are not canonical organization identifiers; overlapping market hints and cross-process duplicate risk remain.","No personal contact details copied."])
    for name,obj in [("summary.json",summary),("candidates.json",candidates)]:
        (out/name).write_text(json.dumps(obj,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps({k:v for k,v in summary.items() if k!="pages"},ensure_ascii=False),flush=True)
    for r in candidates[:30]:print(json.dumps({k:r[k] for k in ("title","buyer","amount_gbp","stage","source","market_hints")},ensure_ascii=False))
    if error or not exhausted or not seen_releases:raise SystemExit("Pilot incomplete; inspect summary; do not publish automatically.")
if __name__=="__main__":main()
