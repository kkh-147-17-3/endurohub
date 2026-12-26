# 검색 일일 보고

운영 서버의 UTC cron에서 한국 시간 11시 30분에 사전 집계하고 12시에 기존 운영 텔레그램 채팅으로 전송한다. PC와 GitHub Actions 예약 실행을 사용하지 않는다. 13시 50분까지 10분 간격으로 미전송을 확인한다. 기존 설치에서 코드만 바뀌면 다음 실행에 적용된다.

## 설치와 확인

운영 master 배포 완료 후 GitHub Actions의 Daily SEO report에서 master를 선택한다.

- check는 집계와 미리보기만 실행한다. 실제 Google API 조회 할당량을 사용한다.
- install은 기존 cron 항목을 유지하고 이 서비스의 표식이 있는 두 줄만 갱신한다. 당일 예약 시간이 지났으면 그날 보고도 실행한다.
- tick은 한국 시간 기준 현재 회차를 실행한다. 성공 기록이 있는 날은 재전송하지 않는다.

서버의 .deploy-backups/seo 디렉터리는 운영 사용자만 읽을 수 있게 둔다. search-console.json에는 Search Console 속성 sc-domain:endurohub.kr을 조회할 수 있는 서비스 계정 정보가 필요하다. 서버에만 보관하고 버전 관리와 로그에서 제외한다. Google Search Console API가 활성화돼야 하며 요청 범위는 webmasters.readonly다. 운영 Python 3에 PyJWT와 cryptography가 필요하다. 텔레그램 전송은 기존 앱 컨테이너 내부에서 환경변수를 사용한다.

## 해석

- 전날 한국 시간 0시부터 다음 날 0시 직전까지의 Nginx GET 요청을 최근 256 MiB에서 집계한다. 로그 범위가 부족하면 일부 집계로 표시한다. IP 대역 일치는 전달 헤더의 마지막 IP를 사용한 보조 근거다. CDN 캐시에서 처리된 요청은 원본 로그에 없을 수 있다.
- 현재 www 사이트맵 URL 중 주요 9개를 먼저 검사한다. 하루 회차당 최대 1,500개, 집계 시간 약 24분 이내에 Google URL Inspection API로 확인한다. 도메인 전체 보고서와 범위가 다르다. 여러 URL을 검사할 수 없으면 미확인으로 구분한다. 일반 대회 페이지의 색인 제출은 별도 절차다.
- 날짜별 집계는 YYYY-MM-DD.json, Telegram API 성공 응답 기록은 YYYY-MM-DD.sent, 실행 로그는 run.log에 남는다. 프로세스 잠금과 전송 성공 기록으로 정상 실행의 중복 발송을 막는다. 전송 직후 응답 유실이나 호스트 장애 시에는 수신 내역도 확인한다.
- 중지하려면 운영 사용자 crontab에서 끝에 # endurohub-seo-daily 표식이 붙은 두 줄만 제거한다.
