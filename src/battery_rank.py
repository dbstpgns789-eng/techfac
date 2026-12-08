"""Rank battery evidence, then compare the original and simplified patent query."""

from collections import defaultdict
from hashlib import sha256
import json
import re
import unicodedata

import numpy as np
import pandas as pd

from battery_collect import OUT
from retrieve import score_tfidf


QUERY = '배터리의 진동을 반복해서 측정하고 누적된 진동과 피로도를 분석해 배터리의 이상 상태를 진단하는 기술'
ORIGINAL = ('배터리 진단 방법 및 시스템. 배터리 상태 진단 방법 및 시스템이 개시된다. 일 실시예에 따르면, '
            '배터리 상태 진단 방법은, 배터리의 진동 값을 반복 측정하는 단계; 및 상기 반복 측정되는 '
            '진동 값의 누적 값을 이용하여 상기 배터리의 상태를 진단하는 단계를 포함할 수 있다.')
SOURCES = ('kipris', 'ntis', 'openalex', 'kci')
BIG = re.compile(r'엘지에너지솔루션|엘지전자|엘지화학|삼성전자|삼성에스디아이|삼성sdi|현대자동차|현대모비스|기아|'
                 r'엘지이노텍|에이치디현대\w*|에이치디한국조선해양|효성\w*|디엘이앤씨|에스케이온|에스케이이노베이션|'
                 r'lgenergysolution|lgelectronics|lgchem|samsungsdi|samsungelectronics|samsung|doosan|'
                 r'hanwhasolutions|hyundaimotor|hyundaimotors|hyundaimotorgroup|hyundaimobis|skon|skinnovation', re.I)
RESEARCH = re.compile(r'대학교|산학협력단|대학$|연구원|기술원|한국전력공사|대한민국\(|병원|'
                      r'\b(?:University|College|Institute|Academy|Hospital|Laboratory|School)\b|'
                      r'Agency for Defense Development|Asan Medical Center|Rural Development Administration|'
                      r'Korean Association Of Science and Technology Studies|Max-Planck-POSTECH Center', re.I)
FOREIGN = re.compile(r'리미티드|엘티디|인코포레이티드|게엠베하|악티엔게젤샤프트|인크\.?$|아게$|엘엘씨$')
FIELDS = ['name', 'company_key', 'id', 'title', 'abstract', 'date', 'url', 'score', 'baseline_match']


def company_key(name):
    name = unicodedata.normalize('NFKC', name).casefold().strip()
    name = re.sub(r'\s*\(south korea\)$', '', name)
    name = re.sub(r'주식회사|유한회사|\(주\)|\(유\)', '', name)
    name = re.sub(r'[, .]+(?:co(?:rporation|rp)?\.?[,]?\s*)?(?:ltd|limited|inc|corp|corporation)\.?$', '', name)
    return re.sub(r'[^\w]|_', '', name)


def read(source):
    path = OUT / f'{source}.json'
    if not path.exists():
        return []
    result = json.loads(path.read_text(encoding='utf-8'))
    return result if isinstance(result, list) else []


def ranked(rows, scores, key_for, baseline=None):
    best = {}
    for row, score in zip(rows, scores, strict=True):
        for name in row['names']:
            key = key_for(name)
            if not key or (key in best and best[key]['score'] >= score):
                continue
            best[key] = dict(name=name, company_key=key, score=float(score),
                             baseline_match=key in baseline if baseline is not None else '',
                             **{field: row[field] for field in ('id', 'title', 'abstract', 'date', 'url')})
    return pd.DataFrame(sorted(best.values(), key=lambda row: (-row['score'], row['company_key'])), columns=FIELDS)


def candidate(row):
    name = row['name']
    return not (BIG.fullmatch(row['company_key']) or RESEARCH.search(name)
                or FOREIGN.search(name) or re.fullmatch(r'(?:[가-힣]{2,3}(?: 외 \d+인)?|미상|개인)', name))


def e5_scores(corpora):
    import torch
    from sentence_transformers import SentenceTransformer

    torch.set_num_threads(4)
    model = SentenceTransformer('intfloat/multilingual-e5-base', local_files_only=True)
    queries = model.encode(['query: ' + QUERY, 'query: ' + ORIGINAL], normalize_embeddings=True)
    for source, texts in corpora.items():
        print(f'{source}: encoding {len(texts)} documents', flush=True)
        vectors = model.encode(['passage: ' + text for text in texts], normalize_embeddings=True, batch_size=8)
        yield source, vectors @ queries.T


def corpus_text(rows):
    return [f"{row['title']}. {row['abstract']}" for row in rows]


def fingerprint(texts):
    data = json.dumps(['intfloat/multilingual-e5-base', QUERY, ORIGINAL, texts], ensure_ascii=False)
    return sha256(data.encode('utf-8')).hexdigest()


def main():
    corpora = {source: read(source) for source in SOURCES}
    if not corpora['kipris']:
        raise SystemExit('KIPRIS corpus required for novelty comparison')
    for source, rows in corpora.items():
        if any('abstract' not in row for row in rows):
            raise SystemExit(f'{source}: run battery_collect.py with TECHFAC_BATTERY_DIR set to a local data directory first')
    aliases = defaultdict(set)
    for row in corpora['kipris']:
        for name, alias in row['aliases']:
            if key := company_key(alias):
                aliases[key].add(company_key(name))

    def key_for(name):
        norm = company_key(name)
        matches = aliases.get(norm, ())
        return next(iter(matches)) if len(matches) == 1 else norm

    baseline = {key_for(name) for row in corpora['kipris'] for name in row['names']}
    summary = {}
    texts_by_source = {source: corpus_text(rows) for source, rows in corpora.items() if rows}
    scores_by_source, pending = {}, {}
    for source, texts in texts_by_source.items():
        path = OUT / f'{source}_e5.npy'
        stamp = path.with_suffix('.sha256')
        if path.exists() and stamp.exists() and stamp.read_text().strip() == fingerprint(texts):
            scores_by_source[source] = np.load(path)
        if source not in scores_by_source or scores_by_source[source].shape != (len(texts), 2):
            pending[source] = texts
    if pending:
        for source, scores in e5_scores(pending):
            path = OUT / f'{source}_e5.npy'
            np.save(path, scores)
            path.with_suffix('.sha256').write_text(fingerprint(pending[source]) + '\n', encoding='ascii')
            scores_by_source[source] = scores
    for source, rows in corpora.items():
        print(f'{source}: ranking {len(rows)} documents', flush=True)
        summary[source] = {'documents': len(rows), 'with_abstract': sum(bool(row['abstract']) for row in rows)}
        if not rows:
            continue
        texts = texts_by_source[source]
        scores = scores_by_source[source]
        ranking = ranked(rows, scores[:, 0], key_for, baseline if source != 'kipris' else None)
        ranking.to_csv(OUT / f'{source}_ranking.csv', index=False, encoding='utf-8-sig')
        eligible = ranking[ranking.apply(candidate, axis=1)] if len(ranking) else ranking
        if source != 'kipris':
            eligible = eligible[~eligible['baseline_match'].astype(bool)]
        review = eligible.head(20).copy()
        review.insert(0, 'rank', range(1, len(review) + 1))
        review.to_csv(OUT / f'{source}_review.csv', index=False, encoding='utf-8-sig')
        summary[source].update(organizations=len(ranking), review=len(review), eligible_for_review=len(eligible))
        if source == 'kipris':
            comparisons = {'e5_plain': scores[:, 0], 'e5_original': scores[:, 1],
                           'tfidf_plain': score_tfidf(QUERY, texts), 'tfidf_original': score_tfidf(ORIGINAL, texts)}
            top = {}
            for mode, comparison in comparisons.items():
                ordered = ranked(rows, comparison, key_for)
                ordered = ordered[ordered.apply(candidate, axis=1)].head(20)
                ordered.to_csv(OUT / f'comparison_{mode}.csv', index=False, encoding='utf-8-sig')
                top[mode] = set(ordered['company_key'])
            summary['comparison_overlap'] = {
                'e5_plain_vs_original': len(top['e5_plain'] & top['e5_original']),
                'tfidf_plain_vs_original': len(top['tfidf_plain'] & top['tfidf_original']),
                'e5_vs_tfidf_plain': len(top['e5_plain'] & top['tfidf_plain']),
                'e5_vs_tfidf_original': len(top['e5_original'] & top['tfidf_original']),
            }
    (OUT / 'summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
