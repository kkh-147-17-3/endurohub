# EnduroHub 디자인 · UX · 인증 검토 및 개선 제안 문서

EnduroHub의 공개 페이지, 로그인·회원가입 플로우, 전반적인 디자인 시스템(`web/src`)을 `1920×1080`(100%) 및 모바일(`390×844`) 기준으로 검토하고 개선안을 정리한 문서 모음입니다.

> **[구현 결과와 변경 전후 비교](./implementation/README.md)**에서 실제 로컬 화면을 확인할 수 있습니다. [공개 화면 18개](./implementation/public-pages.md)와 [로그인·가입 8개 상태](./implementation/auth-ux.md)를 PC와 모바일에서 비교했습니다. 아래 7개 문서는 변경 전 감사 결과와 제안 시안입니다.

## 문서 목록

| 구분 | 문서 | 주요 내용 |
| :--- | :--- | :--- |
| **3자 비교표** | [endurohub-3way-comparison.md](./endurohub-3way-comparison.md) | **최초 Before · 제안했던 After · 현재 코드 기준 After** 한눈에 비교 (디자인 시스템 · 공개 18개 화면 · 인증 UX · 보안 P0) |
| 디자인 시스템 | [endurohub-design-system-proposal.md](./endurohub-design-system-proposal.md) | `web/src` 정량 스캔, 4중 CSS·미사용 폰트·DaisyUI 정리, 다크 모드 대비 버그, 폭/브레이크포인트/타이포/레이어 표준화, 컴포넌트 매트릭스 및 단계별 로드맵 |
| 공개 페이지 전·후 시안 | [endurohub-before-after.md](./endurohub-before-after.md) | 공개 18개 화면의 변경 전·후 비교 시안 (`12px` 라운드 `.eh-panel` 다크 토큰 유지) |
| 인증 · 보안 감사 | [endurohub-auth-audit.md](./endurohub-auth-audit.md) | 로그인·회원가입·온보딩·OAuth 콜백·로그아웃·JWT/세션·관리자 인증 전수 감사 (Mermaid 플로우, P0/P1/P2 결함, 라이브 DOM 실측) |
| 인증 · 가입 UX 시안 | [endurohub-auth-ux-redesign.md](./endurohub-auth-ux-redesign.md) | 로그인~온보딩 완료·모바일(`390×844`) 8개 화면 쌍의 디자인·UX 개선 제안 및 변경 전·후 시안 |
| 상세 감사 (초기 4화면) | [endurohub-fhd-visual-audit.md](./endurohub-fhd-visual-audit.md) | 홈, 월간 캘린더, 2027 연간 일정, 대회 상세 FHD 실측 감사 |
| 상세 감사 (기타 6화면) | [endurohub-other-pages-audit.md](./endurohub-other-pages-audit.md) | 검색, 커뮤니티, 종목 랜딩, 시즌 타임라인, 도구 허브, 공지 FHD 실측 감사 |
| 추가 심층 감사 | [endurohub-deep-audit.md](./endurohub-deep-audit.md) | 도구 하위 페이지, 404, 이벤트 상세, 트레일러닝, 2026 연간 일정, 소개, 게시글 상세, 라이트 모드·모바일 심층 감사 |

## 이미지 자산

모든 문서가 참조하는 스크린샷, 비교 시안, 시각 요약 시트는 [`./images/`](./images/) 폴더에 상대 경로로 연결되어 있습니다.
