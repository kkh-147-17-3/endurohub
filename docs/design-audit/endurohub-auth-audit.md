# EnduroHub 로그인 · 회원가입 · 인증 플로우 전수 검토 보고서

> [!NOTE]
> - **검토 범위**: 프론트엔드([web/src/routes/auth](../../web/src/routes/auth), `hooks.server.ts`, `+layout.svelte`, `mypage`, `RaceCard`, `privacy`, `terms`, `admin`), 백엔드([api/accounts](../../api/accounts), `config/settings.py`, `core/middleware.py`, `templates/emails`), 라이브 `https://www.endurohub.kr` DOM 실측(`1920×1080` 다크 모드 및 `390×844` 모바일).
> - **보안상 고지**: 라이브 `/auth/login` 등 민감 인증 페이지는 호스트 정책에 따라 스크린샷이 제공되지 않았습니다(`latest_screenshot: none`). 따라서 본 보고서의 라이브 수치는 브라우저 인스펙터가 보고한 DOM·레이아웃 측정치로 표기하며, 아래 비교 이미지는 **실제 소스 코드와 DOM 치수를 토대로 재현한 시안**입니다.
> - **코드 변경 여부**: **읽기 전용 검토**만 수행했으며, 저장소 내 어떠한 파일도 수정하지 않았습니다.

---

## 1. 전체 인증 · 가입 플로우 맵 (결함 지점 표시)

```mermaid
flowchart TD
    A["진입점 (헤더 로그인, RaceCard, /timeline, /mypage)"] -->|"next=경로 (RaceCard는 #해시 누락)"| B["/auth/login"]
    B -->|"POST provider (kakao/naver/google)"| C["POST /api/v1/auth/{provider}/login/"]
    C -->|"redirect_uri 미검증 · state 미저장 (P0)"| D["소셜 사업자 인증"]
    D -->|"Google: prompt=consent 매번 강제"| E["/auth/{provider}/callback"]
    E -->|"state CSRF 미검증 (P0) · provider 화이트리스트 미검사"| F["POST /api/v1/auth/{provider}/callback/"]
    F -->|"기존 인증 회원"| G["JWT 7일 발급 (is_active 미체크 · 폐기 불가)"]
    F -->|"신규/미인증 회원"| H["PendingSocialLogin (토큰 평문 DB 저장)"]
    H --> I["/auth/onboarding (0단계: 이메일 인증)"]
    I -->|"필수 동의 name 누락·서버 미기록 (P0)"| J["POST /auth/pending/email/send/ or /email/send/"]
    J -->|"원자성 누락·이메일 폭탄 가능·SMTP 실패 시 기존 인증 유실"| K["6자리 코드 발송 (random.choices · 쿨다운 120s/60s 불일치)"]
    K -->|"오입력 제한·DRF 스로틀 0건 (P0)"| L["POST /auth/.../email/verify/"]
    L -->|"기존 이메일과 일치 시 계정 연동 (is_staff 차단 없음 · ATO 위험)"| M["1~4단계: 닉네임 → 종목 → 지역 → 기록"]
    M -->|"POST /auth/onboarding/ + /me/records/"| N["완료 화면 (eh_evt=signup, 60초 만료·provider 누락)"]
    N -->|"returnTo 복귀"| O["서비스 화면"]
    G --> P["POST /auth/logout"]
    P -->|"auth_token 쿠키만 삭제 (JWT 7일간 유효 · 다른 쿠키 잔존)"| O
```

---

## 2. 최우선 결함 요약 (P0 — 보안 · 법적 증적 · 계정 무결성)

| ID | 심각도 | 영역 | 결함 내용 | 근거 위치 |
| :--- | :---: | :--- | :--- | :--- |
| **AUTH-01** | **P0** | OAuth CSRF | **`state` 검증이 3사 모두 전무함.** `OAuthLoginView`는 Naver에만 `state`를 생성·응답하지만 서버 세션/쿠키에 저장하지 않고, 프론트 `login/+page.server.ts`도 `result.state`를 버립니다. Kakao·Google은 `state` 파라미터 자체가 없습니다. Login CSRF 취약. | [views.py](../../api/accounts/views.py#L218-L263), [login/+page.server.ts](../../web/src/routes/auth/login/+page.server.ts#L46-L56), [providers.py](../../api/accounts/providers.py#L18-L24), [providers.py](../../api/accounts/providers.py#L112-L121) |
| **AUTH-02** | **P0** | OTP 무차별 대입 · 계정 탈취(ATO) | **전역 DRF 스로틀(`DEFAULT_THROTTLE_CLASSES`/`RATES`) 0건 + 오입력 횟수 제한·자동 폐기 0건 + 비암호화 난수(`random.choices`).** 6자리 코드(100만 조합)가 10분간 무제한 시도 가능하며, 특히 `PendingSocialEmailVerifyView`는 일치하는 기존 `User` 이메일에 새 소셜 계정을 연결해 **세션 토큰을 발급**합니다. `is_staff`/`is_superuser` 보호 차단도 없습니다. | [settings.py](../../api/config/settings.py#L134-L150), [views.py](../../api/accounts/views.py#L49-L50), [views.py](../../api/accounts/views.py#L466-L609) |
| **AUTH-03** | **P0** | 약관·개인정보 동의 증적 | **필수 동의 체크박스(`terms`, `privacy`)가 서버로 전송되지 않고 검증·저장도 되지 않습니다.** `<input type="checkbox">`에 `name` 속성이 없고, `UserProfile`에 `terms_agreed_at` / `privacy_agreed_at` / 약관 버전 컬럼이 없습니다. `"코드 다시 보내기"`는 동의 상태를 확인하지 않고 발송됩니다. | [onboarding/+page.svelte](../../web/src/routes/auth/onboarding/+page.svelte#L197-L205), [onboarding/+page.svelte](../../web/src/routes/auth/onboarding/+page.svelte#L236-L239), [models.py](../../api/accounts/models.py#L5-L30) |
| **AUTH-04** | **P0** | 이메일 발송 원자성 · 쿨다운 우회 | ① `EmailSendView`는 SMTP 발송 **전에** `transaction.atomic()`을 커밋해 `profile.email_verified = False` 및 `user.email = email`을 덮어씁니다. 메일 서버 오류(500) 시 기존 인증된 이메일이 유실·미인증 상태로 남습니다.<br>② `PendingSocialEmailSendView`는 `transaction.atomic()`/`select_for_update()`가 없고 `allow_existing=True`로 임의 이메일에 발송 가능하며, 이메일/IP 기준 제한이 없어 새 OAuth 대기 토큰을 생성해 반복 발송(이메일 폭탄)이 가능합니다.<br>③ `get_pending_social_login`은 `created_at`이 아닌 `updated_at` 기준 30분을 검사해 재발송마다 만료가 무한 연장됩니다. | [views.py](../../api/accounts/views.py#L126-L138), [views.py](../../api/accounts/views.py#L361-L403), [views.py](../../api/accounts/views.py#L412-L463) |
| **AUTH-05** | **P0** | Open Redirect / 코드 탈취 | `OAuthLoginView`가 요청 본문의 `redirect_uri`를 화이트리스트 검증 없이 그대로 OAuth 인가 URL에 넣습니다. API가 직접 호출 가능한 환경이면 임의 도메인으로 인증 코드가 전달될 수 있습니다. | [views.py](../../api/accounts/views.py#L211-L227) |
| **AUTH-06** | **P0** | 개인정보처리방침 불일치 | `/privacy`에 **"이메일 인증 코드는 유효기간 만료 또는 사용 후 파기합니다"**라고 명시되어 있으나, `EmailVerifyView`는 `is_used=True`로만 변경하며 `CELERY_BEAT_SCHEDULE`에 `EmailVerification` / `PendingSocialLogin` 정리 태스크가 없습니다. 또한 `EmailVerificationAdmin`이 평문 6자리 `code`를 목록에 노출합니다. | [privacy/+page.svelte](../../web/src/routes/privacy/+page.svelte#L38), [views.py](../../api/accounts/views.py#L495-L496), [settings.py](../../api/config/settings.py#L289-L360), [admin.py](../../api/accounts/admin.py#L58-L71) |

---

## 3. 중요 결함 (P1 — 세션 · 보안 위생 · 플로우 버그 · UX)

### 3-1. 세션 · JWT · 토큰 저장 · 운영 설정

| ID | 결함 내용 | 근거 위치 |
| :--- | :--- | :--- |
| **AUTH-07** | **비활성(`is_active=False`) 계정 인증 허용**: `JWTAuthentication.authenticate()`가 `user.is_active`를 확인하지 않아 정지·차단된 계정도 기존 7일 JWT로 API를 계속 호출할 수 있습니다. (동일하게 `emails.py`의 `send_new_races_alert`도 `UserProfile.email_recipients()` 대신 직접 쿼리해 `is_active=False` 필터가 누락됨.) | [authentication.py](../../api/accounts/authentication.py#L30-L35), [emails.py](../../api/accounts/emails.py#L183-L190) |
| **AUTH-08** | **서버 측 로그아웃·토큰 폐기 미구현 + 쿠키 정리 누락**: JWT는 7일 만료이며 `jti`/토큰 버전/블랙리스트가 없어 유출 시 강제 만료가 불가합니다. `LogoutView`는 더미 응답이며, 프론트 `auth/logout/+page.server.ts`는 `auth_token`만 지우고 `pending_social_token`, `pending_social_email`, `eh_auth_return`, `eh_evt`를 삭제하지 않습니다. | [tokens.py](../../api/accounts/tokens.py#L7-L30), [views.py](../../api/accounts/views.py#L800-L804), [logout/+page.server.ts](../../web/src/routes/auth/logout/+page.server.ts#L4-L8) |
| **AUTH-09** | **소셜 OAuth `access_token` / `refresh_token` 평문 DB 저장**: 로그인 시 프로필 조회 이후 해당 토큰을 재사용하는 기능이 없는데도 `SocialAccount`·`PendingSocialLogin` 테이블에 평문 저장하고 Admin에도 노출됩니다. | [models.py](../../api/accounts/models.py#L125-L127), [models.py](../../api/accounts/models.py#L147-L148), [views.py](../../api/accounts/views.py#L285-L291) |
| **AUTH-10** | **동시성 경쟁(Race Condition) 및 빈 `provider_uid` 충돌 위험**: `PendingSocialEmailVerifyView`는 `transaction.atomic()`이 없어 중복 `SocialAccount` 생성 시 500 `IntegrityError`가 발생할 수 있습니다. `NicknameSetupView` 역시 중복 닉네임 동시 요청 시 500 위험이 있습니다. `NaverOAuth`·`GoogleOAuth`는 `data.get('id', '')`가 빈 문자열을 허용해 ID 누락 시 타 계정과 충돌하며, `KakaoOAuth`는 `data['id']` `KeyError`(500) 방어가 없습니다. | [views.py](../../api/accounts/views.py#L553-L595), [views.py](../../api/accounts/views.py#L343-L349), [providers.py](../../api/accounts/providers.py#L52), [providers.py](../../api/accounts/providers.py#L98), [providers.py](../../api/accounts/providers.py#L146) |
| **AUTH-11** | **환경 변수 기본값 안전성 및 쿠키 `secure` 플래그**: `SECRET_KEY` 기본값이 `'insecure-dev-key-change-me'`, `DEBUG` 기본값이 `'true'`, `CORS_ALLOW_ALL_ORIGINS = DEBUG`로 설정되어 환경 변수 누락 시 취약한 상태로 기동됩니다. 또한 `hooks.server.ts`의 `ehub_sid`는 `secure: false`로 고정되어 있습니다. | [settings.py](../../api/config/settings.py#L19-L21), [settings.py](../../api/config/settings.py#L164), [hooks.server.ts](../../web/src/hooks.server.ts#L56-L62) |
| **AUTH-12** | **관리자 인증(`/admin`) 경계 결함**: ① `getSafeAdminRedirect()`의 `raw.startsWith('/admin')`가 `/administrator`, `/admin-foo` 등을 허용합니다(`/admin/`, `/admin?` 경계 검사 누락). ② `hooks.server.ts`가 정적 공유 `ADMIN_SECRET`을 일반 `===`로 비교합니다(타이밍 공격 이론상 가능, 개별 스태프 해지 불가). | [admin-login.ts](../../web/src/lib/server/admin-login.ts#L7), [hooks.server.ts](../../web/src/hooks.server.ts#L47), [middleware.py](../../api/core/middleware.py#L97-L115) |

### 3-2. 가입 · 온보딩 · 복귀 동선 버그 및 UX 마찰

| ID | 결함 내용 | 근거 위치 |
| :--- | :--- | :--- |
| **AUTH-13** | **마케팅 수신 동의(`email_updates_opt_in`) 무음 초기화**: `EmailVerifyView`가 폼 hidden 값으로 넘어온 `email_updates_opt_in`을 무조건 덮어씁니다. 기존에 수신 동의(`true`)한 회원이 이메일 변경/재인증 시 새로고침하거나 체크를 건드리지 않으면 `false`로 덮어써집니다. | [views.py](../../api/accounts/views.py#L471), [views.py](../../api/accounts/views.py#L503-L505), [onboarding/+page.svelte](../../web/src/routes/auth/onboarding/+page.svelte#L218) |
| **AUTH-14** | **재전송 쿨다운 2배 불일치 (120초 vs 60초)**: 프론트엔드 `startCooldown()`은 `120000ms`(2분)로 버튼을 잠그지만 백엔드 `EmailSendView`·`PendingSocialEmailSendView`는 `timedelta(minutes=1)`(1분)입니다. | [onboarding/+page.svelte](../../web/src/routes/auth/onboarding/+page.svelte#L65), [views.py](../../api/accounts/views.py#L376), [views.py](../../api/accounts/views.py#L431) |
| **AUTH-15** | **복귀 URL(`returnTo`) 유실 및 대회 맥락 누락**: ① 온보딩의 모든 액션(`sendEmail`, `verifyEmail`, `setNickname`, `complete`)이 세션 만료 시 `redirect(303, '/auth/login')`을 하드코딩해 `returnTo`가 사라집니다.<br>② `raceContext()`가 `#(reviews|edition-alert|registration-alert)` 해시가 있는 경로만 인식해, `RaceCard.svelte`처럼 해시 없이 `/auth/login?next=/races/<slug>`로 진입하면 복귀 안내가 전혀 표시되지 않습니다(라이브 DOM 확인 완료). | [onboarding/+page.server.ts](../../web/src/routes/auth/onboarding/+page.server.ts#L74), [onboarding/+page.server.ts](../../web/src/routes/auth/onboarding/+page.server.ts#L103), [onboarding/+page.server.ts](../../web/src/routes/auth/onboarding/+page.server.ts#L153), [onboarding/+page.server.ts](../../web/src/routes/auth/onboarding/+page.server.ts#L174), [login/+page.server.ts](../../web/src/routes/auth/login/+page.server.ts#L18-L30), [RaceCard.svelte](../../web/src/lib/components/RaceCard.svelte#L50) |
| **AUTH-16** | **Google 로그인 매회 동의 화면 강제**: `GoogleOAuth.get_authorize_url()`이 `access_type='offline'`, `prompt='consent'`를 항상 전송해 기존 회원도 로그인할 때마다 권한 동의 화면을 다시 거쳐야 합니다. | [providers.py](../../api/accounts/providers.py#L117-L118) |
| **AUTH-17** | **온보딩 0단계 UX 혼란 및 타 기기 인증 안내 부재**: ① 소셜 로그인 직후 왜 이메일을 다시 인증해야 하는지 설명이 없습니다. ② 필수 동의 미체크 시 `"인증 코드 보내기"`와 `"이미 받은 코드 입력"` 두 버튼이 사유 안내 없이 동시에 비활성화됩니다. ③ 인증 메일의 `인증 화면으로 돌아가기` 버튼은 `{APP_URL}/auth/onboarding`으로 연결되는데, 다른 기기·브라우저에서 열면 `pending_social_token` 쿠키가 없어 이유 안내 없이 `/auth/login`으로 튕깁니다. | [onboarding/+page.svelte](../../web/src/routes/auth/onboarding/+page.svelte#L175-L215), [views.py](../../api/accounts/views.py#L106), [verification_code.html](../../api/templates/emails/verification_code.html#L11-L16) |
| **AUTH-18** | **가입 완료 전환 추적(`eh_evt=signup`) 누락 위험**: ① `onboarding/+page.server.ts`가 `eh_evt`를 `'signup'`(`:${provider}` 없음)으로 저장해 `method: ''`가 기록됩니다. ② 완료 화면에서 자동 리다이렉트하지 않고 버튼 클릭을 기다리는데 쿠키 `maxAge`가 60초라 1분 이상 머무르거나 탭을 닫으면 가입 이벤트가 유실됩니다. | [onboarding/+page.server.ts](../../web/src/routes/auth/onboarding/+page.server.ts#L220-L226), [+layout.svelte](../../web/src/routes/+layout.svelte#L199-L211) |
| **AUTH-19** | **닉네임 규칙 문구 불일치 및 대소문자 중복 허용**: 서버 정규식(`r'^[가-힣a-zA-Z0-9_\- ]+$'`)은 공백을 허용하지만 에러 메시지·온보딩·마이페이지 안내는 `"한글, 영문, 숫자, 밑줄과 하이픈"`만 안내해 공백 허용 여부를 숨깁니다. 또한 `filter(nickname=value)`가 대소문자를 구분해 `Runner`와 `runner` 중복이 가능합니다. | [serializers.py](../../api/accounts/serializers.py#L56-L58), [onboarding/+page.svelte](../../web/src/routes/auth/onboarding/+page.svelte#L246), [mypage/+page.svelte](../../web/src/routes/mypage/+page.svelte#L88) |
| **AUTH-20** | **셀프서비스 회원탈퇴 UI/API 부재**: `/privacy` 제7조는 이메일 접수를 안내하나, 마이페이지 `계정 관리`에는 `로그아웃`만 존재합니다. | [mypage/+page.svelte](../../web/src/routes/mypage/+page.svelte#L242-L261), [privacy/+page.svelte](../../web/src/routes/privacy/+page.svelte#L67) |

---

## 4. P2 — 시각 · 카피 · 접근성 · 정리 항목

- **네이버 버튼 아이콘/텍스트 톤 불일치** ([login/+page.svelte](../../web/src/routes/auth/login/+page.svelte#L19), [L98](../../web/src/routes/auth/login/+page.svelte#L98)): 배경 `#03c75a` 위에 텍스트는 `#102718`(명암비 ~8.3:1), SVG `N` 로고는 `#ffffff`(명암비 ~2.2:1)로 혼용되어 있습니다.
- **데스크톱 `1920×1080` 상단 치우침 및 푸터 부재** ([auth/+layout.svelte](../../web/src/routes/auth/+layout.svelte#L6-L30)): 라이브 DOM 실측 기준 카드 `{x:740, y:109, w:440, h:381.58}`로 하단에 약 `589px`의 빈 어두운 여백이 남으며 `<footer>`가 없습니다.
- **콜백 오류 화면(`?error=access_denied`) 다크 모드 대비** (라이브 DOM): `/auth/kakao/callback?error=access_denied`에서 `p.callback-error`의 적색 경고 문구가 어두운 적갈색 배경 위에 다소 가라앉아 보입니다.
- **문서 `<title>` 구분자 불일치**: `로그인·회원가입 — 엔듀로허브`, `회원가입 — 엔듀로허브`, `로그인 안내 — 엔듀로허브`가 모두 em dash(`—`)를 사용 중입니다(공개 화면은 `- 엔듀로허브` 기준).
- **만료된 `auth_token` 미정리**: `+layout.server.ts`가 `/auth/me/` 실패 시 `auth_token` 쿠키를 삭제하지 않아 만료 쿠키가 모든 SSR 요청에 계속 전송됩니다.
- **인증 메일 제목 영문 혼용**: `[EnduroHub] 이메일 인증 코드` ([views.py](../../api/accounts/views.py#L117)) — UI 한국어 브랜드(`엔듀로허브`)와 불일치.
- **`callback/+page.server.ts`의 `params.provider` 미검증** 및 **`callback/+page.server.ts`의 `apiFetch` 에러 처리**(JSON `error` 필드 없는 5xx 시 일반 메시지 폴백은 정상).
- **테스트 공백**: [api/accounts/tests.py](../../api/accounts/tests.py)(기록 공개 기본값) 및 [test_notification_address.py](../../api/accounts/test_notification_address.py)(이메일 변경 5건) 외에 **OAuth `state` CSRF, OTP 무차별 대입/만료/재사용, `PendingSocialEmailVerifyView` 계정 연동, `is_active=False` JWT 차단, 동의 기록, 로그아웃, `redirect_uri` 화이트리스트** 테스트가 없습니다.

---

## 5. 라이브 DOM 실측 요약 (`https://www.endurohub.kr`, 다크 모드)

| 경로 / 뷰포트 | HTTP | 주요 실측 결과 |
| :--- | :---: | :--- |
| `/auth/login` (`1920×1080`) | `200` | 헤더 `1920×69`(링크 `대회 일정`), 카드 `{x:740, y:109, w:440, h:381.58}`, 하단 빈 여백 ~`589px`, `<footer>` `0`개, 버튼 3개(`48px` 높이, `8px` 간격), 약관 링크 좌측 정렬·동의 문구 없음. |
| `/auth/login?next=/races/제16회-양천마라톤대회` (`1920×1080`) | `200` | 해시(`#reviews` 등)가 없어 **대회 복귀 안내 미표시** (`/auth/login`과 카드 크기 `0px` 동일). |
| `/auth/login?next=/mypage/favorites` (`1920×1080`) | `200` | 관심 대회 안내 카드가 정상 노출되며 카드 높이 `381.58px → 491.14px`(`+109.56px`) 확장. DOM 텍스트 내 `</strong>`와 `로그인` 사이 공백 없음(시각적으로 줄바꿈 처리). |
| `/auth/onboarding` (비로그인) | `200` (리다이렉트) | `/auth/login`으로 303 리다이렉트(401/403 없음). |
| `/auth/kakao/callback?error=access_denied` (`1920×1080`) | `200` | `로그인 안내` 카드(`440×212.39px`), `소셜 로그인이 취소되었습니다.` 경고 배너 + `다시 로그인하기` / `대회 일정 보기` 버튼. |
| `/auth/login` (`390×844` 모바일) | `200` | 가로 오버플로우 없음(`body: 390×844`), 헤더 `390×57`, 카드 `{x:16, y:77, w:358, h:350.08}`(좌우 `16px` 대칭 여백). |

---

## 6. 네이티브 라운드 패널(`.eh-panel`) 기반 변경 전 · 후 시안

> [!IMPORTANT]
> 기존 공개 페이지(`compare-01..18`)와 동일한 **`12px` 라운드 `.eh-panel` 다크 테마 토큰**(`#101312` 바탕, `#181b1a` 패널, `1px solid #39443e`)을 유지했습니다. BEFORE 영역은 호스트 보안 정책상 라이브 캡처가 미제공되어 **소스 코드 및 라이브 DOM 실측 좌표 기반으로 재현**했습니다.

### 19. 로그인 · 회원가입 (`/auth/login`)

![19. 로그인 회원가입 변경 전후 비교](./images/compare-19-auth-login.png)

### 20. 가입 온보딩 1단계 (`/auth/onboarding` — 이메일 인증 · 코드 입력)

![20. 가입 온보딩 1단계 변경 전후 비교](./images/compare-20-auth-onboarding.png)

---

## 7. 권장 수정 우선순위 및 착수 전 결정 사항

1. **1차 (즉시 · 보안/법적 리스크 해소)**: `AUTH-01`(3사 OAuth `state` HttpOnly 쿠키 검증) · `AUTH-02`(CSPRNG `secrets`, DRF 스로틀, OTP 5회 실패 시 폐기, `is_staff` 계정 자동 연동 차단) · `AUTH-03`(필수 약관 서버 전송·검증·동의 시각/버전 저장) · `AUTH-04`(이메일 발송 성공 후/트랜잭션 내 원자 처리 및 `PendingSocialEmailSend` 잠금·속도 제한) · `AUTH-05`(`redirect_uri` 화이트리스트) · `AUTH-07`(`is_active` 체크).
2. **2차 (데이터/세션 정합성)**: `AUTH-06`(만료·사용된 `EmailVerification`/`PendingSocialLogin` 주기적 삭제 태스크 & Admin 평문 `code` 마스킹) · `AUTH-08`(토큰 버전/블랙리스트 및 로그아웃 쿠키 일괄 삭제) · `AUTH-09`(미사용 소셜 OAuth 토큰 평문 저장 제거) · `AUTH-10`(트랜잭션·`provider_uid` 검증) · `AUTH-11`/`AUTH-12`(환경 변수 안전 실패·`ehub_sid` `secure`·`/admin` 경계 검사).
3. **3차 (UX · 시각 · 전환 추적)**: `AUTH-13`~`AUTH-20` + 네이버 아이콘 톤 통일 · 수직 중앙 정렬/미니 푸터 · `raceContext` 해시 없는 경로 지원 · 120s→60s 통일 · `eh_evt=signup:{provider}` 유지 및 즉시 전송 · 테스트 보강.

> [!TIP]
> 실제 코드 수정을 진행하기 전에 다음 정책을 먼저 확정해 주시면 [AGENTS.md](../../AGENTS.md)의 TDD 규칙에 따라 실패 테스트부터 작성하겠습니다.
> - **OTP 최대 시도 횟수·잠금 시간** (예: 5회 오입력 시 코드 즉시 폐기 + 10분 재발송 대기 여부)
> - **기존 이메일 일치 시 소셜 계정 연동 정책** (자동 연동 유지 vs 비밀번호/안내 후 수동 연동, 관리자 계정 차단 여부)
> - **약관 동의 버전 관리 방식** (`terms_agreed_at`/`privacy_agreed_at`만 저장할지, 약관 시행일/버전 문자열까지 저장할지)
> - **회원탈퇴 범위** (이메일 접수 유지 vs 마이페이지 셀프 탈퇴 UI/API 추가 및 게시물 익명화 정책)
