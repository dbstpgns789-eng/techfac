"""③ 검색: 시험 특허 요약을 질의로 넣고 KIPRIS 특허를 유사도로 정렬한 뒤 출원인별로 묶는다.

사용: python src/retrieve.py tfidf|e5 [질의 파일]  (질의 파일이 없으면 시험 특허 제목+요약)
"""
import json, re, sys
from pathlib import Path
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
ANSWERS = {  # 정답지 회사 → 출원인 표기(법인명). E0에서 확인한 표기
    "브라운백": ["브라운백"],
    "플레토로보틱스": ["플레토로보틱스"],
    "쿠쿠": ["쿠쿠홈시스", "쿠쿠전자"],
    "엑스와이지": ["엑스와이지"],
    "커피체리": ["커피체리"],
    "메일빈": ["메일빈"],
}


def applicants(cell):
    """'A(주소)|B(주소)' → ['A', 'B']"""
    # 앞의 '(주)'를 먼저 떼야 한다. 안 떼면 '(주)플레토로보틱스(대전...)'가 빈 문자열이 된다.
    return [re.sub(r"\(.*", "", re.sub(r"^\(주\)\s*", "", a.strip())).strip() for a in str(cell).split("|")]


def load():
    d = pd.read_csv(ROOT / "data/raw/kipris_A47J31.csv")
    is_query = d["출원인"].str.contains("한양대학교 에리카") & (d["출원일자"] == "2023.11.16")
    assert is_query.sum() == 1
    q = d[is_query].iloc[0]
    docs = d[~is_query].reset_index(drop=True)
    return q, docs


def text(row):
    return f"{row['발명의명칭']}. {row['요약']}"


def score_tfidf(query, corpus):
    from sklearn.feature_extraction.text import TfidfVectorizer
    vec = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4), sublinear_tf=True)
    m = vec.fit_transform(corpus + [query])
    return (m[:-1] @ m[-1].T).toarray().ravel()  # TF-IDF 벡터는 L2 정규화되어 있어 내적 = 코사인


def score_e5(query, corpus):
    from sentence_transformers import SentenceTransformer
    model = SentenceTransformer("intfloat/multilingual-e5-base")
    qv = model.encode(["query: " + query], normalize_embeddings=True)
    cache = ROOT / "results/e5_docs.npy"  # 문서 임베딩은 질의와 상관없으므로 한 번만 계산한다
    if cache.exists():
        dv = np.load(cache)
    else:
        dv = model.encode(["passage: " + c for c in corpus], normalize_embeddings=True,
                          batch_size=32, show_progress_bar=True)
        np.save(cache, dv)
    return dv @ qv[0]


def company_ranking(docs, scores):
    """출원인 점수 = 그 출원인 특허 중 최고 유사도"""
    rows = [(a, s, t) for (_, r), s in zip(docs.iterrows(), scores)
            for a, t in [(a, r["발명의명칭"]) for a in applicants(r["출원인"])]]
    df = pd.DataFrame(rows, columns=["출원인", "점수", "최고특허"])
    df = df.sort_values("점수", ascending=False).drop_duplicates("출원인").reset_index(drop=True)
    df.index += 1
    return df


def answer_ranks(ranking):
    out = {}
    for name, aliases in ANSWERS.items():
        hit = ranking[ranking["출원인"].apply(lambda a: any(x in a for x in aliases))]
        out[name] = int(hit.index.min()) if len(hit) else None
    return out


if __name__ == "__main__":
    method = sys.argv[1]
    q, docs = load()
    corpus = [text(r) for _, r in docs.iterrows()]
    qfile = Path(sys.argv[2]) if len(sys.argv) > 2 else None
    query = qfile.read_text(encoding="utf-8").strip() if qfile else text(q)
    tag = method + (f"_{qfile.stem}" if qfile else "")
    out = ROOT / "results"
    out.mkdir(exist_ok=True)
    cache = out / f"scores_{tag}.npy"  # e5는 CPU에서 10분 넘게 걸려 특허별 점수를 저장해 둔다
    if cache.exists():
        scores = np.load(cache)
    else:
        scores = {"tfidf": score_tfidf, "e5": score_e5}[method](query, corpus)
        np.save(cache, scores)
    ranking = company_ranking(docs, scores)
    ranks = answer_ranks(ranking)
    found = [r for r in ranks.values() if r]
    summary = {
        "method": tag, "n_patents": len(docs), "n_companies": len(ranking), "answer_ranks": ranks,
        **{f"recall@{k}": sum(r <= k for r in found) for k in (10, 20, 50, 100)},
    }
    ranking.head(100).to_csv(out / f"ranking_{tag}.csv", encoding="utf-8-sig")
    (out / f"summary_{tag}.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False))
