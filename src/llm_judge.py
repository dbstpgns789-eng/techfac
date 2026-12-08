"""E10: LLM 판정이 사람 판정과 얼마나 맞는지 재고, 맞으면 E9의 미판정 회사를 채워 다시 채점한다.

입력: results/e10/items.csv(회사 94곳 = 사람 판정 78 + E9 미판정 16), results/e10/prompt_{1,2,3}.txt(회사 순서만 다름),
     results/e10/llm_{1,2,3}.json(판정 결과). 판정자는 이 대화 내용을 모르는 새 세션 3개다.
python -X utf8 src/llm_judge.py
"""
import json
from collections import Counter

import pandas as pd
from sklearn.metrics import cohen_kappa_score

from battery_rank import company_key
from retrieve import ROOT

DIR = ROOT / "results/e10"
E9 = ROOT / "results/e9"
LABELS = ["쓸만함", "애매함", "아님"]


def majority(votes):
    top, n = Counter(votes).most_common(1)[0]
    return top if n >= 2 else "갈림"


def agreement(a, b):
    return dict(n=len(a), 일치율=round(sum(x == y for x, y in zip(a, b)) / len(a), 3),
                kappa=round(cohen_kappa_score(a, b, labels=LABELS), 3))


def main():
    items = pd.read_csv(DIR / "items.csv")
    runs = []
    for seed in (1, 2, 3):
        got = {r["id"]: r for r in json.loads((DIR / f"llm_{seed}.json").read_text(encoding="utf-8"))}
        missing = set(items["id"]) - set(got)
        assert not missing, f"run {seed} missing {sorted(missing)}"
        runs.append(got)
    for i, run in enumerate(runs, 1):
        items[f"llm_{i}"] = items["id"].map(lambda x: run[x]["label"])
        items[f"why_{i}"] = items["id"].map(lambda x: run[x]["why"])
    items["llm"] = items[[f"llm_{i}" for i in (1, 2, 3)]].apply(lambda r: majority(list(r)), axis=1)
    items["만장일치"] = items[[f"llm_{i}" for i in (1, 2, 3)]].nunique(axis=1) == 1

    pool = pd.read_csv(ROOT / "results/judge_pool.csv")
    human = dict(zip(pool["출원인"], pool["판정(쓸만함/애매함/아님)"]))
    auto = dict(zip(pool["출원인"], pool["자동판정"].fillna("")))
    items["사람"] = items["출원인"].map(human)
    items["자동판정"] = items["출원인"].map(auto).fillna("")
    items.to_csv(DIR / "labels.csv", index=False, encoding="utf-8-sig")

    h = items[items["사람"].notna() & (items["llm"] != "갈림")]
    hard = h[h["자동판정"] == ""]  # 이름 규칙으로 미리 '아님'을 채운 쉬운 31곳을 뺀 나머지
    summary = {
        "회사": len(items), "사람 판정": int(items["사람"].notna().sum()),
        "3회 만장일치": int(items["만장일치"].sum()), "다수결 갈림": int((items["llm"] == "갈림").sum()),
        "실행 간 일치": {f"{a}-{b}": agreement(list(items[f"llm_{a}"]), list(items[f"llm_{b}"]))
                    for a, b in ((1, 2), (1, 3), (2, 3))},
        "사람 대 LLM(전체)": agreement(list(h["사람"]), list(h["llm"])),
        "사람 대 LLM(자동판정 제외)": agreement(list(hard["사람"]), list(hard["llm"])),
        "혼동표(행=사람, 열=LLM, 자동판정 제외)": pd.crosstab(hard["사람"], hard["llm"]).to_dict(orient="index"),
    }

    llm = {company_key(n): l for n, l in zip(items["출원인"], items["llm"])}
    hum = {company_key(n): l for n, l in zip(items["출원인"], items["사람"]) if isinstance(l, str)}
    rescored = {}
    for f in sorted(E9.glob("ranking_coffee_*.csv")):
        keys = list(pd.read_csv(f, index_col=0).head(20)["company_key"])
        run = f.stem.removeprefix("ranking_coffee_")
        mixed = [hum.get(k) or llm.get(k, "미판정") for k in keys]  # 사람 판정 우선, 없으면 LLM
        only = [llm.get(k, "미판정") for k in keys]  # 모든 방법을 같은 판정자(LLM)로
        rescored[run] = {"사람+LLM 쓸만함": mixed.count("쓸만함"), "LLM만 쓸만함": only.count("쓸만함"),
                         "LLM만 애매함 포함": only.count("쓸만함") + only.count("애매함"),
                         "남은 미판정·갈림": sum(x in ("미판정", "갈림") for x in mixed)}
    summary["E9 다시 채점"] = rescored
    (DIR / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
