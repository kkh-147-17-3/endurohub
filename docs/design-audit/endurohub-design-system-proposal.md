# EnduroHub 디자인 시스템 및 UI 전반 개선 제안서

> [!NOTE]
> - **범위 및 원칙**: `c:\Users\kterr\endurohub\web\src` 전체 CSS·토큰·컴포넌트·라우트를 정량 스캔하고, 기존 라이브 스크린샷·감사 결과와 교차 검증했습니다.
> - **디자인 정체성 유지**: EnduroHub 고유 문법인 **`12px` 라운드 `.eh-panel` + `8px` 컨트롤(`.eh-btn`/`.eh-input`/`.eh-select`) + `4px` `.eh-badge` + 캡슐 `.eh-tabs` + `Pretendard` / `Barlow Condensed`** 체계를 그대로 기준(TO-BE)으로 삼습니다.
> - **코드 변경 여부**: **읽기 전용 검토**이며 저장소 내 어떠한 파일도 수정하지 않았습니다.
> - **연계 문서**: 공개 18개 화면 전·후 시안([endurohub-before-after.md](./endurohub-before-after.md)) · 인증 보안 감사([endurohub-auth-audit.md](./endurohub-auth-audit.md)) · 인증 UX 시안([endurohub-auth-ux-redesign.md](./endurohub-auth-ux-redesign.md))

---

## 1. 시각 요약 (AS-IS → TO-BE)

### 1-1. 토큰 · 아키텍처 · 대비 · 레이아웃 · 브레이크포인트

![EnduroHub 디자인 시스템 아키텍처 현황과 통합 개선안](./images/ds-01-tokens.png)

### 1-2. 핵심 UI 컴포넌트 표준화 매트릭스

![EnduroHub 핵심 UI 컴포넌트 표준화 매트릭스](./images/ds-02-components.png)

---

## 2. `web/src` 정량 진단 요약 (`stories/` 제외)

| 지표 | 실측값 | 의미 |
| :--- | :---: | :--- |
| `--arena-*` 레거시 토큰 참조 | **438건 / 23개 파일** | `FilterBar.svelte`(61), `about`(42), `app.css`(35), `privacy`(24), `CommentForm`(23), `PostCard`(21), `Pagination`(18), `admin/*` 6개 파일 |
| `.arena-*` 클래스 / `body.arena` | **19건** + 전역 `<body>` | `app.html:51`에 `class="arena"` 고정 |
| DaisyUI 잔여 클래스 참조 | **23건** | 전역 플러그인 로드 대비 실제 프로덕션 사용은 `RichEditor.svelte` 스피너 등 극소수(상세는 §3-2) |
| `eh-tokens.css` 외 하드코딩 Hex | **173건 / 22개 파일** | `DistancesEditor`(24), `GiveawaysEditor`(20), `admin/races`(18), `ImageGalleryAdmin`(18), `EditableField`(18), `RichEditor`(14), `auth/login`(6) |
| `<Button>`/`.eh-btn` vs 원시 `<button>` | **318 vs 261건** | 컴포넌트화율 ~55% |
| `<Select>`/`.eh-select` vs 원시 `<select>` | **45 vs 18건** | 3가지 서로 다른 드롭다운 구현 혼용 |
| `border-radius` 값 혼재 | **`0 !important` 4건 등 18+ 변형** | `--r-2`(74), `--r-1`(22), `--r-panel`(16), `--r-pill`(14), `50%`(5), `2px`(4), `0`(2), `3px`(1), `14px`(1), `var(--sp-5)`(1) |
| `font-size` 원시 `px` 우회 | **`13px` 112 · `14px` 89 · `12px` 67 · `15px` 33** | `12px`와 `15px`는 토큰 미정의, `10px`(20)·`9px`(3) 가독성 하한 미달 |
| `@media` 브레이크포인트 | **18종 이상** | `768px` ↔ `800px` 사이 레이아웃 충돌 구간 존재 |
| `<title>` 구분자 | **`-` 16 · `·` 8 · `—` 7** | 브랜드 표기도 `엔듀로허브` / `ENDUROHUB` / `endurohub` / `Admin` 4종 혼재 |
| `!important` / `outline: none` / `prefers-reduced-motion` | **42 / 16 / 8건** | 모션 축소 가드와 포커스 유지 점검 필요 |
| 레거시 Svelte 4 `$page` 스토어 | **21건** | Svelte 5 `$app/state` 전환 미완료 |

---

## 3. 아키텍처 · 번들 · 레거시 정리

### 3-1. 4중 스타일 계층 & 미사용 웹폰트 다운로드
- **현황**: [app.css](../../web/src/app.css#L1-L7)가 `Tailwind v4` + `DaisyUI v5` + `Arena` 레거시 CSS + `eh-tokens`/`eh-components`를 동시에 로드합니다.
- **미사용 웹폰트 3종**: [app.html](../../web/src/app.html#L35-L38)이 매 페이지마다 Google Fonts에서 **`Space Grotesk` · `IBM Plex Mono` · `IBM Plex Sans KR`**를 preload/로드하지만, [eh-tokens.css](../../web/src/lib/styles/eh-tokens.css#L67-L72)는 `--font-mono`와 모든 `--arena-f-*` 별칭을 `Pretendard`로 덮어씁니다.
- **제안**:
  1. Google Fonts `<link>` 3종과 `app.css:103-107` `@theme`의 `Space Grotesk`/`IBM Plex Mono` 선언을 제거해 `Pretendard Variable` + `@fontsource/barlow-condensed/latin-700.css` 2종만 남깁니다.
  2. `app.html:10-11`의 `<meta name="theme-color">`가 `prefers-color-scheme`에만 반응하므로, 수동 다크/라이트 토글(`setTheme`) 시 메타 태그도 함께 갱신합니다.
  3. `app.html:51`의 `<body class="arena">` 및 `app.css:28-97`의 `.arena-*` 클래스와 `.month-range-slider`의 `border-radius: 0 !important`를 단계적으로 `eh-tokens` 기반으로 이관합니다.

### 3-2. DaisyUI v5 제거 가능 여부 & 미사용 컴포넌트 후보
임포트 스캔(`prod` vs `stories`) 결과, 아래 레거시 파일은 프로덕션 라우트에서 `import`되지 않습니다. *(동적/외부 참조 여부를 최종 확인 후 삭제 권장)*

| 컴포넌트 | 프로덕션 임포트 | 비고 |
| :--- | :---: | :--- |
| `components/arena/RaceCard.svelte` | **0** | `components/RaceCard.svelte`와 이름 중복 |
| `components/arena/RaceRow.svelte` | **0** | 미사용 레거시 |
| `components/modals/ActionModal.svelte`, `EventModal.svelte` | **0** | `modals/index.ts` re-export만 존재(`eh/Modal` 7곳 사용) |
| `components/Tools/DistanceSelector.svelte`, `PaceInput.svelte`, `TimeInput.svelte` | **0** | DaisyUI `btn`/`input-bordered` 주요 잔재 |
| `components/ReviewList.svelte`, `ImageUploader.svelte` | **0** | DaisyUI `card-body`/`badge-outline`/`btn-circle` 잔재 |

> [!TIP]
> 위 DaisyUI 의존 컴포넌트들이 사실상 미사용이므로, 실제 운영 코드에서 DaisyUI를 걷어낼 때 손볼 곳은 **`RichEditor.svelte:338`의 스피너(`loading-spinner`) + `lib/race.ts` / `lib/tools/types.ts`의 클래스 문자열 매핑 + `notice/[id]`의 자체 `.btn-outline` 충돌 정리** 수준으로 매우 작습니다.

---

## 4. 컬러 · 다크 모드 대비 · 표면 위계 버그

1. **다크 모드 `--accent-strong` 텍스트 명암비 실패 (~2.3:1)**
   - [eh-tokens.css:199](../../web/src/lib/styles/eh-tokens.css#L199)에서 다크 모드의 `--accent-strong`은 hover 배경용 어두운 초록(`#056247`)입니다.
   - 그러나 다음 **3곳이 전경색(`color`)으로 사용**해 `#181b1a` 패널 위에서 명암비 약 **2.3:1(WCAG AA 미달)**입니다:
     - [eh-components.css:65](../../web/src/lib/styles/eh-components.css#L65) `.eh-iconbtn--active`
     - [eh-components.css:123](../../web/src/lib/styles/eh-components.css#L123) `.eh-event__specs .accent`
     - [notice/coffee-coupon-event/+page.svelte:347](../../web/src/routes/notice/coffee-coupon-event/+page.svelte#L347)
   - **수정**: 전경색은 반드시 `var(--text-accent)`(`#6fc78d`, ~8.4:1)를 사용하고 `--accent-strong`은 배경 전용으로 제한합니다.
2. **`.arena-chip-accent` / `.arena-btn-accent` 저대비 (~2.6:1)**
   - [app.css:56](../../web/src/app.css#L56), [app.css:76](../../web/src/app.css#L76)가 `background: var(--arena-accent)`(`#087856`) 위에 `color: var(--arena-ink)`(라이트 `#202824`)를 얹습니다. `#fff`로 교체하거나 `.eh-btn--signal`로 통합합니다.
3. **다크 모드 `--text-muted` / `--text-faint` 명도 역전**
   - [eh-tokens.css:154-155](../../web/src/lib/styles/eh-tokens.css#L154-L155): `--ink-500`(`--text-muted`, `#939994`)이 `--ink-400`(`--text-faint`, `#9ca8a0`)보다 어둡습니다. `--text-muted: #a7b0aa`(~7.7:1) > `--text-faint: #858f88`(~5.1:1) 순으로 정상화합니다.
4. **`.eh-btn--secondary:hover` 다크 모드 침하 버그**
   - [eh-components.css:49](../../web/src/lib/styles/eh-components.css#L49): hover 시 `var(--paper-50)`을 쓰는데 다크 모드에서 `#101312`는 카드(`#181b1a`)보다 어둡습니다. `var(--paper-100)`(`#262a28`)으로 올려 hover 피드백 방향을 맞춥니다.
5. **표면 바탕색(`--bg-page` vs `--bg-section`) 불일치**
   - `.eh-public`이 붙지 않는 페이지(`about`, `privacy`, `terms`, `mypage`)는 `body`의 `var(--bg-page)`(`#181b1a`)로 떨어져 다른 공개 화면(`#101312` 바탕 위 `#181b1a` 카드)과 톤이 달라집니다. 기본 셸 바탕을 `var(--bg-section)`으로 통일합니다.
6. **`--arena-zone-*` 다크 모드 누락**: [app.css:20-25](../../web/src/app.css#L20-L25)의 훈련 존 5색(E/M/T/I/R)에 `[data-theme="dark"]` 대응이 없습니다.
7. **상단 헤더 반투명 비침**: `--surface-glass`(`rgba(18,20,19,0.82)` + `blur(12px)`)와 하단 탭바(`76%`)에서 스크롤 시 밝은 배지·이미지가 비칩니다. 불투명(`#141817` / 라이트 `#ffffff`) + `1px` 하단 구분선을 권장합니다.

---

## 5. 레이아웃 · 브레이크포인트 · 타이포 · 레이어 표준화

- **컨테이너 폭 7종 → 3단 토큰**
  - 현재: `1280px`(admin·이벤트) / `1088px`(기본, `1920px`에서 좌우 각 `416px` 공백 = **43%**) / `1000px`(비교) / `980px`(마이페이지) / `920px`(검색) / `820px`(구간표) / `760px`(소개·약관·공지·글).
  - 제안: `--container-max: 1200px`(캘린더·검색·도구·연간 일정) · `--container-reading: 760px`(소개·약관·공지·게시글) · `--container-auth: 460~560px`(인증·온보딩).
- **브레이크포인트 18+종 → 4단 통일 (`769~800px` 충돌 제거)**
  - 현재 [eh-components.css:421](../../web/src/lib/styles/eh-components.css#L421)(`max-width: 800px`에서 헤더 숨김·탭바 노출)과 [434줄](../../web/src/lib/styles/eh-components.css#L434)(`max-width: 768px`에서 `.v-pc`/`.v-mob` 전환)이 어긋나 **`769~800px`에서 모바일 탭바와 데스크톱 본문이 동시에 노출**됩니다.
  - 제안: **`480px`(sm) · `768px`(md 단일 전환점) · `1024px`(lg) · `1280px`(xl)** 4개로 수렴합니다.
- **타이포 스케일 공백 & 최소 크기 하한**
  - `--text-xs: 12px`(하한 신설, `9px`/`10px` 23건 폐지), `--text-sm: 13px`(`caption` 별칭), `--text-base: 14px`(`body-sm`), `--text-md: 15px`(신설, 33건 흡수), `--text-lg: 16px`(`body`).
  - 원시 `font-size: 13px`(112건) · `14px`(89건) · `12px`(67건) · `15px`(33건)을 토큰으로 점진 치환합니다.
- **`z-index` 레이어 토큰(`--z-*`) 신설**
  - 현재 `1, 2, 3, 5, 10, 20, 50, 60, 90, 300` 매직 넘버 혼재 → `--z-sticky: 10`, `--z-nav: 40`, `--z-tabbar: 50`, `--z-progress: 60`, `--z-modal: 80`, `--z-toast: 100`.
- **푸터 · 타이틀 · `.v-sechead` 규칙 통일**
  - [+layout.svelte:400-423](../../web/src/routes/+layout.svelte#L400-L423)의 ALL-CAPS 영문 푸터 제목(`RACES/SPORTS/TOOLS/SUPPORT`) → 한국어(`대회/종목/도구/안내`).
  - `<title>` 구분자 → `- 엔듀로허브` 단일 규칙(`—` 7건, `·` 8건, `ENDUROHUB`/`endurohub` 5건 통일).
  - `.v-sechead`의 날카로운 `2px` 검정 줄(`--border-rule`)은 `12px` 라운드 `.eh-panel`과 이질적이므로 여백 + 타이포 위계(필요 시 `1px` `--line`)로 정돈합니다.

---

## 6. 핵심 컴포넌트 · 접근성 · 용어 일관성 결함

| 컴포넌트 / 영역 | 구체 결함 (근거) | 개선안 |
| :--- | :--- | :--- |
| **Select 드롭다운** | `11-training-plan-fhd-audit.png`, `before-16-annual-2026.png` 실측에서 `eh/Select`가 **`▼` + `⌄` 이중 화살표**로 표시됨. `.eh-select-control`에 `display: block`/`inline-grid` 누락, `-webkit-appearance: none`·`background-image: none` 미지정. `RaceComparisonTable.svelte:207`·`RacePacePlan.svelte:306`은 `appearance: auto`, `RacePacePlan`은 `.eh-input` 오용, `RaceRecordFields`는 꺾쇠 없음. | 원시 `<select>` 18곳을 `eh/Select.svelte`로 통합하고 `id`, `required`, `aria-describedby` prop 추가 + 이중 화살표 차단 CSS 보강. |
| **Badge 상태 매핑** | [eh/meta.ts:46-55](../../web/src/lib/components/eh/meta.ts#L46-L55)에서 `finished`가 `'closed'`(`접수 마감`)로 매핑됨. `live`는 영문 `'LIVE'`. | `finished` 상태(`대회 종료`) 별도 분리, `live` → `진행 중`, 마감 임박은 배지(`마감 임박`) + 보조 텍스트(`마감 D-7`)로 분리. |
| **종목명 · 코드 · 가격** | `eh/meta.ts`(`러닝/사이클/RIDE/TRAIL`) vs `+layout.svelte`(`마라톤/자전거/CYCLE/TRL`) vs `FreeRecordForm`(`러닝/자전거`). 연간 일정은 `₩5천`/`₩6만` vs `50,000원` 혼재. | 백엔드 `races/constants.py`와 일치하는 단일 `SPORT_LABELS`/`SPORT_CODES` 및 가격 포맷터(`5,000원`/`60,000원`/`무료`) 사용. |
| **Button (`disabled`+`href`)** | [Button.svelte:38-41](../../web/src/lib/components/eh/Button.svelte#L38-L41): 링크 버튼에 `disabled`를 줘도 `<a>`가 계속 클릭·포커스됨. | `disabled`일 때 `href={undefined}`, `tabindex={-1}`, `aria-disabled="true"` 처리. |
| **Field 접근성** | [Field.svelte:42-65](../../web/src/lib/components/eh/Field.svelte#L42-L65): 힌트·오류 문구에 `id`와 `aria-describedby` 연결이 없어 스크린리더가 오류를 읽지 못함. | `$props.id()`로 힌트 연결 + `aria-invalid={error}`. |
| **Tabs 키보드 이동** | [Tabs.svelte:53-68](../../web/src/lib/components/eh/Tabs.svelte#L53-L68): 좌우 화살표 이동 시 `disabled` 탭을 건너뛰지 못함. | `while (items[next].disabled)` 스킵 루프 추가. |
| **Focus Ring · Motion** | `EventCard`만 `outline: 2px solid` 사용(전역 `--focus-ring`과 불일치), `outline: none` 16곳 중 일부 대체 링 점검 필요, `prefers-reduced-motion` 가드 8곳뿐. | 전역 `:focus-visible` 단일 `--focus-ring` 유지 + `@media (prefers-reduced-motion: reduce)` 전역 1블록(테마 전환·마키·버튼·카드 호버 차단). |
| **모바일 터치 영역** | `.eh-chip`(`34px`), `.eh-btn--sm`(`34px`), 일부 칩(`32px`)이 모바일 터치 권장 크기(`40~44px`) 미달. | `@media (pointer: coarse)`에서 `min-height: 40px` 확보. |

---

## 7. 참고용 `eh-tokens.css` v2 핵심 패치 초안 (미적용)

```css
/* 다크 모드 대비·위계 수정 + 누락 토큰 보강 */
:root {
  --text-xs: 12px;   /* 신규 하한 (9px·10px 폐지) */
  --text-md: 15px;   /* 신규 (raw 15px 33건 흡수) */
  --container-max: 1200px;
  --container-reading: 760px;
  --z-sticky: 10; --z-nav: 40; --z-tabbar: 50; --z-progress: 60; --z-modal: 80; --z-toast: 100;
}

[data-theme="dark"] {
  --ink-500: #a7b0aa; /* --text-muted: ~7.7:1 (faint보다 밝게 정상화) */
  --ink-400: #858f88; /* --text-faint: ~5.1:1 */
  --surface-glass: #141817; /* 반투명 비침 제거 */
}

/* 전경색은 반드시 --text-accent 사용 (--accent-strong은 배경 전용) */
.eh-iconbtn--active,
.eh-event__specs .accent { color: var(--text-accent); }
.eh-btn--secondary:hover:not(:disabled) { background: var(--paper-100); }

/* Select 이중 화살표 방지 */
.eh-select-control { display: block; position: relative; min-width: 0; }
.eh-select { -webkit-appearance: none; appearance: none; background-image: none; }

@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after { animation-duration: 0.01ms !important; transition-duration: 0.01ms !important; }
}
```

---

## 8. 단계별 실행 로드맵 및 사전 확인 사항

| 단계 | 작업 내용 | 기대 효과 |
| :---: | :--- | :--- |
| **1단계 (즉시·고효율)** | 미사용 Google Fonts 3종 제거, `--accent-strong` 전경 오용 3곳 수정, `--text-muted`/`--text-faint` 역전 교정, `.eh-btn--secondary:hover`, `Select` 이중 화살표, `769~800px` 브레이크포인트 충돌, `Badge` `finished` 분리 | 초기 폰트 로딩 절감, 다크 모드 AA+ 대비 복구, 실측 UI 버그 즉시 해소 |
| **2단계 (구조 정리)** | `eh/Button`·`Field`·`Tabs`·`Select` 접근성/API 보강, 원시 `<select>` 18곳 이관, 전역 `prefers-reduced-motion`, 미사용 레거시 컴포넌트 및 DaisyUI v5 정리 | 컴포넌트 일관성 확보, CSS 번들 축소 |
| **3단계 (토큰 통합)** | `--container-max: 1200px` + 3단 폭, 4단 브레이크포인트, `--text-xs`/`--text-md`/`--z-*` 도입, `FilterBar`·`about`·`privacy`·`CommentForm`·`PostCard`·`admin/*`의 `--arena-*`(438건)·하드코딩 Hex(173건) 제거 | 단일 진실 공급원 완성, `1920px` 공간 균형 회복 |
| **4단계 (편집·거버넌스)** | 푸터 한국어화, `<title>` `- 엔듀로허브` 통일, 종목명·가격 포맷터 통일, `$page` → `$app/state` 전환, Storybook 기반 라이트/다크 회귀 검수 정착 | 브랜드·용어 통일, 향후 디자인 드리프트 방지 |

> [!TIP]
> 실제 구현에 들어가기 전에 아래 3가지 정책을 정해 주시면 [AGENTS.md](../../AGENTS.md)의 TDD 규칙에 따라 실패 테스트·Storybook 기준을 잡고 1단계부터 진행하겠습니다.
> 1. **공식 종목명 통일 기준**: `러닝` vs `마라톤` / `자전거` vs `사이클` / 코드 `CYC` vs `CYCLE` vs `RIDE`
> 2. **데스크톱 기본 컨테이너 폭**: `1200px`(제안) 유지 vs 기존 `1088px` 유지
> 3. **DaisyUI v5 및 `prod=0` 레거시 컴포넌트 삭제 승인 여부** (외부/스토리북 의존 확인 후 제거 진행)
