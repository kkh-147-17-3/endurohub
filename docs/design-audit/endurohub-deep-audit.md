# EnduroHub 전체 라우트 심층 검수 (추가 발견 사항)

기존 10개 핵심 공개 페이지(`/`, `/calendar`, `/races/year/2027`, `/races/[slug]`, `/races`, `/community`, `/running`, `/timeline`, `/tools`, `/notice`) **외의 나머지 라우트·하위 도구·에러·모바일·라이트 모드와 `web/src` 전역 코드**를 추가 전수 검수한 결과입니다.

> [!IMPORTANT]
> **코드와 라이브 화면 모두에서 새로 확정된 P0 / 전역 핵심 결함**
> 1. **`접수 마감 D-7` 오해 유발 배지 ([CalendarRaceList.svelte](../../web/src/lib/components/calendar/CalendarRaceList.svelte#L207-L208))**: 마감 7일 이내 `접수 중`(`closing`) 상태일 때 **`"접수 마감 D-7"`**로 표시됩니다. 실제로는 아직 접수 중인데도 마감된 것처럼 읽힙니다(`"마감 임박 · D-7"` 등으로 교정 필요).
> 2. **`.eh-select` 이중 화살표(`▼` + `⌄`) 확산 확인**: `/races/year/2027` · `/community`뿐 아니라 **`/tools/training-plan` (`1주차`) · `/races/year/2026` (`1년 전체`) · `/races/[slug]` (`추천순`)**에서도 동일하게 확인됐습니다.
> 3. **테마 토글 라벨 역전 + 전환 중 로고 깜빡임 ([+layout.svelte](../../web/src/routes/+layout.svelte#L131), [theme.ts](../../web/src/lib/theme.ts#L5-L12), [BrandLogo.svelte](../../web/src/lib/components/BrandLogo.svelte#L16-L19))**: SSR·초기 상태 `theme = $state('light')`와 `app.html` 인라인 다크 설정이 어긋나 다크 화면에서도 푸터 버튼이 `"다크 모드"`로 표시되는 경우가 있고, 라이트 전환 순간 배경은 `0.3s` 트랜지션으로 어두운데 로고는 즉시 검정 글씨로 바뀌어 잠깐 보이지 않습니다.
> 4. **과거 연도 무페이지네이션 (`51,664px`)**: `/races/year/2026`이 **674개** 대회를 단일 DOM에 한꺼번에 렌더합니다.
> 5. **종료된 이벤트 상세 페이지 깨짐 ([coffee-coupon-event/+page.svelte](../../web/src/routes/notice/coffee-coupon-event/+page.svelte#L349-L510))**: 상단 카드는 `12px` 라운드인데 하단 `.participation`은 직각 `0px` 진한 테두리, **`H2`(`40px`)가 `H1`(`32px`)보다 큼**, 데스크톱 `.event-comments` 여백 `0px` 누락, `.event-note` 다크 모드 저대비(`--accent-strong`).

---

## 1. 시각 증거 (호스트 검증 `1920 × 1080` 캡처)

![훈련 플랜 (/tools/training-plan) 추가 검수](./images/11-training-plan-fhd-audit.png)

![대회 비교 · 필터 시트 (/races?compare=1) 추가 검수](./images/12-races-compare-filter-fhd-audit.png)

![404 오류 페이지 라이트 모드 추가 검수](./images/13-error-404-fhd-audit.png)

---

## 2. 전역 코드 전수 스캔 신규 발견 사항

| 영역 | 등급 | 파일 / 라인 | 발견된 문제 |
| :--- | :---: | :--- | :--- |
| **오해 유발 배지** | **P0** | [CalendarRaceList.svelte](../../web/src/lib/components/calendar/CalendarRaceList.svelte#L207-L208) | `closing` 상태에서 `접수 마감 D-7` 출력 → 아직 접수 중임에도 마감처럼 보임 (`오늘 접수 마감` / `접수 마감 D-N`) |
| **상태 라벨 4중 분열** | **P1** | [meta.ts](../../web/src/lib/components/eh/meta.ts#L30-L36), [CalendarRaceList.svelte](../../web/src/lib/components/calendar/CalendarRaceList.svelte#L117-L135), [races/[slug]/+page.svelte](../../web/src/routes/races/[slug]/+page.svelte#L221-L223) | `오픈 예정` ↔ `접수 예정`, `종료` ↔ `대회 종료`, `정보 확인 필요` ↔ `일정 확인 필요`, `live: 'LIVE'` 영문 혼입 |
| **`<title>` 6중 분열** | **P2** | `web/src/routes/**/*+page.svelte` 전수 | `- 엔듀로허브`(대부분), `— 엔듀로허브`(`auth/*`, `running-terms`, `timeline`), `— endurohub`(`tools`, `tools/race-plan`), `· ENDUROHUB`(`notice/*`), `· 엔듀로허브`(`+error.svelte`), `· Admin`(`admin/*`) |
| **미확인 표기 혼용** | **P1** | [RaceComparisonTable.svelte](../../web/src/lib/components/races/RaceComparisonTable.svelte#L87-L160) | 같은 표 안에서 **`미확인`**(코스·참가비 기본·장소 fallback)과 **`확인 필요`**(`scheduleUnderReview` 등)가 뒤섞임 |
| **디버그 로그 잔존** | **P2** | [api.ts](../../web/src/lib/api.ts#L91) | 프로덕션 코드에 `console.log('[apiFetch] ...')` 남아 있음 |
| **미사용 폰트 이중 로딩** | **P2** | [app.html](../../web/src/app.html#L37-L39), [app.css](../../web/src/app.css#L112-L113) | 실제 시스템은 `Pretendard` + `Barlow Condensed`만 쓰지만 `Space Grotesk`, `IBM Plex Mono`, `IBM Plex Sans KR` 3종을 `preload` + `stylesheet`로 로딩 |
| **레거시 `oklch` / `uppercase` 잔존** | **P2** | [app.css](../../web/src/app.css#L20-L24), [RaceCard.svelte](../../web/src/lib/components/arena/RaceCard.svelte#L101-L105), [mypage/+page.svelte](../../web/src/routes/mypage/+page.svelte#L385), [CommentForm.svelte](../../web/src/lib/components/CommentForm.svelte#L278) | 구형 `oklch(...)` 종목색·존 컬러 및 `eh-micro`·`eh-sport`·`eh-stat__label` 영문 `text-transform: uppercase` 다수 잔존 |
| **내부 `/posts` 구경로 링크** | **P1** | [mypage/+page.svelte](../../web/src/routes/mypage/+page.svelte#L145), [posts/[id]/+page.server.ts](../../web/src/routes/posts/[id]/+page.server.ts#L99) | 커뮤니티 메인(`/community`) 대신 `/posts`로 링크/리다이렉트 |
| **미사용 사이드바 DB 쿼리** | **P2** | [views.py](../../api/posts/views.py#L319-L362) | 게시글 상세 API가 `popularPosts`, `upcomingRaces`, `sameRacePosts` 3종을 조회해 내려주지만 프런트 [posts/[id]/+page.svelte](../../web/src/routes/posts/[id]/+page.svelte)에서 전혀 렌더링하지 않음 |

---

## 3. 페이지별 추가 발견 사항

### A. 러닝 도구 하위 5종 · 용어 사전
- **`/tools/race-plan`** ([race-plan/+page.svelte](../../web/src/routes/tools/race-plan/+page.svelte#L34-L86))
  - **P1**: 다른 5개 도구와 달리 `ToolsShell`(5개 탭 바)을 안 쓰고 `max-width: 820px` 단독 화면으로 분리됨 (`1920px`에서 좌우 `~570px` 공백).
  - **P1**: 예정 러닝 대회 **94개**를 필터·페이지네이션 없이 `8,952px` 단일 세로 목록으로 나열.
  - **P2**: 말투 불일치(해요체 `~할 수 있어요.`, `없어요.` ↔ 타 도구 합쇼체 `~합니다.`, `없습니다.`) + `<title>구간표 만들기 — endurohub</title>`.
- **`/tools/training-plan`** ([training-plan/+page.svelte](../../web/src/routes/tools/training-plan/+page.svelte#L160), [tool-pages.ts](../../web/src/lib/seo/tool-pages.ts#L118-L128))
  - **P0**: `1주차` `<select>` **이중 화살표(`▼` + `⌄`)** 라이브 확인.
  - **P1**: 상단 `가상 풀코스 16주 공개 예시` 패널 우측 **~75% 빈 공간** + 좌측 `플랜 구성` 하단 비대칭 공백.
  - **P2**: 설명 문구는 `BASE·BUILD·PEAK·TAPER`, 화면 배지는 `기초·빌드·피크·테이퍼`로 혼용.
- **`/tools/race-predictor`** ([race-predictor/+page.svelte](../../web/src/routes/tools/race-predictor/+page.svelte#L33-L63))
  - **P1**: `showPlanLink={false}`로 헤더 우측 `구간표 만들기`를 빼고 카드 안으로 내려 일관성 깨짐. 표 열 이름은 `구간표`, 버튼은 `보기`인데 클릭 시 `/tools/race-plan`이 아닌 **`/tools/pace-calculator`로 이동**.
  - **P2**: 평균 페이스 단위가 **`race-predictor`는 `/km` 누락(`4:51`)**, **`vo2max`는 포함(`4:51/km`)**.
- **`/tools/vo2max`** ([vo2max/+page.svelte](../../web/src/routes/tools/vo2max/+page.svelte#L38))
  - **P2**: 기본 거리 라벨(`하프`) 대신 **`"입력한 21.0975km 완주 기록"`** 노출.
- **`/running-terms`** ([running-terms/+page.svelte](../../web/src/routes/running-terms/+page.svelte#L17-L23))
  - **P2**: `OTHER_TOOLS` 목록에서 `구간표 만들기` 누락, `기록 예측기`(`tools`는 `대회 기록 예측`) 혼용, 62개 용어 단일 `8,875px` 스크롤, `VO2max` 표기.

### B. 나머지 종목 랜딩 4종 · 2026 아카이브 · 비교 모달
- **`/swimming` · `/cycling`** ([sport-landing.ts](../../web/src/lib/seo/sport-landing.ts#L174-L214))
  - **P1**: 수영·자전거 페이지의 `"함께 보기"`에 무관한 **`러닝 용어 사전`**(`페이스 · LSD · 인터벌`)과 마라톤 `훈련 플랜`이 노출됨.
  - **P2**: `/swimming` `<title>`에만 `2027` 연도 누락, `/cycling` 코스명 순서 불일치(`메디오폰도 (84.9km)` vs `108.1km (그란폰도)`).
- **`/triathlon`**
  - **P1**: 유일 대회(`2027 고성 아이언맨 70.3 대회`)에 참가비·거리 누락, 지역 `"기타"` 노출, 하단 `상세 조건으로 대회 검색` 버튼 누락.
- **`/trail-running`**
  - **P0**: `2027 대관령 시리즈 겨울편...`에 **`접수 마감 D-7`** 호박색 배지 표시(위 P0 `closing` 문구 버그).
  - **P0 (데이터)**: `"광주 무등산트레일"` 링크가 `/races/제2회-한양도성길-트레일런`으로 연결되는 제목↔슬러그 불일치 보고됨(데이터 정합성 점검 필요).
  - **P1**: 18건 2열 분할 시 우측 사이드바 하단 **`~630px` 빈 공간**.
- **`/races/year/2026`**
  - **P0**: **674개** 대회 무페이지네이션 렌더(**`scrollHeight: 51,664px`**) + `1년 전체` **이중 화살표(`▼` + `⌄`)**.
  - **P1 (데이터)**: `"2026금산 송년 무료 초청 마라톤 축제"`에 `참가비 ₩5천`, `"2026 무진장트레일레이스"` 종목 `마라톤`, `"TRAL RUNNING"` 오타, `"2026 평화런"` 등 슬러그 불일치 보고됨.
- **`/races?compare=1` & `대회 비교표` 모달** ([RaceComparisonTable.svelte](../../web/src/lib/components/races/RaceComparisonTable.svelte#L79-L207), [eh-components.css](../../web/src/lib/styles/eh-components.css#L202))
  - **P1**: `.eh-select`의 `min-height: 44px`와 비교표 `height: 38px` 충돌로 코스 드롭다운 텍스트·화살표가 상단에 치우침.
  - **P1**: 비교표 하단 `대회 안내` 행(`이 브라우저에 저장`)이 스크롤 영역 하단에서 잘림, 목록(`₩8만~`)과 모달 기본 코스(`100,000원`) 차이로 혼란 유발.
  - **P2 (데이터)**: `영덕해변`에 `21.0975km`와 `하프코스` 중복, `백양산`에 `21.0975km`와 `21km` 중복.

### C. 커뮤니티 상세 · 글쓰기 · 안내 · 약관 · 로그인 · 이벤트 · 에러
- **`/posts/[id]`** ([posts/[id]/+page.svelte](../../web/src/routes/posts/[id]/+page.svelte#L250-L280))
  - **P1 (접근성)**: `<span class="av">{authorInit}</span>`에 `aria-hidden="true"` 누락 → `"동동호회장"`으로 읽힘.
  - **P1**: 본문 width `760px` 단독 중앙 배치(우측 API 사이드바 데이터 미사용), 카테고리 라벨(`후기` vs 목록 `대회 후기`) 불일치, `white-space: pre-wrap`으로 마크다운 `- ` 기호 그대로 노출.
  - **P1 (라이브 2회 독립 재현)**: 최신 글 `/posts/37`의 `이전 글` 링크가 `href="/posts/37"`(자기 자신)을 가리킵니다(로컬 `created_at__gt` 쿼리에서는 제외되어야 하므로 라이브 배포본/타임스탬프 차이 확인 필요).
- **`/posts/create` · `/posts/[id]/edit`** ([posts/create/+page.svelte](../../web/src/routes/posts/create/+page.svelte#L76-L141))
  - **P2**: `<option value="">— 미선택 —</option>`(em dash), `후기`(`community` 목록은 `대회 후기`), `Select.svelte` 대신 수동 `<svg class="select-chev">` 중복, `← 커뮤니티`에 `.eh-micro`(`uppercase`, 넓은 자간) 오용.
- **`/about`** ([about/+page.svelte](../../web/src/routes/about/+page.svelte#L33-L148))
  - **P1**: 실제 홈에 없는 **`"지도 전환"`** 안내, 실제 도구명(`VDOT 계산기`)과 다른 **`"VO₂max"`** 안내, 데스크톱 화면에서 **모바일 하단 탭바(`대회 · 검색 · 시즌 · 커뮤니티 · 메뉴`)**만 설명.
  - **P2**: `background: var(--arena-paper)` 레거시 토큰, `760px` 좁은 폭(헤더/푸터와 좌측 정렬 불일치), `contact-arrow: →` 잔존.
- **`/terms` ↔ `/privacy`** ([terms/+page.svelte](../../web/src/routes/terms/+page.svelte), [privacy/+page.svelte](../../web/src/routes/privacy/+page.svelte))
  - **P1**: 두 약관 페이지 레이아웃·토글·띄어쓰기가 정반대(`개인정보<br />처리방침` 강제 2줄 vs 1줄, `시행일` 좌상단 vs 우하단, `목차` 기본 펼침 vs 접힘, 불릿 없는 리스트, `개인정보 처리방침` vs `개인정보처리방침`).
- **`/auth/login`** ([auth/login/+page.svelte](../../web/src/routes/auth/login/+page.svelte#L48-L100))
  - **P2**: `1080px` 상단 절반에 카드 치우침(하단 `~600px` 공백), `<main>` 내부에 `<header>` 중첩, 네이버 버튼(`#ffffff` on `#03c75a`) 명도 대비 약함, `<title>` em dash(`—`).
- **`/notice/coffee-coupon-event`** ([coffee-coupon-event/+page.svelte](../../web/src/routes/notice/coffee-coupon-event/+page.svelte#L349-L510))
  - **P0**: 종료된 이벤트인데 하단 `.participation` 직각 `0px` 검은 테두리 박스, **`H2`(`40px`) > `H1`(`32px`) 크기 역전**, 데스크톱 `.event-comments` 상단 여백 `0px` 누락, `.event-note` 다크 모드 저대비(`--accent-strong`).
- **`/mypage`** ([mypage/+page.svelte](../../web/src/routes/mypage/+page.svelte#L127-L150))
  - **P2**: `바로가기` 4카드에 순서 없는 `01~04` 번호 장식, `/posts` 구경로 링크, `"훈련 일지 · 자유 게시판"`(실제 분류와 불일치), `"내 종목 일정 보기"`(`/`는 전체 종목).
- **`404` (`+error.svelte`)**
  - **P2**: `<title>` 중점(`·`) 형식 불일치, `1920×1080`에서 중앙 작은 카드 주변 여백 과다, 하단 영문 ALL-CAPS 푸터.

### D. 라이트 모드 & 모바일 (`390 × 844`)
- **라이트 모드 `/` ([RegistrationSchedule.svelte](../../web/src/lib/components/calendar/RegistrationSchedule.svelte#L44-L67))**:
  - `오늘 마감`과 `오늘 시작`이 **동일한 `--text-accent` 녹색**으로 칠해져 긴급도 구분이 안 됩니다.
  - 반투명 스티키 헤더 뒤로 달력 셀·코스 지도가 비쳐 보입니다(다크·라이트 공통).
- **모바일 `390 × 844` (`/`, `/races/[slug]`)**:
  - 가로 오버플로는 **0건**(`375px` 내 깔끔히 수납)이며 푸터 하단 여백도 탭바 위로 `~38px` 확보됨.
  - 다만 스크롤 중 **반투명 상단 헤더 + 하단 플로팅 탭바** 뒤로 밝은 코스 이미지와 목록 행이 비쳐 가독성이 다소 떨어집니다.

---

## 4. 전체 검수 범위 요약

- **기존 10개 공개 페이지**: `/`, `/calendar`, `/races/year/2027`, `/races/[slug]`, `/races`, `/community`, `/running`, `/timeline`, `/tools`, `/notice` (어노테이션 리포트 + 라운드 패널 기반 변경 전·후 시안 완료)
- **이번 추가 검수 (18개 화면·상태 + 전역 코드 스캔)**: `/tools/pace-calculator`, `/tools/race-plan`, `/tools/race-predictor`, `/tools/training-plan`, `/tools/vo2max`, `/running-terms`, `/swimming`, `/cycling`, `/triathlon`, `/trail-running`, `/races/year/2026`, `/races?compare=1`(비교표 모달 + 필터 시트), `/posts/[id]`, `/about`, `/terms`, `/privacy`, `/auth/login`, `/notice/coffee-coupon-event`, `404`, 라이트 모드(`/`·대회 상세), 모바일 `390×844`(`/`·대회 상세), `posts/create`, `mypage`, `api/posts/views.py`
- **미검수(인증/권한 필요)**: `/admin/*`, `/mypage`(실제 로그인 상태 렌더링), `/auth/onboarding`, `/timeline`(로그인 상태), `/posts/create`(실제 로그인 상태 렌더링)
