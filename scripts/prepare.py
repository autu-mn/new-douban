"""Normalize public book pages and historical movie observations. No synthetic reviews."""
import json
import re
import unicodedata
from collections import Counter
from pathlib import Path
from decimal import Decimal
from datetime import datetime
from hashlib import sha256

ROOT = Path(__file__).resolve().parents[1]
PRIVATE = ROOT / "private"
OUT = PRIVATE / "clean"
BAD = re.compile(r"https?://|www\.|[^\s@]+@[a-z0-9.-]+\.[a-z]+|(?<!\d)1[3-9]\d{9}(?!\d)|(?:微信|QQ|电话|公众号|加群|vx)[号：:\s]*[a-z0-9_-]{4,}|展开全部|展开全文|已被删除|该短评已删除|短评已多次被删|短评已删除",re.I)


def clean(value):
    return " ".join(re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\u200b\ufeff]","",str(value or "")).split())


def sig(body):
    return re.sub(r"[\W_]+","",unicodedata.normalize("NFKC",body).casefold())


def isbn(raw):
    code = re.sub(r"[\s-]","",clean(raw))
    if re.fullmatch("[0-9]{13}",code) and sum(int(v)*(1+2*(i%2)) for i,v in enumerate(code))%10==0:
        return code


def name_ok(name):
    name=clean(name)
    marker=sig(name).replace("註","注").replace("銷","销").replace("戶","户").replace("號","号")
    return bool(name and not BAD.search(name) and not re.fullmatch(
        r"(?:(?:豆瓣)?(?:用户|账号|帐号|账户))?已?(?:注销|删除|停用|封禁)(?:用户|账号|帐号|账户)?|deleted(?:user|account)?",marker))


def evidence_for(d):
    stem=d["kind"]+"-"+d["id"]+".json"
    path=PRIVATE/"review_refresh"/stem
    if not path.exists():
        path=PRIVATE/"review_sources"/stem
    if not path.exists():
        return None
    data=json.loads(path.read_text("utf8"))
    if (data["kind"],data["subject_id"],data["source"])!=(d["kind"],d["id"],d.get("comments_source",d["url"]+"comments/")):
        raise ValueError("source identity mismatch "+stem)
    return data


def eligible(item,body):
    if not item or item["body_sha256"]!=sha256(body.encode()).hexdigest():
        return "unverified"
    if not name_ok(item.get("nickname")):
        return "invalid_name"
    if type(item.get("useful")) is not int or item["useful"]<0 or not item.get("published"):
        return "missing_details"
    return None


def normalize(d, taken=None, *, evidence=None):
    k = d["kind"]
    sid = d["id"]
    title = clean(d["title"])
    desc = clean(d["synopsis"])
    tags = list(dict.fromkeys(clean(t) for t in d["tags"] if clean(t)))
    credits = list(dict.fromkeys(clean(t) for t in d["creators"] if clean(t)))
    if k=="book" and sid=="37270343" and credits==["(明) 吴承恩著","李天飞校注","(明) 吴承恩"]:
        credits = ["(明) 吴承恩","李天飞校注"]
    dt = re.match(r"^([12]\d{3})(?:[-./年]\s*(\d{1,2}))?",clean(d["date"]))
    score = clean(d["score10"])
    votes = clean(d["votes"]).replace(",","")
    if not (k in ("movie","book") and re.fullmatch("[1-9][0-9]*",sid)
            and d["url"] == f"https://{k}.douban.com/subject/{sid}/" and title and desc and tags and credits and dt
            and re.fullmatch(r"\d{1,2}(?:\.\d)?",score) and 0<=Decimal(score)<=10 and votes.isdigit()):
        raise ValueError("invalid metadata")
    month = int(dt[2]) if dt[2] else None
    if month is not None and not 1<=month<=12:
        raise ValueError("invalid month")
    reasons = Counter()
    reviews = []
    seen = set()
    keys = set()
    supplied = {x["key"]:x for x in evidence["items"]} if evidence else {}
    for c in d["comments"]:
        key = clean(c["key"])
        body = clean(c["body"])
        norm = sig(body)
        if evidence is not None and c["stars"] is None:
            reasons["missing_stars"] += 1
        elif not re.fullmatch(r"[1-9]\d*",key) or (c["stars"] is not None and
                (type(c["stars"]) is not int or c["stars"] not in range(1,6))):
            reasons["invalid_id_or_rating"] += 1
        elif len(norm)<5 or len(body)>500:
            reasons["length"] += 1
        elif BAD.search(body) or body.endswith("... (展开)") or "(展开)" in body:
            reasons["contact_or_truncated"] += 1
        elif key in keys or norm in seen or (taken is not None and norm in taken):
            reasons["duplicate"] += 1
        elif evidence is not None and (reason:=eligible(supplied.get(key),body)):
            reasons[reason] += 1
        else:
            seen.add(norm)
            keys.add(key)
            if len(reviews)<12:
                reviews.append(dict(key=key,body=body,stars=c["stars"]))
            else:
                reasons["over_quota"] += 1
    if len(reviews)<10:
        raise ValueError(f"only {len(reviews)} eligible comments")
    return dict(kind=k,id=sid,title=title,year=int(dt[1]),month=month,raw_date=clean(d["date"]),
                isbn13=isbn(d.get("isbn")),publisher=clean(d.get("publisher")) or None,creators=credits,
                tags=tags,synopsis=desc,score10=float(score),votes=int(votes),url=d["url"],
                mode=d.get("mode","public_page"),details_source=d.get("details_source",d["url"]),
                comments_source=d.get("comments_source",d["url"]+"comments/"),
                observed_at=d["observed_at"],comments_at=d["comments_at"],
                comments=reviews,checked=len(d["comments"]),excluded=dict(reasons))


def verify(rows):
    if Counter(r["kind"] for r in rows) != {"movie":50,"book":50}:
        raise ValueError("require 50 films and 50 books")
    for key in ("id","title"):
        if len({(r["kind"],r[key]) for r in rows})!=100:
            raise ValueError("duplicate in category: "+key)
    keys, bodies = set(), set()
    for row in rows:
        if not 10<=len(row["comments"])<=15 or len(row["comments"])+sum(row["excluded"].values())!=row["checked"]:
            raise ValueError("comment balance error")
        for field in ("observed_at","comments_at"):
            if datetime.fromisoformat(row[field]).tzinfo is None:
                raise ValueError("timezone missing")
        if not row["tags"] or not row["creators"] or not row["synopsis"]:
            raise ValueError("mandatory metadata missing")
        for c in row["comments"]:
            key = (row["kind"],c["key"])
            token = sig(c["body"])
            if key in keys or token in bodies or len(token)<5 or BAD.search(c["body"]):
                raise ValueError("duplicate / invalid review "+str(key))
            keys.add(key)
            bodies.add(token)


def validate_attribution(w,meta):
    label=w["kind"]+"-"+w["id"]
    if (meta["kind"],meta["subject_id"],meta["source"]) != (w["kind"],w["id"],w["comments_source"]):
        raise ValueError("attribution identity mismatch: "+label)
    by_key={x["key"]:x for x in meta["items"]}
    if len(by_key)!=len(meta["items"]) or set(by_key)!={c["key"] for c in w["comments"]}:
        raise ValueError("duplicate or unmatched attribution: "+label)
    observed=datetime.fromisoformat(meta["observed"])
    for c in w["comments"]:
        item=by_key[c["key"]]
        if type(c["stars"]) is not int or not 1<=c["stars"]<=5 or eligible(item,c["body"]):
            raise ValueError("review failed strict sample checks: "+label)
        published=datetime.fromisoformat(item["published"])
        if observed.tzinfo is None or published.tzinfo is None or published>observed:
            raise ValueError("invalid source chronology: "+label)


def load_batch(*,allow_legacy=False):
    source = OUT / "works.json"
    raw = source.read_bytes()
    audit = json.loads((OUT/"quality.json").read_text(encoding="utf8"))
    if sha256(raw).hexdigest()!=audit["sha256"]:
        raise ValueError("clean export changed, rerun prepare")
    rows = json.loads(raw)
    verify(rows)
    if audit.get("selection")!="rated-named-v1":
        if allow_legacy and "selection" not in audit:
            return rows
        raise ValueError("expected rated-named-v1 course data")
    for w in rows:
        meta=json.loads((OUT/"attribution"/(w["kind"]+"-"+w["id"]+".json")).read_text("utf8"))
        validate_attribution(w,meta)
    return rows


def build(destination=OUT):
    rows = []
    audit = {"omitted":[],"selection":"rated-named-v1"}
    taken = set()
    for k,pair in [("movie","1292365"),("book","4913064")]:
        selected = []
        titles = set()
        files = (PRIVATE/"source"/(k+"s")).glob("[0-9]*.json")
        candidates = [json.loads(p.read_text(encoding="utf8")) for p in files]
        candidates.sort(key=lambda d:(d["id"]!=pair,d["id"]=="1291992",d["observed_at"],d["id"]))
        for d in candidates:
            reason = None
            if len(selected)>=50:
                reason = "category quota"
            elif not d.get("comments"):
                reason = "missing "+",".join(f for f in ("date","score10","votes","synopsis","creators","comments") if not d.get(f))
            elif clean(d["title"]) in titles:
                reason = "repeated title within category"
            else:
                try:
                    evidence=evidence_for(d)
                    if evidence is None:
                        raise ValueError("no verified attribution")
                    r = normalize(d,taken,evidence=evidence)
                except ValueError as exc:
                    reason = str(exc)
            if reason:
                audit["omitted"].append(dict(kind=k,id=d["id"],reason=reason))
                continue
            titles.add(r["title"])
            taken.update(sig(c["body"]) for c in r["comments"])
            selected.append(r)
        if len(selected)!=50:
            raise ValueError(f"{k}: {len(selected)}/50 ready")
        selected.sort(key=lambda r:(r["id"]!=pair,-r["score10"],-r["votes"],r["id"]))
        rows.extend(selected)
        counts = Counter()
        for row in selected:
            counts.update(row["excluded"])
        sizes = [len(r["comments"]) for r in selected]
        audit[k] = dict(works=len(selected),candidates=sum(r["checked"] for r in selected),
                        excluded=dict(counts),kept=sum(sizes),min=min(sizes),max=max(sizes),
                        unrated=sum(c["stars"] is None for r in selected for c in r["comments"]),
                        credits=sum(len(r["creators"]) for r in selected),
                        tags=len({t for r in selected for t in r["tags"]}),
                        multi_credit=sum(len(r["creators"])>1 for r in selected),
                        with_month=sum(r["month"] is not None for r in selected),
                        with_isbn=sum(bool(r["isbn13"]) for r in selected),
                        with_publisher=sum(bool(r["publisher"]) for r in selected),
                        years=[min(r["year"] for r in selected),max(r["year"] for r in selected)])
    verify(rows)
    rows.insert(1,rows.pop(50))
    raw = json.dumps(rows,ensure_ascii=False,indent=2).encode("utf8")
    audit["sha256"] = sha256(raw).hexdigest()
    destination.mkdir(parents=True,exist_ok=True)
    for w in rows:
        source=evidence_for(w)
        by_id={i["key"]:i for i in source["items"]}
        source["items"]=[by_id[x["key"]] for x in w["comments"]]
        target=destination/"attribution"/(w["kind"]+"-"+w["id"]+".json")
        target.parent.mkdir(exist_ok=True)
        target.write_text(json.dumps(source,ensure_ascii=False,indent=2),encoding="utf8")
    (destination/"works.json").write_bytes(raw)
    summary = json.dumps(audit,ensure_ascii=False,indent=2)
    (destination/"quality.json").write_text(summary,encoding="utf8")
    print(summary)
    return rows


if __name__=="__main__":
    build()
