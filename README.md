# EnduroHub

대한민국 endurance sports 커뮤니티 플랫폼. 마라톤, 수영, 사이클, 트라이애슬론, 트레일러닝 대회 정보를 제공하고 커뮤니티 기능을 지원합니다.

🔗 **라이브 서비스 → [www.endurohub.kr](https://www.endurohub.kr)**  
📋 **전체 기능과 제품 요구사항 → [docs/PRD.md](docs/PRD.md)**<br>
📄 **상세 포트폴리오 문서 → [docs/portfolio.md](docs/portfolio.md)**

> 백엔드 구현 상세는 [docs/backend-django.md](docs/backend-django.md),
> 주요 기술 결정은 [docs/기술-의사결정.md](docs/기술-의사결정.md) 참고.

## Tech Stack

- **Backend**: Django REST Framework, PostgreSQL, Gunicorn
- **Frontend**: SvelteKit (SSR), Svelte 5, Tailwind CSS, DaisyUI
- **Infra**: Docker Compose, Nginx
- **외부 서비스**: Kakao/Naver/Google OAuth, Sentry, Google Analytics, Gemini AI

## 주요 기능

- **대회 검색 및 필터링** — 종목, 지역, 상태, 거리, 기간별 필터
- **대회 캘린더** — 월별/연도별 대회 일정 조회
- **커뮤니티 게시판** — 리뷰, 훈련 팁, 장비 추천, 질문 등
- **대회 리뷰** — 평점, 코스 난이도, 운영 만족도 평가
- **훈련 도구** — 페이스 계산기, 레이스 예측기, VO2max 계산기, 훈련 계획
- **소셜 로그인** — 카카오, 네이버, 구글 OAuth

## 프로젝트 구조

```
api/          # Django REST API (accounts, races, posts, core)
web/          # SvelteKit 프론트엔드
nginx/        # Nginx 리버스 프록시 설정
```

## 시작하기

```bash
# 환경변수 설정
cp .env.example .env
# .env 파일에 DB, OAuth 키 등 입력

# 개발 환경 실행
docker-compose -f docker-compose.dev.yml up

# 프로덕션 실행
docker-compose up -d
```

| 서비스 | 포트 |
|--------|------|
| Web    | 3000 |
| API    | 8000 |
| Nginx  | 80   |

## 트레일러닝·수영·사이클 공식 대회 수집

주최사와 접수처의 공개 목록에서 대회를 찾고, 공식 요강·포스터에서 한국 개최 여부와 일반 참가 근거를 확인합니다.
대회 모음 사이트의 목록, 소개문, 이미지는 수집하지 않습니다. 각 출처의 이용 조건은 운영 전에 별도로 확인하세요.

| 종목 | 출처 | 수집 범위 |
|---|---|---|
| 트레일러닝 | [락앤런](https://rocknrun.kr/JTR), [대관령 시리즈](https://daegwallyeongrun.com/ko), [대한트레일런협회](https://ktra.kr/) | 메뉴와 대회 안내에서 확인되는 대회, 참가 규정 |
| 수영 | [대한수영연맹](https://www.korswim.co.kr/11), [제주수영연맹](https://www.kjaq.kr/41), [한국바다수영협회](https://akows.com/gcathp5) | 마스터즈·생활체육 경영, 오픈워터, 바다수영. 같은 대회의 종목별 접수는 병합 |
| 사이클 | [대한사이클연맹 생활체육](https://bikelife.cycling.or.kr/events/tour/), [스피드에이전시](https://www.speedagency.kr/info2.html), [더바이크](https://www.thebike.co.kr/race/race) | 그란폰도·메디오폰도·MTB 등. 더바이크는 최신 목록의 자체 접수 대회만 조회 |

### 지역 연맹과 주최사 추가 수집처

| 종목 | 확인하는 공식 페이지 |
|---|---|
| 수영 | [이천](https://www.2000sf.or.kr/game/game.php), [춘천](https://ccswim.or.kr/_CONTENTS/index.php?Sm_uid=10), [대전](https://www.djswimming.or.kr/default/mp2/mp2_sub3.php), [울산](https://ulsanswimming.com/board/notice), [강원](https://www.gwswim.or.kr/bbs/board.php?bo_table=501) |
| 사이클 | [XCWORKS 최신 행사](https://www.xcworks.com/main/main.html), [빙그레 그란폰도](https://www.binggraegranfondo.com/sub/event.html), [투르 드 진안고원](https://jtvplus.com/page/01.php) |
| 트레일러닝 | 아웃도어스포츠코리아 [울릉](https://www.osk.run/46)·[정글](https://www.osk.run/158), KOREA 50K [동두천](https://korea50k.com/racescheduleinfo)·[춘천](https://korea50k.com/ccinfo), [제주국제](https://www.jejutrail.com/), [제주오름](https://www.jejuoreumtrailrunning.com/) |

지역 게시판은 최신 목록에서 공식 상세 주소만 조합합니다. 강원은 본문에 개최일이 없을 때 같은 공지의 첨부 요강을 검토 대상으로 남깁니다.
신규 주최사의 사이트가 개편되면 크롤러의 수집 주소와 Django의 허용 경로를 함께 점검하세요.

### 로컬 미리보기

저장소 루트에서 Python 3.12 환경에 `python -m pip install -r crawler/requirements.txt`로 설치합니다.
루트 `.env`에 API와 크롤러가 공유하는 `LLM_API_KEY`를 설정합니다. 크롤러는 기존 `OPENAI_API_KEY`를 읽지 않습니다.
공식 요강·인스타그램 판독과 오전 8시 상세 보강에는 `LLM_PROVIDER=openai`와 OpenAI Responses API를 지원하는
`LLM_BASE_URL`(기본값 `https://api.openai.com/v1`)이 필요합니다. API의 검색과 접수 마감 판정은 `anthropic`도 지원합니다.
Helm 배포 시 `app-secrets` Secret에 `LLM_API_KEY`를 넣고 `appEnv`에서 `LLM_PROVIDER`와 `LLM_BASE_URL`을 설정합니다.

OpenAI 기본 모델은 `gpt-6.1-terra`입니다. 일반 크롤러는 `CRAWLER_MODEL`, 공식 요강·인스타그램 판독과
오전 8시 상세 보강은 `CRAWLER_EXTRACTION_MODEL`로 모델을 변경할 수 있습니다.
판독 시 추론 강도는 `CRAWLER_EXTRACTION_REASONING_EFFORT`로 설정하며 기본값은 `high`입니다.
API의 검색과 접수 마감 판정은 `LLM_MODEL`을 사용합니다. 후기 요약은 `AI_RECAP_MODEL`이 비어 있으면 `LLM_MODEL`을 따릅니다.

```bash
CRAWLER_API_BASE=https://www.endurohub.kr python -m crawler.official_preview \
  --instagram-posts 1 --cache-dir crawler/store/official/cache \
  --output crawler/store/official/latest.json

CRAWLER_API_BASE=https://www.endurohub.kr python -m crawler.official_preview \
  --sport swimming --year 2026 --event-from 2026-01-01 \
  --output crawler/store/official/swimming-2026.json
```

- 기본 범위는 한국 시간 기준 올해와 내년 중 아직 끝나지 않은 대회입니다. `--year`와 `--sport`는 반복 지정할 수 있습니다.
  `--limit 2`는 종목별로 공식 대회 최대 2개만 판독합니다. 공식 페이지의 포스터는 최대 2장까지 확인합니다.
- `--instagram-posts`는 기본 0입니다. 1~50을 지정하면 아래 Meta 설정으로 해당 종목 계정의 최근 120일 게시물 중 지정한 수만큼 캡션과 첫 이미지를 확인합니다.
  같은 종목·제목·행사 기간이고 장소가 맞는 게시물을 묶어 게시 계정과 원문 링크를 보존합니다.
  공식 안내와 접수 기간·상태가 충돌하거나 추가 접수 공지가 있으면 `review`로 분리합니다.
  공식 근거가 없는 경우 기존 대회와의 매칭 결과까지만 표시하고 승인 ID를 발급하지 않습니다.
- 판독에는 OpenAI API 비용이 발생합니다. `--cache-dir`을 지정하면 같은 모델과 입력의 판독 결과를 재사용합니다.
  원문 HTML, 포스터 파일, Meta 토큰은 보고서에 저장하지 않습니다. 캐시와 보고서는 신뢰할 수 있는 운영 경로에서만 관리하세요.
- 대회 API는 월 범위만 지정한 공개 목록 GET으로 매번 다시 읽습니다. 동일 URL에서 일정이 바뀐 경우를 찾기 위해 해당 연도 전체를 대조합니다.
  페이지 누락이나 중복이 있으면 비교를 중단합니다. 운영 DB에 쓰는 경로는 미리보기 명령에 없습니다.

### 정기 수집과 관리자 승인

정기 수집에서는 아래 기준으로 대회를 처리합니다. 수동 미리보기와 `--notify-admin`은 DB에 쓰지 않습니다.

| 상황 | 정기 수집 동작 |
|---|---|
| 공식 주최사·접수처 또는 대한철인3종협회에서 개최일과 장소, 일반 참가 근거를 확인한 신규 대회 | DB에서 중복과 병합 이력을 다시 확인하고 등록합니다. 접수 시작일과 마감일은 확인한 날짜만 저장합니다. |
| 기존 대회에서 비어 있던 접수일을 확인 | 대회가 일치하고 전체 접수 기간이 유효할 때만 빈칸을 채웁니다. 잠금, 수동 관리, 검증 완료, 단계별 접수, 일정 승인 대기, 같은 제안의 거절 이력이 있으면 자동으로 채우지 않습니다. |
| 기존 접수 시작일·마감일이 변경됨 | 기존 값을 유지합니다. 로드런과 마감 확인 작업은 관리자 변경 요청을 만들고, 공식 주최사와 협회는 변경 전후를 검토 메일에 표시합니다. |
| 원문에서 날짜가 빠지거나 공백 표기만 변경됨 | 기존 값을 보존합니다. 로드런은 빈 코스 목록, 비어 있는 설명·연락처·공식 URL 등도 삭제 요청으로 처리하지 않습니다. |
| 접수 기간 역전, 출처 간 충돌, 추가 모집, 참가 자격 불명, 중복 의심 | 임의로 날짜를 추정하거나 기존 정보를 바꾸지 않습니다. 검토 메일에서 근거를 확인합니다. |
| 로드런에서 기존과 같은 값이 다시 확인됨 | 해당 필드의 이전 요청을 '자동 종료'로 남깁니다. 원문 누락이나 잘못된 날짜만으로 유효한 요청을 철회하지 않습니다. |

로드런과 마감 확인 작업은 같은 대회·항목에서 변경 전후 값이 같은 제안을 거절하면 다시 요청하지 않습니다.
값이 달라지면 새 제안으로 검토합니다. 마감 확인 작업은 마감일을 제시한 경우 원문 날짜까지 대조합니다.
날짜 없이 조기 마감만 명시된 경우에는 일정 충돌이나 보호 설정이 없을 때 접수 상태만 갱신할 수 있습니다.

공식 주최사와 협회 자동 반영은 Django Celery 워커의 `RACE_AUTO_IMPORT_ENABLED=true`가 기본입니다.
`false`로 변경하고 워커를 다시 시작하면 두 출처는 검토 메일만 보냅니다. 로드런은 별도로 실행됩니다.
자동 반영 결과는 워커 로그에서 대회 ID로 확인합니다. 협회 대회는 시·도가 명확하지 않으면 지역을 '기타'로 저장합니다.

### 공식 주최사 보고서와 수동 반영

`discipline_counts`는 종목별 집계입니다. `discovery`는 자격 검증 전 공지 수입니다. `issues`는 조회·판독 오류이며,
일부 실패는 `partial`, 전체 실패는 `failed`로 표시합니다. 보고서의 `checked_at`과 `status`를 먼저 확인하세요.

| 분류 | 처리 |
|---|---|
| `new` | 공식 대회와 매칭되는 기존 행이 없는 신규 후보 |
| `changes` | 공식 URL과 대회명이 일치하는 기존 대회 한 건의 변경 전후 값. 기존 코스·참가비는 비어 있을 때만 보완 |
| `duplicates` | 행사 기간에 기존 경기일이 포함되고 이름이 유사하거나, 여러 후보가 겹치는 경우 |
| `unchanged` | 동일 대회로 확인했고 제안할 변경 없음 |
| `review` | 자격·일정·접수 충돌, 날짜 미확정, 운영자가 관리하는 항목 등 추가 확인 필요 |
| `excluded` | 판독 단계에서 전문선수 전용·선발전·비대회 등으로 제외. 목록 단계에서 걸러진 항목은 집계에서 제외 |

신뢰할 수 있는 보고서의 `new` 또는 `changes` 한 건을 선택해 공식 근거와 변경 전후 값을 확인합니다.
`approval_id`는 해당 제안을 식별하는 체크섬이며 인증 기능은 없습니다. 기본 명령은 저장 없이 검증합니다.

```bash
python api/manage.py import_official_race crawler/store/official/latest.json --approve <approval_id>
```

실제 DB에 저장할 때만 같은 명령 끝에 `--apply`를 추가합니다. Django가 접속한 DB의 중복·병합 이력,
잠금 필드, 수동 관리 여부, 조회 후 변경 여부를 다시 확인합니다. 중복·검토 건에는 승인 ID가 없습니다.
접수 링크는 보고서에 표시하며 DB의 공식 URL에는 근거가 된 대회 안내 페이지를 사용합니다.

### Docker Compose 일일 수집

Docker Compose는 `OFFICIAL_RACE_PREVIEW_ENABLED=true`, `OFFICIAL_RACE_INSTAGRAM_POSTS=5`를 기본값으로 사용합니다.
매일 오전 10시 15분에 공식 사이트와 계정별 최근 게시물 최대 5건을 확인합니다. 첫 실행이거나 직전 정상 조회 시각까지
거슬러 올라가지 못한 계정이 한도에 도달하면 보고서와 검토 알림에 누락 가능성을 표시합니다. 0은 인스타그램만 건너뛰고
`OFFICIAL_RACE_PREVIEW_ENABLED=false`는 이 작업을 끕니다. 오전 8시 상세 보강은 별도로 실행됩니다.
크롤러가 미리보기 원본을 저장하면 Django 워커가 같은 날 수집한 공식 후보의 체크섬·출처·날짜·DB 상태를 재검증합니다.
`partial` 보고서는 오류와 무관한 후보만 자동 반영할 수 있습니다. 전체 실패와 검토 전용 후보는 자동 반영하지 않습니다.
별도 검토가 필요한 후보는 아래 방법으로 확인합니다.

```bash
docker compose cp crawler-worker:/var/lib/endurohub/official/latest.json ./official-preview.json
docker compose cp ./official-preview.json api:/tmp/official-preview.json
docker compose exec api python manage.py import_official_race /tmp/official-preview.json --approve <approval_id>
```

`crawler_previews` 볼륨에 최근 보고서와 판독 캐시를 보관합니다. 전체 실패 시 직전 보고서를 유지하고,
실패 보고서가 생성된 경우 `failed.json`으로 저장합니다. DB 대조 중단 등 실행 오류는 워커 로그에서 확인합니다.

### 종목별 수집 로그

`docker compose logs --since 24h crawler-worker celery-worker | grep race_crawl`로 확인합니다.
공식 사이트의 `found`는 기간 필터 전 공지 수, `active`는 기간 내 판독 대상 수(개최일 미확정 수영 포함)입니다.
`new`와 `changes`는 후보입니다. 반영할 후보가 있는 경우 Django 워커의 `official_db`에서 실제 등록(`created`),
수정(`updated`), 재실행으로 인한 무변경(`unchanged`), 보류(`deferred`)를 구분합니다.
`roadrun`은 저장 시 분류한 종목별로, `federation`은 철인3종 계열 전체로 집계합니다.
공통 인증 문제 등 종목을 특정할 수 없는 오류는 `unassigned_issues`에만 기록합니다.
실행 기록이 없으면 성공으로 간주하지 말고 워커 상태와 최근 보고서의 `checked_at`을 확인합니다.

## 관리자 검토 메일

운영 환경의 `CRAWL_REPORT_EMAIL` 한 곳에 전달합니다. 발송에는 Django 워커의 `EMAIL_HOST_USER`,
`EMAIL_HOST_PASSWORD`와 Redis가 필요합니다. 시간은 한국 시간 기준입니다.

| 시각 | 메일 대상 |
|---|---|
| 매시 정각 로드런 수집 후 | 역전되거나 대회일을 넘긴 접수 기간, 판독할 수 없는 날짜. 신규·수정 완료 보고와 구분합니다. |
| 매시 20분 | DB에 남은 변경 요청, 이미지 제보와 인스타그램 검토 건. 관리자 화면 링크를 포함합니다. |
| 매일 10시 15분 | 공식 사이트·인스타그램의 자동 반영 후 남은 후보, 추가 확인 사항, 조회 오류 |
| 매일 10시 35분 | 대한철인3종협회의 철인3종·듀애슬론·아쿠아슬론 중 남은 후보와 미확정 공지 |
| 매일 12시 마감 확인 후 | 근거를 확인하지 못한 마감일과 잘못된 접수 기간. 기존 마감일 변경 요청은 매시 20분에 알립니다. |

일반 크롤러도 검토용 파일을 저장하거나 자동 복구에 실패하면 알립니다.
같은 출처에서 발송에 성공한 항목은 Redis에 7일간 기록합니다. 내용이 바뀌면 다음 실행에서 다시 보내고,
변경이 없거나 제외된 항목은 보내지 않습니다. Redis가 초기화되면 동일한 알림을 다시 받을 수 있습니다.
발송 오류는 최대 4회 재시도합니다. 메일 발송을 재시도해도 DB 반영 작업은 실행되지 않습니다.
한국 시간으로 어제까지 종료된 대회는 검토 메일에서 제외하고 원본 보고서에 남깁니다. 날짜가 불확실하거나
기존 대회가 진행 중인 경우, 수집 오류, DB에 남은 승인 대기와 이미지 요청은 계속 표시합니다.
변경 요청은 메일의 관리자 링크에서 확인하고 목록에서 일괄 승인·거절할 수 있습니다.
인스타그램 게시물이 출처에 포함된 신규·변경·중복·확인 필요 후보는 별도 관리자 검토함에 저장합니다.
메일의 **관리자 화면에서 검토** 링크를 열거나 Django 관리자에서 **인스타그램 대회 검토**를 선택합니다.
원 게시물·공식 링크와 기존 대회 정보를 비교한 다음 반영 대상을 선택하고 필요한 항목을 채워 승인합니다.
**제외**는 검토 이력만 남기며 동일한 후보가 다시 수집되어도 결정을 유지합니다. 대회 저장과 승인 기록은
같은 트랜잭션에서 처리됩니다. 인스타그램 후보는 공식 주최사 자동 저장과 승인 ID 명령을 거치지 않습니다.

수동 실행은 기본적으로 메일을 보내지 않습니다. 아래 명령은 실행 중인 Redis·Celery 환경에서 메일을 예약합니다.

```bash
docker compose exec crawler-worker python -m crawler.official_preview --instagram-posts 1 --notify-admin --cache-dir /var/lib/endurohub/official/cache --output /var/lib/endurohub/official/latest.json
docker compose exec api python manage.py preview_triathlon --notify-admin
docker compose exec api python manage.py shell -c 'from races.tasks import notify_race_review; notify_race_review.delay()'
```

## 인스타그램 대회 미리보기

추적 계정과 확인 출처는 `crawler/instagram_accounts.json`에 있습니다. 프로젝트 루트의 `.env`에
[Meta Business Discovery](https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-facebook-login/business-discovery)
조회가 가능한 Facebook 페이지 토큰을 `INSTAGRAM_ACCESS_TOKEN`에 사용합니다.
`INSTAGRAM_IG_USER_ID`에는 페이지에 연결된 Instagram 프로페셔널 계정의 숫자 ID를 지정합니다.
매일 실행되는 크롤러에는 페이지 토큰과 Instagram ID만 전달합니다.

### 페이지 토큰 발급 및 교체

1. [Graph API 탐색기](https://developers.facebook.com/tools/explorer/)에서 해당 앱의 Facebook 사용자 토큰을 만듭니다.
   연결한 페이지를 선택하고 `pages_show_list`, `pages_read_engagement`, `instagram_basic`,
   `instagram_manage_insights` 권한을 확인합니다.
2. [액세스 토큰 디버거](https://developers.facebook.com/tools/debug/accesstoken/)에서 사용자 토큰을 연장합니다.
   페이지의 Graph ID는 상세 범위의 `pages_read_engagement`에서 확인할 수 있습니다.
3. `FACEBOOK_PAGE_ID`에 이 숫자 ID를 지정하고 저장소 루트에서 아래 명령을 실행합니다.
   숨김 입력란에 장기 사용자 토큰을 입력합니다.
   사용자 토큰을 명령행 인자, 프로젝트 파일, 공유 로그에 남기지 마세요.

```bash
python -m crawler.instagram_page_token --page-id "$FACEBOOK_PAGE_ID"
```

이 명령은 기존 `.env`의 Instagram 숫자 ID와 연결된 페이지만 대상으로 합니다.
Meta의 `debug_token`에서 `type=PAGE`, `is_valid=true`, `expires_at=0`을 확인하고
`runkorea` 게시물 조회가 성공하면 로컬 `.env`의 `INSTAGRAM_ACCESS_TOKEN`만 교체합니다.
실패하면 기존 파일을 유지합니다. [장기 페이지 토큰](https://developers.facebook.com/documentation/facebook-login/guides/access-tokens/get-long-lived)은
만료일이 없어도 앱 접근 권한이나 페이지 연결이 바뀌면 무효화될 수 있습니다.
[데이터 접근 기한](https://developers.facebook.com/docs/graph-api/reference/debug_token/)이 있으면 별도로 표시합니다.
권한 문제가 생기면 Facebook에서 다시 인증한 뒤 발급 절차를 반복합니다.

로컬 변경은 운영 서버에 자동 전송되지 않습니다. 토큰만 교체할 때는 운영 `.env`를 갱신하고
`docker compose up -d --no-deps --force-recreate crawler-worker`로 새 값을 적용합니다.
크롤러 코드도 바뀌었다면 새 이미지가 필요합니다. 기본 배포 워크플로가 `crawler/` 변경을 감지합니다.

### 인스타그램 미리보기 실행

캡션과 포스터는 오전 8시 상세 보강과 같은 OpenAI API 설정을 사용합니다.
`LLM_API_KEY`가 필요하며, 기본값은 `CRAWLER_EXTRACTION_MODEL=gpt-6.1-terra`,
`CRAWLER_EXTRACTION_REASONING_EFFORT=high`입니다.

```bash
python -m crawler.instagram_preview --list-accounts
CRAWLER_API_BASE=https://www.endurohub.kr python -m crawler.instagram_preview --posts-per-account 5
```

주최자 19개, 크리에이터 16개, 플랫폼 3개, 커뮤니티 2개를 추적합니다.
광고·협찬 표시가 있어도 국내 아마추어 대회 모집이면 검토하고, 제품 홍보·정기 훈련·선수 전용 행사는 제외합니다.
인증에 실패하면 남은 계정 조회를 중단하고 공통 오류를 한 번만 알립니다.

일일 통합 작업은 등록된 공식 출처에 더해 카카오페이 롱런, 허그런, 하트런, 돌아와요 부산항에,
창녕부곡온천마라톤, 제주오름트레일런의 지정된 안내 페이지를 확인할 수 있습니다.
이름·개최 기간·일반 참가 근거가 확인되어야 신규·변경 승인을 제안합니다.
추가 접수는 `registration_updates`에 따로 보관합니다.

캡션에 공식 URL만 있어도 날짜 추출과 별개로 확인합니다. 프로필 링크를 안내한 경우에만
Business Discovery의 `website`를 보조로 사용합니다. `crawler/instagram_links.py`의 대회 사이트
25곳에서 허용한 HTTPS 경로만 읽습니다. 락앤런처럼 여러 대회를 안내하는 홈페이지에서는
게시물과 대회명·연도·시즌·일정이 일치하는 공개 요강을 확인합니다. 전국마라톤협회는
공식 접수 페이지가 표시하는 공개 대회 정보와 확인된 요강 포스터를 읽습니다. 게시물당 최대 3개, 실행당 최대 20개의 서로 다른 링크를
확인하며, 링크마다 같은 호스트의 요강 2개와 포스터 2개까지 읽습니다. 추적 매개변수는 제거하고,
이미 읽은 출처는 재사용하며, 같은 대회를 알린 계정과 원 게시물을 근거에 함께 남깁니다.

공식 안내에 있는 개최일·장소·일반 참가 근거와 접수 기간·마감 표시를 확인합니다.
대회를 특정할 수 없거나 미허용 링크, 추가 모집, 출처 간 충돌, 승인 대상 이외의 사이트는
검토 대기로 남깁니다. 미허용 URL은 방문하지 않고 도메인과 원 게시물로 안내합니다.
`instagram_links`에서 링크가 있는 게시물 수, 방문·재사용·판독·미허용 건수를 확인할 수 있습니다.

단독 미리보기는 확인한 공식 요강 또는 주최자 계정의 참가 근거가 있는 일반 모집만 신규·변경
후보로 제시합니다. 인플루언서·플랫폼의 제보만 있는 경우 검토 대기로 남기며 단독 결과로는
`import_official_race`를 실행할 수 없습니다.
`--notify-admin`으로 별도 알림을 요청할 수 있습니다. 기본 조회 기간은 120일이며,
개최가 끝난 대회는 `--event-from YYYY-MM-DD`를 지정해 조회할 수 있습니다. 결과는 표준 출력에
JSON으로 표시되며 신규·변경·중복 후보와 원문 링크, 대조 결과가 포함됩니다. 대회 목록은
조회 API로 읽습니다. `--notify-admin`을 지정하면 관리자 검토 기록만 저장하며, 대회 정보는 관리자 승인에서 반영합니다.
