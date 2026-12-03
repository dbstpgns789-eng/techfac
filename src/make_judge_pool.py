"""네 실행(TF-IDF/E5 × 원문/풀어 쓴 질의)의 상위 20곳을 합쳐 판정용 목록을 만든다.
개인·대학·연구원·해외·국내 대기업은 판정 기준(README)에 따라 '아님'으로 미리 채우고 이유를 남긴다."""
import re
import pandas as pd
from retrieve import ROOT, applicants

RUNS = ["tfidf", "e5", "tfidf_plain_user", "e5_plain_user"]
FOREIGN = r"엘디에이|엘티디|피티이|게엠베하|에스\.?피\.?에이|아게|코포레이션|가부시키가이샤|비\.?브이|리미티드|소시에떼|에스\.?알\.?엘|에스에이|인코포레이티드|엘엘씨|카게"
BIG = r"엘지전자|삼성전자|현대|SK|에스케이|롯데|씨제이|CJ"
INST = r"대학교|산학협력단|연구원|연구소|재단"


def auto_label(name):
    if re.search(INST, name):
        return "아님", "대학·연구기관"
    if re.search(FOREIGN, name):
        return "아님", "해외 기업"
    if re.search(BIG, name):
        return "아님", "국내 대기업"
    if not re.search(r"주식회사|회사|\(주\)|코리아|로보틱스|산업|테크", name) and re.fullmatch(r"[가-힣]{2,4}", name):
        return "아님", "개인(이름 형태로 추정)"
    return "", ""


if __name__ == "__main__":
    # 주의: 판정이 채워진 judge_pool.csv를 덮어쓴다. 다시 만들 때만 실행한다.
    pool = {}
    for run in RUNS:
        r = pd.read_csv(ROOT / f"results/ranking_{run}.csv", index_col=0).head(20)
        for rank, row in r.iterrows():
            pool.setdefault(row["출원인"], {})[run] = rank

    d = pd.read_csv(ROOT / "data/raw/kipris_A47J31.csv")
    rows = []
    for name, ranks in pool.items():
        titles = [t for t, a in zip(d["발명의명칭"], d["출원인"]) if name in applicants(a)]
        label, why = auto_label(name)
        rows.append({"출원인": name, **{f"순위_{k}": ranks.get(k, "") for k in RUNS},
                     "특허수": len(titles), "특허제목": " / ".join(titles[:6]),
                     "자동판정": label, "자동판정이유": why, "판정(쓸만함/애매함/아님)": "", "메모": ""})
    out = pd.DataFrame(rows).sort_values(["자동판정", "출원인"])
    out.to_csv(ROOT / "results/judge_pool.csv", index=False, encoding="utf-8-sig")
    print(len(out), (out["자동판정"] == "").sum())
