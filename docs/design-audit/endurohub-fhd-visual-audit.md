# EnduroHub 실제 화면 Full HD (1920×1080, 100%) 시각 검수

이전 와이어프레임 대신, 운영 중인 [endurohub.kr](https://www.endurohub.kr/)의 **실제 `1920 × 1080` (100% 배율)** 렌더링 화면을 직접 캡처하여 문제 영역과 번호 핀을 오버레이했습니다.

> [!NOTE]
> - 빨간색 **P0**: 핵심 UX 저해·시각 신호 역전·실제 UI 버그
> - 노란색 **P1**: 구조·IA·레이아웃 불균형
> - 파란색 **P2**: 시각 일관성·컴포넌트 스타일 파편화
> - 모든 설명 카드는 Full HD 좌·우 빈 여백(`x=24..400`, `x=1504..1888`)에 배치해 실제 본문 영역(`x=432..1472`)이 가려지지 않도록 구성했습니다.

---

## 1. 메인 페이지 (`/`)

![메인 페이지 (/) Full HD 100% 시각 검수](./images/01-home-fhd-audit.png)

| 핀 | 등급 | 관련 파일 | 실제 화면에서 확인된 문제 | 개선 방향 |
| :---: | :---: | :--- | :--- | :--- |
| **1** | **P0** | [eh-tokens.css](../../web/src/lib/styles/eh-tokens.css#L140-L141) | `1905px` 본문 중 좌·우 `432.5px`씩 **총 `865px`(45.4%)**가 비어 있는 반면, 중앙 `1040px` 안 달력 셀은 좁아 `2027 제11회 새...`처럼 모든 대회명이 6~7자에서 잘림 | Full HD 이상 컨테이너 폭을 유연하게 확장(`1280~1440px`)해 달력 가독성 확보 |
| **2** | **P0** | [CalendarBoard.svelte](../../web/src/lib/components/calendar/CalendarBoard.svelte#L186-L214), [CalendarConditions.svelte](../../web/src/lib/components/calendar/CalendarConditions.svelte#L91-L97) | 종목/접수중 원클릭 필터가 `[필터]` 모달 뒤에 숨어 있고, `2027년 1월` 클릭 → 메뉴 → 모달(이전/다음 2버튼) 3단계를 거쳐도 원하는 월로 점프 불가 | 종목 빠른 필터 칩 + `접수 중만` 토글 상단 노출, 1~12월 점프 팝오버 제공 |
| **3** | **P0** | [CalendarBoard.svelte](../../web/src/lib/components/calendar/CalendarBoard.svelte#L230-L246) | 하루에 여러 대회가 있어도 첫 1건 제목만 잘려 보이고 `--sport-*` 5색이나 접수 가능 여부가 표시되지 않음. 세로 구분선도 없어 빈 날짜 열 정렬이 흐림 | 종목 컬러 도트·접수 가능 표시와 얇은 세로 그리드선 추가 |
| **4** | **P1** | [CalendarBoard.svelte](../../web/src/lib/components/calendar/CalendarBoard.svelte#L248-L263) | 선택일(1월 1일) 카드 1개 아래 **`387px` 빈 공간**이 남고, 바로 아래 `01.01` 전체 목록에 같은 대회가 중복 노출 | 선택일 영역을 리스트와 연동하거나 최소 높이·보조 정보 균형 조정 |
| **5** | **P1** | [SavedRaceUpdate.svelte](../../web/src/lib/components/calendar/SavedRaceUpdate.svelte#L91), [RegistrationSchedule.svelte](../../web/src/lib/components/calendar/RegistrationSchedule.svelte#L51) | 페이지 배경(`--bg-section`)과 동일한 배경색 + 무테두리로 카드 경계가 소멸. 비회원 저장 대회 없음 안내 바도 상단 공간을 차지 | `surface-card` + hairline 테두리 적용, 비회원 빈 상태 바 축소·숨김 |
| **6** | **P0** | [CalendarBoard.svelte](../../web/src/lib/components/calendar/CalendarBoard.svelte#L266-L273) | `<details class="month-list" open>` 기본 펼침 때문에 페이지 총 높이가 **`4,030px`**로 늘어 추천 대회·최근 리뷰·완주 기록이 화면 밖으로 밀림. 1월 1일 대회는 한 화면에 3번 중복 | 기본 접힘(또는 미리보기 + `리스트` 탭 유도)으로 전환 |

---

## 2. 월별 캘린더 (`/calendar?month=4&year=2027`)

![월별 캘린더 (/calendar?month=4&year=2027) Full HD 100% 시각 검수](./images/02-monthly-calendar-fhd-audit.png)

| 핀 | 등급 | 관련 파일 | 실제 화면에서 확인된 문제 | 개선 방향 |
| :---: | :---: | :--- | :--- | :--- |
| **1** | **P1** | [calendar/+page.svelte](../../web/src/routes/(calendar)/calendar/+page.svelte#L29-L39), [CalendarBoard.svelte](../../web/src/lib/components/calendar/CalendarBoard.svelte#L182) | `4월` 아카이브 URL(`/calendar?month=4&year=2027`)인데도 `<h1>`이 `전국 지구력 대회 일정`으로 고정됨 | `/calendar` 진입 시 `2027년 4월 대회 일정` 등 연·월 동적 H1 적용 |
| **2** | **P0** | [CalendarBoard.svelte](../../web/src/lib/components/calendar/CalendarBoard.svelte#L238-L243) | 성수기 주말 **4/10(5개), 4/11(5개), 4/18(4개)** 모두 첫 대회명 6자만 말줄임으로 표시되어 어떤 종목·접수 가능 대회가 있는지 스캔 불가 | 셀 내 종목별 컬러 도트/카운트 배지 및 접수 중 인디케이터 도입 |
| **3** | **P0** | [CalendarRaceList.svelte](../../web/src/lib/components/calendar/CalendarRaceList.svelte#L325-L327) | `접수 중`·`접수 예정` 배지의 배경이 `transparent`로 지워져, 회색 박스를 유지하는 **`접수 마감`보다 신청 가능 대회가 눈에 덜 띔** | `접수 중`(`--positive-bg` / `--positive`) 강조 복원, `접수 마감`·`종료` 저채도 후퇴 |
| **4** | **P0** | [CalendarBoard.svelte](../../web/src/lib/components/calendar/CalendarBoard.svelte#L266-L273) | 우측 `4월 3일` 3건(`WINSPACE`·`버닝런`·`장수트레일`)이 하단 `04.03` 목록에 그대로 중복 렌더링되고 총 높이 **`5,270px`** 도달 | 캘린더 뷰 하단 전체 목록 기본 접힘으로 중복 제거 |
| **5** | **P2** | [CalendarBoard.svelte](../../web/src/lib/components/calendar/CalendarBoard.svelte#L110-L124) | `/calendar`에서는 추천·접수일정 모듈이 빠지고, `리스트` 탭 전환 시 `maxHeight` 인라인 고정으로 이중 스크롤 충돌 발생 | 페이지 간 모듈 기준 통일 및 `maxHeight` 인라인 스크롤 트랩 제거 |

---

## 3. 연간 · 월별 일정 (`/races/year/2027`)

![연간·월별 일정 (/races/year/2027) Full HD 100% 시각 검수](./images/03-annual-2027-fhd-audit.png)

| 핀 | 등급 | 관련 파일 | 실제 화면에서 확인된 문제 | 개선 방향 |
| :---: | :---: | :--- | :--- | :--- |
| **1** | **P1** | [YearSchedule.svelte](../../web/src/lib/components/races/YearSchedule.svelte#L153-L225) | 첫 대회 행이 나오기 전까지 **7개 층위**(`~610px`)가 쌓여 `1920×1080`에서도 4개 행만 온전히 노출됨 | 헤더·연도 전환·월 선택·기간 탭을 2단 구조로 압축 |
| **2** | **P1** | [YearScheduleOverview.svelte](../../web/src/lib/components/races/YearScheduleOverview.svelte#L29), [YearSchedule.svelte](../../web/src/lib/components/races/YearSchedule.svelte#L168) | 같은 화면의 **상단 1~12월 타일**은 `/`·`/calendar`로 이탈(`1월`만 `/`, `2~10월`은 `/calendar?month=M&year=2027`), 바로 아래 **`1월` 셀렉트**는 현재 페이지 유지 | 1~12월 타일을 현재 페이지 월 필터로 통일하고 달력 링크는 보조 버튼으로 분리 |
| **3** | **P0** | [Select.svelte](../../web/src/lib/components/eh/Select.svelte#L34-L39), [eh-components.css](../../web/src/lib/styles/eh-components.css#L194-L203) | **[실제 라이브 UI 버그]** `1월` 드롭다운 안에 **녹색 삼각형(`▼`)과 회색 꺾쇠(`⌄`)가 동시에 두 개** 겹쳐 렌더링됨 | `appearance: none` 우선순위 및 daisyUI/커스텀 SVG 화살표 충돌 제거 |
| **4** | **P1** | [YearScheduleOverview.svelte](../../web/src/lib/components/races/YearScheduleOverview.svelte#L36-L38), [YearScheduleArchive.svelte](../../web/src/lib/components/races/YearScheduleArchive.svelte#L12-L26) | 상단은 `"일정 확인 중 9개는 아래 '다른 대회 보기'에서 확인할 수 있습니다."`라고 안내하나, 실제 하단 아카이브에는 **2~10월 정상 대회 98개**까지 전부 섞여 있음(라벨도 `일정 확인 필요`로 불일치) | 취소·일정 확인 필요 섹션을 별도 분리하고 라벨 통일 |
| **5** | **P1** | [YearSchedule.svelte](../../web/src/lib/components/races/YearSchedule.svelte#L159-L228) | `"기준일 2027년 1월 1일 한국 시간"`, `"접수 상태는 수집 당시 기준입니다."`, `"기준일 포함, 가까운 날짜순"` 등 시스템 관점 문구가 3곳에 분산 노출 | 한 줄의 간결한 각주로 통합해 첫 목록 위 높이 절감 |
| **6** | **P2** | [CalendarRaceList.svelte](../../web/src/lib/components/calendar/CalendarRaceList.svelte) | 같은 컴포넌트가 연간(`groupByDate=false`, 짧은 `01.01`), 캘린더(날짜 헤더+카드 분리), 검색(3줄 세로 날짜+`20px` 녹색 밑줄 제목) 3가지로 파편화 | 날짜 열·제목 크기·배지 규칙을 1~2개 모드로 통합 |

---

## 4. 대회 상세 (`/races/제16회-양천마라톤대회`)

![대회 상세 (/races/제16회-양천마라톤대회) Full HD 100% 시각 검수](./images/04-race-detail-fhd-audit.png)

| 핀 | 등급 | 관련 파일 | 실제 화면에서 확인된 문제 | 개선 방향 |
| :---: | :---: | :--- | :--- | :--- |
| **1** | **P1** | [races/[slug]/+page.svelte](../../web/src/routes/races/[slug]/+page.svelte#L755), [meta.ts](../../web/src/lib/components/eh/meta.ts#L29-L36) | 목록의 `접수 예정`이 상세에선 `오픈 예정`으로 변경됨. `♥` 저장 버튼도 접수 중엔 하단 CTA 옆(`여수해양`·`북극곰`), 예정/마감엔 상단 공유 옆(`양천마라톤`)으로 위치가 이동 | 상태 용어 통일 및 `♥` 버튼 위치 한 곳에 고정 |
| **2** | **P0** | [races/[slug]/+page.svelte](../../web/src/routes/races/[slug]/+page.svelte#L801-L828) | `20,000 ~ 40,000원` 범위를 이미 알고 있는데도 상단 요약에 금액 대신 `종목별 참가비 보기` 링크만 노출(정작 실제 표는 바로 아래 `170px` 거리에 이미 보임) | 요약 행에 실제 범위(`20,000 ~ 40,000원`) 우선 표시 + 필요 시 보조 앵커 |
| **3** | **P1** | [RaceCourses.svelte](../../web/src/lib/components/races/RaceCourses.svelte#L105) | `.pair table { max-width: 27rem; }` 때문에 `635px` 카드 내부에서 표가 `432px`로 끊겨 **우측 `203px` 빈 공간**이 발생하고 하단 구분선·본문과 우측 정렬 축이 깨짐 | 카드 폭 `100%` 사용(또는 코스 메타/제한시간 컬럼 확장 시에도 정렬 유지) |
| **4** | **P0** | [races/[slug]/+page.svelte](../../web/src/routes/races/[slug]/+page.svelte#L941-L1085) | 깔끔한 `대회 소개` 바로 아래 크롤링된 **`"홈페이지 수정중입니다."`** 원문이 그대로 노출됨. 한 카드에 7종 정보가 혼재하며, `날씨` 스트립(있는 대회 기준)도 원문 맨 아래에 매몰됨 | 더미/안내성 원문 필터링, 코스표/소개/원문 카드 분리, 날씨 상단 승격 |
| **5** | **P1** | [races/[slug]/+page.svelte](../../web/src/routes/races/[slug]/+page.svelte#L1554-L1575) | 좌측 히어로는 배경 카드 없이 떠 있고 우측 지도·타임라인은 카드. 스크롤 시 `#pace-plan`만 전체폭(`1038px`)을 쓰고 다시 `#course-map`(`677px`)이 좌측 열로 줄어 **우측 `339 × 971px` 빈 공간** 발생 | 좌측 히어로 표면 톤 정돈 및 하단 섹션 폭·2열 균형 정리 |
| **6** | **P0** | [races/[slug]/+page.svelte](../../web/src/routes/races/[slug]/+page.svelte#L848-L859), [L1606](../../web/src/routes/races/[slug]/+page.svelte#L1606) | 모바일(`≤900px`)에서 `rail` 끝의 `마지막 업데이트 · 대회 정보 오류 제보` 영역이 코스 지도·구성품보다 먼저(페이지 중간) 끼어듦. 별도로 `underReview` 안내 박스는 취소와 같은 빨간 스타일(`.rd-cancel-notice`) 재사용. 또한 **비로그인 방문자에게도 점선 `관리자 페이지에서 수정 →` 링크가 노출되는지 확인 필요** | 모바일 `.rd-railnote` 최하단 이동, `underReview` 박스 `--caution` 분리, 관리자 버튼 노출 조건 점검 |

---

## 5. 라이브 점검으로 추가 확인된 공통 불일치 요약

| 항목 | 현재 상태 (실제 화면 대조) | 영향 |
| :--- | :--- | :--- |
| **접수 상태 배지 대비** | `접수 중`·`접수 예정` = 배경 없음(투명) / `접수 마감` = 회색 박스 유지 | 마감된 대회가 신청 가능한 대회보다 더 뚜렷하게 보이는 신호 역전 |
| **종목명 혼용** | 대회 목록 `마라톤 / 자전거 / 트레일러닝` vs 홈 완주 기록 `러닝 / 사이클 / 트레일` | 같은 메인 페이지 안에서 용어가 갈림 |
| **상태명 혼용** | 목록 `접수 예정 / 종료` vs 상세 `오픈 예정 / 대회 종료` | 상세 진입 시 동일 상태의 이름이 달라짐 |
| **참가비 3중 포맷** | 캘린더·연간 `₩5만~` / 검색·관심 `50,000원부터` / 상세 `20,000 ~ 40,000원` | 가격 스캔 및 비교 인지 부담 증가 |
| **스크롤 시 헤더 투과** | sticky `<header>`(`69px`) 아래로 스크롤된 지도·본문 텍스트가 비쳐 보임 | 내비게이션 가독성 저하 |
| **드롭다운 이중 화살표** | `/races/year/2027`의 `1월` `<select>` 내부에 `▼`와 `⌄` 2개 동시 노출 | 즉각적인 시각 결함 (P0) |
