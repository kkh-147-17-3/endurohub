# EnduroHub 나머지 주요 페이지 Full HD (`1920 × 1080`, 100%) 시각 검수

메인·월별·연간·상세 외 나머지 핵심 공개 페이지 **6곳**(`/races`, `/community`, `/running`, `/timeline`, `/tools`, `/notice`)을 실제 `1920 × 1080` (100% 배율) 화면으로 캡처해 검수한 결과입니다.

> [!IMPORTANT]
> **사이트 전역에 걸친 추가 발견 사항**
> 1. **`.eh-select` 이중 화살표(`▼` + `⌄`) 전역 버그**: `/races/year/2027`의 `1월`뿐 아니라 `/community`의 `전체 분류`·`최신순`에서도 동일하게 발생([Select.svelte](../../web/src/lib/components/eh/Select.svelte), [eh-components.css](../../web/src/lib/styles/eh-components.css#L194-L203)).
> 2. **페이지 `<title>` 브랜드 표기 4중 분열**: `- 엔듀로허브` (`/races`), `— 엔듀로허브` (`/timeline`), `— endurohub` (`/tools`), `· ENDUROHUB` (`/notice`).
> 3. **목록 정렬·행 스타일의 심각한 파편화**: `/races`는 10개월 뒤 미래 역순 + 한 목록 안에서 2가지 행 디자인이 교차하고, `/running`은 첫 화면 7건 중 6건이 `접수 마감`으로 채워짐.

---

## 1. 대회 검색 (`/races`)

![대회 검색 (/races) Full HD 100% 시각 검수](./images/05-races-search-fhd-audit.png)

| 핀 | 등급 | 관련 파일 | 실제 화면에서 확인된 문제 | 개선 방향 |
| :---: | :---: | :--- | :--- | :--- |
| **1** | **P1** | [races/+page.svelte](../../web/src/routes/races/+page.svelte#L219) | `.races-page { max-width: 920px }` 때문에 헤더(`1088px`)보다 양쪽 **`108px`씩 안으로 꺾임**. Full HD 화면의 **54%(`1,033px`)**가 빈 여백 | 사이트 공통 컨테이너 폭으로 정렬 통일 |
| **2** | **P0** | [CalendarRaceList.svelte](../../web/src/lib/components/calendar/CalendarRaceList.svelte#L329-L353), [races/+page.svelte](../../web/src/routes/races/+page.svelte#L186) | `inlineSingleDates` 때문에 **한 리스트 안에서 두 디자인이 교차**: 1건 날짜(`10.16`, `09.25`)는 좌측 3줄 날짜열 + **`20px` 녹색 밑줄**, 2건 날짜(`10.09`, `09.26`)는 상단 헤더 + **`16px` 흰색 무밑줄** | 단일 통일 행 스타일(일관된 날짜 열 + 제목 크기 + 구분자)로 정리 |
| **3** | **P0** | [races/+page.server.ts](../../web/src/routes/races/+page.server.ts) | `2027.01.01` 기준 기본 진입 시 **`2027.10.16`→`10.09`→`09.26` 역순**으로 노출되어 지금 신청할 1~3월 대회가 아닌 7~10개월 뒤 `접수 예정`만 첫 화면에 표시됨 | 기본 정렬을 **오늘 이후 가까운 날짜순(또는 접수 중 우선)**으로 변경 |
| **4** | **P0** | [CalendarRaceList.svelte](../../web/src/lib/components/calendar/CalendarRaceList.svelte#L325-L327), [arena.ts](../../web/src/lib/arena.ts#L86-L103) | `접수 확인 필요`만 주황색 박스이고 `접수 중`·`접수 예정`은 배경 없는 평문. 같은 1페이지 안에 `₩5만`과 `45,000원` 표기가 섞임 | `접수 중` 시각 대비 복원 및 참가비 단일 포맷 통일 |

---

## 2. 커뮤니티 (`/community`)

![커뮤니티 (/community) Full HD 100% 시각 검수](./images/06-community-fhd-audit.png)

| 핀 | 등급 | 관련 파일 | 실제 화면에서 확인된 문제 | 개선 방향 |
| :---: | :---: | :--- | :--- | :--- |
| **1** | **P0** | [community/+page.svelte](../../web/src/routes/community/+page.svelte#L112-L127), [Select.svelte](../../web/src/lib/components/eh/Select.svelte) | `전체 분류`·`최신순` `<select>` **2곳 모두 이중 화살표(`▼` + `⌄`)** 렌더링. `최신순`은 높이 오프셋도 어긋남 | `.eh-select` 전역 `appearance: none` 충돌 수정 |
| **2** | **P1** | [community/+page.svelte](../../web/src/routes/community/+page.svelte#L90-L93) | 부상·장비·훈련·Q&A 성격의 글까지 **18건 전체가 `자유` 태그**. 스니펫에 `ㅈㄱㄴ` 초성 및 마크다운 `- ` 기호가 그대로 평탄화 노출 | 분류 선택 UI 개선(글쓰기 기본값 검토) + 초단문/마크다운 기호 스니펫 정제 |
| **3** | **P0** | [community/+page.svelte](../../web/src/routes/community/+page.svelte#L159) | 사이드바 `다가오는 대회` 링크가 `raceCanonicalPath(race.slug)` 대신 **숫자 ID(`/races/710`, `/races/824`)**를 사용해 불필요한 301 리다이렉트 발생 | 정규 slug 경로(`raceCanonicalPath`)로 교체 |
| **4** | **P1** | [community/+page.svelte](../../web/src/routes/community/+page.svelte#L154-L173) | `지금 뜨는 글` 데이터가 비어 우측 사이드바가 `y=420px`에서 종료, 피드 끝(`y=2141px`)까지 **`1,721px` 빈 수직 공간** 방치 | 사이드바 sticky 적용 및 최근 대회 후기/접수 마감 임박 대회로 보조 섹션 보강 |

---

## 3. 종목 랜딩 (`/running`)

![종목 랜딩 (/running) Full HD 100% 시각 검수](./images/07-sport-running-fhd-audit.png)

| 핀 | 등급 | 관련 파일 | 실제 화면에서 확인된 문제 | 개선 방향 |
| :---: | :---: | :--- | :--- | :--- |
| **1** | **P1** | [+layout.svelte](../../web/src/routes/+layout.svelte#L288-L299) | `/running` 등 종목 랜딩 페이지 진입 시 상단 7개 메뉴 어디에도 활성 밑줄이 표시되지 않아 현재 위치 상실 | `대회` 또는 `검색` 메뉴에 활성 상태 매핑 |
| **2** | **P0** | [SportLanding.svelte](../../web/src/lib/components/sports/SportLanding.svelte#L93-L108) | `"다가오는 대회 98개"` 바로 아래 첫 화면(`0..1080`) **7개 대회 중 6개가 `접수 마감`**, **`접수 중`은 0건** (1월 초 마감 대회가 최상단을 점유) | 기본 목록을 **접수 중·접수 예정 우선**(또는 마감 제외/하단 분리)으로 구성 |
| **3** | **P1** | [SportLanding.svelte](../../web/src/lib/components/sports/SportLanding.svelte#L120-L175) | `코스별 거리`에서 `5km`·`10km`는 우측 수치가 비어 있고, 우측 `.guide`가 좌측 목록보다 **`905px` 짧고 non-sticky**라 하단 절반이 빈 공간 | 거리 규격 통일(`5,000m` / `10,000m` 또는 레이아웃 정렬) + `.guide` sticky 처리 |
| **4** | **P2** | [SportLanding.svelte](../../web/src/lib/components/sports/SportLanding.svelte#L84-L105) | 연도 포함 날짜 헤더(`2027.01.01`) + 흰색 무밑줄 행이 `/races`(녹색 밑줄) 및 `/`(월일 헤더)와 또 다르게 동작 | 전 페이지 공통 리스트 포맷으로 통일 |

---

## 4. 시즌 타임라인 (`/timeline`)

![시즌 타임라인 (/timeline) Full HD 100% 시각 검수](./images/08-timeline-fhd-audit.png)

| 핀 | 등급 | 관련 파일 | 실제 화면에서 확인된 문제 | 개선 방향 |
| :---: | :---: | :--- | :--- | :--- |
| **1** | **P0** | [timeline/+page.svelte](../../web/src/routes/timeline/+page.svelte#L226-L253) | 우측 상단 **`< 2027년 >`** 선택기 바로 아래에 **`"선택 연도와 관계없이 표시합니다."`**가 붙어 있어 연도 컨트롤과 본문이 정면 모순(실제로 2026/2028은 바뀜) | 비회원 화면에서는 연도 전환기를 숨기거나, 선택 연도 기준의 접수 중 대회를 일관되게 표시 |
| **2** | **P0** | [timeline/+page.svelte](../../web/src/routes/timeline/+page.svelte#L257), [CalendarRaceList.svelte](../../web/src/lib/components/calendar/CalendarRaceList.svelte#L325-L327) | `접수 중` 3건이 모두 배경 없는 흐린 텍스트로 묻힘. 첫 행(`무료초청10k`)은 `무료` 참가비 줄이 누락되어 2·3행(`₩5만`, `₩3만`)과 높이가 어긋남 | `접수 중` 대비 복원 및 `무료` 참가비 명시 |
| **3** | **P1** | [timeline/+page.svelte](../../web/src/routes/timeline/+page.svelte#L258-L280) | 우측 `내 시즌 만들기`는 텍스트 3줄뿐이라 실제 타임라인 화면을 상상하기 어렵고, 좌측 `접수 중인 대회 더 보기`(`652px`)가 로그인 CTA(`322px`)보다 2배 커서 시선 분산 | 타임라인 샘플 미리보기(간결한 에디토리얼 예시) 추가 및 보조 링크 경량화 |

---

## 5. 러닝 도구 (`/tools`)

![러닝 도구 (/tools) Full HD 100% 시각 검수](./images/09-tools-fhd-audit.png)

| 핀 | 등급 | 관련 파일 | 실제 화면에서 확인된 문제 | 개선 방향 |
| :---: | :---: | :--- | :--- | :--- |
| **1** | **P1** | [tools/+page.svelte](../../web/src/routes/tools/+page.svelte#L6-L12) | 핵심 도구인 **`구간표 만들기`**(`/tools/race-plan`)가 아래 `대회와 훈련` 목록에서 누락되고 우측 상단 버튼에만 고립됨 | 도구 목록에 `구간표 만들기`를 일관되게 포함 |
| **2** | **P1** | [tools/+page.svelte](../../web/src/routes/tools/+page.svelte#L28) | `페이스 계산기` 카드(`1040px`) 좌측 절반에만 입력 컨트롤이 몰려 **우측 `520px`이 완전히 비어 있음** | 우측 절반에 실시간 계산 페이스·구간 요약(5km/10km/하프/풀 통과 예상)을 나란히 배치 |
| **3** | **P1** | [tools/+page.svelte](../../web/src/routes/tools/+page.svelte#L31-L41) | `대회와 훈련` 5개 행이 `1014px` 초광폭 1열이라 짧은 설명과 우측 `>` 사이 **`650px` 공백 횡단** 발생 | 데스크톱에서는 깔끔한 2열 hairline 그리드로 압축 |
| **4** | **P2** | [tools/+page.svelte](../../web/src/routes/tools/+page.svelte#L15) | `<title>`이 `러닝 도구실 — endurohub` (소문자 영문 + em dash)로 사이트 전역 타이틀 규칙과 불일치 | `<title>러닝 도구 - 엔듀로허브</title>`로 통일 |

---

## 6. 공지사항 (`/notice`)

![공지사항 (/notice) Full HD 100% 시각 검수](./images/10-notice-fhd-audit.png)

| 핀 | 등급 | 관련 파일 | 실제 화면에서 확인된 문제 | 개선 방향 |
| :---: | :---: | :--- | :--- | :--- |
| **1** | **P1** | [notice/+page.svelte](../../web/src/routes/notice/+page.svelte#L11-L16) | 4개 탭 중 **`공지 0`, `대회소식 0`** 2개가 비어 있고 유일한 글도 종료된 2026년 이벤트 1건뿐 | 0건 탭은 비활성/숨김 처리하거나 최근 업데이트·운영 안내 콘텐츠 보강 |
| **2** | **P2** | [notice/+page.svelte](../../web/src/routes/notice/+page.svelte#L50-L72) | `이벤트 종료`가 분류와 상태를 하나의 회색 알약에 합쳤고, 우측 `참여 기간 2026.09.03–09.30` / `게시일 2026.09.03`이 좌측 정렬되어 화살표와 간격이 들쭉날쭉 | 분류(`이벤트`)와 상태(`종료`) 분리, 우측 메타 우측 정렬(`text-align: right`) 및 날짜 공백 정규화(`2026.09.03 ~ 09.30`) |
| **3** | **P1** | [notice/+page.svelte](../../web/src/routes/notice/+page.svelte#L80-L92), [+layout.svelte](../../web/src/routes/+layout.svelte#L367-L388) | 1행 아래 **`353px` 수직 빈 공간** + 푸터 영문 ALL-CAPS (`RACES / SPORTS / TOOLS / SUPPORT`) + `<title>공지사항 · ENDUROHUB</title>` 불일치 | 푸터 한국어 제목 통일(`대회 / 종목 / 도구 / 안내`) 및 `<title>` 규칙 일원화 |
