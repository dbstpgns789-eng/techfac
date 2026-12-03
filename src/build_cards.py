"""⑤ 후보 카드: 후보 회사마다 근거 특허 3건을 골라 LLM 프롬프트를 만들고, 받은 카드를 검사한다.

python src/build_cards.py prepare   # results/cards/prompts/*.txt 생성
python src/build_cards.py check     # results/cards/out/*.json 검사 → results/cards/cards.csv
LLM 호출은 codex exec가 맡는다(키 없이, 깨끗한 세션). 실제 서비스에서는 API 호출로 바꿔야 한다.
"""
import json, sys
import numpy as np
import pandas as pd
from retrieve import ROOT, load, applicants

RUN = "tfidf_plain_user"  # E4에서 가장 좋았던 조합
DIR = ROOT / "results/cards"
QUERY = (ROOT / "data/queries/plain_user.txt").read_text(encoding="utf-8").strip()
FEATURES = ["유량 측정", "크레마 영상 분석", "누적 사용량·유지 관리", "원격 확인·그래프 표시"]

PROMPT = """너는 대학 기술이전 담당자를 돕는다. 아래 [우리 특허]를 이 [후보 회사]에 소개할 이유를 쓴다.

규칙
- [후보 회사의 특허]에 적힌 내용만 근거로 쓴다. 회사에 대해 따로 아는 내용, 뉴스, 추측은 쓰지 않는다.
- 근거 출원번호는 아래 목록에 있는 번호만 쓴다.
- 연결 기능은 다음 중에서만 고른다: {features}
- 연결이 약하면 억지로 꾸미지 말고 reason에 약하다고 쓴다.
- 파일을 읽거나 명령을 실행하지 말고 바로 JSON으로 답한다.

[우리 특허]
{query}

[후보 회사]
{company}

[후보 회사의 특허]
{patents}
"""

SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["reason", "features", "evidence"],
    "properties": {
        "reason": {"type": "string", "description": "추천 이유 1~2문장"},
        "features": {"type": "array", "items": {"type": "string", "enum": FEATURES}},
        "evidence": {"type": "array", "items": {"type": "string"}, "description": "근거 출원번호"},
    },
}


def candidates():
    J = pd.read_csv(ROOT / "results/judge_pool.csv").set_index("출원인")["판정(쓸만함/애매함/아님)"]
    top = pd.read_csv(ROOT / f"results/ranking_{RUN}_filtered.csv", index_col=0).head(20)["출원인"]
    return [c for c in top if J.get(c) == "쓸만함"]


def evidence(docs, scores, company, k=3):
    mine = [i for i, a in enumerate(docs["출원인"]) if company in applicants(a)]
    mine = sorted(mine, key=lambda i: -scores[i])[:k]
    return docs.iloc[mine]


if __name__ == "__main__":
    mode = sys.argv[1]
    _, docs = load()
    if mode == "prepare":
        scores = np.load(ROOT / f"results/scores_{RUN}.npy")
        (DIR / "prompts").mkdir(parents=True, exist_ok=True)
        (DIR / "schema.json").write_text(json.dumps(SCHEMA, ensure_ascii=False), encoding="utf-8")
        for n, c in enumerate(candidates(), 1):
            ev = evidence(docs, scores, c)
            pats = "\n\n".join(f"- 출원번호 {r['출원번호']}: {r['발명의명칭']}\n  요약: {r['요약']}" for _, r in ev.iterrows())
            p = PROMPT.format(features=", ".join(FEATURES), query=QUERY, company=c, patents=pats)
            (DIR / "prompts" / f"{n:02d}.txt").write_text(p, encoding="utf-8")
            (DIR / "prompts" / f"{n:02d}.meta.json").write_text(json.dumps(
                {"company": c, "given": [str(x) for x in ev["출원번호"]]}, ensure_ascii=False), encoding="utf-8")
        print(n)
    elif mode == "check":
        rows = []
        for meta in sorted((DIR / "prompts").glob("*.meta.json")):
            m = json.loads(meta.read_text(encoding="utf-8"))
            out = DIR / "out" / meta.name.replace(".meta", "")
            card = json.loads(out.read_text(encoding="utf-8")) if out.exists() else None
            bad = [e for e in (card or {}).get("evidence", []) if e not in m["given"]]
            rows.append({"번호": meta.name[:2], "출원인": m["company"],
                         "추천이유": card and card["reason"], "연결기능": card and " / ".join(card["features"]),
                         "근거": card and " / ".join(card["evidence"]), "목록밖근거": " / ".join(bad),
                         "생성됨": card is not None})
        df = pd.DataFrame(rows)
        df.to_csv(DIR / "cards.csv", index=False, encoding="utf-8-sig")
        print(len(df), "생성", int(df["생성됨"].sum()), "목록밖근거카드", int((df["목록밖근거"] != "").sum()))
