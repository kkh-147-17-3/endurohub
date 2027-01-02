# 스타일과 미사용 파일 정리

[결과 요약](README.md) · [공통 디자인](design-system.md) · [검증 결과](verification.md)

## 운영 화면에서 바뀐 의존성

| 점검 항목 | 작업 시작 시점 | 적용 후 |
| --- | ---: | ---: |
| `--arena-` 선언과 참조 | 449개 | 0개 |
| 공통 Select 밖의 네이티브 `select` | 5곳 | 0곳 |
| `$app/stores` 참조 | 11곳 | 0곳 |
| 운영 빌드의 CSS 파일 합계 | 376,827바이트 | 303,242바이트 |

`web/src`의 Svelte, CSS, TypeScript, HTML에서 `stories/`를 제외한 수치다. 감사 원문 작성 이후에도 작업본이 바뀌어 이번에는 구현을 시작한 시점부터 다시 집계했다. 개발 중 추가한 달력 지역 선택까지 총 여섯 곳을 공통 Select로 이관했다. CSS는 빌드 결과의 `client/_app/immutable/assets/*.css` 58개를 각각 합친 값이다. 약 19.5% 줄었으며, 특정 페이지에서 전송하는 압축 용량과는 다르다.

| 대상 | 변경 사항 |
| --- | --- |
| DaisyUI | [전역 플러그인](../../../web/src/app.css)과 [패키지](../../../web/package.json), [잠금 파일](../../../web/package-lock.json)에서 제거했다. [편집기](../../../web/src/lib/components/RichEditor.svelte)의 로딩 표시 등 사용처를 대체했다. |
| 스타일 변수 | 운영 소스에서 `--arena-*` 참조를 공통 변수로 이관했다. 페이스 표의 훈련 강도 색은 별도 용도로 유지한다. |
| 글꼴 | [문서 헤더](../../../web/src/app.html)에서 Space Grotesk, IBM Plex Mono, IBM Plex Sans KR의 Google Fonts 요청을 제거했다. 기본 본문은 Pretendard 계열, 숫자 강조는 Barlow Condensed를 사용한다. |
| 화면 상태 | 경로, 로그인 정보, 탐색 상태, 새 버전 감지를 SvelteKit의 `$app/state`로 이관했다. 이전 화면을 보존하는 Storybook 자료는 집계에서 제외했다. |
| 비교 자료 | Storybook에서 현재 화면을 여는 데이터와 이전 버전의 자료를 구분한다. 비교용 기존 소스 세 벌은 수정하지 않는다. |

## 정리한 컴포넌트

아래 경로는 `web/src/lib/components/` 기준이다. 삭제 전 운영 코드와 Storybook에서 파일명, 모듈 경로, 재내보내기를 확인했다.

| 경로 | 처리 |
| --- | --- |
| `arena/RaceCard.svelte`, `arena/RaceRow.svelte` | 사용하지 않는 과거 대회 카드와 행을 제거했다. 별도 경로의 `components/RaceCard.svelte`는 유지했다. |
| `Tools/DistanceSelector.svelte`, `Tools/PaceInput.svelte`, `Tools/TimeInput.svelte` | 사용처 없는 이전 도구 입력 컴포넌트 세 개를 제거했다. |
| `ImageUploader.svelte`, `ReviewList.svelte` | 미사용 업로더와 리뷰 목록을 제거했다. |
| `modals/ActionModal.svelte`, `modals/EventModal.svelte` | 미사용 모달 두 개와 [모듈 진입점](../../../web/src/lib/components/modals/index.ts)의 관련 내보내기를 제거했다. |

## 기존 작업 보존

위 목록 중 `arena/` 두 파일, `Tools/` 세 파일과 `ImageUploader.svelte`에는 작업 시작 전에 커밋되지 않은 변경이 있었다. 해당 여섯 파일의 시작 시점 원본을 로컬 `.cache/design-audit-01a2d00b/web/src/lib/components/`에 복사하고 파일별 해시를 대조했다.

[기존 수정분 보존 패치](legacy-local-changes.patch)는 기준 커밋 `02627ed946497167eae9146bafbc1882ed80f90e`의 여섯 파일과 그때의 작업본 사이 차이다. 패치 복원은 해당 커밋의 별도 작업 폴더에서 할 수 있다. 운영 코드에서 제거한 컴포넌트를 다시 불러오지 않아도 변경 전 내용을 확인할 수 있다.

기존 비교 자료는 [기본 버전](../../../web/src/stories/before/AGENTS.md), [날짜 그룹](../../../web/src/stories/before-date-groups/AGENTS.md), [달력 높이](../../../web/src/stories/before-density/AGENTS.md)의 보존 지침을 따른다. 이번 변경의 전후 화면은 [별도 이미지](images/)로 관리한다.
