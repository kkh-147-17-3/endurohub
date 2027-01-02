# IndexNow 운영

운영 Celery worker에서만 호스트별로 활성화한다. 로컬과 테스트 환경의 기본값은 모두 꺼짐이다.

1. API의 `races.0029_indexnow_snapshot` 마이그레이션을 적용하고 web, worker, beat를 같은 릴리스로 배포한다.
2. web 정적 파일은 `https://www.endurohub.kr/be22f7d651bc4dd9bb725350e7bdf02a.txt`로 제공한다. 블로그는 Rank Math Instant Indexing이 제공하는 `https://blog.endurohub.kr/ff1ad674cf024d6f984e43d5d3686068.txt`를 사용한다. 키를 재발급했다면 worker의 BLOG_KEY와 scripts/activate-indexnow.sh의 blog 값도 함께 갱신한다.
3. 두 도메인에서 각각 HTTPS로 키 파일을 조회한다. 리다이렉트 없이 HTTP 200이고 본문이 확장자를 뺀 파일명과 같아야 한다. worker에서도 이 조건을 확인한 후에만 전송한다.
4. master 배포가 성공하면 GitHub Actions의 Activate IndexNow를 master에서 실행한다. 이 작업은 키를 확인하고 운영 .env를 백업한 뒤 `INDEXNOW_ENABLED=true`(대회), `INDEXNOW_BLOG_ENABLED=true`(블로그)를 설정하고 worker를 갱신하여 동기화한다. beat가 매시 0분부터 대회를, 5분부터 블로그를 각각 10분 간격으로 실행한다.
5. worker 로그에서 `IndexNow`와 호스트, HTTP 응답, 전송 수, 잔여 수를 확인한다. 200은 접수, 202는 키 검증 대기다. 실제 색인 여부는 검색엔진별로 확인한다.

첫 실행은 현재 공개된 모든 대회 상세 URL과 블로그 글 사이트맵 URL을 호스트별로 전송한다. 이후 대회는 사이트맵의 공개 조건과 주요 DB 필드의 해시를 사용한다. [Google 색인에서만 제외한 지난 대회](past-race-index.md)는 계속 알린다. 블로그는 Rank Math의 sitemap_index.xml 아래 post-sitemap 파일의 loc와 lastmod를 비교한다. 글의 lastmod가 없으면 같은 주소의 내용 수정은 감지할 수 없다. DB 외부에서 바뀐 대회 템플릿이나 두 실행 사이에 원복된 변경도 감지하지 않는다.

한 번에 호스트별 최대 10,000개를 보낸다. 실패하면 직전 접수 상태를 유지하고 다음 주기에 다시 비교한다. 실행을 멈출 때는 해당 플래그를 false로 되돌리고 worker를 재생성한다. 스냅샷은 보존한다. 접수 직후 DB 저장 전에 프로세스가 종료되면 같은 URL이 다시 전송될 수 있다.
