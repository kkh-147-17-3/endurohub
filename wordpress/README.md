# 엔듀로허브 블로그

[PC 시안](desktop.png) · [모바일 시안](mobile.png) · [화면 너비에 따라 시안 보기](preview.html) · [설치용 ZIP](endurohub-blog.zip)

## 적용 범위

blog.endurohub.kr 루트에 설치된 워드프레스용 독립 블록 테마다. 활성화하면 기존 Kadence 테마가 교체된다. 기존 테마에 저장된 레이아웃, 메뉴, 위젯 설정은 자동으로 옮겨지지 않는다. 운영 사이트의 글이나 이미지를 변경하거나 외부에서 불러오는 설치 스크립트는 없다.

1. 스테이징에서 외모 → 테마 → 새 테마 추가 → 테마 업로드로 endurohub-blog.zip을 설치한다. 워드프레스 6.9에서 확인했다.
2. 활성화 후 외모 → 편집기 → 템플릿에서 첫 화면과 글을 확인한다. 기존 정적 홈의 본문 대신 블록 테마의 첫 화면 템플릿을 사용한다. 기본은 다크이고 사이트 스타일에서 라이트를 선택할 수 있다.
3. 최신 글 4개에 특성 이미지와 이미지 대체 텍스트를 등록한다. 첫 글은 요약도 입력하면 좋다. 글 본문 안의 사진만으로는 특성 이미지가 설정되지 않는다. 이미지가 없으면 제목과 글 정보만 나온다. 시안용 예시 사진과 문구는 테마에 포함하지 않았다.
4. 글 검색, 전체 보기, 기존 카테고리 링크, 플러그인 블록과 댓글을 점검한다. 현재 블로그의 카테고리 주소는 /category/race-review/, /category/race-schedule/, /category/training-tips/다. 다른 주소를 쓰면 편집기의 머리글에서 바꾼다.
5. 확인이 끝난 뒤 운영 환경에 설치한다. 이전 화면으로 되돌리려면 기존 Kadence를 다시 활성화한다.

## 카테고리 운영

- 대회 일정에는 제목을 ‘2026년 4월 대회 총정리’처럼 연도와 월로 시작하는 글을 등록한다. 발행일과 관계없이 해당 월에 표시된다. 기본은 등록된 가장 최근 연도다. 연월이 없는 글은 ‘다른 대회 일정’에 표시된다. 종목 버튼은 본 사이트의 예정 대회 검색으로, 초록 버튼은 접수 중인 전체 대회로 연결된다.
- 훈련 팁 글에는 워드프레스 태그 이름으로 마라톤, 트레일러닝, 사이클, 수영, 철인3종 중 해당하는 종목을 지정한다. 여러 종목도 가능하다. 태그 없는 글은 전체에서만 보인다. 첫 두 글은 발행일이 가장 최근인 글이다. 실제 글과 특성 이미지가 있어야 각 종목의 사진이 나온다.
- 카테고리별 템플릿에서 일정과 훈련 팁의 목록은 각각 [eh_schedule], [eh_training] 단축코드를 사용한다. 기존 대회 후기에는 공통 목록을 사용한다.

## 레이아웃

- 첫 화면은 워드프레스 쿼리 반복문 두 개로 구성한다. 발행일 내림차순으로 첫 글을 크게, 다음 세 글을 목록으로 보여준다. 상단 고정 우선순위는 적용하지 않는다. 전체 보기는 워드프레스에서 발행된 글을 검색하는 목록으로 연결한다.
- 801px 이상에서는 대표 사진 왼쪽, 설명 오른쪽, 하단 세 열이다. 800px 이하에서는 대표 사진을 위로 보내고 최신 글을 작은 사진과 제목이 있는 세로 목록으로 바꾼다. 본 사이트로 가는 버튼은 모바일에서 '대회 찾기'로 줄이고 접수 중인 대회 필터를 유지한다.
- 대표 이미지는 약 2.15:1, 목록 이미지는 약 16:9로 잘린다. 주 피사체를 중앙에 두고 사진 자체에는 제목을 넣지 않는 편이 좋다.
- [본문 미리보기](typography.html)에서 제목과 본문의 굵기를 확인할 수 있다. 제목, 메뉴, 목록, 본문은 Pretendard Variable을 사용한다. 본문은 400, 인용은 600, 제목은 700~800으로 설정했다. 월별 일정의 숫자는 Barlow Condensed 600을 사용한다. 본문에 편집기에서 지정한 글꼴이 있으면 해당 설정을 우선한다.
- 글꼴은 테마의 assets/fonts 폴더에서 불러온다. 한글은 필요한 문자 범위만 브라우저가 내려받는다. Pretendard 1.3.9, @fontsource/barlow-condensed 5.3.1의 라이선스 파일을 함께 제공한다.
- 본문 폭 720px, 넓은 영역 1088px, 좌우 여백 16–24px, 이미지 모서리 12px, 버튼 8px이다. 제목과 링크, 버튼은 웹의 ink-900, signal-700, signal-600을 사용한다.

## 유지보수

[웹 토큰](../web/src/lib/styles/eh-tokens.css)을 참조해 theme.json과 styles/light.json을 관리한다. blocks.css는 theme.json의 styles.css와 일치해야 한다. 저장소 루트에서 PowerShell 7로 다음 명령을 실행한다.

~~~powershell
$config = Get-Content -Raw wordpress/endurohub-blog/theme.json | ConvertFrom-Json
$config.styles.css = (Get-Content -Raw wordpress/blocks.css).Trim().Replace("`r`n","`n")
$config | ConvertTo-Json -Depth 50 | Set-Content -Encoding utf8 wordpress/endurohub-blog/theme.json
node --test wordpress/theme.test.mjs
Compress-Archive -Path wordpress/endurohub-blog -DestinationPath wordpress/endurohub-blog.zip -Force
~~~
