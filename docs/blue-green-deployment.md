# API와 웹 Blue-Green 배포

master 푸시가 Deploy를 실행한다. GitHub Actions의 `deploy-master` 그룹(`cancel-in-progress: true`)이 이전 Deploy 실행을 즉시 취소하고, 서버의 `rollout.lock`은 `flock -w 900`으로 대기해 이미 분리 실행 중인 롤아웃이 안전하게 끝난 뒤 최신 커밋을 배포한다. 수동 롤백과 운영 워크플로(`deploy-production`)는 master 푸시로 취소되지 않으며 같은 서버 잠금으로 직렬화된다. 기존 서버의 Compose 프로젝트, Nginx, 외부 네트워크, DB, Redis, 공유 볼륨, 성공 커밋 기록이 준비된 환경을 대상으로 한다.

## 전환 과정

1. 현재 경로와 성공 기록을 대조한다. 가용 메모리 3 GiB, 여유 디스크 8 GiB, DB 여유 연결 16개 이상을 요구한다. 1분 부하가 논리 CPU 수의 두 배를 넘으면 중단한다.
2. 기존 api/web에서 green으로 전환한 다음부터 green과 blue를 번갈아 쓴다. 각 웹은 같은 색의 API만 직접 호출한다. 새 이미지에는 전체 Git SHA를 붙인다. 호스트의 준비 검사 포트는 127.0.0.1에만 게시한다.
3. DB 변경은 scripts/migration_gate.py의 허용 목록을 따른다. 새 모델, 일부 메타데이터 변경과 기본값·인덱스·관계가 없는 nullable 컬럼 추가 등을 허용한다. 변경 전 백업이 실패하면 중단한다. 삭제, 이름 변경, 임의 SQL 등은 별도 호환성 검토와 단계별 배포가 필요하다. 롤백은 DB를 되돌리지 않는다.
4. DB, 캐시, 관리자 정적 파일, API와 SSR 화면, robots.txt, 실시간 사이트맵과 해당 슬롯의 저장본 일치 여부를 검사한다. API와 웹은 각각 최대 180초 동안 3초 간격으로 연속 3회 통과해야 한다. 기존 및 새 웹의 해시 파일은 공유 경로에 보관하며 마지막 게시 후 14일이 지나면 이후 게시 시 정리한다.
5. nginx/conf.d/active-slot.inc를 원자적으로 교체한다. nginx -t 성공 후 graceful reload로 전환한다. Nginx 내부 8080 포트는 크롤러가 현재 API를 찾는 경로다.
6. 전환 전부터 홈, 목록, 연도, 대회 API, 사이트맵, robots.txt를 순환 검사한다. 전환 후 60초 이상 관찰하고 변경된 워커와 단일 Beat를 차례로 교체한다. 기존 Nginx 워커 종료를 최대 300초 기다린다. 성공 기록이 확정된 뒤 이전 API와 웹을 중지한다. 최근 세 릴리스의 이미지와 사용 중인 워커 태그를 보존한다.

### 대회 취소 상태의 호환성 검토

`races.0030_allow_cancelled_race_status`는 기존 PostgreSQL의 `races_status_check`가 차단하던 `cancelled`만 허용한다. 구버전과 신버전 모두 이 상태를 읽을 수 있다. 기존 대회 데이터와 다른 상태의 허용 여부는 그대로 유지하며, 이전 버전으로 복귀해도 취소 이력을 보존한다.

배포 검사는 이 함수와 검토한 마이그레이션 파일의 SHA-256이 일치할 때만 해당 `RunPython`을 허용한다. 파일을 수정하면 호환성을 다시 검토해야 한다. 기존 백업 절차와 역방향 마이그레이션 차단은 동일하게 적용된다.

## 장애 대응

- 전환 전 실패하면 기존 경로를 유지한다. 전환 중 검증에 실패하면 이전 경로와 워커 버전을 복구한다. 이전 버전까지 비정상이면 두 쌍을 보존하고 복구 기록을 남긴다. 다음 배포 시 미완료 전환부터 복구한다. SSH 연결이 끊겨도 서버의 배포 프로세스가 잠금을 유지한다.
- 성공 이후 수동 복귀는 Actions의 **Roll back API and web**에서 master를 선택해 실행한다. 직전 검증 버전을 같은 준비 검사와 관찰 절차로 복원한다. 코드와 Compose 파일, DB 스키마는 유지된다. 다음 master 푸시 전에 문제가 된 코드를 수정하거나 되돌린다.
- 상태 확인은 서버 프로젝트 디렉터리에서 다음 명령을 사용한다. 관리 작업은 활성 서비스 변수를 사용한다.

```bash
source scripts/active-service.sh
docker compose ps "$ACTIVE_API" "$ACTIVE_WEB" nginx
cat .deploy-backups/releases.json
docker compose exec -T "$ACTIVE_API" python manage.py migrate --check
```

- .deploy-backups/rollout.* 로그와 pending-switch.json을 확인한다. 완료 마커나 라우팅 파일을 직접 수정하지 않는다. 전체 compose up/down, orphan 삭제, 일괄 이미지 정리는 운영 DB와 롤백에 필요한 컨테이너를 손상시킬 수 있다.
- 단일 호스트, Nginx 자체, 공유 DB나 Redis 장애는 별도 복구가 필요하다. 워커 교체 중 대기열 처리가 잠시 지연될 수 있다.

## 이미지 외부 삽입 차단

메인 사이트는 업로드 이미지, 정적 이미지, 대회 공유 카드의 외부 삽입을 403으로 거절한다. 엔듀로허브와 블로그, 직접 열기, 출처가 없는 검색봇과 공유 미리보기 서버는 허용한다. 출처를 생략한 외부 브라우저 요청은 최상위 문서 이동(`navigate`와 `document`)만 허용한다. 공유용 `cdn.endurohub.kr`에는 적용하지 않는다.

검색 결과의 미리보기와 원본 열기는 HTTPS 출처가 구글(`google.com`, `google.co.kr` 및 각각의 `www`, `images` 호스트) 또는 네이버 검색(`search.naver.com`, `m.search.naver.com`)일 때 허용한다. 이 응답에는 `Cross-Origin-Resource-Policy: cross-origin`과 `Cache-Control: private, no-store`를 적용한다. 일반 이미지는 `same-site`를 유지하고 두 응답 모두 `Vary: Referer`를 보낸다. 네이버 블로그·카페나 봇 이름에 대한 예외는 없다. 출처 헤더만으로 서버가 파일을 복사해 재게시하는 행위까지 막을 수는 없다.

[Cloudflare의 기본 캐시](https://developers.cloudflare.com/cache/concepts/cache-control/)는 `Vary: Referer`로 응답을 분리하지 않는다. `endurohub.kr`의 Cache Rules에서 다음 조건에 **Bypass cache**를 적용한다. 규칙 이름은 `EnduroHub - bypass shared image cache for external requests`다. 이미지 캐시를 강제하는 규칙보다 뒤에 두어 외부 요청에 Nginx의 판단이 적용되도록 한다.

```text
(http.host in {"www.endurohub.kr" "endurohub.kr"} and (http.request.uri.path.extension in {"apng" "avif" "bmp" "gif" "heic" "heif" "ico" "jfif" "jpg" "jpeg" "jxl" "png" "svg" "svgz" "tif" "tiff" "webp"} or starts_with(http.request.uri.path, "/og/races/")) and (http.request.headers["sec-fetch-site"][0] eq "cross-site" or (http.referer ne "" and not (http.referer wildcard "https://www.endurohub.kr/*" or http.referer wildcard "https://endurohub.kr/*" or http.referer wildcard "https://blog.endurohub.kr/*"))))
```

배포 후 [경로별로 캐시를 삭제](https://developers.cloudflare.com/cache/how-to/purge-cache/purge_by_prefix/)한다. 두 메인 호스트의 업로드 이미지, 정적 이미지, 공유 카드에 한정하고 공개 CDN은 제외한다. 같은 URL을 자사에서 먼저 요청해 캐시를 채운 뒤 검색 출처에서 200과 `cross-origin`, 외부 사이트에서 403, 다시 자사에서 200과 `same-site`를 확인한다.

운영 서버에서 아래 명령으로 Cloudflare를 거치지 않고 Nginx를 검사한다. 처음 두 요청은 각각 200과 `same-site`, 200과 `cross-origin`을 반환하고 나머지는 403이 나와야 한다. 기본 curl 사용자 에이전트는 기존 크롤러 차단 대상이므로 별도 값을 쓴다.

```bash
image=http://127.0.0.1/images/home-hero.webp
curl -sSI -A 'EnduroHub image check' -H 'Host: www.endurohub.kr' -e 'https://blog.endurohub.kr/' "$image"
curl -sSI -A 'EnduroHub image check' -H 'Host: www.endurohub.kr' -H 'Sec-Fetch-Site: cross-site' -e 'https://search.naver.com/' "$image"
curl -sSI -A 'EnduroHub image check' -H 'Host: www.endurohub.kr' -e 'https://outside.invalid/' "$image"
curl -sSI -A 'EnduroHub image check' -H 'Host: www.endurohub.kr' -H 'Sec-Fetch-Site: cross-site' "$image"
```

## 검증

```bash
python3 -B scripts/test_release.py
python3 -B scripts/test_blue_green.py
python3 -B scripts/test_nginx_hosts.py
python3 -B scripts/test_nginx_images.py
# Helm과 PyYAML이 있으면 운영 차트에서 렌더링한 설정으로도 같은 요청을 검사한다.
ENDUROHUB_TEST_HELM=helm python3 -B scripts/test_nginx_images.py
python3 -B scripts/test_sitemap_rollout.py
bash scripts/test_web_assets.sh
```
