"""E9: 검색 방식 비교. TF-IDF, E5, 둘을 순위로 섞은 RRF, cross-encoder 재순위를 같은 판정으로 채점한다.

python -X utf8 src/rerank.py collect   # KIPRIS 웹에서 커피(A47J31) 특허를 초록과 함께 받는다 → data/raw/
python -X utf8 src/rerank.py run       # 순위 계산·채점 → results/e9/

커피: E1~E4와 같은 분류·기간을 KIPRIS 웹 검색으로 다시 받는다(원래 합본은 엑셀 내려받기라 저장소에 없다).
     판정은 results/judge_pool.csv(사용자 판정 3차까지)를 쓴다. 판정은 바꾸지 않는다.
배터리: TECHFAC_BATTERY_DIR=data/raw/battery로 battery_collect.py kipris를 먼저 실행해 초록이 든 수집 파일을 만든다.
     판정은 results/battery/judgments.csv(Codex 공개 근거 판정)를 쓴다.
"""
import json
import os
import re
import sys
from hashlib import sha256
from pathlib import Path
from urllib.parse import urljoin

import numpy as np
import pandas as pd
import requests

from battery_collect import KIPRIS, fetch, plain, soup
from battery_rank import QUERY as BATTERY_QUERY, candidate as battery_candidate, company_key
from filter import is_candidate as coffee_candidate
from retrieve import ROOT, score_tfidf

RAW = ROOT / "data/raw"
OUT = ROOT / "results/e9"
COFFEE_RAW = RAW / "kipris_A47J31_web.json"
COFFEE_IPC = "IPC=[A47J31]*AD=[20200101~20261201]"
COFFEE_TEST = "1020230159469"  # 시험 특허(한양대 ERICA). 후보에서 뺀다.
E5 = "intfloat/multilingual-e5-base"
RERANKER = "BAAI/bge-reranker-v2-m3"
RRF_K = 60
RERANK_TOP = 50  # RRF→재순위: RRF 상위 50곳만 재순위 점수로 다시 정렬


def collect():
    rows = []
    with requests.Session() as session:
        landing = fetch(KIPRIS + "/khome/search/searchResult.do", session, queryText=COFFEE_IPC)
        form = soup(landing).select_one("#kpatSearchForm")
        data = {f["name"]: f.get("value", "") for f in form.select("input[name]")}
        for page in range(1, 200):
            data["currentPage"] = str(page)
            r = session.post(urljoin(KIPRIS, form["action"]), data=data, timeout=30,
                             headers={"Referer": landing.url, "X-Requested-With": "XMLHttpRequest"})
            r.raise_for_status()
            items = r.json().get("resultList", [])
            print("page", page, len(items), flush=True)
            if not items:
                break
            rows += [dict(id=i["AN"], title=plain(i.get("TL")), abstract=plain(i.get("AB")), date=i["AD"],
                          names=[n.strip() for n in i.get("AP", "").split("|") if n.strip()]) for i in items]
    rows = list({r["id"]: r for r in rows}.values())
    COFFEE_RAW.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    print("문서", len(rows), "요약 결측", sum(not r["abstract"] for r in rows), "→", COFFEE_RAW)


def clean(name):
    """'(주)○○', '○○(주)' 표기를 retrieve.applicants와 같이 정리한다."""
    return re.sub(r"\s*\(주\)$", "", re.sub(r"^\(주\)\s*", "", name)).strip()


def cached(path, key, compute):
    stamp = path.with_suffix(".sha256")
    if path.exists() and stamp.exists() and stamp.read_text().strip() == key:
        return np.load(path)
    value = compute()
    np.save(path, value)
    stamp.write_text(key + "\n")
    return value


def e5_scores(tag, query, texts):
    from sentence_transformers import SentenceTransformer
    key = sha256(json.dumps([E5, texts], ensure_ascii=False).encode()).hexdigest()
    model = SentenceTransformer(E5, device="cuda")
    docs = cached(RAW / f"e9_{tag}_e5_docs.npy", key, lambda: model.encode(
        ["passage: " + t for t in texts], normalize_embeddings=True, batch_size=32))
    return docs @ model.encode(["query: " + query], normalize_embeddings=True)[0]


def rerank_scores(tag, query, texts):
    from sentence_transformers import CrossEncoder
    key = sha256(json.dumps([RERANKER, query, texts], ensure_ascii=False).encode()).hexdigest()

    def compute():
        model = CrossEncoder(RERANKER, device="cuda", max_length=512, model_kwargs={"torch_dtype": "float16"})
        return np.asarray(model.predict([(query, t) for t in texts], batch_size=16, show_progress_bar=True),
                          dtype=np.float32)
    return cached(RAW / f"e9_{tag}_{sha256(query.encode()).hexdigest()[:8]}_rerank.npy", key, compute)


def companies(docs, scores, keep):
    """출원인 점수 = 그 출원인 특허 중 최고 점수(E1~E8과 같음). 필터를 통과한 곳만 순서대로."""
    best = {}
    for doc, s in zip(docs, scores):
        for name in map(clean, doc["names"]):
            k = company_key(name)
            if k and (k not in best or s > best[k][1]):
                best[k] = (name, float(s), doc["title"])
    order = sorted(best.items(), key=lambda kv: -kv[1][1])
    return [(k, *v) for k, v in order if keep(k, v[0])]


def rrf(*lists):
    score, info = {}, {}
    for lst in lists:
        for rank, (k, name, _, title) in enumerate(lst, 1):
            score[k] = score.get(k, 0) + 1 / (RRF_K + rank)
            info.setdefault(k, (name, title))
    return [(k, info[k][0], s, info[k][1]) for k, s in sorted(score.items(), key=lambda kv: -kv[1])]


def methods(tag, docs, query):
    texts = [f"{d['title']}. {d['abstract']}" for d in docs]
    return {"tfidf": score_tfidf(query, texts), "e5": e5_scores(tag, query, texts),
            "rerank": rerank_scores(tag, query, texts)}


def rankings(docs, raw, keep):
    r = {m: companies(docs, s, keep) for m, s in raw.items()}
    r["rrf"] = rrf(r["tfidf"], r["e5"])
    rr = {k: s for k, _, s, _ in r["rerank"]}
    # 점수 칸에는 재순위 점수를 넣는다(정렬 기준과 같게)
    r["rrf_rerank"] = sorted(((k, n, rr[k], t) for k, n, _, t in r["rrf"][:RERANK_TOP]), key=lambda row: -row[2])
    return {m: r[m] for m in ("tfidf", "e5", "rrf", "rerank", "rrf_rerank")}


def coffee():
    docs = [d for d in json.loads(COFFEE_RAW.read_text(encoding="utf-8")) if d["id"] != COFFEE_TEST]
    test = next(d for d in json.loads(COFFEE_RAW.read_text(encoding="utf-8")) if d["id"] == COFFEE_TEST)
    pool = pd.read_csv(ROOT / "results/judge_pool.csv")
    labels = {company_key(n): j for n, j in zip(pool["출원인"], pool["판정(쓸만함/애매함/아님)"])}
    keep = lambda k, name: coffee_candidate(name)
    queries = {"plain": (ROOT / "data/queries/plain_user.txt").read_text(encoding="utf-8").strip(),
               "original": f"{test['title']}. {test['abstract']}"}
    out = {"documents": len(docs)}
    for q, text in queries.items():
        for m, ranked in rankings(docs, methods("coffee", docs, text), keep).items():
            top = [labels.get(k, "미판정") for k, *_ in ranked[:20]]
            out[f"{q}/{m}"] = {"쓸만함": top.count("쓸만함"), "애매함 포함": top.count("쓸만함") + top.count("애매함"),
                               "미판정": top.count("미판정")}
            save(f"coffee_{q}_{m}", ranked, labels)
    return out


def battery():
    path = Path(os.environ.get("TECHFAC_BATTERY_DIR", RAW / "battery")) / "kipris.json"
    docs = json.loads(path.read_text(encoding="utf-8"))
    j = pd.read_csv(ROOT / "results/battery/judgments.csv")
    labels = dict(zip(j["company_key"], j["judgment"]))
    keep = lambda k, name: battery_candidate({"name": name, "company_key": k})
    out = {"documents": len(docs)}
    for m, ranked in rankings(docs, methods("battery", docs, BATTERY_QUERY), keep).items():
        keys = [k for k, *_ in ranked]
        top10 = [labels.get(k, "미판정") for k in keys[:10]]
        out[m] = {"포엔 순위": keys.index("포엔") + 1 if "포엔" in keys else None,
                  "상위10 쓸 만함·애매함": sum(l in ("쓸 만함", "애매함") for l in top10),
                  "상위10 아님": top10.count("아님"), "상위10 미판정": top10.count("미판정")}
        save(f"battery_{m}", ranked, labels)
    return out


def save(name, ranked, labels):
    df = pd.DataFrame([(k, n, s, t, labels.get(k, "미판정")) for k, n, s, t in ranked[:30]],
                      columns=["company_key", "출원인", "점수", "최고특허", "판정"])
    df.index += 1
    df.to_csv(OUT / f"ranking_{name}.csv", encoding="utf-8-sig")


def run():
    OUT.mkdir(exist_ok=True)
    summary = {"coffee": coffee()}
    if (Path(os.environ.get("TECHFAC_BATTERY_DIR", RAW / "battery")) / "kipris.json").exists():
        summary["battery"] = battery()
    unjudged = {}  # 상위 20곳 중 판정이 없는 커피 회사: 사람이 판정해야 재순위 점수를 확정할 수 있다
    for f in sorted(OUT.glob("ranking_coffee_*.csv")):
        for _, row in pd.read_csv(f, index_col=0).head(20).iterrows():
            if row["판정"] == "미판정":
                unjudged.setdefault(row["출원인"], [row["최고특허"], []])[1].append(f.stem.removeprefix("ranking_coffee_"))
    pd.DataFrame([(n, t, " ".join(r), "", "") for n, (t, r) in unjudged.items()],
                 columns=["출원인", "최고특허", "나온 실행", "판정(쓸만함/애매함/아님)", "메모"]
                 ).to_csv(OUT / "to_judge.csv", index=False, encoding="utf-8-sig")
    (OUT / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    {"collect": collect, "run": run}[sys.argv[1]]()
