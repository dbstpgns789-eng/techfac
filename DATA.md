# 공개 데이터와 재현 방법

이 저장소는 프로젝트 코드, 기획서, 데모, 실험 점수·순위, 판정 파일과 출처 링크를 담고 있다. 배터리 수집 스냅샷과 순위표에는 비교에 사용한 문서 ID와 제목을 실었다. 특허·논문 초록 원문, KIPRIS 엑셀 내보내기와 합본, NTIS 보조 탐색의 원본 스냅샷, 원문을 포함한 실행 프롬프트, 실행 로그와 임베딩 캐시는 로컬에서 관리한다. [KIPRISPlus 데이터 및 재배포 안내](https://plus.kipris.or.kr/portal/bbs/Faq_info.do?buttonIndex=&pageIndex=9), [OpenAlex 콘텐츠 권리 안내](https://help.openalex.org/access/fulltext/), [KCI 오픈액세스 안내](https://www.kci.go.kr/kciportal/ss-mng/bbs/bbsHelp10.kci)

## 배터리 실험

Python 환경에서 아래 패키지와 E5 모델을 준비한다. 새로 계산하려면 [배터리 실험의 수집 명령](results/battery/README.md)을 먼저 실행해 초록이 들어 있는 로컬 입력을 만든다. 공개 스냅샷은 보고서 수치의 추적용이다. 웹 검색과 데이터베이스 인덱스는 갱신될 수 있으므로 재수집 결과가 저장된 결과와 달라질 수 있다.

```sh
python -m pip install requests beautifulsoup4 numpy pandas scikit-learn openpyxl sentence-transformers
python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('intfloat/multilingual-e5-base')"
```

## 커피 실험

KIPRIS 국내 특허·실용신안 검색에서 `IPC=[A47J31]*AD=[20200101~20261201]` 결과를 엑셀로 내려받는다. 페이지별 엑셀을 `data/raw`에 두고 `src/load_kipris.py`로 `data/raw/kipris_A47J31.csv`를 만든다. `src/retrieve.py`의 `tfidf`와 `e5` 실행은 이 합본을 사용한다. 모델 점수와 기존 판정 결과는 `results`에 있다.
