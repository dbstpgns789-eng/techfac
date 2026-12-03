"""E7 설계 근거 확인.
(1) TF-IDF가 어떤 글자 조각으로 순위를 정했는지: 질의-문서 코사인을 조각별 기여로 나눠 상위 문서들에서 합산한다.
(2) 출원인 점수 묶는 방식 비교: 최고점(max) / 평균(mean) / 상위 3건 합(top3) → 필터 뒤 상위 20곳 판정.
"""
import json
import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from retrieve import ROOT, load, text, applicants, company_ranking
from filter import is_candidate

_, docs = load()
corpus = [text(r) for _, r in docs.iterrows()]
query = (ROOT / "data/queries/plain_user.txt").read_text(encoding="utf-8").strip()
out = {}

# (1) 조각별 기여 (retrieve.py와 같은 설정)
vec = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4), sublinear_tf=True)
m = vec.fit_transform(corpus + [query])
D, q = m[:-1], m[-1]
scores = (D @ q.T).toarray().ravel()
vocab = np.array(vec.get_feature_names_out())
idf = dict(zip(vocab, vec.idf_))
top = np.argsort(-scores)[:50]
contrib = np.asarray(D[top].multiply(q).sum(axis=0)).ravel()  # 상위 50개 문서에서 조각별 기여 합
order = np.argsort(-contrib)[:25]
out["idf_범위"] = [round(float(vec.idf_.min()), 2), round(float(vec.idf_.max()), 2)]
out["idf_예시"] = {w: round(float(idf[w]), 2) for w in [" 커피", "커피 ", "추출", "크레마", "세척", "필터", "관리", "원격", "카메라"] if w in idf}
out["기여_상위25"] = [[vocab[i], round(float(contrib[i]), 3), round(float(idf[vocab[i]]), 2)] for i in order]
total = contrib.sum()
common = sum(contrib[i] for i in range(len(vocab)) if idf[vocab[i]] < 2)
out["흔한조각(idf<2)_기여비율"] = round(float(common / total), 3)

# (2) 묶는 방식 비교
J = pd.read_csv(ROOT / "results/judge_pool.csv").set_index("출원인")["판정(쓸만함/애매함/아님)"]
rows = [(a, s) for (_, r), s in zip(docs.iterrows(), scores) for a in applicants(r["출원인"])]
pat = pd.DataFrame(rows, columns=["출원인", "점수"])
agg = {
    "max": pat.groupby("출원인")["점수"].max(),
    "mean": pat.groupby("출원인")["점수"].mean(),
    "top3": pat.groupby("출원인")["점수"].apply(lambda s: s.nlargest(3).sum()),
}
out["묶는방식"] = {}
for k, s in agg.items():
    r = s.sort_values(ascending=False)
    r = r[[is_candidate(c) for c in r.index]].head(20)
    lab = r.index.map(J)
    out["묶는방식"][k] = {"쓸만함": int((lab == "쓸만함").sum()), "애매함": int((lab == "애매함").sum()),
                         "아님": int((lab == "아님").sum()), "미판정": [c for c, l in zip(r.index, lab) if pd.isna(l)],
                         "평균특허수": round(float(pat[pat["출원인"].isin(r.index)].groupby("출원인").size().mean()), 1)}
(ROOT / "results/e7_why.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
