"""배터리 하이브리드 수집 순위: 여러 수집 경로의 문서를 합쳐 E5로 출원인 순위를 매긴다.

python -X utf8 src/battery_hybrid.py OUT.json [--query fixed|draft] DOCS.json [DOCS.json ...]

- 문서는 id로 합친다(앞에 준 파일이 먼저). 문서마다 어느 파일(경로)에서 왔는지 routes에 남긴다.
- 문서 벡터는 data/raw/battery_ipc/vec_cache.npz에 id별로 저장해 두고 새 문서만 인코딩한다.
- 질의: fixed = battery_rank.QUERY(사람이 쓴 문장), draft = results/battery/query_draft.json의 LLM 초안.
- 회사 점수 = 그 회사 문서 중 최고점, battery_rank.candidate()로 거른 뒤 상위 20곳과 집계를 저장한다.
"""
import json
import sys
from pathlib import Path

import numpy as np

from battery_rank import QUERY, candidate, company_key

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "data/raw/battery_ipc/vec_cache.npz"
MODEL = "intfloat/multilingual-e5-base"


def load(paths):
    docs = {}
    for path in paths:
        for d in json.loads(Path(path).read_text(encoding="utf-8")):
            docs.setdefault(d["id"], dict(d, routes=[]))["routes"].append(Path(path).stem)
    return list(docs.values())


def vectors(docs, model):
    cache = dict(np.load(CACHE, allow_pickle=True)["items"].item()) if CACHE.exists() else {}
    new = [d for d in docs if d["id"] not in cache]
    if new:
        print("새로 인코딩", len(new), flush=True)
        vecs = model.encode(["passage: " + f"{d['title']}. {d['abstract']}" for d in new],
                            normalize_embeddings=True, batch_size=16, show_progress_bar=True)
        cache.update(zip([d["id"] for d in new], vecs))
        np.savez(CACHE, items=np.array(cache, dtype=object))
    return np.array([cache[d["id"]] for d in docs])


def main():
    out, args = Path(sys.argv[1]), sys.argv[2:]
    mode = "fixed"
    if args[0] == "--query":
        mode, args = args[1], args[2:]
    query = QUERY if mode == "fixed" else json.loads(
        (ROOT / "results/battery/query_draft.json").read_text(encoding="utf-8"))["draft"]["query_draft"]
    from sentence_transformers import SentenceTransformer
    model = SentenceTransformer(MODEL, local_files_only=True)
    docs = load(args)
    scores = vectors(docs, model) @ model.encode(["query: " + query], normalize_embeddings=True)[0]
    best = {}
    for d, s in zip(docs, scores):
        for n in d["names"]:
            k = company_key(n)
            if k and (k not in best or best[k]["score"] < s):
                best[k] = dict(name=n, company_key=k, score=float(s), title=d["title"], id=d["id"], routes=d["routes"])
    passed = sorted((r for r in best.values() if candidate(r)), key=lambda r: -r["score"])
    result = dict(query_mode=mode, query=query, documents=len(docs),
                  documents_by_route={p: sum(p in d["routes"] for d in docs) for p in {r for d in docs for r in d["routes"]}},
                  applicants=len(best), passed_filter=len(passed), top20=passed[:20])
    out.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k != "top20"}, ensure_ascii=False))
    for i, r in enumerate(passed[:20], 1):
        print(i, round(r["score"], 4), r["name"], r["routes"])


if __name__ == "__main__":
    main()
