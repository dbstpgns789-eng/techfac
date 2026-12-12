# Techfac · 후보 발굴 에이전트

학교 특허 한 건을 넣으면, 그 기술을 쓸 만한 국내 중소기업 후보를 찾아 근거와 우려를 붙여 주는 에이전트입니다. 한양대 ERICA 자연어처리 수업 최종 프로젝트(팀)입니다.

- 발표 자료: [PDF](presentation/Techfac_presentation_1215.pdf)
- 데모 영상(90초): [presentation/demo.mp4](presentation/demo.mp4)
- 발표 대본: [presentation/script.md](presentation/script.md)

## 문제

한양대 ERICA에는 살아 있는 등록특허가 약 1,500건 있고, 기술이전을 전담하는 담당자는 3명 정도입니다. 특허 하나를 팔려면 그 기술이 필요한 회사를 찾아야 하는데, 한 사람이 수백 건을 맡다 보니 특허마다 회사를 조사할 시간이 없습니다. 설명회에서 만난 기업이 계약까지 가는 비율은 5% 안팎입니다. LLM에 웹 검색을 켜고 물어보는 방법은 담당자가 새로울 것이 없다고 했습니다.

담당자 이야기는 캡스톤 팀과 함께 진행한 산학협력단 기술사업화팀 담당자 인터뷰(2026-11-30)에서 들었습니다. 캡스톤 팀이 커피 특허를 LLM에 직접 넣어 봤을 때도 뉴스에 나온 회사나 담당자도 이미 아는 대기업이 주로 나왔습니다(2026-11-27).

## 에이전트가 하는 일

| 단계 | 하는 일 | 코드 |
|---|---|---|
| 1. 검색 문장 | LLM이 특허 요약만 읽고 검색 문장 1개와 검색어를 쓴다. 웹은 쓰지 않는다. 수집에는 구체 검색어 3개를 쓴다 | `src/query_draft.py` |
| 2. 수집 | KIPRIS 공개 검색으로 두 경로를 합친다. 특허 분류(G01R31/36) 전체와, 검색어로 받은 100건 | 일회성 수집 코드(저장소에 없음, 조건은 [실험 기록](EXPERIMENT_LOG.md)). 합치기는 `src/battery_hybrid.py` |
| 3. 순위 · 필터 | 문서를 E5(multilingual-e5-base) 벡터로 바꿔 검색 문장과 가까운 순서로 회사를 줄 세운다. 회사 점수는 그 회사 특허 중 최고점이다. 대기업, 대학·연구기관, 해외 법인, 개인은 뺀다 | `src/battery_hybrid.py`, `src/battery_rank.py` |
| 4. 판정 · 반박 | 상위 20곳마다 새 LLM 세션이 웹에서 실제 사업을 찾아 판정한다. "쓸 만함"을 받은 회사는 다른 세션이 반대 근거를 먼저 찾는다 | `src/agent_judge.py` |
| 5. 검토 목록 | 출처가 붙은 사업, 적용 제안, 반박의 우려를 카드에 나란히 놓는다. 연락할 곳은 담당자가 고른다. 데모의 카드 3장은 판정·반박 JSON을 줄여 코드에 옮겨 적었다 | `src/pitch_demo.py` (데모 화면) |

판정과 반박은 Codex(`codex --search exec`)로 돌리고, 실패하면 Claude(`claude -p`, 웹 검색·열람 도구만 허용)로 넘깁니다. 결과는 회사마다 JSON으로 `results/battery_agent/`에 있습니다.

## 실행

수집한 특허 원문은 `data/raw/`에만 두고 공개하지 않습니다(자세한 범위는 [DATA.md](DATA.md)). 그래서 저장소만 받아서는 순위부터 다시 돌릴 수 없고, 아래는 단계별 스크립트의 사용법입니다. 각 단계의 실행 결과는 `results/`에 있습니다.

```bash
pip install -r requirements.txt
python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('intfloat/multilingual-e5-base')"   # E5 모델 미리 받기

python -X utf8 src/query_draft.py                                   # 검색 문장·검색어 → results/battery/query_draft.json
python -X utf8 src/battery_hybrid.py OUT.json --query draft DOCS.json [DOCS.json ...]   # 경로 합치기와 순위 (벡터 캐시는 data/raw/battery_ipc/)
python -X utf8 src/agent_judge.py judge  CANDIDATES.json JUDGE_DIR  # 1차 판정
python -X utf8 src/agent_judge.py review JUDGE_DIR REVIEW_DIR       # 쓸 만함만 반박
python -X utf8 src/pitch_demo.py && python -X utf8 src/record_demo.py 90   # 데모 화면과 영상
```

- 판정 단계는 `codex`와 `claude` CLI가 로그인된 상태여야 돕니다.
- `pitch_demo.py`는 `data/raw`의 원문이 있어야 돕니다. 만든 화면은 [presentation/demo.html](presentation/demo.html)에 있습니다.
- `record_demo.py`는 `playwright`, `imageio-ffmpeg`와 `playwright install chromium`이 필요합니다.

## 결과

- 커피 특허를 사람이 판정한 시험에서, E5 검색 상위 20곳 중 쓸 만한 후보가 6곳(특허 요약 그대로)에서 15곳(사람이 풀어 쓴 질의 + 기업 필터)으로 늘었습니다. 늘어난 몫은 대부분 필터에서 나왔고, 필터는 판정 기준을 규칙으로 옮긴 것이라 어느 정도는 예상된 결과입니다. 나중에 웹으로 사업을 확인한 회사 중 3곳은 업종이 다르거나 커피 사업이 확인되지 않았습니다.
- 학교 특허를 실제로 사 간 기록 101쌍(기업 57곳)으로는 검색 단계만, 양도 전 자료만 써서 쟀습니다. 구매 기업이 같은 분야 특허를 갖고 있던 쌍은 19쌍(18.8%)이었고, 그중 8쌍이 후보에 들어왔으며 들어온 8쌍 중 5쌍(기업 2곳)은 3위 안이었습니다. 101쌍 전체로 보면 상위 20위 안에 든 정답은 5.0~5.9%입니다. 나머지 81%는 다른 분야 기술을 샀거나 사기 전에 특허가 없어서, 특허 유사도로는 닿지 않습니다.
- 수집을 넓히는 실험 세 가지(NTIS 정부 과제 추가, 특허 분류 경로 추가, 관련도 상위 1,000건까지 받기)는 모두 실행 전에 적은 통과선에 못 미쳤습니다. 이 중 분류 경로 실험은 101쌍에서 특허마다 첫 분류 코드 하나만 쓴 방식이었고, 배터리 데모의 분류 경로(G01R31/36 묶음 전체)는 그보다 앞서 사람이 정한 것입니다.
- 배터리 특허로는 에이전트 전 단계를 돌렸습니다(E15). 문서 2,791건, 출원인 701곳, 필터 후 456곳에서 상위 20곳을 판정했고, 1차에서 쓸 만함을 받은 9곳은 반박을 거치며 모두 애매함 이하로 내려갔습니다. 그래서 결과물은 확정 명단이 아니라 근거와 우려가 붙은 검토 목록입니다.

## 한계

- 후보 판정은 특허 2건으로만 했습니다. 커피는 사람 1명이, 배터리는 LLM이 판정했습니다.
- 101쌍 평가는 제목 키워드로 모은 검색 단계만 쟀습니다. 정답은 양도 이력이라 계약 형태(예: 창업 기업으로의 이전)는 구분하지 않았습니다.
- 판정 기준 문장과 수집 분류 코드는 배터리 특허에 맞춰 사람이 정했습니다. 다른 특허에 쓰려면 이 둘도 특허에서 자동으로 뽑아야 합니다.
- 데모 실행에서 판정 20곳 중 14곳(Codex)과 반박 9곳 중 8곳(Codex 3곳, Claude 서브에이전트 5곳)은 12/08에 낸 결과를 다시 썼습니다.
- 상위 20곳 중 19곳은 분류 경로에서만 왔고, 검색어 경로에도 걸린 회사는 1곳(캠시스)입니다.
- 반박 지시는 "과대평가를 찾아라"로 낮추는 쪽에 기울어 있습니다. 반박으로 내려간 4곳을 사람이 보니 쓸 만함과 애매함 사이였습니다(12/08).
- 배터리 분류 경로 2,708건과 LLM 검색어 100건을 받은 일회성 수집 코드는 저장소에 정리되어 있지 않습니다. 검색 조건은 [실험 기록](EXPERIMENT_LOG.md)에 있습니다.

## 문서

| 문서 | 내용 |
|---|---|
| [EXPERIMENT_LOG.md](EXPERIMENT_LOG.md) | 실험 기록 E0~E15, 결정과 그 근거, 예상이 틀린 기록 |
| [presentation/facts.md](presentation/facts.md) | 발표에 쓴 숫자와 그 출처 파일 |
| [EXPERIMENT_REPORT.md](EXPERIMENT_REPORT.md) | 12/03 팀 공유용 중간 보고서 |
| [6pager_draft.md](6pager_draft.md) | 기획서 초안 |
| [DATA.md](DATA.md) | 데이터 출처와 공개 범위 |
| [HANDOFF.md](HANDOFF.md) | 팀원용 개발 인수인계 |

## 팀

| 이름 | 맡은 일 |
|---|---|
| 황예성 | 데모 화면, 검색 방식 비교, LLM 판정 검증, 실제 기술이전 평가, 기업 자료 데이터셋 |
| 윤세훈 | 기획, 에이전트 설계, 수집과 판정 실험 |
| 박서준 | 발표 자료 |

문제와 아이디어는 윤세훈이 처음 찾아 캡스톤 팀에 제안했고, 산학협력단 인터뷰와 회의는 캡스톤 팀과 함께 진행했습니다.
