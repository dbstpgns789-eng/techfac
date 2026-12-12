"""12/15 발표용 데모 화면: E15 에이전트 실행 결과를 presentation/demo.html로 만든다.

python -X utf8 src/pitch_demo.py

숫자는 결과 파일에서 직접 읽는다(presentation/facts.md와 같은 출처). 카드 문장은 판정·반박 JSON을
줄여 쓴 것이고, 문장마다 원문 파일을 src로 남겨 검증할 수 있게 한다. 반박의 capacity(재무) 문장은 쓰지 않는다.
"""
import json
import re
from pathlib import Path

from battery_rank import BIG, FOREIGN, ORIGINAL, RESEARCH, company_key

ROOT = Path(__file__).resolve().parents[1]
AGENT = ROOT / "results/battery_agent"
OUT = ROOT / "presentation"

# 카드 문장: 판정(judge)·반박(review) 원문을 줄인 것. 새 사실을 더하지 않는다.
CARDS = {
    "라이드": dict(
        does="전기차 시승·판매 앱(라이드나우)과 렌터카 방문 정비(라이드케어)를 운영",
        apply="장기렌터카 정기점검·반납 검사에서 팩 진동 누적값을 보조 지표로 쓰자는 제안 (진동 수집 여부는 미확인)",
        con_vibration="반납 때 센서를 달아도 그 전 운행 중 진동 이력은 얻을 수 없다",
        con_overlap="자사 출원은 BMS 데이터로 배터리 가치를 매기는 방식이라, 겹치기보다 조건부 보완",
    ),
    "배터랩": dict(
        does="전기차·ESS 배터리 팩의 셀 단위 임피던스(EIS) 진단 보드와 화재 예측 서비스",
        apply="진단 보드에 진동 센서를 더해 누적 진동값을 보조 지표로 쓰자는 제안",
        con_vibration="공개 사양은 임피던스·전압·전류·온도뿐, 진동 센서는 확인되지 않음",
        con_overlap="측정 신호가 달라 대체보다 보완 쪽",
    ),
    "민테크": dict(
        does="임피던스 기반 배터리 진단 장비, 배터리 데이터 분석(B-OnScope)과 운행 중 진단 시제품",
        apply="운행 중 진단에 진동 센서를 더해 누적 진동값을 보조 지표로 쓰자는 제안",
        con_vibration="팩 진동 센서 탑재나 고객 요구는 확인되지 않음",
        con_overlap="진단 목적은 겹치지만 측정 방식이 달라 보완 가능성이 더 큼",
    ),
}
HERO = "라이드"
PICKS = ["라이드", "배터랩", "민테크"]


def short(name):
    return re.sub(r"주식회사|\(주\)|㈜", "", name).strip()


def domains(urls):
    out = []
    for u in urls:
        m = re.match(r"https?://(?:www\.)?([^/]+)", u)
        if m and m[1] not in out:
            out.append(m[1])
    return out[:4]


def removed_counts():
    docs = {}
    for p in (ROOT / "data/raw/battery/kipris_llm.json", ROOT / "data/raw/battery_ipc/kipris_G01R31_36.json"):
        for d in json.loads(p.read_text(encoding="utf-8")):
            docs.setdefault(d["id"], d)
    names = {}
    for d in docs.values():
        for n in d["names"]:
            if (k := company_key(n)):
                names.setdefault(k, n)
    c = {"대기업": 0, "대학·연구기관": 0, "해외 법인": 0, "개인": 0}
    for k, n in names.items():  # battery_rank.candidate()와 같은 순서로 분류
        if BIG.fullmatch(k):
            c["대기업"] += 1
        elif RESEARCH.search(n):
            c["대학·연구기관"] += 1
        elif FOREIGN.search(n):
            c["해외 법인"] += 1
        elif re.fullmatch(r"(?:[가-힣]{2,3}(?: 외 \d+인)?|미상|개인)", n):
            c["개인"] += 1
    return c


def main():
    rank = json.loads((AGENT / "ranking.json").read_text(encoding="utf-8"))
    draft = json.loads((ROOT / "results/battery/query_draft.json").read_text(encoding="utf-8"))["draft"]
    top = []
    for i, r in enumerate(rank["top20"], 1):
        j = json.loads((AGENT / "judge" / f"{r['company_key']}.json").read_text(encoding="utf-8"))
        rv = AGENT / "review" / f"{r['company_key']}.json"
        rv = json.loads(rv.read_text(encoding="utf-8")) if rv.exists() else None
        top.append(dict(rank=i, key=r["company_key"], name=short(r["name"]), score=round(r["score"], 4),
                        llm_route="kipris_llm" in r["routes"], judgment=j["judgment"], sme=j["is_sme"],
                        review=rv["verdict"] if rv else None,
                        note="현대자동차그룹 계열" if r["company_key"] == "현대케피코" else None))
    cards = {}
    for k in PICKS:
        j = json.loads((AGENT / "judge" / f"{k}.json").read_text(encoding="utf-8"))
        rv = json.loads((AGENT / "review" / f"{k}.json").read_text(encoding="utf-8"))
        cards[k] = dict(CARDS[k], name=short(j["name"]), patent=j["patent_title"], first=j["judgment"],
                        after=rv["verdict"].replace("으로 하향", ""), vib=rv["vibration_need"]["concern"],
                        overlap=rv["overlap"]["concern"], sources=domains(j["evidence"]),
                        src=[f"results/battery_agent/judge/{k}.json", f"results/battery_agent/review/{k}.json"])
    routes = rank["documents_by_route"]
    data = dict(
        patent=dict(title="배터리 진단 방법 및 시스템", applicant="한양대학교 ERICA 산학협력단",
                    pub="KR20240137949A", reg="KR102847114B1", filed="2023-03-09",
                    abstract=ORIGINAL.split(". ", 1)[1]),
        agent=dict(query=draft["query_draft"], terms=[t["term"] for t in draft["terms_specific"]]),
        collect=dict(ipc="G01R31/36", ipc_docs=routes["kipris_G01R31_36"], llm_docs=routes["kipris_llm"],
                     total=rank["documents"], overlap=routes["kipris_G01R31_36"] + routes["kipris_llm"] - rank["documents"],
                     applicants=rank["applicants"], removed=removed_counts(), passed=rank["passed_filter"]),
        top20=top, cards=cards, hero=HERO, picks=PICKS,
        tally={k: sum(t["judgment"] == k for t in top) for k in ("쓸 만함", "애매함", "아님", "확인 불가")},
        reviewed=sum(t["review"] is not None for t in top),
    )
    assert sum(data["collect"]["removed"].values()) + data["collect"]["passed"] == data["collect"]["applicants"]
    html = (OUT / "demo_template.html").read_text(encoding="utf-8")
    (OUT / "demo.html").write_text(html.replace("__DATA__", json.dumps(data, ensure_ascii=False).replace("</", "<\\/")),
                                   encoding="utf-8")
    (OUT / "demo_data.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print("demo.html", data["collect"], data["tally"])


if __name__ == "__main__":
    main()
