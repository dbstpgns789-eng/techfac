"""배터리 특허 데모: 기존 E5 순위·판정에 '어떤 검색어·출처로 찾았는지'를 붙여 데모 화면을 만든다.

사용:
  python -X utf8 src/battery_demo.py fetch   # 검색어별 KIPRIS·NTIS 결과를 다시 받아 출처만 기록
  python -X utf8 src/battery_demo.py build   # diagrams/battery_demo.html 생성

fetch는 수집 스냅샷(kipris.json 등)과 E5 순위를 바꾸지 않는다. 문서 ID별로 어떤 검색어에 걸렸는지만
results/battery/provenance.json에 남긴다. NTIS는 판정 파일에 있는 기관의 과제만 남긴다(재제공 범위 최소화).
"""
import csv
import json
import re
import sys
from pathlib import Path
from urllib.parse import urljoin

from battery_collect import NTIS, TERMS, fetch as get, patents, soup
from battery_rank import ORIGINAL, QUERY, company_key

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "results/battery"  # 공개 결과 폴더에 고정한다(TECHFAC_BATTERY_DIR와 무관)
NTIS_TERMS = ("배터리 진동", "배터리 진단")  # battery_collect.py ntis_exploratory와 같은 검색어
PROVENANCE = OUT / "provenance.json"
CARDS = OUT / "demo_cards.csv"  # 카드 문장(사업·적용 지점). 판정 근거에서 옮겨 적은 것이며 코드가 덮어쓰지 않는다.
PATENT = {
    "no": "KR20240137949A",
    "title": "배터리 진단 방법 및 시스템",
    "url": "https://patents.google.com/patent/KR20240137949A/ko",
    "abstract": ORIGINAL.split(". ", 1)[1],
}
ORDER = {"쓸 만함": 0, "애매함": 1, "확인 불가": 2, "아님": 3}


def read_csv(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def ntis_cards(term):
    """NTIS 공개 검색 첫 페이지의 과제 카드(제목, 연도, 수행기관). ntis_exploratory와 같은 파싱."""
    rows = {}
    for card in soup(get(NTIS, searchWord=term, dbt='projectU', sort='RANK/DESC')).select('.result-list-inner'):
        link = card.select_one('a[href*="project/pjtInfo.do?pjtId="]')
        info = [part.get_text(' ', strip=True) for part in card.select('.info-txt > .txt')]
        if not link or len(info) < 2 or not '2020' <= info[0] <= '2026':
            continue
        id = re.search(r'pjtId=(\d+)', link['href'])[1]
        row = rows.setdefault(id, dict(title=re.sub(r'^「[^」]+」\s*', '', link.get_text(' ', strip=True)),
                                       date=info[0], url=urljoin('https://www.ntis.go.kr/', link['href']), names=[]))
        if info[1] not in row['names']:
            row['names'].append(info[1])
    return rows


def fetch():
    judged = {row["company_key"] for row in read_csv(OUT / "judgments.csv")}
    kipris = {}
    for term in TERMS:
        for doc in patents(term, 4):
            kipris.setdefault(doc["id"], [])
            if term not in kipris[doc["id"]]:
                kipris[doc["id"]].append(term)
    ntis = {}
    for term in NTIS_TERMS:
        for id, row in ntis_cards(term).items():
            orgs = [n for n in row["names"] if company_key(n) in judged]
            if not orgs:
                continue
            kept = ntis.setdefault(id, dict(id=id, title=row["title"], year=row["date"], url=row["url"],
                                            names=[], terms=[]))
            kept["names"] += [n for n in orgs if n not in kept["names"]]
            kept["terms"] += [term] if term not in kept["terms"] else []
    PROVENANCE.write_text(json.dumps({"kipris_terms": kipris, "ntis_projects": list(ntis.values())},
                                     ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("KIPRIS 문서", len(kipris), "· NTIS 과제(판정 기관)", len(ntis))


def links(cell):
    return [u.strip() for u in (cell or "").split("|") if u.strip()]


def build():
    prov = json.loads(PROVENANCE.read_text(encoding="utf-8"))
    snapshot = {row["id"]: row for row in json.loads((OUT / "kipris.json").read_text(encoding="utf-8"))}
    review = {row["company_key"]: row for row in read_csv(OUT / "kipris_review.csv")}
    kci = {row["company_key"]: row for row in read_csv(OUT / "kci_review.csv")}
    text = {row["company_key"]: row for row in read_csv(CARDS)}
    cards = []
    for j in read_csv(OUT / "judgments.csv"):
        key, source = j["company_key"], j["source"]
        found = []  # 이 회사를 찾은 자료: 출처, 검색어, 문서, 링크
        if source == "kipris":
            r = review[key]
            found.append(dict(source="KIPRIS 특허", kind="출원인", id=r["id"], title=r["title"], date=r["date"],
                              url=r["url"], terms=prov["kipris_terms"].get(r["id"], []),
                              rank=int(r["rank"]), score=round(float(r["score"]), 3), name=r["name"]))
        elif source == "kci":
            r = kci[key]
            found.append(dict(source="KCI 논문", kind="저자 소속", id=r["id"], title=r["title"], date=r["date"],
                              url=r["url"], terms=list(TERMS), rank=int(r["rank"]),
                              score=round(float(r["score"]), 3), name=r["name"]))
        for p in prov["ntis_projects"]:
            names = [n for n in p["names"] if company_key(n) == key]
            if names:
                found.append(dict(source="NTIS 과제", kind="수행기관", id=p["id"], title=p["title"], date=p["year"],
                                  url=p["url"], terms=p["terms"], name=names[0]))
        t = text.get(key, {})
        cards.append(dict(key=key, name=found[0]["name"] if found else key, judgment=j["judgment"],
                          reason=j["reason"], business=t.get("business", ""), apply=t.get("apply", ""),
                          found=found, evidence=links(j["business_evidence"])))
    cards.sort(key=lambda c: (ORDER[c["judgment"]], min((f.get("rank", 99) for f in c["found"]), default=99)))
    kipris_ids = set(prov["kipris_terms"])
    data = dict(
        patent=PATENT, query=QUERY,
        pool=dict(terms=list(TERMS), ntis_terms=list(NTIS_TERMS),
                  kipris_docs=len(snapshot), kipris_orgs=json.loads((OUT / "summary.json").read_text(
                      encoding="utf-8"))["kipris"]["organizations"],
                  kipris_eligible=json.loads((OUT / "summary.json").read_text(encoding="utf-8"))["kipris"][
                      "eligible_for_review"], kipris_review=len(review), kipris_refetched=len(kipris_ids),
                  kipris_still_found=len(kipris_ids & snapshot.keys()),
                  ntis_projects=len(prov["ntis_projects"])),
        cards=cards)
    template = (ROOT / "diagrams/battery_demo_template.html").read_text(encoding="utf-8")
    html = template.replace("__DATA__", json.dumps(data, ensure_ascii=False).replace("</", "<\\/"))
    (ROOT / "diagrams/battery_demo.html").write_text(html, encoding="utf-8")
    print("카드", len(cards), "→ diagrams/battery_demo.html")


if __name__ == "__main__":
    {"fetch": fetch, "build": build}[sys.argv[1]]()
