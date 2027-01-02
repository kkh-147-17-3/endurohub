# EnduroHub 프로젝트 인계

기준: 2026-12-30경 로컬 작업 트리. 실제 운영 상태는 별도 확인한다. 이 문서와 과거 대화가 충돌하면 현재 코드·테스트·운영 설정을 확인한다.

## 목표와 기능

국내 마라톤·트레일러닝·수영·사이클·철인3종 참가자를 위한 대회 정보와 커뮤니티 서비스. 대회 검색·필터·캘린더·연도별 일정·상세·비교, 관심 대회, 리뷰·게시판, 훈련 계산 도구와 개인화 기능을 제공한다. 전체 범위는 [PRD](docs/PRD.md), 운영 방법은 [README](README.md)를 참고한다.

사용자가 밝힌 장기 방향은 대회 정보에서 통합 스포츠 서비스로 확장하는 것이다. 구체적인 미구현 기능이나 일정이 확정됐다는 뜻은 아니다.

## 기술과 구조

- `web/`: SvelteKit 2 SSR, Svelte 5, TypeScript, Tailwind CSS 4, DaisyUI 5. `src/routes/`는 페이지·엔드포인트, `src/lib/`는 컴포넌트·API·SEO·도메인 로직, `tests/`는 Node 기반 테스트, `src/stories/`는 Storybook과 비교용 화면이다.
- `api/`: Django REST Framework, PostgreSQL, Gunicorn. `races/`, `accounts/`, `posts/`, `core/`, `notices/`, `rewards/`와 설정·마이그레이션·관리 명령이 있다. Celery와 Redis가 비동기 작업을 담당한다.
- `crawler/`: 공식 주최사·협회·로드런·인스타그램 출처 탐색, LLM 추출, 검증, 미리보기와 운영 반영. `nginx/`는 프록시, `docker-compose*.yml`은 실행·관측성 설정, `infra/charts/endurohub/`는 Helm, `airflow/dags/`는 별도 DAG다.
- 공식 자료 보강은 등록된 공식 URL에서 탐색을 시작한다. `crawler/tests/fixtures/identity/`에는 실제 사이트 구조를 로컬로 재현한 회귀 자료와 실행 방법이 있다. 일반 테스트와 실제 LLM을 호출하는 유료 검증은 구분한다.
- `docs/`: PRD, 백엔드, SEO, 대회 병합·데이터 복구 등 상세 운영 문서. `scripts/`와 `.github/workflows/`는 운영 자동화·CI·배포, `monitoring/`은 관측성, `wordpress/`는 블로그 산출물이다.
- `brand/SVG/`는 리본 로고의 원본과 단색 버전이다. 웹과 WordPress 로고·파비콘·공유 이미지는 `web/`의 `npm run build:brand`로 생성한다. [브랜드 사용 안내](brand/README.md).
- 대회 상세는 다음 회차, 인근·연관 추천과 지난 대회 링크를 별도로 제공한다. 추천과 실험의 실제 조건·측정 정의는 [대회 추천](docs/race-recommendations.md)에 있다. WordPress 테마와 월별 일정 생성·SEO 흐름은 [블로그 문서](wordpress/README.md)를 참고한다.
- OAuth, Sentry, PostHog, OpenTelemetry 및 외부 LLM 연동이 있다. 설정 방법은 `.env.example`과 README를 확인하고 실제 자격 증명은 문서화하지 않는다.

## 현재 상태와 다음 단계

- 서비스와 수집·관리자 검토·SEO 추적이 구현되어 있다. 최근 대화에서는 과거 연도 페이지 발견성, canonical·색인 모니터링, 대회 변경/인스타그램 검토, 반응형 디자인을 집중적으로 다뤘다. 검색엔진의 실제 색인 상태와 검토함 건수는 시간에 따라 달라지므로 직접 재조회한다.
- 현재 작업 트리에 README, 캘린더·연도별 일정·대회 URL/사이트맵 및 관련 테스트 등의 미커밋 변경과 생성 산출물이 있다. 기존 사용자 작업으로 취급하고 덮어쓰거나 함께 커밋하지 않는다. 완료·배포 여부는 diff와 운영 상태로 확인한다.
- 다음 작업에서는 요청 범위의 기존 변경과 테스트를 먼저 확인한다. SEO는 [일일 보고](docs/seo-daily.md)의 관측 범위·누락 기준을 따르고, 데이터 충돌·수집 오류는 원문과 검토함을 재확인한다. 대회 병합은 [병합 문서](docs/race-merge.md)의 미리보기와 보호 조건을 따른다.
- 최근 대화에서 상세 추천 첫 카드 A/B 분석, 후기 요약의 미처리 재실행, 이미지 캐시 삭제 후 검증이 거론됐다. 대화상의 예약·미완료 기록은 현재 운영 사실을 보장하지 않으므로 후속 요청 시 작업 이력·예약·운영 상태부터 확인한다.
- 배포 구조와 복구 절차는 [Blue-Green 배포](docs/blue-green-deployment.md), 검색엔진 URL 알림은 [IndexNow](docs/indexnow.md), 공식 자료별 보강·이미지 정책은 [대회 보강](docs/race-enrichment.md)을 따른다.
- 개발 검증 진입점: `web/`에서 `npm run check`, 관련 `npm run test:seo`, `test:calendar`, `test:tools` 및 해당 통합 테스트; API·크롤러는 변경 부위의 기존 테스트와 Django 검사. 실행 환경과 상세 명령은 README/CI를 확인한다.
