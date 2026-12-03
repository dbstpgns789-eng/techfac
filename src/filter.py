"""④-1 필터: 판정 기준의 '아님' 규칙(개인·대학·연구원·해외·국내 대기업)으로 출원인을 거른다.
사용자 판정으로 바로잡은 곳(마가 = 회사)은 예외로 둔다."""
import sys
import pandas as pd
from retrieve import ROOT
from make_judge_pool import auto_label

KEEP = {"마가"}  # E3에서 사용자가 회사로 판정


def is_candidate(name):
    return name in KEEP or auto_label(name)[0] != "아님"


if __name__ == "__main__":
    for run in sys.argv[1:]:
        r = pd.read_csv(ROOT / f"results/ranking_{run}.csv", index_col=0)
        f = r[r["출원인"].apply(is_candidate)].reset_index(drop=True)
        f.index += 1
        f.to_csv(ROOT / f"results/ranking_{run}_filtered.csv", encoding="utf-8-sig")
        print(run, len(r), "->", len(f))
