"""E11: 실제 기술이전(양도) 기업을 정답으로 둔 Recall@k 평가. 대상은 한양대 ERICA 특허 전 분야.

python -X utf8 src/transfer_eval.py gold     # ERICA 출원 → 기업 양도 특허와 양도일 수집 → data/raw/transfer/
python -X utf8 src/transfer_eval.py collect  # 특허마다 양도일 이전 후보 특허 수집 → data/raw/transfer/cand/
python -X utf8 src/transfer_eval.py run      # 순위·지표 계산 → results/e11/

정답: 출원인이 ERICA(공동출원 제외)이고 KIPRIS 등록사항에 기업으로의 권리 이전(양도·일부양도)이 있는 특허.
     법인합병과 대기업은 뺀다. 기준일은 양도 등록일 전날이다.
후보: 기준일 이전 10년 안에 출원된 특허를 두 경로로 모은다. 제목 키워드 OR 검색을 같은 IPC 서브클래스 안에서
     한 번, 전 분야에서 한 번 하고 각 KIPRIS 관련도 상위 300건씩. 같은 대학 특허와 시험 특허 자체는 뺀다.
"""
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from urllib.parse import urljoin

import numpy as np
import pandas as pd
import requests

from battery_collect import KIPRIS, fetch, plain, soup
from battery_rank import FOREIGN, RESEARCH, company_key
from retrieve import ROOT, score_tfidf

RAW = ROOT / "data/raw/transfer"
CAND = RAW / "cand"
OUT = ROOT / "results/e11"
UNIV = re.compile(r"산학협력단|대학교|대학|연구원|과학기술원|재단")
SELF = "에리카"
# 대기업·계열사. battery_rank.BIG(배터리 분야)에 업종 일반 그룹명을 더했다.
BIG = re.compile(r"^(?:삼성|엘지|현대|기아|에스케이|포스코|롯데|한화|씨제이|두산|지에스|케이티|네이버|카카오|신세계|효성|"
                 r"코오롱|한진|금호|오씨아이|에이치디|lg|sk|cj|gs|kt|hd)", re.I)  # company_key 앞부분 기준
PAGES = 10  # 30건 × 10쪽 = 경로당 300건
YEARS = 10
STOP = set("및 또는 이를 그 이의 위한 위하여 이용한 이용하는 포함하는 구비한 갖는 가지는 기반 기반의 방법 장치 시스템 "
           "제조방법 제조 구조 구조체 모듈 그 상기 따른 의한 통한 대한 관한 있는 되는 하는 새로운 개선된".split())


def session_search(query, pages=PAGES):
    """KIPRIS 웹 검색(관련도순). 결과 목록과 전체 건수."""
    rows, total = [], 0
    with requests.Session() as s:
        landing = fetch(KIPRIS + "/khome/search/searchResult.do", s, queryText=query)
        form = soup(landing).select_one("#kpatSearchForm")
        data = {f["name"]: f.get("value", "") for f in form.select("input[name]")}
        for page in range(1, pages + 1):
            data["currentPage"] = str(page)
            p = s.post(urljoin(KIPRIS, form["action"]), data=data, timeout=40,
                       headers={"Referer": landing.url, "X-Requested-With": "XMLHttpRequest"}).json()
            total = int(p.get("countInfo", {}).get("totalcount") or total)
            items = p.get("resultList", [])
            rows += items
            if len(items) < 30:
                break
    return rows, total


def names(cell):
    return [n.strip() for n in (cell or "").split("|") if n.strip() and n.strip() != "&nbsp;"]


def is_company(name):
    k = company_key(name)
    return bool(k) and not (UNIV.search(name) or RESEARCH.search(name) or FOREIGN.search(name) or BIG.search(k)
                            or re.fullmatch(r"[가-힣]{2,4}(?: 외 \d+인)?", name))


# ---------- 정답 ----------

def registration_events(s, referer, gn):
    txt = soup(s.post(KIPRIS + "/khome/biblio/rgstInfo.do", data={"rgstno": gn}, timeout=30,
                      headers={"Referer": referer})).get_text(" ", strip=True)
    body = txt.split("특허권자란", 1)[-1].split("등록료란", 1)[0]
    events = []
    for m in re.finditer(r"\((권리의[^)]*이전등록[^)]*)\)(.*?)(\d{4})년 (\d{2})월 (\d{2})일 등록", body):
        to = re.search(r"등록권리자 (.*?)(?: 등록원인|$)", m.group(2))
        why = re.search(r"등록원인 (\S+)", m.group(2))
        events.append(dict(kind=m.group(1), date=f"{m.group(3)}-{m.group(4)}-{m.group(5)}",
                           to=to.group(1) if to else "", cause=why.group(1) if why else ""))
    return events


def gold():
    RAW.mkdir(parents=True, exist_ok=True)
    items, total = session_search(f"AP=[{SELF}산학협력단]*TRH=[주식회사]", pages=100)
    print("검색", total, "건")
    patents = []
    for it in items:
        ap, trh = names(it["AP"]), names(it["TRH"])
        if any(not UNIV.search(a) for a in ap):
            continue  # 공동출원
        ap_keys = {company_key(a) for a in ap}
        new = [t for t in trh if not UNIV.search(t) and company_key(t) not in ap_keys]
        if new and it.get("GN") and it["GN"] != "&nbsp;":
            patents.append(dict(id=it["AN"], filed=it["AD"], gn=it["GN"], title=plain(it["TL"]),
                                abstract=plain(it.get("AB")), ipc=it["IPC"], transferees=new))

    def attach(p):
        with requests.Session() as s:
            landing = fetch(KIPRIS + "/khome/search/searchResult.do", s, queryText=f"AN=[{p['id']}]")
            return dict(p, events=registration_events(s, landing.url, p["gn"]))
    with ThreadPoolExecutor(4) as ex:
        patents = list(ex.map(attach, patents))
    pairs = []
    for p in patents:
        for c in p["transferees"]:
            hit = [e for e in p["events"] if company_key(c) and company_key(c) in company_key(e["to"])]
            if not hit:
                continue
            first = min(hit, key=lambda e: e["date"])
            pairs.append(dict(id=p["id"], company=c, key=company_key(c), transfer=first["date"], cause=first["cause"],
                              large=bool(BIG.search(company_key(c)))))
    (RAW / "erica_gold.json").write_text(json.dumps({"patents": patents, "pairs": pairs}, ensure_ascii=False, indent=1),
                                         encoding="utf-8")
    df = pd.DataFrame(pairs)
    print("양도 특허", len(patents), "쌍", len(df), "원인", df["cause"].value_counts().to_dict(), "대기업", int(df["large"].sum()))


def gold_pairs():
    g = json.loads((RAW / "erica_gold.json").read_text(encoding="utf-8"))
    pats = {p["id"]: p for p in g["patents"]}
    pairs = [x for x in g["pairs"] if x["cause"] != "법인합병" and not x["large"]]
    return pats, pairs


# ---------- 후보 ----------

def keywords(title, k=6):
    words = []
    for w in re.findall(r"[가-힣A-Za-z0-9]+", title):
        w = re.sub(r"(을|를|이|가|의|에|에서|으로|로|와|과|및)$", "", w)
        if len(w) >= 2 and w not in STOP and w not in words:
            words.append(w)
    return words[:k]


def cutoff(transfer):
    end = date.fromisoformat(transfer) - timedelta(days=1)
    return (end.replace(year=end.year - YEARS)).strftime("%Y%m%d"), end.strftime("%Y%m%d")


def collect_one(job):
    pid, p, transfer = job
    path = CAND / f"{pid}_{transfer}.json"
    if path.exists():
        return
    start, end = cutoff(transfer)
    kw = "+".join(keywords(p["title"]))
    sub = p["ipc"].split("|")[0][:4]
    docs, totals = {}, {}
    for route, q in (("ipc", f"({kw})*IPC=[{sub}]*AD=[{start}~{end}]"), ("all", f"({kw})*AD=[{start}~{end}]")):
        items, totals[route] = session_search(q)
        for rank, it in enumerate(items, 1):
            if it["AN"] == pid or any(SELF in n for n in names(it["AP"])):
                continue
            d = docs.setdefault(it["AN"], dict(id=it["AN"], title=plain(it["TL"]), abstract=plain(it.get("AB")),
                                              filed=it["AD"], names=names(it["AP"]), routes={}))
            d["routes"][route] = rank
    path.write_text(json.dumps(dict(id=pid, transfer=transfer, keywords=kw, subclass=sub, totals=totals,
                                    docs=list(docs.values())), ensure_ascii=False), encoding="utf-8")


def collect():
    CAND.mkdir(parents=True, exist_ok=True)
    pats, pairs = gold_pairs()
    jobs = sorted({(x["id"], x["transfer"]) for x in pairs})
    with ThreadPoolExecutor(4) as ex:
        for i, _ in enumerate(ex.map(collect_one, [(pid, pats[pid], t) for pid, t in jobs]), 1):
            if i % 10 == 0:
                print(i, "/", len(jobs), flush=True)
    print("수집", len(jobs), "건")


# ---------- 순위·지표 ----------

def e5_model():
    from sentence_transformers import SentenceTransformer
    return SentenceTransformer("intfloat/multilingual-e5-base", device="cuda")


def company_ranking(docs, scores):
    best = {}
    for d, s in zip(docs, scores):
        for n in d["names"]:
            if not is_company(n):
                continue
            k = company_key(n)
            if k not in best or s > best[k]:
                best[k] = float(s)
    return [k for k, _ in sorted(best.items(), key=lambda kv: -kv[1])]


def rrf(*lists, k=60):
    score = {}
    for lst in lists:
        for r, c in enumerate(lst, 1):
            score[c] = score.get(c, 0) + 1 / (k + r)
    return [c for c, _ in sorted(score.items(), key=lambda kv: -kv[1])]


def run():
    OUT.mkdir(exist_ok=True)
    pats, pairs = gold_pairs()
    model = e5_model()
    cache = {}
    rows = []
    for x in pairs:
        cand = json.loads((CAND / f"{x['id']}_{x['transfer']}.json").read_text(encoding="utf-8"))
        docs = cand["docs"]
        p = pats[x["id"]]
        query = f"{p['title']}. {p['abstract']}"
        row = dict(id=x["id"], title=p["title"], company=x["company"], subclass=cand["subclass"],
                   transfer=x["transfer"], docs=len(docs))
        if not docs:
            rows.append(row)
            continue
        texts = [f"{d['title']}. {d['abstract']}" for d in docs]
        need = [d["id"] for d in docs if d["id"] not in cache]
        if need:
            vecs = model.encode(["passage: " + texts[i] for i, d in enumerate(docs) if d["id"] in set(need)],
                                normalize_embeddings=True, batch_size=64)
            cache.update(zip([d["id"] for d in docs if d["id"] in set(need)], vecs))
        qv = model.encode(["query: " + query], normalize_embeddings=True)[0]
        kipris = [-min(d["routes"].values()) for d in docs]  # 두 경로 중 더 높은 KIPRIS 순위
        tfidf = score_tfidf(query, texts)
        e5 = np.array([cache[d["id"]] for d in docs]) @ qv
        ranks = {"kipris": company_ranking(docs, kipris), "tfidf": company_ranking(docs, tfidf),
                 "e5": company_ranking(docs, e5)}
        ranks["rrf"] = rrf(ranks["tfidf"], ranks["e5"])
        pool = ranks["tfidf"]
        row.update(companies=len(pool), in_pool=x["key"] in pool,
                   in_ipc_route=any(x["key"] in {company_key(n) for n in d["names"]} for d in docs if "ipc" in d["routes"]),
                   in_all_route=any(x["key"] in {company_key(n) for n in d["names"]} for d in docs if "all" in d["routes"]))
        for m, lst in ranks.items():
            row[f"rank_{m}"] = lst.index(x["key"]) + 1 if x["key"] in lst else None
        rows.append(row)
    df = pd.DataFrame(rows)
    df.to_csv(OUT / "per_pair.csv", index=False, encoding="utf-8-sig")
    summary = metrics(df)
    (OUT / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=1))


def metrics(df):
    n = len(df)
    out = {"평가 쌍": n, "특허": int(df["id"].nunique()), "기업": int(df["company"].map(company_key).nunique()),
           "후보 기업 수 중앙값": float(df["companies"].median()),
           "후보에 정답 포함(상한)": round(float(df["in_pool"].fillna(False).mean()), 3),
           "같은 분야 경로에 포함": round(float(df["in_ipc_route"].fillna(False).mean()), 3),
           "전 분야 경로에 포함": round(float(df["in_all_route"].fillna(False).mean()), 3)}
    for k in (10, 20, 50):
        # 무작위: 정답이 후보에 있으면 상위 k에 들 확률 = min(k/후보 수, 1)
        rand = (df["in_pool"].fillna(False) * (k / df["companies"].clip(lower=1)).clip(upper=1)).sum() / n
        out[f"Recall@{k}"] = {"무작위": round(float(rand), 3), **{
            m: round(float((df[f"rank_{m}"] <= k).sum() / n), 3) for m in ("kipris", "tfidf", "e5", "rrf")}}
    out["MRR"] = {m: round(float((1 / df[f"rank_{m}"]).fillna(0).sum() / n), 3) for m in ("kipris", "tfidf", "e5", "rrf")}
    return out


if __name__ == "__main__":
    {"gold": gold, "collect": collect, "run": run}[sys.argv[1]]()
