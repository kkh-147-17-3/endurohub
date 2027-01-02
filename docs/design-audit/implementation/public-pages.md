# 공개 화면 전후 비교

[결과 요약](README.md) · [검증 방법과 한계](verification.md)

[공개 페이지 시안](../endurohub-before-after.md)의 번호에 맞춰 18개 화면을 비교했다. 대회명과 건수는 비교용 데이터다. 404는 라이트 모드에서, 다른 화면은 다크 모드에서 촬영했다. 왼쪽은 변경 전, 오른쪽은 변경 후다. 각 이미지 아래에서 원본을 열 수 있다.

## 01  홈

`/` · [구현 파일](../../../web/src/lib/components/calendar/CalendarBoard.svelte)

**변경 전**  월 전체 대회가 펼쳐져 선택일과 같은 항목을 반복해서 읽어야 했다.

**변경 후**  선택일을 먼저 보여 주고 월 목록은 접어 둔다. PC에서는 종목과 접수 상태를 바로 고른다. 추천은 처음에 3개를 보여 주고 더 볼 수 있다.

[![홈 PC와 모바일 비교. 왼쪽은 작업 전, 오른쪽은 작업 후](images/compare/01.png)](images/compare/01.png)

[PC 전](images/before/01-pc.png) · [PC 후](images/after/01-pc.png) · [모바일 전](images/before/01-mobile.png) · [모바일 후](images/after/01-mobile.png)

## 02  월간 캘린더

`/calendar?month=4&year=2027` · [구현 파일](../../../web/src/lib/components/calendar/CalendarBoard.svelte)

**변경 전**  다른 달로 이동해도 제목에서 선택한 달을 확인하기 어려웠다.

**변경 후**  화면 제목에 연도와 월을 함께 표시한다. 선택일 아래에서 월 목록을 펼치면 같은 달의 다른 대회도 카드로 확인할 수 있다.

[![월간 캘린더 PC와 모바일 비교. 왼쪽은 작업 전, 오른쪽은 작업 후](images/compare/02.png)](images/compare/02.png)

[PC 전](images/before/02-pc.png) · [PC 후](images/after/02-pc.png) · [모바일 전](images/before/02-mobile.png) · [모바일 후](images/after/02-mobile.png)

## 03  연간 일정

`/races/year/2027` · [구현 파일](../../../web/src/lib/components/races/YearSchedule.svelte)

**변경 전**  날짜와 참가비가 행마다 다른 위치에 놓여 대회를 비교하기 어려웠다.

**변경 후**  월을 누르면 해당 월의 대회로 좁혀진다. 달력으로 가는 링크는 따로 두었다. PC에서는 날짜, 대회, 지역, 참가비와 접수 상태를 열에 맞춘다.

[![연간 일정 PC와 모바일 비교. 왼쪽은 작업 전, 오른쪽은 작업 후](images/compare/03.png)](images/compare/03.png)

[PC 전](images/before/03-pc.png) · [PC 후](images/after/03-pc.png) · [모바일 전](images/before/03-mobile.png) · [모바일 후](images/after/03-mobile.png)

## 04  대회 상세

`/races/suwon-run` · [구현 파일](../../../web/src/routes/races/%5Bslug%5D/+page.svelte)

**변경 전**  참가비를 알아보려면 코스별 표로 이동해야 했다.

**변경 후**  요약 영역에서 참가비를 먼저 확인하고 넓어진 표에서 코스별 금액을 비교한다. 테스트 대회는 5km 20,000원과 10km 40,000원이다.

[![대회 상세 PC와 모바일 비교. 왼쪽은 작업 전, 오른쪽은 작업 후](images/compare/04.png)](images/compare/04.png)

[PC 전](images/before/04-pc.png) · [PC 후](images/after/04-pc.png) · [모바일 전](images/before/04-mobile.png) · [모바일 후](images/after/04-mobile.png)

## 05  대회 검색

`/races` · [구현 파일](../../../web/src/routes/races/+page.server.ts)

**변경 전**  처음 열면 전체 기간에서 개최일이 가장 늦은 대회가 먼저 나왔다.

**변경 후**  오늘 이후의 대회를 개최일이 가까운 순으로 보여 준다. 지난 대회는 전체 기간이나 개최월로 찾는다. 마감 임박만 선택하면 마감일순이다.

[![대회 검색 PC와 모바일 비교. 왼쪽은 작업 전, 오른쪽은 작업 후](images/compare/05.png)](images/compare/05.png)

[PC 전](images/before/05-pc.png) · [PC 후](images/after/05-pc.png) · [모바일 전](images/before/05-mobile.png) · [모바일 후](images/after/05-mobile.png)

## 06  커뮤니티

`/community` · [구현 파일](../../../web/src/routes/community/+page.svelte)

**변경 전**  다가오는 대회에 접수가 끝난 행사가 섞일 수 있었고 숫자 ID로 연결했다.

**변경 후**  접수 중인 대회를 정규 상세 주소로 연결한다. 사이드바에서 페이스 계산기와 구간표, 게시글 분류 안내를 찾을 수 있다.

[![커뮤니티 PC와 모바일 비교. 왼쪽은 작업 전, 오른쪽은 작업 후](images/compare/06.png)](images/compare/06.png)

[PC 전](images/before/06-pc.png) · [PC 후](images/after/06-pc.png) · [모바일 전](images/before/06-mobile.png) · [모바일 후](images/after/06-mobile.png)

## 07  마라톤

`/running` · [구현 파일](../../../web/src/lib/server/sport-landing.ts)

**변경 전**  첫 페이지를 개최일순으로만 잘라 뒤에 있는 접수 중 대회가 보이지 않을 수 있었다.

**변경 후**  접수 중인 대회를 별도로 조회해 다가오는 대회와 합친다. 중복을 제거하고 일정이 확인된 접수 중 대회를 우선해 보여 준다.

[![마라톤 PC와 모바일 비교. 왼쪽은 작업 전, 오른쪽은 작업 후](images/compare/07.png)](images/compare/07.png)

[PC 전](images/before/07-pc.png) · [PC 후](images/after/07-pc.png) · [모바일 전](images/before/07-mobile.png) · [모바일 후](images/after/07-mobile.png)

## 08  비회원 시즌

`/timeline` · [구현 파일](../../../web/src/routes/timeline/+page.svelte)

**변경 전**  처음부터 연도 이동 버튼이 노출돼 개인 시즌을 관리할 수 있는 것처럼 보였다.

**변경 후**  현재 시즌과 연간 일정 링크로 시작한다. 연도를 명시한 주소와 회원의 연도별 탐색 경로를 유지한다.

[![비회원 시즌 PC와 모바일 비교. 왼쪽은 작업 전, 오른쪽은 작업 후](images/compare/08.png)](images/compare/08.png)

[PC 전](images/before/08-pc.png) · [PC 후](images/after/08-pc.png) · [모바일 전](images/before/08-mobile.png) · [모바일 후](images/after/08-mobile.png)

## 09  러닝 도구

`/tools` · [구현 파일](../../../web/src/routes/tools/+page.svelte)

**변경 전**  페이스 계산기 옆이 비어 있었고 도구 목록에서 구간표를 찾기 어려웠다.

**변경 후**  페이스와 통과 시간을 입력 옆에서 확인한다. 구간표, 대회 비교, 기록 예측, VDOT, 훈련 플랜, 용어 사전을 여섯 카드로 정리했다.

[![러닝 도구 PC와 모바일 비교. 왼쪽은 작업 전, 오른쪽은 작업 후](images/compare/09.png)](images/compare/09.png)

[PC 전](images/before/09-pc.png) · [PC 후](images/after/09-pc.png) · [모바일 전](images/before/09-mobile.png) · [모바일 후](images/after/09-mobile.png)

## 10  공지사항

`/notice` · [구현 파일](../../../web/src/routes/notice/+page.svelte)

**변경 전**  공지 분류의 건수와 이벤트 진행 상태를 구별하기 어려웠다.

**변경 후**  분류와 이벤트 종료 상태를 별도 라벨로 표시한다. 목록 아래에 운영 공지, 정보 제보, 문의 경로를 두었다.

[![공지사항 PC와 모바일 비교. 왼쪽은 작업 전, 오른쪽은 작업 후](images/compare/10.png)](images/compare/10.png)

[PC 전](images/before/10-pc.png) · [PC 후](images/after/10-pc.png) · [모바일 전](images/before/10-mobile.png) · [모바일 후](images/after/10-mobile.png)

## 11  훈련 플랜

`/tools/training-plan` · [구현 파일](../../../web/src/routes/tools/training-plan/+page.svelte)

**변경 전**  주간 훈련을 세로로 읽으면서 요일별 운동을 비교해야 했다.

**변경 후**  넓은 화면에서 한 주를 가로로 비교하고 단계별 훈련 구성을 함께 살펴볼 수 있다.

[![훈련 플랜 PC와 모바일 비교. 왼쪽은 작업 전, 오른쪽은 작업 후](images/compare/11.png)](images/compare/11.png)

[PC 전](images/before/11-pc.png) · [PC 후](images/after/11-pc.png) · [모바일 전](images/before/11-mobile.png) · [모바일 후](images/after/11-mobile.png)

## 12  없는 페이지

`/not-found-example` · [구현 파일](../../../web/src/lib/components/ErrorScreen.svelte)

**변경 전**  검색과 홈으로 돌아가는 두 경로만 눈에 띄었다.

**변경 후**  기존 복구 동선에 대회 검색, 월간 일정, 커뮤니티, 러닝 도구 바로가기를 더했다. HTTP 404 응답을 유지한다.

[![없는 페이지 PC와 모바일 비교. 왼쪽은 작업 전, 오른쪽은 작업 후](images/compare/12.png)](images/compare/12.png)

[PC 전](images/before/12-pc.png) · [PC 후](images/after/12-pc.png) · [모바일 전](images/before/12-mobile.png) · [모바일 후](images/after/12-mobile.png)

## 13  이벤트 상세

`/notice/coffee-coupon-event` · [구현 파일](../../../web/src/routes/notice/coffee-coupon-event/+page.svelte)

**변경 전**  참여 안내와 본문에서 테두리와 제목 크기가 서로 달랐다.

**변경 후**  이벤트 제목과 소제목의 위계를 정리하고 참여 안내에도 공통 패널을 적용한다.

[![이벤트 상세 PC와 모바일 비교. 왼쪽은 작업 전, 오른쪽은 작업 후](images/compare/13.png)](images/compare/13.png)

[PC 전](images/before/13-pc.png) · [PC 후](images/after/13-pc.png) · [모바일 전](images/before/13-mobile.png) · [모바일 후](images/after/13-mobile.png)

## 14  구간표 만들기

`/tools/race-plan` · [구현 파일](../../../web/src/routes/tools/race-plan/+page.svelte)

**변경 전**  긴 대회 목록 전체를 스크롤해 코스를 찾았다.

**변경 후**  지역, 코스, 월과 이름으로 좁히고 12개씩 넘긴다. 조건을 바꾸면 첫 페이지로 돌아간다.

[![구간표 만들기 PC와 모바일 비교. 왼쪽은 작업 전, 오른쪽은 작업 후](images/compare/14.png)](images/compare/14.png)

[PC 전](images/before/14-pc.png) · [PC 후](images/after/14-pc.png) · [모바일 전](images/before/14-mobile.png) · [모바일 후](images/after/14-mobile.png)

## 15  트레일러닝

`/trail-running` · [구현 파일](../../../web/src/lib/components/sports/SportLanding.svelte)

**변경 전**  접수 마감 대회가 상단에 섞이고 임박 상태와 마감 상태가 혼동됐다.

**변경 후**  접수 가능한 대회를 먼저 보여 준다. 아직 신청할 수 있으면 ‘접수 중’과 마감까지 남은 일수를 함께 확인할 수 있다.

[![트레일러닝 PC와 모바일 비교. 왼쪽은 작업 전, 오른쪽은 작업 후](images/compare/15.png)](images/compare/15.png)

[PC 전](images/before/15-pc.png) · [PC 후](images/after/15-pc.png) · [모바일 전](images/before/15-mobile.png) · [모바일 후](images/after/15-mobile.png)

## 16  지난해 아카이브

`/races/year/2026` · [구현 파일](../../../web/src/lib/components/races/YearSchedule.svelte)

**변경 전**  지난 대회의 상세 행을 한 번에 그려 화면이 길어졌다.

**변경 후**  조건에 맞는 대회를 20개씩 넘겨 본다. 현재 페이지에서 빠진 대회의 링크도 서버가 생성한 HTML에서 찾을 수 있다.

[![지난해 아카이브 PC와 모바일 비교. 왼쪽은 작업 전, 오른쪽은 작업 후](images/compare/16.png)](images/compare/16.png)

[PC 전](images/before/16-pc.png) · [PC 후](images/after/16-pc.png) · [모바일 전](images/before/16-mobile.png) · [모바일 후](images/after/16-mobile.png)

## 17  서비스 소개

`/about` · [구현 파일](../../../web/src/routes/about/+page.svelte)

**변경 전**  지도 전환 등 실제 화면과 맞지 않는 기능 안내가 있었다.

**변경 후**  캘린더와 리스트, VDOT 계산기와 구간표 등 이용 가능한 기능을 설명한다.

[![서비스 소개 PC와 모바일 비교. 왼쪽은 작업 전, 오른쪽은 작업 후](images/compare/17.png)](images/compare/17.png)

[PC 전](images/before/17-pc.png) · [PC 후](images/after/17-pc.png) · [모바일 전](images/before/17-mobile.png) · [모바일 후](images/after/17-mobile.png)

## 18  게시글 상세

`/posts/37` · [구현 파일](../../../web/src/routes/posts/%5Bid%5D/+page.svelte)

**변경 전**  게시글을 읽은 뒤 이동할 수 있는 대회와 다른 글이 제한됐다.

**변경 후**  접수 중인 가까운 대회를 사이드바에서 정규 주소로 연결하고 현재 글을 다른 글 목록에서 제외한다.

[![게시글 상세 PC와 모바일 비교. 왼쪽은 작업 전, 오른쪽은 작업 후](images/compare/18.png)](images/compare/18.png)

[PC 전](images/before/18-pc.png) · [PC 후](images/after/18-pc.png) · [모바일 전](images/before/18-mobile.png) · [모바일 후](images/after/18-mobile.png)
