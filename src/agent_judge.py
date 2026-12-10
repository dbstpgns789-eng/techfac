"""후보 판정 에이전트와 반박 에이전트. 회사마다 새 LLM 세션이 웹 검색으로 근거를 찾는다.

python -X utf8 src/agent_judge.py judge  CANDIDATES.json OUT_DIR    # 1차 판정
python -X utf8 src/agent_judge.py review JUDGE_DIR OUT_DIR           # 1차 '쓸 만함'만 반박 검토

CANDIDATES.json: [{name, company_key, title, id}, ...] (battery_hybrid.py 결과의 top20).
백엔드는 codex exec --search를 먼저 쓰고, 실패하면(크레딧 소진 등) claude -p로 넘어간다.
결과는 회사별 JSON이고 이미 있는 회사는 건너뛴다. 세션은 빈 임시 폴더에서 열어 저장소 내용을 보지 않는다.
"""
import json
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from battery_rank import ORIGINAL

LEVEL = {"type": "string", "enum": ["문제 없음", "약한 우려", "강한 우려", "확인 불가"]}
Q = {"type": "object", "additionalProperties": False, "required": ["answer", "evidence", "concern"],
     "properties": {"answer": {"type": "string"}, "evidence": {"type": "array", "items": {"type": "string"}},
                    "concern": LEVEL}}
JUDGE_SCHEMA = {"type": "object", "additionalProperties": False,
                "required": ["judgment", "is_sme", "business", "apply", "reason", "evidence"],
                "properties": {"judgment": {"type": "string", "enum": ["쓸 만함", "애매함", "아님", "확인 불가"]},
                               "is_sme": {"type": "string", "enum": ["중소기업", "중견·대기업", "연구기관·공공", "확인 불가"]},
                               "business": {"type": "string"}, "apply": {"type": "string"},
                               "reason": {"type": "string"}, "evidence": {"type": "array", "items": {"type": "string"}}}}
REVIEW_SCHEMA = {"type": "object", "additionalProperties": False,
                 "required": ["capacity", "overlap", "vibration_need", "verdict", "verdict_reason"],
                 "properties": {"capacity": Q, "overlap": Q, "vibration_need": Q,
                                "verdict": {"type": "string", "enum": ["쓸 만함 유지", "애매함으로 하향", "아님으로 하향"]},
                                "verdict_reason": {"type": "string"}}}


def judge_prompt(c):
    return f"""대학 기술이전 담당자가 아래 대학 특허를 사 갈 국내 기업을 찾고 있다.

대학 특허: {ORIGINAL}

후보 기업: {c['name']}
이 기업이 낸 가장 관련 있는 특허 제목: {c['title']}

웹 검색으로 이 기업의 실제 사업(제품, 고객, 운영 방식)과 규모를 확인하고 판정하라.
- 쓸 만함: 국내 중소기업이고, 배터리의 반복 진동 측정·누적 진동 기반 상태 진단을 적용할 제품이나 업무가 실제로 있다.
- 애매함: 배터리 관련 사업은 있으나 진동 누적 진단을 붙일 곳이 불분명하다.
- 아님: 대기업·중견기업·연구기관·공공기관이거나, 배터리 진단과 무관하다.
- 확인 불가: 사업을 확인할 공개 자료가 없다.
business에는 출처에서 확인한 사실만, apply에는 적용 가능성에 대한 판단을 쓴다. 확인하지 못한 것은 확인하지 못했다고 쓴다.
evidence에는 실제로 열어 본 출처 URL만 넣는다. 동명 회사에 주의하라."""


def review_prompt(j):
    first = {k: j[k] for k in ("judgment", "is_sme", "business", "apply", "reason", "evidence")}
    return f"""너는 기술이전 후보 판정을 반박하는 검토자다. 다른 검토자가 아래 기업을 '쓸 만함'으로 판정했다.
그 판정이 과대평가인지 찾는 것이 너의 일이다. 판정을 지지하는 근거만 모으지 말고, 반대 근거를 먼저 찾아라.

대학 특허: {ORIGINAL}
후보 기업: {j['name']}
1차 판정(JSON): {json.dumps(first, ensure_ascii=False)}

웹 검색으로 확인해 세 질문에 답하라.
1. capacity: 이 기업의 규모(매출, 인원, 투자)로 특허 매입이나 기술이전 비용을 감당할 수 있는가.
2. overlap: 이 기업이 이미 가진 진단 기술·특허가 대학 특허와 겹쳐 대체 관계인가, 빠진 부분을 채우는 보완 관계인가.
3. vibration_need: 이 기업의 실제 제품·현장에서 배터리 진동을 반복 측정할 동기가 있는가, 아니면 1차 판정이 진동 센서를 억지로 붙인 적용인가.
각 답의 evidence에는 실제로 열어 본 URL만 넣고, 확인하지 못한 것은 확인하지 못했다고 쓴다.
마지막으로 verdict와 그 이유를 쓴다."""


def ask(prompt, schema):
    """codex를 먼저, 실패하면 claude. (결과, 백엔드 이름)을 돌려준다."""
    with tempfile.TemporaryDirectory() as d:
        sch, last = Path(d, "schema.json"), Path(d, "out.json")
        sch.write_text(json.dumps(schema, ensure_ascii=False), encoding="utf-8")
        r = subprocess.run(["codex", "--search", "exec", "--ephemeral", "--ignore-user-config", "--ignore-rules",
                            "--skip-git-repo-check", "-s", "read-only", "-C", d, "--output-schema", str(sch),
                            "-o", str(last), "-"], input=prompt, text=True, encoding="utf-8", capture_output=True)
        if r.returncode == 0 and last.exists():
            return json.loads(last.read_text(encoding="utf-8")), "codex exec --search"
        r = subprocess.run(["claude", "-p", "--output-format", "json", "--json-schema", json.dumps(schema),
                            "--allowedTools", "WebSearch", "WebFetch"], input=prompt, text=True,
                           encoding="utf-8", capture_output=True, cwd=d, check=True)
        return json.loads(r.stdout)["structured_output"], "claude -p"


def run(items, out_dir, make):
    out_dir.mkdir(parents=True, exist_ok=True)

    def one(item):
        path = out_dir / f"{item['company_key']}.json"
        if path.exists():
            return
        prompt, schema = make(item)
        res, backend = ask(prompt, schema)
        res.update(name=item["name"], company_key=item["company_key"], patent_title=item.get("title"),
                   patent_id=item.get("id"), backend=backend)
        path.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
        print(item["name"], res.get("judgment") or res.get("verdict"), backend, flush=True)
    with ThreadPoolExecutor(3) as ex:
        list(ex.map(one, items))


def main():
    cmd, src, out = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3])
    if cmd == "judge":
        data = json.loads(src.read_text(encoding="utf-8"))
        run(data["top20"] if isinstance(data, dict) else data, out, lambda c: (judge_prompt(c), JUDGE_SCHEMA))
    else:
        firsts = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(src.glob("*.json"))]
        run([j for j in firsts if j["judgment"] == "쓸 만함"], out, lambda j: (review_prompt(j), REVIEW_SCHEMA))


if __name__ == "__main__":
    main()
