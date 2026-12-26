# 공식 홈페이지 403과 SVG 코스 지도 회귀 검사

2026년 12월 26일 EnduroHub 공개 상세 API에서 대회 ID·이름·개최일과 `officialUrl`을 대조했다.
[등록 정보와 응답 목록](browser.json)에 있는 주소로 시작한다. 하위 페이지 주소는 크롤러가 복제한 문서에서 찾는다.
테스트용 DB에서는 같은 ID로 수집 대상 API를 먼저 호출해 등록 주소와 수집 항목이 일치하는지 확인한다.

## 대회별 인수 조건

| 대회와 등록 주소 | 수집 과정 | 통과 조건 |
| --- | --- | --- |
| 624 [2026 코리아 시즌 레이스](http://k-run.kr) | HTTP와 HTTPS에서 각각 403을 받은 뒤 같은 HTTPS 주소를 일반 브라우저로 한 번 연다. | 사무국의 전체 개최 취소 공지만 긴급 검토에 올린다. 상태는 승인 전까지 유지한다. 기존 취소 검토가 있으면 중복 등록하지 않는다. 뒤에 있는 요강·사진 수집과 AI 호출은 0건이다. |
| 716 [2027 북극곰 마라톤](http://polarbearrun.kr) | 두 번의 403 뒤 첫 화면에서 대회·개최일·출발지를 확인한다. 기념품 카드와 코스 안내 메뉴를 읽는다. | 5km·10km·하프의 지도 3장과 기념 티셔츠·완주 메달 사진 2장을 저장한다. 상품 설명이 다른 대회만 가리키는 사진, 간식·경품과 배경을 제외한다. 기존 종목·참가비 잠금을 유지한다. |
| 804 [제5회 코리아오픈 레이스](http://www.koreaopenrace.com) | 307과 302 이동을 거친 뒤 코스와 기념품 안내를 찾아간다. 응답은 확장자가 없는 PHP 주소의 `image/svg+xml; charset=UTF-8` 한 건이며 `Content-Length`가 없다. | 하프·10km·5km·전체도에서 각각 해당 반환점만 보이는 PNG 4장을 확인한다. 대기 중인 참가비 검토안을 유지한다. 기념품 준비 중 이미지는 공개하지 않는다. |

북극곰 첫 화면의 기념품 카드 두 장은 해당 대회의 지급품으로 직접 표시된다.
기념품 상세의 같은 이미지에는 다른 행사명이 대체 문구로 남아 있다. 첫 화면에 있는 독립적인 근거를 사용한다.
별도 검사에서는 복제본의 첫 화면에서 두 카드를 지운 뒤 원래 메뉴를 통해 기념품 상세로 이동한다.
표기가 ‘제2회 청춘 릴레이 마라톤’이거나 ‘제2회 청춘 릴레이’로 줄어든 경우 모두 사진을 저장하지 않는다.
이전 연도 폴더에 업로드된 지도는 폴더명으로 연도를 추측하지 않는다. 사진 자체에 다른 대회명이나 회차가 확인되면 제외한다.

코리아오픈은 네 개의 `img`가 한 SVG를 공유한다. 브라우저가 모든 `currentSrc`를 첫 번째 주소로 보고해도
각 요소의 `#half`, `#ten`, `#five`와 전체 보기를 구분한다. 지도 안의 주황색 반환점 위치를 확인하며
10km와 5km의 확대·이동도 검사한다. 같은 그림을 URL만 바꿔 내보내면 통과할 수 없다.

## 로컬 복제 범위

- [새 압축 파일](resources-browser.zip)과 [기존 압축 파일 목록](sources.json)을 SHA-256으로 함께 읽는다.
  이미 같은 바이트가 있는 원본은 한 번만 보관한다. 새 응답 목록에는 403 응답 4건, 리디렉션 2건,
  정상 문서 14건, 이미지 URL 20개가 있다. 북극곰의 코스 안내·기념품·참가비·시상 안내와
  코리아오픈의 요강·참가 안내·기념품·코스·신청 첫 안내를 포함한다.
- 렌더링된 공개 DOM에서 탐색에 필요한 링크, 표, 안내문, 이미지와 문제가 된 CSS 배경을 보존했다.
  로그인·신청 폼과 스크립트, 연락처, 계좌번호, 입금자 명단 등은 제외했다. 신청서를 제출하지 않는다.
- [재생 코드](../../browser_replay.py)는 등록 주소에서 출발한 브라우저와 두 번째 브라우저에 각각 별도의
  오프라인 컨텍스트를 사용한다. 응답이 빠졌거나 발견하지 않은 링크를 따라가거나 파일 해시가 다르면 실패한다.
  일반 브라우저의 응답을 재현할 때도 사이트의 실시간 접근 가능 여부까지 보장하지 않는다.
- [추가 레이아웃 검사](../../test_svg_course.py)는 같은 지도 복제본으로 외부 이미지 서버, 상대 경로,
  이미지 리디렉션, 직접 삽입한 SVG, 숨겨진 요소, 지연 로딩 중인 미리보기, 중복 지도와 비지도 판정을 검사한다.
  [사진별 설명 검사](../../test_browser_assets.py)는 중첩된 표에서 공용 안내문과 개별 사진의 설명을 구분한다.
- [접근 조건 검사](../../test_organizer_browser.py)는 재시도 시 호스트·경로·쿼리·프래그먼트를 확인한다.
  [실패 응답 검사](../../test_browser_replay.py)에서는 로그인 양식, 인증 요구, 대기 지시 또는 반복된 403을
  만나면 탐색을 끝내고 해당 응답에서 대회 정보를 추출하지 않는지 확인한다.
- [API 통합 검사](../../browser_pipeline.py)는 메모리 SQLite와 임시 이미지 폴더만 사용한다. 공개 필드·잠금을
  복원하고 참가비 검토안은 테스트용으로 만든다. 비공개 운영 검토 내용이나 전체 변경 이력을 복제하지 않는다.
  업로드, WebP 변환, 썸네일, 수집 보고, 공개 응답, 다음 수집 대상에서의 제외까지 확인한다.

## 실행

크롤러 의존성과 Playwright Chromium 또는 Chrome을 준비하고 저장소 루트에서 실행한다.

```sh
python -m pytest -q crawler/tests/test_browser_replay.py crawler/tests/test_svg_course.py crawler/tests/test_organizer_browser.py crawler/tests/test_organizer_media.py crawler/tests/test_browser_assets.py
```

기본 검사에서는 사진 해시와 지도 반환점으로 판독 결과를 재생한다.
실제 AI를 사용하려면 `.env`에 `LLM_API_KEY`를 설정하고 다음 명령을 실행한다.
이 경우에도 사이트 문서와 이미지는 로컬 자료만 사용한다. 모델 오류는 테스트 실패다.

```sh
python -m pytest -q -s crawler/tests/test_browser_replay.py -k registered_browser_capture --live-ai
```

저장까지 함께 확인할 때는 API와 크롤러 의존성이 모두 있는 환경에서 아래 통합 명령을 사용한다.
PowerShell 예시이며 POSIX의 `PYTHONPATH` 구분자는 `:`이다.

```powershell
$env:DJANGO_SETTINGS_MODULE = 'config.settings_test'
$env:PYTHONPATH = 'api;.'
python -m pytest -q -s -c api/pytest.ini crawler/tests/browser_pipeline.py
```

통합 검사에도 `--live-ai`를 붙일 수 있다. 두 명령 모두 실호출 모드로 실행하면 비용이 두 번 발생한다.
이번 실제 모델 검증은 통합 명령으로 수행했다. 코리아 시즌 레이스는 0회, 북극곰은 사진 8회,
코리아오픈은 요강 1회와 사진 5회로 총 14개의 응답을 확인했다. 공급자 내부 재시도나 청구액을 센 수치는 아니다.
실제 응답을 입력 해시와 대조해 다시 재생하면서 기존 참가비 검토안이 유지되는 것도 확인했다.

## 실행 환경

일반 브라우저를 열기 위해 Linux의 화면 없는 워커에는 Xvfb와 xauth가 필요하다.
[크롤러 이미지](../../../Dockerfile)에 가상 화면과 한글 글꼴을 포함했고 [의존성](../../../requirements.txt)에 Linux용 PyVirtualDisplay를 추가했다.
가상 화면은 재시도가 필요한 동안에만 사용한다. 배포 시 크롤러 이미지를 다시 빌드한다.
운영 DB 스키마나 웹 화면 변경은 없다.

### 실제 Linux 브라우저 전환 검사

[워커 검사](../../browser_worker.py)는 403을 두 번 받은 뒤 별도의 Chromium 프로세스와 가상 화면을 실제로 띄운다.
기존 프로필을 가져오지 않았는지, 열린 브라우저가 닫히는지, 세 대회 결과가 같은지 확인한다.
복제 자료를 읽기 전용으로 연결하고 컨테이너 네트워크를 끈다. 운영 DB와 AI 키가 필요 없다.
저장소 루트에서 PowerShell로 실행할 수 있다.

```powershell
docker build --tag endurohub-crawler:verify-public-browser ./crawler
$fixtures = (Resolve-Path -LiteralPath ./crawler/tests/fixtures).Path
docker run --rm --init --network none --memory=1536m --env TZ=Asia/Seoul `
  --mount "type=bind,src=$fixtures,dst=/app/crawler/tests/fixtures,readonly" `
  endurohub-crawler:verify-public-browser python -B -m unittest -v crawler.tests.browser_worker
```

첫 브라우저는 리디렉션까지 재현하기 위해 Chrome DevTools Protocol로 응답을 전달한다.
두 번째 브라우저에는 이미 Playwright 요청 처리가 설정돼 있어 같은 복제 자료를 Playwright로 전달한다.
이렇게 해야 화면에 표시된 이미지가 크롤러의 응답 기록에도 남는다.
