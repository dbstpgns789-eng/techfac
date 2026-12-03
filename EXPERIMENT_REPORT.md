# Techfac 실험 결과 보고서

2026-12-03 · 팀 공유용

## 배터리 실험 결과

고정 검색어로는 KIPRIS 대조군 밖에서 연락을 검토할 만한 기업을 확인하지 못했다. NTIS 공개 검색어를 두 단어로 줄인 보조 탐색에서는 **어스앤배터리**와 **에프에프캠핑카**를 찾았다. 본실험과 보조 탐색을 각각 집계했다.

| 출처 | 수집 문서 | 고유 출원인·기관 | 검토 | 쓸 만함 | 그중 신규 |
|---|---:|---:|---:|---:|---:|
| KIPRIS | 100 | 60 | 20 | 1 | 대조군 |
| NTIS 공개 검색 | 0 | 0 | 0 | 0 | 0 |
| OpenAlex | 100 | 95 | 0 | 0 | 0 |
| KCI | 8 | 15 | 2 | 0 | 0 |

- **포엔 · KIPRIS 대조군.** 전기차 배터리팩 재제조·진단을 운영한다. 재제조한 팩의 시험 주행에서 진동 이력을 진단에 활용하는 방안을 검토할 수 있다. [포엔 진단 서비스](https://repair.poen.co.kr/54), [고용24 기업 정보](https://www.work24.go.kr/wk/a/b/1500/empDetailAuthView.do?infoTypeCd=VALIDATION&infoTypeGroup=tb_workinfoworknet&wantedAuthNo=KJK6002610260019)
- **어스앤배터리 · NTIS 보조 탐색.** 사용후 배터리 진단·검사와 ESS 실증에 참여했다. 운송·설치 중의 진동 이력과 설치 후 상태 검사를 연결하는 방안을 검토할 수 있다. [산업통상부 실증 자료](https://www.motir.go.kr/kor/article/ATCL3f49a5a8c/165633/view?mno=4)
- **에프에프캠핑카 · NTIS 보조 탐색.** 캠핑카 제조와 BMS 기반 배터리 진단 과제 근거가 있다. 운행 중 차체 진동을 받는 보조 배터리의 상태를 계속 감시하는 방안을 검토할 수 있다. [NTIS 과제](https://www.ntis.go.kr/project/pjtInfo.do?pjtId=2410005857), [고용24 기업 정보](https://www.work24.go.kr/wk/a/b/1500/empDetailAuthView.do?infoTypeCd=VALIDATION&infoTypeGroup=tb_workinfoworknet&wantedAuthNo=KEC0632611090002)

## 관련도 판정에서 확인한 것

- 시험 특허는 [KR20240137949A](https://patents.google.com/patent/KR20240137949A/ko)다. KIPRIS 검색으로 문서를 모은 다음 E5로 제목·요약을 풀어 쓴 질의와 비교했다. 출원인별 최고 유사도 문서를 사용하고, 같은 회사의 법인 표기를 통일했다. 새 기업 여부는 KIPRIS 상위 20곳이 아니라 수집한 출원인 60곳 전체와 비교했다.
- KCI의 스마트비전텍은 이차전지 검사장비 연구에 참여했지만, 논문에서 진동을 분석한 대상은 검사장비의 부품 공급장치였다. 배터리 자체의 상태를 진단하는 적용 근거가 약해 `애매함`으로 판정했다. [스마트비전텍 참여 논문](https://jkspe.or.kr/journal/view.php?number=7122)
- 배터리 KIPRIS에서 원문·풀어 쓴 질의와 TF-IDF·E5를 비교했다. 필터를 통과한 이름이 21곳이라 상위 20곳 구성은 조건 간 19~20곳이 겹쳤지만 순서는 달랐다. 포엔은 E5 원문 5위, E5 풀어 쓴 질의 8위, TF-IDF 원문 4위, TF-IDF 풀어 쓴 질의 14위였다.
- 앞선 커피 실험에서는 풀어 쓴 질의·TF-IDF·기업 필터 조합에서 20곳 중 17곳을 처음에 쓸 만하다고 판정했다. 사업 정보로 문제가 드러난 4곳을 제외하면 참고치는 13곳이다. 기존 판정은 실험 기록에 보존했다. [커피 실험 및 과정 기록](README.md)

## 해석 범위

신규 후보는 이번 KIPRIS 검색에서 확보한 출원인 목록 밖에서 찾은 기업이다. 전체 특허 보유 여부와 구매 의사는 확인 범위 밖이다. 배터리 후보의 판정은 Codex의 공개 근거 검토이며 독립 판정자의 검토를 거치지 않았다. NTIS API 키 오류 이후 공개 웹 검색으로 전환했고, 검색어를 줄인 보조 탐색에서는 요약 없이 과제 제목과 수행기관을 검토했다. [배터리 상세 실험 기록](results/battery/README.md), [후보별 판정](results/battery/judgments.csv)
