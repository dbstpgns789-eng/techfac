"""필터 뒤 상위 20곳 중 아직 판정하지 않은 출원인을 judge_pool.csv 끝에 덧붙인다. 기존 판정은 건드리지 않는다."""
import pandas as pd
from retrieve import ROOT, applicants
from make_judge_pool import RUNS, auto_label

pool = pd.read_csv(ROOT / "results/judge_pool.csv")
d = pd.read_csv(ROOT / "data/raw/kipris_A47J31.csv")
new = {}
for run in RUNS:
    top = pd.read_csv(ROOT / f"results/ranking_{run}_filtered.csv", index_col=0).head(20)
    for rank, name in top["출원인"].items():
        if name not in set(pool["출원인"]):
            new.setdefault(name, {})[run] = rank
rows = []
for name, ranks in new.items():
    titles = [t for t, a in zip(d["발명의명칭"], d["출원인"]) if name in applicants(a)]
    label, why = auto_label(name)
    rows.append({"출원인": name, **{f"순위_{k}": ranks.get(k, "") for k in RUNS}, "특허수": len(titles),
                 "특허제목": " / ".join(titles[:6]), "자동판정": label, "자동판정이유": why})
pool = pd.concat([pool, pd.DataFrame(rows)], ignore_index=True)
pool.to_csv(ROOT / "results/judge_pool.csv", index=False, encoding="utf-8-sig")
print(len(rows), len(pool), pool["판정(쓸만함/애매함/아님)"].notna().sum())
