# EnduroHub 3자 비교표: 최초 Before · 제안했던 After · 현재 코드 기준 After

> [!NOTE]
> - 본 문서는 [docs/design-audit](./README.md)의 최초 검토 시안(`Before` · `제안 After`)과 **현재 수정된 코드(`현재 코드 기준 After`)**를 한 파일에 나란히 비교합니다.
> - **이미지 안내**: 각 **3자 비교 이미지(`3way-*.png`)**는 **`1. 최초 Before → 2. 제안했던 After → 3. 현재 코드 기준 After`** 3단으로 구성했습니다. **3번 패널은 실제 `vite build`로 빌드한 SvelteKit SSR 앱(`web/build/index.js`)을 로컬에서 기동하고 headless Chrome으로 직접 캡처한 실제 라이브 렌더링 이미지**입니다.
> - **상태 범례**: `✅ 반영` · `🟡 부분 반영` · `⏸ 정책 확인 대기`

---

## 1. 디자인 시스템 · 토큰 · 번들 · 접근성

![디자인 시스템 아키텍처 AS-IS vs TO-BE](./images/ds-01-tokens.png)
![핵심 UI 컴포넌트 표준화 매트릭스](./images/ds-02-components.png)

| 항목 | 최초 Before | 제안했던 After | 현재 코드 기준 After | 상태 |
| :--- | :--- | :--- | :--- | :---: |
| 레거시 `--arena-*` / `.arena-*` | 438건(23개 파일) / 19건, `body.arena` 전역 고정 | `eh-tokens` 단일 체계로 통합, `body.arena` 제거 | `--arena-*` **0건**, `.arena-*` **0건**, `app.html` `body.arena` 제거 | ✅ 반영 |
| DaisyUI v5 플러그인 | `app.css` 전역 플러그인 로드 (23건 참조) | 미사용 의존 정리 후 플러그인 제거 | `@plugin "daisyui"` 제거 완료 (임시 호환 `.badge-*` 문자열 8건만 잔여) | ✅ 반영 |
| 미사용 웹폰트 3종 | `Space Grotesk`, `IBM Plex Mono`, `IBM Plex Sans KR` 매 페이지 로드 | `Pretendard Variable` + `Barlow Condensed 700`만 유지 | `app.html`에서 Google Fonts 3종 preload/stylesheet 제거 완료 | ✅ 반영 |
| 다크 모드 `theme-color` | `prefers-color-scheme` 미디어 쿼리만 반응 | 수동 `data-theme` 토글과 동기화 | `app.html` 인라인 스크립트로 `#141817` / `#ffffff` 동기화 | ✅ 반영 |
| 미사용 레거시 컴포넌트 | `prod=0` 컴포넌트 다수 잔존 | 미사용 레거시 정리 | 9종 삭제 (`ImageUploader`, `ReviewList`, `DistanceSelector`, `PaceInput`, `TimeInput`, `arena/RaceCard`, `arena/RaceRow`, `modals/ActionModal`, `modals/EventModal`) | ✅ 반영 |
| `--accent-strong` 전경 오용 | 다크 모드 `#056247` 텍스트(약 `2.3:1`) 3곳 + `admin` 1곳 | `var(--text-accent)`(`#6fc78d`, 약 `8.4:1`)로 교체 | `eh-components.css` 2곳, `coffee-coupon-event`, `EditableField.svelte:251` **모두 교체 완료 (전경 오용 0건)** | ✅ 반영 |
| 다크 모드 `muted`/`faint` 역전 | `--ink-500: #939994` < `--ink-400: #9ca8a0` | `--ink-500: #a7b0aa` > `--ink-400: #858f88` | `eh-tokens.css`에서 `#a7b0aa` / `#858f88` 교정 완료 | ✅ 반영 |
| `.eh-btn--secondary:hover` | 다크 모드에서 `--paper-50`으로 침하 | `--paper-100`으로 상승 | `eh-components.css:49` `var(--paper-100)` 적용 완료 | ✅ 반영 |
| `FilterBar` 배지 대비 | `var(--accent)` 배경 위 `var(--text-strong)` (라이트 약 `2.6:1`) | `#fff` 텍스트로 교체 | `FilterBar.svelte:652` `color: #fff;` 교체 완료 | ✅ 반영 |
| 상단 헤더 반투명 비침 | `surface-glass` 반투명 + `blur(12px)` | 불투명 `#141817` / `#ffffff` + `1px` 하단 선 | `eh-tokens.css` `#ffffff` / `#141817`, `eh-components.css` blur 제거 완료 | ✅ 반영 |
| 훈련 존 `--zone-*` 다크 대응 | 라이트 `oklch`만 정의 (`--arena-zone-*`) | `[data-theme="dark"]` 대응 추가 | `app.css` `--zone-e/m/t/i/r` 다크 오버라이드 추가 | ✅ 반영 |
| 컨테이너 폭 규격 | 7종 난립 (`760~1280px`, 기본 `1088px`) | `1200px` / `760px` / `460~560px` 토큰 | `--container-max: 1200px`, `--container-reading: 760px`, `--container-auth: 560px`, `--container-interest: 640px` 도입 | ✅ 반영 |
| 브레이크포인트 충돌 | `max-width: 800px` vs `768px` (`769~800px` 충돌) | `768px` 단일 전환점으로 통일 | `web/src` 전역 `max-width: 800px` / `min-width: 801px` **0건**(`768px`/`769px` 전면 통일 완료) | ✅ 반영 |
| `9px`/`10px` 초소형 폰트 | 23건 존재, `12px`/`15px` 토큰 누락 | `--text-xs: 12px` 하한 · `--text-md: 15px` 신설, `9·10px` 폐지 | `eh-tokens.css` 토큰 추가, `9px`/`10px` **23건 → 0건** 완료 | ✅ 반영 |
| 레이어 `--z-*` · 모션 · 터치 | `z-index` 매직넘버, `prefers-reduced-motion` 8건, 칩 `34px` | `--z-*` 토큰, 전역 모션 축소, `40px` 터치 | `--z-sticky`~`--z-toast` 도입, 전역 `prefers-reduced-motion: reduce`, `pointer: coarse` `min-height: 40px` 적용 | ✅ 반영 |
| `Select` 이중 화살표 & 통합 | 원시 `<select>` 18건, 이중 화살표(`▼+⌄`), 3종 패턴 | 전수 `eh/Select.svelte` 통합, 단일 꺾쇠 방어 | 원시 소문자 `<select>` **0건**, `.eh-select-control { display: block }`, `-webkit-appearance: none; background-image: none;`, `id`/`required`/`aria-*` 보강 | ✅ 반영 |
| `Badge` / `Button` / `Field` / `Tabs` | `finished → closed`, `disabled+href` 클릭됨, `aria-describedby` 누락, `disabled` 탭 포커스됨 | 각 결함 해소 + `live → 진행 중` | `eh/meta.ts` `finished(대회 종료)`·`진행 중` 분리, `Button` `href={undefined}`·`tabindex={-1}`, `Field` `hintId` 연결, `Tabs` `nextEnabledTab()` 적용 | ✅ 반영 |
| `<title>` 구분자 · 브랜드 표기 | `—` 7건 · `·` 8건 · `ENDUROHUB`/`endurohub` 혼재 | `- 엔듀로허브` 단일 규칙 | `—` **0건**, `·` **1건**(`로그인·회원가입 - 엔듀로허브` 합성어만 유지) | ✅ 반영 |
| 레거시 Svelte 4 `$page` | 21건 | `$app/state` 전환 | `$page` 스토어 **0건** | ✅ 반영 |
| 푸터 영문 ALL-CAPS | `RACES` / `SPORTS` / `TOOLS` / `SUPPORT` | 한국어 `대회` / `종목` / `도구` / `안내` | `+layout.svelte:400-423` 한국어 적용 완료 | ✅ 반영 |

---

## 2. 공개 18개 화면 비교 (`compare-01` ~ `compare-18`)

| # | 화면 / 경로 | 최초 Before | 제안했던 After | 현재 코드 기준 After | 상태 |
| :---: | :--- | :--- | :--- | :--- | :---: |
| 01 | 홈 (`/`) | `1088px` 폭, 달력 세로선 부재, 3행 필터 분산, 우측 레일 하단 ~380px 공백, 이중 화살표, 영문 푸터 | `1200px` 폭, 상단 1행 인라인 종목 카운트 칩+`접수 중만`, 달력 세로 격자·녹색 점, 우측 레일 `이번 주 접수 일정`+`관심 대회`, 접힘 목록 상태 요약+`리스트로 보기`, 3열 추천 카드 | `CalendarBoard.svelte`+`CalendarDiscovery.svelte` 상단 1행 종목 카운트 칩·`접수 중만` 통합, 달력 세로 경계·녹색 점, `RegistrationSchedule` 4건 우측 레일 최상단 배치, 접힘 목록 상태 요약·`리스트로 보기` 반영 | ✅ 반영 |
| 02 | 월별 캘린더 (`/calendar`) | 고정 H1, 3행 필터 분산, 월별 주요 대회 카드 중첩·배지 누락, 우측 레일 범례 부재 | 동적 월별 H1(`2027년 4월 대회 일정`), 상단 1행 종목 칩, 우측 레일 범례+`4월 전체 검색`, 접힘 목록 상태 요약, 배지+코스 포함 독립 `.eh-panel` `4월 주요 대회` | `CalendarBoard.svelte` 상단 1행 인라인 필터, `.agenda-foot` 범례+월별 검색 링크, 접힘 목록 상태 요약, `.month-card` 상태 배지+지역·종목·코스 표시 및 카드 중첩 해소 반영 | ✅ 반영 |
| 03 | 2027 연간 일정 (`/races/year/2027`) | 좁은 폭, 텍스트 연도 링크, 12개월 아래 중복 월 Select 행, 표 제목 초록 밑줄·연도 반복 | `1200px`, `[2027][2026]` 필 스위처+`전체 검색`, `전체` 포함 13칸 월 스트립(중복 Select 숨김), 결과 바 `접수 중만`+`상세 필터`, `01.02 토`+초록 출발시간+`마감 임박` 5열 표, 하단 기준일·페이지 바 | `ScheduleYears.svelte` 필 스위처+빈 연도 가드, `YearScheduleOverview.svelte` `전체` 포함 13칸 스트립, `YearSchedule.svelte` 데스크톱 중복 툴바 제거·결과 바 `접수 중만`/`상세 필터`·하단 기준일+번호형 페이지 바, `CalendarRaceList.svelte` `01.02 토`·출발시간·`마감 임박` 반영 | ✅ 반영 |
| 04 | 대회 상세 (`/races/[slug]`) | 세로 1열 요약, 아이콘 단독 저장, `대회 기본정보` 단일 패널, 좌/우 `.eh-panel` 불균형 | 2열 요약(`대회일/출발`, `대회장/참가비`, 전폭 `종목`), `♡ 관심 저장`·`공유하기`·`공식 홈페이지 ↗` 버튼, `종목 및 참가비`+`대회 안내`(3열 메타) 2패널 분리, 우측 `대회장 위치`+`타임라인 N개 일정` | `races/[slug]/+page.svelte` `대회일`을 `.rd-summary` 2열 그리드에 통합(전폭 `종목`), `#overview` 내부 `종목 및 참가비`·`대회 안내`(3열 `.rd-info-grid`) 독립 `.eh-panel` 분리, `타임라인 N개 일정`, 필형 액션 버튼 반영 | ✅ 반영 |
| 05 | 대회 검색 (`/races`) | `920px` 폭, 분산된 검색·필터·비교 버튼, 날짜별 카드 분리(이중 경계), `FilterBar` `--arena-*` 61건 | `1200px`, 헤더 `[대회 비교][월간 캘린더]`, 통합 `.eh-panel` 필터 박스(검색+`필터`+`검색` CTA+종목 칩+`접수 중만`+기간), 단일 `.eh-panel` 5열 표(`27 01.01 금`+출발시간+`마감 임박`) | `races/+page.svelte` 헤더 액션 통합, `RaceFilterBar.svelte` 통합 `.eh-panel` 필터(종목 칩+`접수 중만`+`마감 임박`+기간), `CalendarRaceList.svelte` `compactYear` 단일 `.eh-panel` 5열 표 반영 | ✅ 반영 |
| 06 | 커뮤니티 (`/community`) | 우측 사이드바 활용 약함, 원시 `<select>` | `.eh-panel` 사이드 안내 박스, `<Select>` 통일 | `community/+page.svelte` `<Select>` 2종 통일, 우측 사이드바 `접수 중인 가까운 대회`·`함께 쓰는 도구` 4종(`전체 일정`/`도구 전체` 링크 포함)·`분류 안내` 및 `768px` 통일 반영 | ✅ 반영 |
| 07 | 러닝 랜딩 (`/running`) | `finished` 배지 혼용, 상단 내비 활성 누락, 표 제목 4줄 꺾임, 하단 푸터 부재 | `대회` 활성 매핑, `다가오는 마라톤`+녹색 `접수 중 N개 보기` 필+`상세 검색`, `01.10 일`+출발시간 5열 표, 표 하단 안내+전체 보기 바 | `SportLanding.svelte` `open-pill` 녹색 캡슐·`상세 검색`·`.schedule-foot` 하단 바, `CalendarRaceList.svelte` `!showSport` 열 폭·`01.10 일`·출발시간, `+layout.svelte` `대회` 활성 매핑 반영 | ✅ 반영 |
| 08 | 시즌 타임라인 (`/timeline`) | `<title>` em-dash(`—`), 상단 연도 제어 불균형, 비로그인 텍스트 나열 안내, 영문 푸터 | `- 엔듀로허브`, 우상단 `[2027 시즌][2027 연간 일정]`, 좌측 5열 표+하단 안내 바, 우측 `내 시즌 구성 예시`(3행 미리보기+`로그인하고 시작하기`+`무료 · 10초 시작`), 한국어 푸터 | `timeline/+page.svelte` 우상단 2버튼, 좌측 5열 표+`.guest-foot`, 우측 `내 시즌 구성 예시` 3행 타임라인 미리보기+CTA 힌트, 한국어 푸터 반영 | ✅ 반영 |
| 09 | 도구 허브 (`/tools`) | `<title>러닝 도구실 — endurohub</title>` | `- 엔듀로허브`, `ToolsShell`·2열 6카드·2열 페이스 결과 | `tools/+page.svelte` `러닝 도구 - 엔듀로허브`, `ToolsShell`, 2열 페이스 계산 결과 + `구간표 만들기` 포함 6카드 그리드 반영 | ✅ 반영 |
| 10 | 공지사항 (`/notice`) | `· ENDUROHUB`, 하단 여백 과다, 날짜 좌측 정렬 | `- 엔듀로허브`, 우측 날짜 정렬, 보조 안내 `.eh-panel` 3종 | `notice/+page.svelte` `공지사항 - 엔듀로허브`, 이벤트/종료 배지 분리, 우측 날짜 정렬, 하단 3열 안내 패널(`운영 공지·대회 정보 제보·문의`) 반영 | ✅ 반영 |
| 11 | 훈련 플랜 (`/tools/training-plan`) | 상단 카드 우측 ~75% 공백, 이중 화살표, 세로 요일 목록 | 가로 요약, `가상 목표까지` 가로 바, 단계 구성 3열 표, 1주차 배지+2지표+7일 그리드 | `plan-context` 가로 정렬, `goal-bar`, `phase-guide` 3열 표, 1주차 `.eh-badge` + 2지표 + 중앙 정렬 7일 카드, `bar-label` `--text-xs`, 단일 `<Select>` 반영 | ✅ 반영 |
| 12 | 404 오류 (`+error.svelte` · `ErrorScreen`) | `404 · ... · 엔듀로허브` 구분자, 단조로운 링크 | `- 엔듀로허브` 통일, 제목+설명 4열 복구 카드 | `+error.svelte` `- 엔듀로허브`, `ErrorScreen.svelte` 4열 복구 카드(제목+1줄 설명+호버 강조) 및 `768px` 브레이크포인트 반영 | ✅ 반영 |
| 13 | 이벤트 상세 (`/notice/coffee-coupon-event`) | `H2(40px) > H1`, `--accent-strong` 저대비, 직각 댓글 박스, `· ENDUROHUB`, `–` 날짜 | `1200px` 폭, `이벤트`/`종료` 배지, `H1>H2`, `.eh-panel`·`8px` 버튼 통일, `~` 날짜 | `coffee-coupon-event/+page.svelte` `1200px`, 상/중/하 `.eh-panel`, `이벤트`/`종료` 배지, `1px` 구분선, `.eh-btn--signal` 버튼, `~` 날짜, `- 엔듀로허브` 모두 반영 | ✅ 반영 |
| 14 | 구간표 만들기 (`/tools/race-plan`) | `ToolsShell` 누락, 94개 세로 무한 목록, 해요체, `— endurohub` | `ToolsShell`, 1행 통합 필터 바 + 날짜·제목·꺾쇠 2열 카드 + 하단 안내·번호형 페이지 바 | `race-plan/+page.svelte` `ToolsShell`, 검색 아이콘+1행 `.eh-panel.filter-bar`, 날짜/지역·제목·꺾쇠 2열 카드, `.pager-bar`(안내+번호형 페이지네이션), 합쇼체 반영 | ✅ 반영 |
| 15 | 트레일러닝 (`/trail-running`) | `"접수 마감 D-7"` 오해 유발, 소수 대회 시 1열 붕괴, 상단 내비 활성 누락 | 2열(좌측 5열 표+우측 코스 안내) 유지, 녹색 `접수 중` 필+하단 바, `대회` 메뉴 활성 | `SportLanding.svelte` 대회 1건 이상 시 2열 레이아웃 유지·녹색 `open-pill`·`.schedule-foot`, `CalendarRaceList.svelte` `01.24 일` 5열 표, `+layout.svelte` `대회` 활성 매핑 반영 | ✅ 반영 |
| 16 | 2026 연간 일정 (`/races/year/2026`) | 674개 단일 DOM, 이중 화살표, 중복 월 Select, `종료` 혼용 | `[2027][2026]` 필 스위처, `전체` 포함 13칸 스트립(중복 Select 숨김), 20개 페이지네이션, `12.20 일` 5열 표·`대회 종료` 통일 | `ScheduleYears.svelte` 필 스위처, `YearScheduleOverview.svelte` 13칸 스트립, `YearSchedule.svelte` `pageSize=20`+하단 기준일·번호형 페이지 바, `CalendarRaceList.svelte` `12.20 일`·`대회 종료` 반영 | ✅ 반영 |
| 17 | 서비스 소개 (`/about`) | `760px` 폭, 직각 2열 박스, `--arena-*` 42건, 사실 오류(`지도 전환`/`VO₂max`) | `1200px`, 2열 히어로+CTA, 4열 기능/5열 종목, 하단 2열(2×2 이용방법+문의) | `about/+page.svelte` 2열 `.hero-panel`, 4열 기능·5열 종목, 하단 2열 `.bottom-grid`(테두리 중첩 없는 2×2 이용방법+하단 정렬 문의), 사실 오류 교정 반영 | ✅ 반영 |
| 18 | 게시글 상세 (`/posts/[id]`) | `760px` 단독(사이드바 미활용), `max-width: 800px` | H1 상단 배지, `byline` 구분선, `목록으로` 링크, 2열 이전/다음 카드, 1줄 사이드바 | `posts/[id]/+page.svelte` H1 상단 배지, `.post-hd` 구분선, `목록으로` 링크, 본문-댓글 사이 2열 `.pn-card`, 우측 1줄 가까운 대회 + 다른 최근 글 반영 | ✅ 반영 |

### 전체 공개 18개 화면 3자 비교 이미지 (`최초 Before → 제안했던 After → 실제 SvelteKit 빌드 라이브 캡처`)
![01. 메인 페이지 3자 비교](./images/3way-01-home.png)
![02. 월별 캘린더 3자 비교](./images/3way-02-monthly-calendar.png)
![03. 2027 연간 일정 3자 비교](./images/3way-03-annual-2027.png)
![04. 대회 상세 3자 비교](./images/3way-04-race-detail.png)
![05. 대회 검색 3자 비교](./images/3way-05-races-search.png)
![06. 커뮤니티 3자 비교](./images/3way-06-community.png)
![07. 종목 랜딩 러닝 3자 비교](./images/3way-07-sport-running.png)
![08. 시즌 타임라인 3자 비교](./images/3way-08-timeline.png)
![09. 러닝 도구 3자 비교](./images/3way-09-tools.png)
![10. 공지사항 3자 비교](./images/3way-10-notice.png)
![11. 훈련 플랜 3자 비교](./images/3way-11-training-plan.png)
![12. 404 오류 페이지 3자 비교](./images/3way-12-error-404.png)
![13. 이벤트 상세 3자 비교](./images/3way-13-coffee-event.png)
![14. 구간표 만들기 3자 비교](./images/3way-14-race-plan.png)
![15. 트레일러닝 3자 비교](./images/3way-15-trail-running.png)
![16. 2026 연간 일정 3자 비교](./images/3way-16-annual-2026.png)
![17. 서비스 소개 3자 비교](./images/3way-17-about.png)
![18. 게시글 상세 3자 비교](./images/3way-18-post-detail.png)

---

## 3. 로그인 · 회원가입 · 온보딩 UX 비교 (`ux-compare-01` ~ `ux-compare-08`)

| # | 화면 / 상태 | 최초 Before | 제안했던 After | 현재 코드 기준 After | 상태 |
| :---: | :--- | :--- | :--- | :--- | :---: |
| 01 | 로그인 (`/auth/login`) | 상단 치우침(하단 ~589px 공백), 푸터 없음, `?next=/races/slug` 복귀 안내 누락, 네이버 흰 `N`+어두운 글씨, 약관 예고 문구 없음 | 수직 중앙 정렬 + 1행 링크 푸터, H1 하단 복귀 맥락 박스(`.ctx-box`), 네이버 `#102718`, 카드 하단 비밀번호 불필요 안내 | `auth/+layout.svelte` 중앙 정렬·1행 서비스 링크 푸터·`대회 일정으로`, `login/+page.svelte` H1 하단 `.ctx-box`(eyebrow+돌아가기)·중앙 정렬 `.auth-links`·카드 하단 `.sub-note` 모두 반영 | ✅ 반영 |
| 02 | 소셜 취소·오류 (`/auth/{provider}/callback`) | 제목 `"로그인 안내"`, 공급자 맥락 없음 | `"{공급자} 로그인이 중단되었습니다"`, 풀폭 2단 버튼, 하단 문의 행 | `callback/+page.svelte` 공급자별 제목, 경고 테두리 박스, 풀폭 2단 CTA, 하단 문의 행 및 `768px` 통일 반영 | ✅ 반영 |
| 03 | 온보딩 이메일·동의 | 5단계, 재인증 사유 없음, `전체 동의` 없음, `"이미 받은 코드 입력"` 동의 종속 | 4단계 번호 표시, 재인증 사유 1줄, 동의 헤더+`전체 동의`, 좌측 소셜 재선택·우측 코드 입력 | `onboarding/+page.svelte` `1~4` 단계 번호, 재인증 사유 문구, `.consents-head`+`data-consent-all`, 좌측 소셜 재선택 / 우측 `"이미 받은 코드 입력"` 분리 반영 | ✅ 반영 |
| 04 | 온보딩 코드 입력 | 일반 `<input>`, `120초` vs 백엔드 `60초` 불일치 | 6칸 `Barlow Condensed` 슬롯+활성 하이라이트, `유효시간 MM:SS 남음`, 좌/우 재전송 바, 하단 도움말 박스 | 6칸 `code-slots`(`--font-figures`, `active`/`filled`), `유효시간 MM:SS 남음`, 좌측 `이메일 변경` / 우측 `N초 후 다시 보내기`, 하단 `.help-box` 반영 | ✅ 반영 |
| 05 | 온보딩 닉네임 | 완료 단계 단순 글자색, 공백 규칙 누락, 글자 수/미리보기 없음 | 완료 `✓` 표시, 라벨 우측 글자 수, 공백 안내, 표시 예시 미리보기 | `.steps .finished` `✓` 긍정 톤, `.nick-head` 우측 `{nickname.length} / 50자`, 공백 포함 안내, `.preview-row` 반영 | ✅ 반영 |
| 06 | 온보딩 관심 설정 | 종목·지역 2화면 분리, `전국` 옵션 없음, `건너뛰기`가 초록 주 버튼 | 1화면 섹션 박스+녹색 카운트, `전국` 옵션, 좌측 `이전` / 우측 `건너뛰기`+`다음 단계로` | `관심 설정` 1화면 통합, `.interest-group` 박스+녹색 카운트, `nationwide` API+테스트 5건, 좌측 `이전` / 우측 `모두 건너뛰기`+`다음 단계로`, `40px` 칩 모두 반영 | ✅ 반영 |
| 07 | 온보딩 완주 기록·완료 | 빈 화면에 작은 버튼 1개, 완료 요약 없음, `"이전 화면으로 돌아가기"` 모호 | 중앙 점선 박스(내부 `기록 추가`), `가입 완료` 배지+2열 요약 표+풀폭 2단 CTA | `.record-empty` 중앙 점선 박스+내부 `기록 추가`, 좌/우 `이전`/`가입 완료`, `.done-badge`+2열 `.summary-box`+풀폭 2단 CTA 반영 | ✅ 반영 |
| 08 | 모바일 `390×844` | 칩 높이 `32px`, 하단 고정 액션 바 없음, `800px` 혼용 | `40px` 칩, 하단 고정 `이전` + 풀폭 `다음 단계로` 바, `768px` 통일 | `.chips :global(button) { min-height: 40px }`, `768px` 통일, `.interest-actions` 하단 고정(`이전` + 풀폭 `다음 단계로`) 반영 | ✅ 반영 |

### 대표 3자 비교 이미지 (`최초 Before → 제안했던 After → 실제 SvelteKit 빌드 라이브 캡처`)
![01. 로그인 회원가입 3자 비교](./images/3way-ux-01-login.png)
![03. 온보딩 이메일 가입 동의 3자 비교](./images/3way-ux-03-onboarding-email.png)
![06. 온보딩 관심 설정 통합 3자 비교](./images/3way-ux-06-onboarding-interests.png)
![08. 모바일 390×844 3자 비교](./images/3way-ux-08-mobile.png)

---

## 4. 인증 보안 · 백엔드 무결성 (`endurohub-auth-audit.md`)

| ID | 최초 Before | 제안했던 After | 현재 코드 기준 After | 상태 |
| :--- | :--- | :--- | :--- | :---: |
| **AUTH-01** | OAuth 3사 `state` CSRF 미검증 (Naver 생성만 하고 미저장) | 3사 모두 HttpOnly 쿠키 저장·검증 | 로그인마다 무작위 `state`를 만들어 10분짜리 HttpOnly 쿠키로 저장하고 콜백에서 1회 검증 | ✅ 반영 |
| **AUTH-02** | 전역 DRF 스로틀 0건, `random.choices`, OTP 오입력 무제한, `is_staff` 보호 없음 | `secrets.choice`, DRF 스로틀, 최대 시도 횟수 폐기, `is_staff` 연동 차단 | 인증 코드는 `secrets`로 생성하고 5회 틀리면 폐기, IP당 1시간 20통 제한, 관리자 계정에 새 소셜 계정 연결 차단 | ✅ 반영 |
| **AUTH-03** | `terms`/`privacy` 체크박스 `name` 없음 → 서버 미전송·미기록 | 서버 전송·검증 및 동의 일시(/버전) 기록 | 두 항목에 모두 동의해야 새 계정 생성, `UserProfile`에 동의 시각과 약관·처리방침 버전 저장. 기존 회원은 기록 없이 이용 | ✅ 반영 |
| **AUTH-04** | `EmailSendView` SMTP 실패 전 커밋, `PendingSocialEmailSendView` 쿨다운 우회 | 발송 원자성 보장, `select_for_update` + 이메일/IP 제한 | 발송 실패 시 이메일·인증 상태·코드 롤백, 잠금, 같은 주소 1분 대기, 가입 대기 30분 고정, IP당 1시간 20통 | ✅ 반영 |
| **AUTH-05** | `OAuthLoginView` `redirect_uri` 미검증 | 허용 도메인/경로 화이트리스트 | `OAUTH_REDIRECT_ORIGINS`의 `/auth/{provider}/callback`만 허용 | ✅ 반영 |
| **AUTH-06** | `/privacy` 파기 조항 vs DB 미파기, Admin 평문 `code` 노출 | 만료/사용 코드 정리 태스크, Admin 마스킹 | 매시 50분 정리 작업, Admin에서 코드·토큰 제거 | ✅ 반영 |
| **AUTH-07** | `JWTAuthentication` 및 `send_new_races_alert` `is_active` 미체크 | `user.is_active` 체크, `email_recipients()` 재사용 | 정지 계정은 인증 거부, 새 대회·주간 메일 모두 `email_recipients()` 사용 | ✅ 반영 |
| **AUTH-08** | 로그아웃 시 `auth_token` 쿠키만 삭제 (JWT 7일간 유효) | 토큰 폐기/버전, 잔여 쿠키 일괄 삭제 | 로그아웃한 세션만 서버에서 거부하고 로그인 관련 쿠키 전체 삭제. 모든 기기 로그아웃은 없음 | ✅ 반영 |
| **AUTH-15** | 온보딩 액션 만료 시 `/auth/login` 하드코딩으로 `returnTo` 유실 | `loginHref(returnTo)`로 유지 | `onboarding/+page.server.ts` **4개 액션 모두 수정 완료** | ✅ 반영 |
| **AUTH-20** | `/privacy` 이메일 탈퇴만 안내, 마이페이지 탈퇴 UI/API 없음 | 현행 유지 또는 셀프 탈퇴 추가 (정책 결정) | 현행 유지 | ⏸ 정책 확인 대기 |
