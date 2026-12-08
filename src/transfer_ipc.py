"""E13: E11 후보 수집에 IPC 경로를 더하면 실제 구매 기업이 후보에 더 들어오는가.

python -X utf8 src/transfer_ipc.py bound    # 1단계: 쌍마다 IPC 경로에 정답 기업이 있는지와 경로 크기
python -X utf8 src/transfer_ipc.py diag     # 진단: wide 경로를 제목 키워드로 거르면 정답이 남는가
python -X utf8 src/transfer_ipc.py depth    # E14: wide+키워드 관련도 순서에서 정답이 몇 번째에 나오는가
python -X utf8 src/transfer_ipc.py collect  # 2단계: 합친 후보에 정답이 들어온 쌍만 대조군·IPC 후보 수집
python -X utf8 src/transfer_ipc.py run      # 2단계: TF-IDF 순위와 지표 → results/e13/

IPC 경로는 두 가지다. wide = 시험 특허의 모든 IPC 메인그룹, narrow = 첫 번째 IPC 코드 하나.
기간과 제외 규칙(같은 대학, 시험 특허 자체)은 E11과 같다. 회사는 company_key가 정확히 같을 때만 인정한다.
"""
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import pandas as pd
import requests
from urllib.parse import urljoin

from battery_collect import KIPRIS, fetch, plain, soup
from battery_rank import company_key
from retrieve import ROOT, score_tfidf
from transfer_eval import CAND, SELF, collect_one, company_ranking, cutoff, gold_pairs, keywords, names, session_search

RAW = ROOT / "data/raw/transfer_ipc"
OUT = ROOT / "results/e13"
CAP = 100  # 2단계 IPC 경로 최대 페이지(30건 × 100 = 3,000건)


def search(query, pages):
    for wait in (0, 10, 30, 60):
        time.sleep(wait)
        try:
            return session_search(query, pages)
        except Exception as e:  # KIPRIS가 연결을 자주 끊는다
            err = e
    raise err


def routes(p):
    codes = p["ipc"].split("|")
    return {"wide": "+".join(sorted({c.split("/")[0] for c in codes})), "narrow": codes[0]}


def bound_one(x, pats):
    p, (start, end) = pats[x["id"]], cutoff(x["transfer"])
    row = dict(id=x["id"], company=x["company"], key=x["key"], transfer=x["transfer"])
    for route, ipc in routes(p).items():
        _, row[f"{route}_size"] = search(f"IPC=[{ipc}]*AD=[{start}~{end}]", 1)
        items, _ = search(f"IPC=[{ipc}]*AP=[{x['key']}]*AD=[{start}~{end}]", 3)
        row[f"{route}_hit"] = any(company_key(n) == x["key"] for it in items for n in names(it["AP"])
                                  if it["AN"] != x["id"])
        row[f"{route}_ipc"] = ipc
    return row


def bound():
    RAW.mkdir(parents=True, exist_ok=True)
    pats, pairs = gold_pairs()
    with ThreadPoolExecutor(3) as ex:
        rows = list(ex.map(lambda x: bound_one(x, pats), pairs))
    df = pd.DataFrame(rows)
    e11 = pd.read_csv(ROOT / "results/e11/per_pair.csv", dtype={"id": str})
    df = df.merge(e11[["id", "company", "in_pool", "rank_tfidf"]], on=["id", "company"], how="left")
    df.to_csv(RAW / "bound.csv", index=False, encoding="utf-8-sig")
    n = len(df)
    for route in ("wide", "narrow"):
        union = df["in_pool"].fillna(False) | df[f"{route}_hit"]
        print(route, "IPC 경로 포함", round(df[f"{route}_hit"].mean(), 3), "| 대조군 ∪ IPC", round(union.mean(), 3),
              "| 경로 크기 중앙값", int(df[f"{route}_size"].median()), "최대", int(df[f"{route}_size"].max()))
    print("대조군(E11) 포함", round(df["in_pool"].fillna(False).mean(), 3), "쌍", n)


def diag_one(x, pats):
    p, (start, end) = pats[x["id"]], cutoff(x["transfer"])
    q = f"({'+'.join(keywords(p['title']))})*IPC=[{routes(p)['wide']}]"
    _, size = search(f"{q}*AD=[{start}~{end}]", 1)
    items, _ = search(f"{q}*AP=[{x['key']}]*AD=[{start}~{end}]", 3)
    hit = any(company_key(n) == x["key"] for it in items for n in names(it["AP"]) if it["AN"] != x["id"])
    return dict(id=x["id"], company=x["company"], kw_wide_size=size, kw_wide_hit=hit)


def diag():
    pats, pairs = gold_pairs()
    with ThreadPoolExecutor(3) as ex:
        df = pd.DataFrame(list(ex.map(lambda x: diag_one(x, pats), pairs)))
    b = pd.read_csv(RAW / "bound.csv", dtype={"id": str}).merge(df, on=["id", "company"])
    b.to_csv(RAW / "bound.csv", index=False, encoding="utf-8-sig")
    print("wide 포함", round(b["wide_hit"].mean(), 3), "| wide+키워드 포함", round(b["kw_wide_hit"].mean(), 3),
          "| wide+키워드 크기 중앙값", int(b["kw_wide_size"].median()), "최대", int(b["kw_wide_size"].max()),
          "| 1,000건 이하 쌍", int((b["kw_wide_size"] <= 1000).sum()))


def first_position(query, key, own, pages=100):
    """관련도 순서로 페이지를 넘기다 key 회사의 특허가 처음 나온 위치(1부터). 없으면 None."""
    with requests.Session() as s:
        landing = fetch(KIPRIS + "/khome/search/searchResult.do", s, queryText=query)
        form = soup(landing).select_one("#kpatSearchForm")
        data = {f["name"]: f.get("value", "") for f in form.select("input[name]")}
        pos = 0
        for page in range(1, pages + 1):
            data["currentPage"] = str(page)
            for wait in (0, 10, 30, 60):
                time.sleep(wait)
                try:
                    items = s.post(urljoin(KIPRIS, form["action"]), data=data, timeout=40, headers={
                        "Referer": landing.url, "X-Requested-With": "XMLHttpRequest"}).json().get("resultList", [])
                    break
                except Exception:
                    items = None
            for it in items or []:
                if it["AN"] == own or any(SELF in n for n in names(it["AP"])):
                    continue  # E11과 같이 시험 특허와 같은 대학 특허는 순위에서 뺀다
                pos += 1
                if any(company_key(n) == key for n in names(it["AP"])):
                    return pos
            if not items or len(items) < 30:
                return None
    return None


def depth():
    pats, pairs = gold_pairs()
    b = pd.read_csv(RAW / "bound.csv", dtype={"id": str})
    hits = set(zip(b.loc[b["kw_wide_hit"], "id"], b.loc[b["kw_wide_hit"], "company"]))
    jobs = [x for x in pairs if (x["id"], x["company"]) in hits]

    done = RAW / "depth"
    done.mkdir(exist_ok=True)

    def one(x):
        path = done / f"{x['id']}_{x['key']}.json"  # 쌍마다 바로 저장해 중단돼도 이어서 돌린다
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
        p, (start, end) = pats[x["id"]], cutoff(x["transfer"])
        q = f"({'+'.join(keywords(p['title']))})*IPC=[{routes(p)['wide']}]*AD=[{start}~{end}]"
        row = dict(id=x["id"], company=x["company"], first_pos=first_position(q, x["key"], x["id"]))
        path.write_text(json.dumps(row, ensure_ascii=False), encoding="utf-8")
        print(x["company"], row["first_pos"], flush=True)
        return row
    with ThreadPoolExecutor(3) as ex:
        df = pd.DataFrame(list(ex.map(one, jobs)))
    df.to_csv(RAW / "depth.csv", index=False, encoding="utf-8-sig")
    n = len(pairs)
    for cap in (300, 600, 1000, 3000):
        print(f"상한 {cap}건: 정답 포함", round(float((df["first_pos"] <= cap).sum() / n), 3))


def collect_ipc(x, pats):
    path = RAW / f"{x['id']}_{x['transfer']}.json"
    if path.exists():
        return
    start, end = cutoff(x["transfer"])
    items, total = search(f"IPC=[{routes(pats[x['id']])['narrow']}]*AD=[{start}~{end}]", CAP)
    docs = [dict(id=it["AN"], title=plain(it["TL"]), abstract=plain(it.get("AB")), names=names(it["AP"]))
            for it in items if it["AN"] != x["id"] and not any(SELF in n for n in names(it["AP"]))]
    path.write_text(json.dumps(dict(total=total, docs=docs), ensure_ascii=False), encoding="utf-8")


def targets():
    df = pd.read_csv(RAW / "bound.csv", dtype={"id": str})
    return df[df["in_pool"].fillna(False) | df["narrow_hit"]]


def collect():
    CAND.mkdir(parents=True, exist_ok=True)
    pats, pairs = gold_pairs()
    need = set(zip(targets()["id"], targets()["company"]))
    jobs = [x for x in pairs if (x["id"], x["company"]) in need]
    for x in jobs:
        for wait in (0, 10, 30, 60):
            time.sleep(wait)
            try:
                collect_one((x["id"], pats[x["id"]], x["transfer"]))
                break
            except Exception:
                pass
        collect_ipc(x, pats)
        print(x["company"], flush=True)


def rank_of(docs, query, key):
    if not docs:
        return None, 0
    lst = company_ranking(docs, score_tfidf(query, [f"{d['title']}. {d['abstract']}" for d in docs]))
    return (lst.index(key) + 1 if key in lst else None), len(lst)


def run():
    OUT.mkdir(parents=True, exist_ok=True)
    pats, pairs = gold_pairs()
    bound_df = pd.read_csv(RAW / "bound.csv", dtype={"id": str})
    need = set(zip(targets()["id"], targets()["company"]))
    rows = []
    for x in pairs:
        row = dict(id=x["id"], company=x["company"])
        if (x["id"], x["company"]) in need:
            p = pats[x["id"]]
            query = f"{p['title']}. {p['abstract']}"
            ctrl = json.loads((CAND / f"{x['id']}_{x['transfer']}.json").read_text(encoding="utf-8"))["docs"]
            ipc = json.loads((RAW / f"{x['id']}_{x['transfer']}.json").read_text(encoding="utf-8"))
            union = list({d["id"]: d for d in ctrl + ipc["docs"]}.values())
            row["rank_ctrl"], row["n_ctrl"] = rank_of(ctrl, query, x["key"])
            row["rank_union"], row["n_union"] = rank_of(union, query, x["key"])
            row["ipc_total"], row["ipc_got"] = ipc["total"], len(ipc["docs"])
        rows.append(row)
    df = pd.DataFrame(rows).merge(bound_df[["id", "company", "narrow_hit", "in_pool"]], on=["id", "company"])
    df.to_csv(OUT / "per_pair.csv", index=False, encoding="utf-8-sig")
    n = len(df)
    summary = {"쌍": n,
               "정답 포함": {"대조군": round(float(df["rank_ctrl"].notna().mean()), 3),
                          "대조군+IPC": round(float(df["rank_union"].notna().mean()), 3)},
               "후보 기업 수 중앙값": {"대조군": float(df["n_ctrl"].median()), "대조군+IPC": float(df["n_union"].median())}}
    for k in (10, 20, 50):
        summary[f"Recall@{k}"] = {c: round(float((df[f"rank_{c}"] <= k).sum() / n), 3) for c in ("ctrl", "union")}
    (OUT / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    {"bound": bound, "diag": diag, "depth": depth, "collect": collect, "run": run}[sys.argv[1]]()
