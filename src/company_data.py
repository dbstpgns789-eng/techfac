"""E12: 기업 자료 데이터셋. 회사마다 날짜가 붙은 자료(특허·NTIS 과제)를 한 표로 합치고,
E11 정답 기업이 양도일 이전에 각 출처에 얼마나 잡히는지 센다.

python -X utf8 src/company_data.py collect  # 정답 기업별 KIPRIS 출원·NTIS 과제 → data/raw/company/
python -X utf8 src/company_data.py run      # events.csv(합친 표) → results/e12/ (건수만)

가설: 특허만 보면 정답 기업 상당수가 '자료 없음'이다. NTIS 과제를 더하면 양도 전 자료가 있는 정답 쌍이 늘어난다.
대조군: 같은 회사의 양도 전 특허 출원(이름 정확 일치).
통과 조건: NTIS를 더해 양도 전 자료가 있는 정답 쌍이 특허만 볼 때보다 10%p 이상 늘면 NTIS 후보 경로를 E11에 붙인다.

데이터셋(events.csv) 한 줄 = 회사 하나의 날짜 붙은 자료 하나: key, source, date, id, title.
  source: kipris(출원일) | ntis(과제 연도, 1월 1일로 둔다). 다른 출처(DART 등)도 같은 열로 붙인다.
회사 일치: 출원인·수행기관 이름의 company_key가 정답 key와 정확히 같을 때만 인정한다(E11 reach의 부분 일치 과대 집계를 고침).
시간 기준: 양도일 이전 자료만 센다. NTIS는 연도만 있어 '양도 연도보다 앞선 해'만 인정한다(보수적).
NTIS는 제3자 재제공 제한이 있어 과제명·원문은 data/raw/에만 두고 results/에는 건수만 쓴다.
"""
import json
import re
import sys
import time
from pathlib import Path

import pandas as pd
import requests
from bs4 import BeautifulSoup

from battery_collect import NTIS
from battery_rank import company_key
from retrieve import ROOT
from transfer_eval import gold_pairs, session_search

RAW = ROOT / "data/raw/company"
OUT = ROOT / "results/e12"
NTIS_PAGE = 100
NTIS_PAGES = 5


def ntis_projects(word):
    """NTIS 공개 과제 검색. 검색폼을 POST로 다시 보내야 쪽당 건수와 쪽 넘김이 먹는다."""
    rows = []
    with requests.Session() as s:
        page = BeautifulSoup(s.get(NTIS, params=dict(searchWord=word, dbt="projectU", sort="RANK/DESC"),
                                   timeout=25).content, "html.parser")
        form = page.select_one("form#searchForm")
        data = {i["name"]: i.get("value", "") for i in form.select("input[name]")
                if not i["name"].startswith("navigation")}
        for n in range(1, NTIS_PAGES + 1):
            data.update(pageNumber=str(n), gubun="link", pageYn="Y", pageSize=str(NTIS_PAGE))
            page = BeautifulSoup(s.post(NTIS, data=data, timeout=25).content, "html.parser")
            cards = page.select(".result-list-inner")
            for card in cards:
                link = card.select_one('a[href*="pjtId="]')
                info = [x.get_text(" ", strip=True) for x in card.select(".info-txt > .txt")]
                if link and len(info) >= 2:
                    rows.append(dict(id=link["href"].split("pjtId=")[1].split("&")[0], year=info[0], org=info[1],
                                     title=link.get_text(" ", strip=True)))
            if len(cards) < NTIS_PAGE:
                break
    return rows


def companies():
    _, pairs = gold_pairs()
    out = {}
    for p in pairs:
        out.setdefault(p["key"], p["company"])
    return out


def retry(fn, *args, tries=4):
    for n in range(tries):
        try:
            return fn(*args)
        except requests.RequestException:
            if n == tries - 1:
                raise
            time.sleep(20 * (n + 1))


def words(key, name):
    """검색어: 정규화한 key와, 기호를 살린 원래 상호(예: 나노-뷰). KIPRIS·NTIS는 기호가 빠지면 못 찾는다."""
    raw = re.sub(r"주식회사|\(주\)|유한회사|\(유\)", "", name).strip()
    return [key] + ([raw] if raw and raw != key else [])


def collect():
    (RAW / "ntis").mkdir(parents=True, exist_ok=True)
    (RAW / "kipris").mkdir(parents=True, exist_ok=True)
    for key, name in companies().items():
        f = RAW / "ntis" / f"{key}.json"
        if not f.exists():
            rows = [r for w in words(key, name) for r in retry(ntis_projects, w)]
            f.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
        f = RAW / "kipris" / f"{key}.json"
        if not f.exists():
            rows, total = [], 0
            for w in words(key, name):
                got, n = retry(session_search, f"AP=[{w}]")
                rows, total = rows + got, total + n
            keep = [dict(id=r.get("AN"), date=r.get("AD"), title=r.get("TL"), ap=r.get("AP")) for r in rows]
            f.write_text(json.dumps(dict(total=total, rows=keep), ensure_ascii=False), encoding="utf-8")
        print(key, "ok", flush=True)
        time.sleep(1)


def day(text):
    digits = "".join(ch for ch in str(text or "") if ch.isdigit())
    return f"{digits[:4]}-{digits[4:6]}-{digits[6:8]}" if len(digits) >= 8 else None


def events():
    rows = []
    for key in companies():
        for r in json.loads((RAW / "ntis" / f"{key}.json").read_text(encoding="utf-8")):
            if company_key(r["org"]) == key and r["year"].isdigit():
                rows.append(dict(key=key, source="ntis", date=f"{r['year']}-01-01", id=r["id"], title=r["title"]))
        k = json.loads((RAW / "kipris" / f"{key}.json").read_text(encoding="utf-8"))
        for r in k["rows"]:
            aps = [a.strip() for a in (r["ap"] or "").split("|")]
            if any(company_key(a) == key for a in aps) and day(r["date"]):
                rows.append(dict(key=key, source="kipris", date=day(r["date"]), id=r["id"], title=r["title"]))
    df = pd.DataFrame(rows).drop_duplicates(["key", "source", "id", "date"])
    df.to_csv(RAW / "events.csv", index=False, encoding="utf-8-sig")
    return df


def run():
    ev = events()
    _, pairs = gold_pairs()
    out = []
    for p in pairs:
        e = ev[ev.key == p["key"]]
        kip = e[(e.source == "kipris") & (e.date < p["transfer"])]
        nt = e[(e.source == "ntis") & (e.date.str[:4] < p["transfer"][:4])]
        out.append(dict(id=p["id"], key=p["key"], transfer=p["transfer"], kipris_before=len(kip),
                        ntis_before=len(nt), ntis_any=int((e.source == "ntis").sum())))
    df = pd.DataFrame(out)
    OUT.mkdir(parents=True, exist_ok=True)
    df.to_csv(OUT / "coverage.csv", index=False, encoding="utf-8-sig")
    n = len(df)
    kp, nt = df.kipris_before > 0, df.ntis_before > 0
    co = df.drop_duplicates("key")
    summary = dict(
        pairs=n, companies=len(co),
        pairs_with=dict(kipris=round(kp.mean(), 3), ntis=round(nt.mean(), 3), either=round((kp | nt).mean(), 3),
                        ntis_only=round((nt & ~kp).mean(), 3), none=round((~kp & ~nt).mean(), 3)),
        companies_with=dict(kipris=round((co.kipris_before > 0).mean(), 3), ntis=round((co.ntis_before > 0).mean(), 3),
                            ntis_ever=round((co.ntis_any > 0).mean(), 3)),
        passed=bool((kp | nt).mean() - kp.mean() >= 0.10),
    )
    (OUT / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    {"collect": collect, "run": run}[sys.argv[1]]()
