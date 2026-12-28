# API와 웹 Blue-Green 배포

master 푸시가 Deploy를 실행한다. GitHub Actions의 deploy-production 그룹과 서버의 flock으로 중복 실행을 막는다. 기존 서버의 Compose 프로젝트, Nginx, 외부 네트워크, DB, Redis, 공유 볼륨, 성공 커밋 기록이 준비된 환경을 대상으로 한다.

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

## 검증

```bash
python3 -B scripts/test_release.py
python3 -B scripts/test_blue_green.py
python3 -B scripts/test_nginx_hosts.py
python3 -B scripts/test_sitemap_rollout.py
bash scripts/test_web_assets.sh
```
