"""E6: 웹 검색으로 후보 회사의 사업 정보를 받고, 사업 정보 유무로 카드를 다시 만들어 비교한다.

python src/business.py prepare_biz    # results/e6/biz_prompts/*.txt
python src/business.py prepare_cards  # results/e6/{nobiz,biz}/prompts/*.txt (biz는 사업 정보가 있어야 함)
python src/business.py check          # URL 확인, 강도 비교 → results/e6/compare.csv
LLM 호출은 codex exec(새 세션)가 맡는다.
"""
import json, re, sys, urllib.request
import numpy as np
import pandas as pd
from retrieve import ROOT, load, applicants
from build_cards import RUN, QUERY, FEATURES, candidates, evidence

DIR = ROOT / "results/e6"

BIZ_PROMPT = """웹 검색으로 아래 한국 회사가 무슨 사업을 하는지 알아본다.

회사: {company}
소재지(특허 출원 기록): {addr}

규칙
- 같은 이름의 다른 회사와 헷갈리지 않도록 소재지와 커피·음료 관련 여부로 확인한다. 확인이 안 되면 found를 false로 둔다.
- 제품·서비스, 주요 고객(예: 프랜차이즈, 무인 매장, 가정, 렌탈), 운영 방식만 1~3문장으로 쓴다.
- 특허 내용이나 이 회사에 무엇을 팔면 좋을지는 쓰지 않는다.
- 근거로 실제로 연 페이지의 URL만 sources에 넣는다. 날짜를 알면 YYYY-MM-DD, 모르면 빈 문자열.
- 파일을 읽거나 명령을 실행하지 않는다.
"""

BIZ_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["found", "business", "sources"],
    "properties": {
        "found": {"type": "boolean"},
        "business": {"type": "string"},
        "sources": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["url", "title", "date"],
            "properties": {"url": {"type": "string"}, "title": {"type": "string"}, "date": {"type": "string"}}}},
    },
}

CARD_PROMPT = """너는 대학 기술이전 담당자를 돕는다. 아래 [우리 특허]를 이 [후보 회사]에 소개할 이유를 쓴다.

규칙
- 아래에 주어진 자료에 적힌 내용만 근거로 쓴다. 따로 아는 내용이나 추측은 쓰지 않는다.
- 근거 출원번호는 아래 목록에 있는 번호만 쓴다.
- 연결 기능은 다음 중에서만 고른다: {features}
- strength는 이 회사가 우리 특허를 필요로 할 가능성이다. 강함/보통/약함 중 하나.
- 연결이 약하면 억지로 꾸미지 말고 약함으로 둔다.
- 파일을 읽거나 명령을 실행하지 말고 바로 JSON으로 답한다.

[우리 특허]
{query}

[후보 회사]
{company}

[후보 회사의 특허]
{patents}
{biz}"""

CARD_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["strength", "reason", "features", "evidence"],
    "properties": {
        "strength": {"type": "string", "enum": ["강함", "보통", "약함"]},
        "reason": {"type": "string"},
        "features": {"type": "array", "items": {"type": "string", "enum": FEATURES}},
        "evidence": {"type": "array", "items": {"type": "string"}},
    },
}


def address(docs, company):
    for a in docs["출원인"]:
        for part in str(a).split("|"):
            if company in applicants(part):
                m = re.search(r"\(([^)]*)", re.sub(r"^\(주\)\s*", "", part.strip()))
                return m.group(1) if m else ""
    return ""


def url_ok(url):
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        return urllib.request.urlopen(req, timeout=10).status < 400
    except Exception:
        return False


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


if __name__ == "__main__":
    mode = sys.argv[1]
    _, docs = load()
    cands = candidates()
    if mode == "prepare_biz":
        write(DIR / "biz_schema.json", json.dumps(BIZ_SCHEMA, ensure_ascii=False))
        for n, c in enumerate(cands, 1):
            write(DIR / "biz_prompts" / f"{n:02d}.txt", BIZ_PROMPT.format(company=c, addr=address(docs, c)))
    elif mode == "prepare_cards":
        scores = np.load(ROOT / f"results/scores_{RUN}.npy")
        write(DIR / "card_schema.json", json.dumps(CARD_SCHEMA, ensure_ascii=False))
        for n, c in enumerate(cands, 1):
            ev = evidence(docs, scores, c)
            pats = "\n\n".join(f"- 출원번호 {r['출원번호']}: {r['발명의명칭']}\n  요약: {r['요약']}" for _, r in ev.iterrows())
            meta = json.dumps({"company": c, "given": [str(x) for x in ev["출원번호"]]}, ensure_ascii=False)
            bizf = DIR / "biz_out" / f"{n:02d}.json"
            b = json.loads(bizf.read_text(encoding="utf-8"))
            biz = f"\n[후보 회사의 사업 정보 (웹 검색)]\n{b['business']}\n" if b["found"] else "\n[후보 회사의 사업 정보 (웹 검색)]\n확인되지 않음\n"
            for variant, extra in (("nobiz", ""), ("biz", biz)):
                p = CARD_PROMPT.format(features=", ".join(FEATURES), query=QUERY, company=c, patents=pats, biz=extra)
                write(DIR / variant / "prompts" / f"{n:02d}.txt", p)
                write(DIR / variant / "prompts" / f"{n:02d}.meta.json", meta)
    elif mode == "check":
        J = pd.read_csv(ROOT / "results/judge_pool.csv").set_index("출원인")["메모"]
        rows = []
        for n, c in enumerate(cands, 1):
            b = json.loads((DIR / "biz_out" / f"{n:02d}.json").read_text(encoding="utf-8"))
            urls = [s["url"] for s in b["sources"]]
            row = {"번호": f"{n:02d}", "출원인": c, "사업정보찾음": b["found"], "사업정보": b["business"],
                   "출처수": len(urls), "열리는출처수": sum(url_ok(u) for u in urls), "출처": " / ".join(urls)}
            given = json.loads((DIR / "nobiz/prompts" / f"{n:02d}.meta.json").read_text(encoding="utf-8"))["given"]
            for v in ("nobiz", "biz"):
                card = json.loads((DIR / v / "out" / f"{n:02d}.json").read_text(encoding="utf-8"))
                row[f"강도_{v}"] = card["strength"]
                row[f"이유_{v}"] = card["reason"]
                # evidence에 설명 문장을 붙여 쓰는 경우가 있어 13자리 출원번호만 뽑아 검사한다
                nums = re.findall(r"\d{13}", " ".join(card["evidence"]))
                row[f"목록밖근거_{v}"] = " / ".join(x for x in nums if x not in given)
                row[f"형식어김_{v}"] = any(not re.fullmatch(r"\d{13}", e) for e in card["evidence"])
            row["판정메모"] = J.get(c)
            rows.append(row)
        df = pd.DataFrame(rows)
        df.to_csv(DIR / "compare.csv", index=False, encoding="utf-8-sig")
        summary = {
            "사업정보 찾음": int(df["사업정보찾음"].sum()),
            "출처 수 / 열리는 출처 수": [int(df["출처수"].sum()), int(df["열리는출처수"].sum())],
            "강도_nobiz": df["강도_nobiz"].value_counts().to_dict(),
            "강도_biz": df["강도_biz"].value_counts().to_dict(),
            "목록밖근거 카드": [int((df["목록밖근거_nobiz"] != "").sum()), int((df["목록밖근거_biz"] != "").sum())],
            "근거 형식 어김 카드": [int(df["형식어김_nobiz"].sum()), int(df["형식어김_biz"].sum())],
        }
        (DIR / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
        print(json.dumps(summary, ensure_ascii=False))
