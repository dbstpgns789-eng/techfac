# Techfac 개발 인수인계

[실험 결과 보고서](EXPERIMENT_REPORT.md)와 [커피 데모](diagrams/demo_flow.html)에서 목표와 화면을 먼저 확인한다. 현재 저장소에는 배터리·커피 특허 실험 스크립트, 수집 문서의 공개 메타데이터, 순위, 후보별 판정과 근거가 있다. 화면 데모는 저장된 데이터를 읽는 정적 HTML이다. 배터리 스크립트에는 실험에서 사용한 특허와 질의가 미리 지정돼 있다.

## 먼저 실행할 것

Python 3.13.5 환경에서 실험을 실행했다. 저장소 루트에서 의존성을 설치하고, 브라우저에서 `diagrams/demo_flow.html`을 열면 커피 특허 데모를 확인할 수 있다. 아래는 공개 결과 파일과 분리한 폴더에 특허·과제 표본을 수집하는 PowerShell 예시다.

```powershell
python -m pip install -r requirements.txt
$env:TECHFAC_BATTERY_DIR = 'data/raw/battery'
python -X utf8 src/battery_collect.py kipris --sample
python -X utf8 src/battery_collect.py ntis --sample
```

macOS·Linux에서는 `export TECHFAC_BATTERY_DIR=data/raw/battery`로 설정한다. 본수집과 E5 실행, 커피 엑셀 재현은 [데이터 안내](DATA.md)를 따른다. 게시된 수치를 검토할 때는 [문서 점수](results/battery/document_scores.csv)와 [후보 판정](results/battery/judgments.csv)을 사용한다.

## 첫 개발 목표

담당자가 공개특허 번호 한 건을 넣고, 검색에 쓸 문장을 확인·수정한 뒤, 근거가 있는 기업 후보 목록을 받을 수 있게 한다. 먼저 배터리 특허 한 건으로 입력부터 결과까지 연결한다. 다음으로 다른 특허 한 건을 넣어도 입력과 결과가 구분되는지 확인한다.

1. **서준님 · 수집과 검색 연결.** 특허번호, 담당자가 확인한 질의 문장, 수집용 검색어를 실행 입력으로 받는다. KIPRIS와 NTIS에서 문서와 기업을 가져오고, 제목·요약의 E5 점수로 순위를 매긴다. NTIS는 구체적인 검색에서 시작하고 결과가 부족하면 검색어를 넓힌다. 어느 검색어로 찾았는지 기록하고 검색 결과 0건을 인증·접근 오류와 구분한다. 서로 다른 특허의 입력과 순위가 덮어써지지 않는지 확인한다. [수집 코드](src/battery_collect.py), [순위 코드](src/battery_rank.py)
2. **예성님 · 후보 근거와 화면 흐름.** 기존 데모를 참고해 입력, 질의 확인, 후보 결과의 세 화면을 연결한다. 어스앤배터리와 에프에프캠핑카는 과제에서 맡은 역할과 실제 사업을 각각 확인하고, 적용 가능성은 별도로 적는다. 카드에는 기업명, 관련 근거, 출처 링크, 적용 가능성, 확인이 필요한 사항을 보여 준다. 저장소에 있는 결과로 화면을 먼저 연결할 수 있다. [배터리 후보 판정](results/battery/judgments.csv), [커피 데모](diagrams/demo_flow.html)

질의를 자동으로 풀어 쓰는 기능은 담당자가 직접 입력·확인하는 흐름이 연결된 뒤 붙인다. 출처 문장과 모델이 제안한 표현을 나란히 확인할 수 있게 한다. 학교 특허 1,500건의 등록과 공유 DB 도입은 첫 흐름을 실제로 확인한 뒤 범위를 정한다.

각자 브랜치에서 작업하고 `main`으로 PR을 올린다. PR에 입력으로 쓴 특허번호·질의, 실행 방법, 실제로 반환된 후보 한 건과 출처를 적는다. 여러 번 실행했으면 0건·오류·정상 결과를 구분해 기록한다. 새로 내려받은 원문은 `data/raw/`에 저장하고 키나 로컬 실행 로그는 공유 결과에 넣지 않는다.
