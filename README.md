# EnduroHub

대한민국 endurance sports 커뮤니티 플랫폼. 마라톤, 수영, 사이클, 트라이애슬론, 트레일러닝 대회 정보를 제공하고 커뮤니티 기능을 지원합니다.

🔗 **라이브 서비스 → [www.endurohub.kr](https://www.endurohub.kr)**  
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

### 로컬 미리보기

저장소 루트에서 Python 3.12 환경에 `python -m pip install -r crawler/requirements.txt`로 설치합니다.
루트 `.env`에 `OPENAI_API_KEY`가 필요합니다. 판독 모델과 추론 강도는 오전 8시 상세 보강과 같은
`CRAWLER_EXTRACTION_MODEL`과 `CRAWLER_EXTRACTION_REASONING_EFFORT`를 사용합니다. 기본값은 `gpt-6.1-terra`와 `high`입니다.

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

### 보고서와 단건 승인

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

### Docker Compose 일일 미리보기

Docker Compose는 `OFFICIAL_RACE_PREVIEW_ENABLED=true`, `OFFICIAL_RACE_INSTAGRAM_POSTS=1`을 기본값으로 사용합니다.
매일 오전 10시 15분에 공식 사이트와 추적 계정별 최근 게시물 한 개를 확인합니다. 직전 확인 이후 여러 건이
게시되면 일부를 놓칠 수 있습니다. 게시물 수를 늘리면 조회량과 판독 비용이 증가합니다. 0은 인스타그램만 건너뛰고
`OFFICIAL_RACE_PREVIEW_ENABLED=false`는 이 작업을 끕니다. 오전 8시 상세 보강은 별도로 실행됩니다.
미리보기 결과로 대회를 자동 등록하거나 변경하지 않습니다.

```bash
docker compose cp crawler-worker:/var/lib/endurohub/official/latest.json ./official-preview.json
docker compose cp ./official-preview.json api:/tmp/official-preview.json
docker compose exec api python manage.py import_official_race /tmp/official-preview.json --approve <approval_id>
```

`crawler_previews` 볼륨에 최근 보고서와 판독 캐시를 보관합니다. 전체 실패 시 직전 보고서를 유지하고,
실패 보고서가 생성된 경우 `failed.json`으로 저장합니다. DB 대조 중단 등 실행 오류는 워커 로그에서 확인합니다.

## 관리자 검토 메일

운영 환경의 `CRAWL_REPORT_EMAIL` 한 곳에 전달합니다. 발송에는 Django 워커의 `EMAIL_HOST_USER`,
`EMAIL_HOST_PASSWORD`와 Redis가 필요합니다. 시간은 한국 시간 기준입니다.

| 시각 | 메일 대상 |
|---|---|
| 매시 정각 로드런 수집 후 | 접수 마감일이 시작일보다 이른 항목. 기존 신규·수정 완료 보고와 구분합니다. |
| 매시 20분 | DB에 남은 모든 `RacePendingChange`. 변경 전후 값, 이미지 제보, 관리자 승인 화면 링크를 포함합니다. |
| 매일 10시 15분 | 공식 사이트·인스타그램의 신규, 변경, 중복 후보, 추가 확인 사항, 조회 오류 |
| 매일 10시 35분 | 대한철인3종협회의 올해·내년 철인3종·듀애슬론·아쿠아슬론 후보와 미확정 공지 |

일반 크롤러도 검토용 파일을 저장하거나 자동 복구에 실패하면 알립니다.
같은 출처에서 발송에 성공한 항목은 Redis에 7일간 기록합니다. 내용이 바뀌면 다음 실행에서 다시 보내고,
변경이 없거나 제외된 항목은 보내지 않습니다. Redis가 초기화되면 동일한 알림을 다시 받을 수 있습니다.
발송 오류는 최대 4회 재시도합니다. 승인·거절은 메일 링크를 통해 관리자 화면에서 처리합니다.
검토용 미리보기에는 자동 승인 기능이 없습니다.

수동 실행은 기본적으로 메일을 보내지 않습니다. 아래 명령은 실행 중인 Redis·Celery 환경에서 메일을 예약합니다.

```bash
docker compose exec crawler-worker python -m crawler.official_preview --instagram-posts 1 --notify-admin --cache-dir /var/lib/endurohub/official/cache --output /var/lib/endurohub/official/latest.json
docker compose exec api python manage.py preview_triathlon --notify-admin
docker compose exec api python manage.py shell -c 'from races.tasks import notify_race_review; notify_race_review.delay()'
```

## 인스타그램 대회 미리보기

추적 계정과 확인 출처는 `crawler/instagram_accounts.json`에 있습니다. 프로젝트 루트의 `.env`에
[Meta Business Discovery](https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-facebook-login/business-discovery)
권한을 갖춘 `INSTAGRAM_ACCESS_TOKEN`과 조회에 사용할 전문 계정의 `INSTAGRAM_IG_USER_ID`를 설정합니다.
캡션과 포스터는 오전 8시 상세 보강과 같은 OpenAI API 설정을 사용합니다.
`OPENAI_API_KEY`가 필요하며, 기본값은 `CRAWLER_EXTRACTION_MODEL=gpt-6.1-terra`,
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
게시물에 포함된 임의 URL은 따라가지 않습니다. 추가 접수는 `registration_updates`에 따로 보관합니다.

인스타그램 단독 명령은 주최자 계정의 참가 근거가 있는 일반 모집만 신규·변경 후보로 제시합니다.
인플루언서·플랫폼 제보는 검토용이며, 단독 결과로는 `import_official_race`를 실행할 수 없습니다.
`--notify-admin`으로 별도 알림을 요청할 수 있습니다. 기본 조회 기간은 120일이며,
개최가 끝난 대회는 `--event-from YYYY-MM-DD`를 지정해 조회할 수 있습니다. 결과는 표준 출력에
JSON으로 표시되며 신규·변경·중복 후보와 원문 링크, 대조 결과가 포함됩니다. 대회 목록은
조회 API로 읽고, 결과는 DB에 저장하지 않습니다.
