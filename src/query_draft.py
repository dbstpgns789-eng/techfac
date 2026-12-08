"""특허 제목·요약으로 검색 문장 초안과 수집 검색어를 LLM에게 받는다(비용 없이 codex exec, 새 세션).

사용: python -X utf8 src/query_draft.py
결과: results/battery/query_draft.json (프롬프트, 출력, 생성 시각, 기존 검색어와의 겹침)
LLM에는 기존 검색어(TERMS)를 보여 주지 않는다. 실제 서비스에서는 API나 로컬 모델 호출로 바꾼다.
"""
from datetime import datetime
import json
from pathlib import Path
import subprocess
import tempfile

from battery_collect import TARGET, TERMS
from battery_rank import ORIGINAL

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "results/battery/query_draft.json"
TERM = {"type": "object", "additionalProperties": False, "required": ["term", "source_phrase"],
        "properties": {"term": {"type": "string"}, "source_phrase": {"type": "string"}}}
SCHEMA = {"type": "object", "additionalProperties": False,
          "required": ["query_draft", "terms_specific", "terms_specific_en", "terms_broad"],
          "properties": {"query_draft": {"type": "string"},
                         "terms_specific": {"type": "array", "items": TERM},
                         "terms_specific_en": {"type": "array", "items": TERM},
                         "terms_broad": {"type": "array", "items": TERM}}}
PROMPT = f"""대학 기술이전 담당자가 아래 특허를 사 갈 국내 기업을 찾으려 한다. 아래 특허 내용만 사용하라.

특허 {TARGET}
{ORIGINAL}

1. query_draft: 기업 담당자가 읽고 이해할 수 있게 핵심 기능을 풀어 쓴 한국어 한 문장. 기존 문서와 의미 유사도를 비교하는 검색 문장으로 쓴다.
2. terms_specific: 특허 DB(KIPRIS)와 국가 R&D 과제 DB(NTIS)에 넣을 구체적인 한국어 검색어 2~4개. 각 2~3단어.
3. terms_specific_en: terms_specific에 대응하는 영어 검색어(논문 DB용).
4. terms_broad: 구체적인 검색어 결과가 부족할 때 쓸 넓은 한국어 검색어 2~3개. 각 1~2단어.
각 검색어의 source_phrase에는 근거가 된 특허 원문 구절을 그대로 옮긴다."""


def words(term):
    return frozenset(term.lower().split())


def main():
    with tempfile.TemporaryDirectory() as empty:
        schema, last = Path(empty, "schema.json"), Path(empty, "out.json")
        schema.write_text(json.dumps(SCHEMA, ensure_ascii=False), encoding="utf-8")
        subprocess.run(["codex", "exec", "--ephemeral", "--ignore-user-config", "--ignore-rules",
                        "--skip-git-repo-check", "-s", "read-only", "-C", empty,
                        "--output-schema", str(schema), "-o", str(last), "-"],
                       input=PROMPT, text=True, encoding="utf-8", check=True, capture_output=True)
        draft = json.loads(last.read_text(encoding="utf-8"))
    existing = {words(t) for t in TERMS}
    new = [t["term"] for t in draft["terms_specific"] + draft["terms_specific_en"]]
    overlap = [t for t in new if words(t) in existing]
    OUT.write_text(json.dumps({"patent": TARGET, "generated_at": datetime.now().isoformat(timespec="seconds"),
                               "llm": "codex exec (새 세션, 기존 검색어 미제공)", "prompt": PROMPT,
                               "draft": draft, "existing_terms": list(TERMS),
                               "overlap": overlap, "overlap_ratio": f"{len(overlap)}/{len(new)}"},
                              ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(draft, ensure_ascii=False, indent=1))
    print("겹침", len(overlap), "/", len(new), overlap)


if __name__ == "__main__":
    main()
