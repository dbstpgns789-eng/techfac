"""judge_pool.csv의 판정으로 실행별 Precision@20과 새 후보 수를 계산한다."""
import json
import pandas as pd
from retrieve import ROOT, ANSWERS

BASE = ["tfidf", "e5", "tfidf_plain_user", "e5_plain_user"]
RUNS = BASE + [r + "_filtered" for r in BASE]
J = pd.read_csv(ROOT / "results/judge_pool.csv").set_index("출원인")["판정(쓸만함/애매함/아님)"]
known = [a for v in ANSWERS.values() for a in v]

out = {}
for run in RUNS:
    top = pd.read_csv(ROOT / f"results/ranking_{run}.csv", index_col=0).head(20)["출원인"]
    lab = top.map(J)
    useful = top[lab == "쓸만함"]
    new = [c for c in useful if not any(k in c for k in known)]
    out[run] = {"P@20(쓸만함)": int((lab == "쓸만함").sum()), "P@20(애매함 포함)": int(lab.isin(["쓸만함", "애매함"]).sum()),
                "새 후보 수": len(new), "새 후보": new}
(ROOT / "results/judged_scores.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
