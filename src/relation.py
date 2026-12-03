"""E8 보완/대체 판정: E6 사업 정보 카드 프롬프트에 '겹치는 기능 / 빠진 기능' 판정을 더해 다시 만든다.

python src/relation.py prepare   # results/e8/prompts/*.txt
python src/relation.py check     # results/e8/relation.csv
"""
import json, re, sys
from pathlib import Path
from build_cards import FEATURES

ROOT = Path(__file__).resolve().parents[1]
SRC, DIR = ROOT / "results/e6/biz/prompts", ROOT / "results/e8"

EXTRA = """
추가 판정
- overlap: 우리 특허 기능 가운데 [후보 회사의 특허]에 이미 같은 기능이 적혀 있는 것.
- missing: 우리 특허 기능 가운데 [후보 회사의 특허]에 없는 것.
- 둘 다 다음 중에서만 고른다: {features}
- relation: 우리 특허가 이 회사에 없는 기능을 채워 주면 보완, 이미 같은 기능을 가지고 있어 살 이유가 약하면 대체, 자료로 가를 수 없으면 판단 어려움.
- relation_reason: 그렇게 본 이유를 한 문장으로. [후보 회사의 특허]에 적힌 내용만 근거로 쓴다.
"""

SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["strength", "relation", "overlap", "missing", "relation_reason", "reason", "evidence"],
    "properties": {
        "strength": {"type": "string", "enum": ["강함", "보통", "약함"]},
        "relation": {"type": "string", "enum": ["보완", "대체", "판단 어려움"]},
        "overlap": {"type": "array", "items": {"type": "string", "enum": FEATURES}},
        "missing": {"type": "array", "items": {"type": "string", "enum": FEATURES}},
        "relation_reason": {"type": "string"},
        "reason": {"type": "string"},
        "evidence": {"type": "array", "items": {"type": "string"}},
    },
}

if __name__ == "__main__":
    mode = sys.argv[1]
    if mode == "prepare":
        (DIR / "prompts").mkdir(parents=True, exist_ok=True)
        (DIR / "schema.json").write_text(json.dumps(SCHEMA, ensure_ascii=False), encoding="utf-8")
        for f in sorted(SRC.glob("[0-9][0-9].txt")):
            p = f.read_text(encoding="utf-8") + EXTRA.format(features=", ".join(FEATURES))
            (DIR / "prompts" / f.name).write_text(p, encoding="utf-8")
    elif mode == "check":
        import pandas as pd
        rows = []
        for f in sorted((DIR / "out").glob("[0-9][0-9].json")):
            o = json.loads(f.read_text(encoding="utf-8"))
            meta = json.loads((SRC / f"{f.stem}.meta.json").read_text(encoding="utf-8"))
            nums = re.findall(r"\d{13}", " ".join(o["evidence"]))
            rows.append({"번호": f.stem, "출원인": meta["company"], "관계": o["relation"], "강도": o["strength"],
                         "겹침": " / ".join(o["overlap"]), "빠짐": " / ".join(o["missing"]),
                         "겹침빠짐중복": bool(set(o["overlap"]) & set(o["missing"])),
                         "관계이유": o["relation_reason"],
                         "목록밖근거": " / ".join(x for x in nums if x not in meta["given"])})
        df = pd.DataFrame(rows)
        df.to_csv(DIR / "relation.csv", index=False, encoding="utf-8-sig")
        print(df["관계"].value_counts().to_dict(), "목록밖", int((df["목록밖근거"] != "").sum()),
              "겹침빠짐중복", int(df["겹침빠짐중복"].sum()))
