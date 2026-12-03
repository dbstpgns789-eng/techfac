"""Collect public evidence for the battery experiment. Run with --sample first."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from html import unescape
from itertools import zip_longest
import json
import os
from pathlib import Path
import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup
import requests


OUT = Path(os.environ.get("TECHFAC_BATTERY_DIR") or Path(__file__).resolve().parents[1] / "results/battery")
TERMS = ("배터리 진동 진단", "배터리 진동 피로", "battery vibration diagnosis", "battery vibration fatigue")
FIRST, LAST = "2020-01-01", "2026-12-03"
TARGET = "KR20240137949A"
KIPRIS = "https://www.kipris.or.kr"
KCI = "https://www.kci.go.kr"
KCI_ARTICLE = KCI + "/kciportal/ci/sereArticleSearch/ciSereArtiView.kci"
NTIS = "https://www.ntis.go.kr/ThSearchProjectList.do"
OPENALEX = "https://api.openalex.org/works"


def fetch(url, session=requests, **params):
    response = session.get(url, params=params, timeout=25)
    response.raise_for_status()
    return response


def soup(response):
    return BeautifulSoup(response.content, "html.parser")


def plain(value):
    return ' '.join(unescape(re.sub(r'<[^>]+>', '', value or '')).split())


def document(id, title, abstract, date, url, names, aliases=()):
    return dict(id=id, title=plain(title), abstract=plain(abstract), date=date,
                url=url, names=list(dict.fromkeys(n.strip() for n in names if n.strip())), aliases=list(aliases))


def patents(term, pages):
    query = f"({'*'.join(term.split())})*AD=[20200101~20261203]"
    with requests.Session() as session:
        landing = fetch(KIPRIS + "/khome/search/searchResult.do", session, queryText=query)
        form = soup(landing).select_one("#kpatSearchForm")
        data = {field['name']: field.get('value', '') for field in form.select('input[name]')}
        for page in range(1, pages + 1):
            data['currentPage'] = str(page)
            response = session.post(urljoin(KIPRIS, form['action']), data=data, timeout=30,
                                    headers={'Referer': landing.url, 'X-Requested-With': 'XMLHttpRequest'})
            response.raise_for_status()
            payload = response.json()
            if payload.get('resultCode') not in (None, '00'):
                raise ValueError(f"KIPRIS resultCode={payload['resultCode']}")
            results = payload.get('resultList', [])
            print(f"KIPRIS {term!r}, page {page}, {len(results)} documents", flush=True)
            if not results:
                break
            for item in results:
                public_id = "KR" + item['OPN'][2:] + "A" if item.get('OPN', '').isdigit() else ''
                if public_id == TARGET or not FIRST <= item['AD'] <= LAST:
                    continue
                if public_id:
                    url = f"https://patents.google.com/patent/{public_id}/ko"
                else:
                    url = KIPRIS + "/khome/search/searchResult.do?queryText=" + item['AN']
                names = item.get('AP', '').split('|')
                english = item.get('APE', '').split('|')
                aliases = zip(names, english) if len(names) == len(english) else ()
                yield document(item['AN'], item.get('TL'), item.get('AB'), item['AD'], url, names, aliases)


def openalex(term, pages):
    params = {'search': term, 'per_page': 50,
              'filter': f'authorships.institutions.country_code:KR,from_publication_date:{FIRST},to_publication_date:{LAST}',
              'select': 'id,doi,title,abstract_inverted_index,publication_date,authorships'}
    for page in range(1, pages + 1):
        results = fetch(OPENALEX, page=page, **params).json()['results']
        if not results:
            break
        for item in results:
            names = [institution['display_name'] for author in item['authorships']
                     for institution in author['institutions'] if institution['country_code'] == 'KR']
            abstract = ' '.join(word for _, word in sorted((pos, word)
                                for word, positions in (item.get('abstract_inverted_index') or {}).items()
                                for pos in positions))
            yield document(item['id'], item['title'], abstract, item['publication_date'],
                           item.get('doi') or item['id'], names)


def kci_ids(term):
    page = soup(fetch(KCI + '/kciportal/po/search/poArtiSearList.kci', **{'poSearchBean.queryText': term}))
    return list(dict.fromkeys(match[1] for anchor in page.select('a[href*="ciSereArtiView.kci"]')
                              if (match := re.search(r'artiId=(ART\d+)', anchor['href']))))


def kci_article(id):
    response = fetch(KCI_ARTICLE, **{'sereArticleSearchBean.artiId': id})
    page = soup(response)
    institution = page.select_one('input[name="hdnInsiNm"]')
    landing = soup(fetch(KCI + '/kciportal/landing/article.kci', arti_id=id))
    tags = {tag.get('name'): tag.get('content', '') for tag in landing.select('meta[name^="citation_"]')}
    date = tags.get('citation_publication_date', '').replace('/', '-')
    if len(date) == 4:
        date += '-01-01'
    if len(date) == 7:
        date += '-01'
    if not FIRST <= date <= LAST:
        return None
    names = institution.get('value', '').split(',') if institution else []
    return document(id, tags.get('citation_title'), tags.get('citation_abstract'), date, response.url, names)


def ntis_status():
    """Check official public search when the authenticated API rejects the key."""
    checks = {}
    for term in TERMS:
        try:
            page = soup(fetch(NTIS, searchWord=term, dbt='projectU', sort='RANK/DESC'))
            projects = page.select('a[href*="project/pjtInfo.do?pjtId="]')
            if projects:
                checks[term] = f'found {len(projects)} links; inspect the public project detail before collecting'
            else:
                checks[term] = 'no_results' if page.select_one('.noData') else 'unrecognized_response'
        except requests.RequestException as exc:
            checks[term] = type(exc).__name__
    return checks


def ntis_exploratory():
    """Public result cards expose titles, years, and named participating organizations."""
    groups = []
    for term in ('배터리 진동', '배터리 진단'):
        page = soup(fetch(NTIS, searchWord=term, dbt='projectU', sort='RANK/DESC'))
        rows = {}
        for card in page.select('.result-list-inner'):
            link = card.select_one('a[href*="project/pjtInfo.do?pjtId="]')
            info = [part.get_text(' ', strip=True) for part in card.select('.info-txt > .txt')]
            if not link or len(info) < 2 or not '2020' <= info[0] <= '2026':
                continue
            id = re.search(r'pjtId=(\d+)', link['href'])[1]
            title = re.sub(r'^「[^」]+」\s*', '', link.get_text(' ', strip=True))
            if id not in rows:
                rows[id] = document(id, title, '', info[0], link['href'], [info[1]])
            elif info[1] not in rows[id]['names']:
                rows[id]['names'].append(info[1])
        groups.append(rows)
    for id in groups[0].keys() & groups[1].keys():
        groups[0][id]['names'] = list(dict.fromkeys(groups[0][id]['names'] + groups[1][id]['names']))
    return round_robin([list(rows.values()) for rows in groups])


def round_robin(lists, limit=100):
    rows = {}
    for group in zip_longest(*lists):
        for row in group:
            if row and row['title'] and row['id'] not in rows:
                rows[row['id']] = row
                if len(rows) == limit:
                    return list(rows.values())
    return list(rows.values())


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('source', choices=('kipris', 'openalex', 'kci', 'ntis', 'ntis_exploratory'))
    cli.add_argument('--sample', action='store_true')
    args = cli.parse_args()
    source = args.source
    terms = TERMS[:1] if args.sample else TERMS
    if source == 'ntis':
        result = ntis_status()
    elif source == 'ntis_exploratory':
        result = ntis_exploratory()
    else:
        pages = 1 if args.sample else (4 if source == 'kipris' else 2)
        with ThreadPoolExecutor(max_workers=4) as pool:
            if source == 'kci':
                ids = [(term, kci_ids(term)) for term in terms]
                hits = list(dict.fromkeys(id for _, term_ids in ids for id in term_ids))
                articles = dict(zip(hits, pool.map(kci_article, hits)))
                groups = [[articles[id] for id in term_ids] for _, term_ids in ids]
            else:
                collect = patents if source == 'kipris' else openalex
                groups = [list(collect(term, pages)) for term in terms]
        result = round_robin(groups, 1 if args.sample else 100)
        if args.sample:
            result = [row for row in round_robin(groups) if row['names'] and row['abstract']][:1]
    target = OUT / f'{source}{"_sample" if args.sample else ""}.json'
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(source, len(result), target.name)


if __name__ == '__main__':
    main()
