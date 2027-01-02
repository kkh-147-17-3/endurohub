# 가입 과정 전후 비교

[결과 요약](README.md) · [검증 방법과 한계](verification.md)

[인증 UX 시안](../endurohub-auth-ux-redesign.md)의 로그인부터 가입 완료까지를 실제 브라우저에서 확인했다. 시안의 7번은 완주 기록과 완료 화면으로 나누고, 8번의 모바일 비교는 모든 상태에 포함했다. 소셜 제공자와 메일 서버에 연결하지 않고 테스트 계정으로 각 상태를 열었다. 왼쪽은 변경 전, 오른쪽은 변경 후다. 각 이미지 아래에서 원본을 열 수 있다.

## 관심 지역 저장 결과

| 이전 상태 | 가입할 때 한 일 | 서버 결과 |
| --- | --- | --- |
| 서울 | 전국 선택 | 관심 지역을 비운다. |
| 서울 | 지역 건너뛰기 또는 기존 앱에서 빈 목록 전송 | 서울을 유지한다. |
| 미설정 | 경기와 제주 선택 | 두 지역을 저장한다. |
| 서울 | 전국과 개별 지역을 동시에 전송 | 저장하지 않고 422로 응답한다. |
| 서울 | 허용되지 않은 지역 전송 | 저장하지 않고 422로 응답한다. |

[요청 검증](../../../api/accounts/serializers.py)과 [저장 처리](../../../api/accounts/views.py)는 명시적인 `nationwide` 값으로 전국과 건너뛰기를 구별한다. [API 테스트](../../../api/accounts/tests.py)와 [가입 브라우저 테스트](../../../web/tests/auth-onboarding.integration.mjs)에서 각각 저장 결과와 전송 값을 확인한다.

## 01  소셜 로그인

`/auth/login` · [구현 파일](../../../web/src/routes/auth/login/+page.svelte)

**변경 전**  대회 주소에 리뷰 등 구간 정보가 없으면 복귀 안내가 빠졌다.

**변경 후**  일반 대회 경로로 진입해도 대회명과 돌아갈 링크를 보여 준다. 가입 시 동의 절차를 미리 안내한다.

[![소셜 로그인 PC와 모바일 비교. 왼쪽은 작업 전, 오른쪽은 작업 후](images/compare/auth-01.png)](images/compare/auth-01.png)

[PC 전](images/before/auth-01-pc.png) · [PC 후](images/after/auth-01-pc.png) · [모바일 전](images/before/auth-01-mobile.png) · [모바일 후](images/after/auth-01-mobile.png)

## 02  소셜 로그인 취소

`/auth/kakao/callback?error=access_denied` · [구현 파일](../../../web/src/routes/auth/%5Bprovider%5D/callback/+page.svelte)

**변경 전**  오류가 발생한 제공자와 다시 진행할 경로가 명확하지 않았다.

**변경 후**  카카오 로그인을 취소한 예시다. 다시 시도할 수 있도록 오류가 발생한 제공자와 복귀 경로를 안내한다.

[![소셜 로그인 취소 PC와 모바일 비교. 왼쪽은 작업 전, 오른쪽은 작업 후](images/compare/auth-02.png)](images/compare/auth-02.png)

[PC 전](images/before/auth-02-pc.png) · [PC 후](images/after/auth-02-pc.png) · [모바일 전](images/before/auth-02-mobile.png) · [모바일 후](images/after/auth-02-mobile.png)

## 03  이메일과 동의

`/auth/onboarding` · [구현 파일](../../../web/src/routes/auth/onboarding/+page.svelte)

**변경 전**  동의 항목을 각각 선택해야 했다.

**변경 후**  전체 동의를 추가하고 필수 두 항목과 소식 수신 선택 항목을 구분한다. 필수 동의가 빠지면 필요한 조치를 안내한다.

[![이메일과 동의 PC와 모바일 비교. 왼쪽은 작업 전, 오른쪽은 작업 후](images/compare/auth-03.png)](images/compare/auth-03.png)

[PC 전](images/before/auth-03-pc.png) · [PC 후](images/after/auth-03-pc.png) · [모바일 전](images/before/auth-03-mobile.png) · [모바일 후](images/after/auth-03-mobile.png)

## 04  인증 코드 입력

`/auth/onboarding` · [구현 파일](../../../web/src/routes/auth/onboarding/+page.svelte)

**변경 전**  한 칸에 여섯 자리를 입력하고 재발송까지 120초를 기다렸다.

**변경 후**  실제 입력 필드 하나를 여섯 칸으로 표현한다. 붙여넣기와 모바일 자동완성을 지원하고 재발송 대기를 60초로 맞춘다.

[![인증 코드 입력 PC와 모바일 비교. 왼쪽은 작업 전, 오른쪽은 작업 후](images/compare/auth-04.png)](images/compare/auth-04.png)

[PC 전](images/before/auth-04-pc.png) · [PC 후](images/after/auth-04-pc.png) · [모바일 전](images/before/auth-04-mobile.png) · [모바일 후](images/after/auth-04-mobile.png)

## 05  닉네임

`/auth/onboarding` · [구현 파일](../../../web/src/routes/auth/onboarding/+page.svelte)

**변경 전**  입력 중인 이름의 길이를 확인하기 어려웠다.

**변경 후**  닉네임의 허용 문자와 현재 글자 수를 표시한다. 계정 중복 여부는 저장 시 서버 응답으로 판단한다.

[![닉네임 PC와 모바일 비교. 왼쪽은 작업 전, 오른쪽은 작업 후](images/compare/auth-05.png)](images/compare/auth-05.png)

[PC 전](images/before/auth-05-pc.png) · [PC 후](images/after/auth-05-pc.png) · [모바일 전](images/before/auth-05-mobile.png) · [모바일 후](images/after/auth-05-mobile.png)

## 06  관심 설정

`/auth/onboarding` · [구현 파일](../../../web/src/routes/auth/onboarding/+page.server.ts)

**변경 전**  종목과 지역을 다른 단계에서 설정했다. 기존 지역을 한 번에 해제할 방법이 없었다.

**변경 후**  한 화면에서 종목과 지역을 고른다. 두 항목을 별도로 건너뛸 수 있고 ‘전국’을 선택하면 지역 제한이 해제된다.

[![관심 설정 PC와 모바일 비교. 왼쪽은 작업 전, 오른쪽은 작업 후](images/compare/auth-06.png)](images/compare/auth-06.png)

[PC 전](images/before/auth-06-pc.png) · [PC 후](images/after/auth-06-pc.png) · [모바일 전](images/before/auth-06-mobile.png) · [모바일 후](images/after/auth-06-mobile.png)

## 07  완주 기록

`/auth/onboarding` · [구현 파일](../../../web/src/routes/auth/onboarding/+page.svelte)

**변경 전**  다섯 번째 화면에 기록 추가 버튼이 있고 완료할 수 없는 이유가 불분명했다.

**변경 후**  네 번째 단계에서 입력 예시와 기록 활용처를 보여 준다. 입력 폼이 열려 있으면 저장하거나 닫아야 완료할 수 있음을 안내한다.

[![완주 기록 PC와 모바일 비교. 왼쪽은 작업 전, 오른쪽은 작업 후](images/compare/auth-07.png)](images/compare/auth-07.png)

[PC 전](images/before/auth-07-pc.png) · [PC 후](images/after/auth-07-pc.png) · [모바일 전](images/before/auth-07-mobile.png) · [모바일 후](images/after/auth-07-mobile.png)

## 08  가입 완료

`/auth/onboarding` · [구현 파일](../../../web/src/routes/auth/onboarding/+page.svelte)

**변경 전**  일반적인 완료 메시지와 복귀 버튼을 표시했다.

**변경 후**  닉네임과 관심 설정을 요약한다. 기록을 일부만 저장한 경우 성공 수와 보완 경로를 안내한다.

[![가입 완료 PC와 모바일 비교. 왼쪽은 작업 전, 오른쪽은 작업 후](images/compare/auth-08.png)](images/compare/auth-08.png)

[PC 전](images/before/auth-08-pc.png) · [PC 후](images/after/auth-08-pc.png) · [모바일 전](images/before/auth-08-mobile.png) · [모바일 후](images/after/auth-08-mobile.png)
