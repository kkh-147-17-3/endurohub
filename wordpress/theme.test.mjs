import {test} from 'node:test';
import {runInNewContext} from 'node:vm';
import {existsSync,readFileSync} from 'node:fs';
import assert from 'node:assert/strict';
const theme = file => readFileSync(new URL('./endurohub-blog/'+file,import.meta.url),'utf8');
test('블로그 헤더와 푸터가 공식 로고를 사용하고 기존 링크를 유지한다', () => {
  for (const [part, url] of [['header', '/'], ['footer', 'https://www.endurohub.kr/']]) {
    const html = theme('parts/'+part+'.html');
    assert.ok(html.includes('class="eh-brand"') && html.includes('href="'+url+'">EnduroHub'));
  }
  assert.equal(theme('assets/brand/endurohub-logo-color.svg'),
    readFileSync(new URL('../brand/SVG/endurohub-logo-color.svg', import.meta.url), 'utf8'));
});
test('블로그 공유 카드와 사이트 아이콘은 테마에 함께 설치된다', () => {
  for (const [name, width, height] of [['og-blog', 1200, 630], ['apple-touch-icon', 180, 180],
      ...[32,192,512].map(size=>['favicon-'+size, size, size])]) {
    const png = readFileSync(new URL('./endurohub-blog/assets/brand/'+name+'.png', import.meta.url));
    assert.deepEqual([png.readUInt32BE(16), png.readUInt32BE(20)], [width, height], name);
  }
  assert.equal(theme('assets/brand/favicon.svg'),
    readFileSync(new URL('../brand/SVG/endurohub-symbol-color.svg', import.meta.url), 'utf8'));
});
test('헤더 로고·메뉴·대회 찾기는 같은 행 높이와 수직 중심을 사용한다', () => {
  const css = JSON.parse(theme('theme.json')).styles.css;
  for (const selector of ['.eh-bar .eh-brand a', '.eh-links a', '.eh-bar .eh-cta a']) {
    const rule = css.split(selector+' {')[1]?.split('}')[0] ?? '';
    assert.match(rule, /display:\s*(inline-)?flex\b/, selector);
    assert.match(rule, /align-items:\s*center\b/, selector);
    assert.match(rule, /min-height:\s*40px\b/, selector);
    assert.match(rule, /line-height:\s*1(?:;|$|\s)/, selector);
  }
  assert.doesNotMatch(css, /\.eh-links a\s*\{[^}]*margin-bottom:/);
});
test('워드프레스 기본 아이콘 스타일이 돋보기의 내부를 덮지 않는다', () => {
  const css = JSON.parse(theme('theme.json')).styles.css;
  assert.ok(css.match(/\.eh-bar \.eh-search-toggle svg\s*\{[^}]*fill:\s*none/));
});
test('검색 결과에는 검색 조건, 소형 썸네일, 페이지 이동, 빈 상태가 있다', () => {
  const page = theme('templates/search.html');
  assert.ok(page.includes('eh-result-search') && !page.includes('글 목록'));
  assert.equal(page.match(/<!-- wp:search /g)?.length,1);
  assert.ok(page.includes('wp:query-no-results') && page.includes('wp:query-pagination-numbers'));
  assert.ok(page.includes('"inherit":true') && page.includes('eh-result-list'));
  const css = JSON.parse(theme('theme.json')).styles.css;
  assert.match(css,/\.eh-result-list .wp-block-post:has\(figure\)[^{]*\{[^}]*minmax\(0,1fr\)/);
  assert.ok(css.includes('.eh-result-list .wp-block-post-excerpt { display:none'));
});
test('돋보기는 검색 대화상자를 열고 결과에서는 같은 입력란에 초점을 보낸다', () => {
  const header = theme('parts/header.html');
  assert.ok(header.includes('eh-header-search'));
  assert.ok(!header.includes('"buttonPosition":"button-only"'));
  const code = theme('assets/search.js');
  const events = {};
  const calls = [];
  const button = {addEventListener:(name,fn)=>events[name]=fn,focus:()=>calls.push('back')};
  const field = {focus:()=>calls.push('focus'),select:()=>calls.push('select')};
  const dialog = {showModal:()=>calls.push('open'),close:()=>calls.push('close'),
    addEventListener:(k,fn)=>events['dialog-'+k]=fn,querySelector:()=>field};
  const run = modal=>runInNewContext(code,{document:{
    querySelector:s=>s==='.eh-search-toggle'?button:s==='#eh-search-panel'?modal:field,
    querySelectorAll:()=>[],
  }});
  run(dialog);
  events.click({preventDefault(){}});
  assert.deepEqual(calls,['open','focus']);
  events['dialog-close']();
  assert.equal(calls.pop(),'back');
  calls.length=0;
  run(null);
  events.click({preventDefault(){}});
  assert.deepEqual(calls,['focus','select']);
});
test('헤더는 마우스 오버, 키보드 초점, 현재 메뉴를 구분한다', () => {
  const css = JSON.parse(theme('theme.json')).styles.css;
  assert.ok(!css.includes('.eh-bar a:hover,'));
  assert.match(css,/\.eh-bar :is\(a,button\):focus-visible\s*\{[^}]*outline:\s*2px/);
  assert.match(css,/\.eh-links a:hover\s*\{[^}]*background:/);
  assert.ok(css.includes('.eh-links a[aria-current]::after'));
  assert.ok(!theme('assets/review.css').includes('.eh-links a[href'));
});
test('상세 후기의 PC 목차와 모바일 가로 목차가 현재 구간을 안내한다', () => {
  const css = theme('assets/review.css');
  assert.match(css, /\.reading aside\s*\{position:sticky/);
  assert.match(css, /@media\(max-width:960px\)[\s\S]*\.jump\s*\{display:flex/);
  const js = theme('assets/review.js');
  assert.match(js, /aria-current/);
  assert.match(js, /addEventListener\('scroll'/);
});
test('기본 블록으로 작성한 후기의 긴 목차와 이미지가 없는 헤더도 화면 안에 들어간다', () => {
  const css = theme('assets/review.css');
  assert.ok(css.includes('.intro:not(:has(figure))'));
  assert.match(css, /\.jump\s*\{[^}]*overflow-x:\s*auto/);
  assert.ok(css.includes('counter-increment:chapter'));
  assert.ok(css.includes('.eh-prose :is(img,video,iframe)'));
});
test('워드프레스에서 선택형 대회 정보를 편집하고 일반 글 저장과 자동 저장은 구분한다', () => {
  const php = theme('review.php');
  assert.match(php, /add_meta_box\('eh-review-facts'/);
  for (const field of ['date', 'place', 'distance', 'sport']) assert.ok(php.includes('_eh_review_'+field));
  for (const sport of ['running','trail_running','cycling','swimming','triathlon']) assert.ok(php.includes(sport));
  for (const guard of ['wp_verify_nonce','wp_is_post_autosave','wp_is_post_revision','current_user_can']) assert.ok(php.includes(guard));
});
test('한글 앵커를 지정한 후기에서도 현재 소제목을 표시한다', () => {
  let active;
  const ids = ['출발', '도착'];
  const links = ids.map(id => ({
    getAttribute: () => '#'+id, hash: '#'+encodeURIComponent(id),
    setAttribute: () => { active = id; }, removeAttribute: () => {},
  }));
  runInNewContext(theme('assets/review.js'), {
    window: {innerHeight:800, scrollY:1200}, addEventListener() {},
    document: {
      querySelectorAll:()=>links, documentElement:{scrollHeight:3000},
      getElementById: id=>ids.includes(id) ? {getBoundingClientRect:()=>({top:100})} : null,
    },
  });
  assert.equal(active,'도착');
});
test('검색 버튼은 아이콘을 텍스트 기준선 대신 세로 중앙에 둔다', () => {
  const css = JSON.parse(theme('theme.json')).styles.css;
  const rules = css.match(/\.eh-bar \.wp-block-search__button\s*\{([^}]+)\}/)?.[1];
  assert.match(rules, /display:\s*inline-flex/);
  assert.match(rules, /align-items:\s*center/);
  assert.match(rules, /justify-content:\s*center/);
  assert.match(css, /\.eh-bar \.wp-block-search__button svg\s*\{[^}]*display:\s*block/);
});

test('헤더의 대회 찾기는 본 사이트의 접수 중인 대회로 연결된다', () => {
  const header = theme('parts/header.html');
  const link = header.match(/href="(https:\/\/www\.endurohub\.kr\/races[^"]*)"/);
  assert.ok(link, '대회 검색 링크가 필요합니다');
  const url = new URL(link[1].replaceAll('&amp;', '&'));
  assert.equal(url.searchParams.get('status'),'registration_open');
  assert.equal(url.searchParams.get('period'),'upcoming');
});
test('블로그 메뉴는 운영 사이트의 세 카테고리와 글 검색을 제공한다', () => {
  const header = theme('parts/header.html');
  for (const slug of ['race-review','race-schedule','training-tips']) {
    assert.ok(header.includes('/category/'+slug+'/'),slug);
  }
  assert.match(header,/<!-- wp:search /);
});
test('정적 첫 화면에서도 대표 글 한 편과 다음 세 글의 특성 이미지가 표시된다', () => {
  const home = theme('templates/front-page.html');
  const queries = [...home.matchAll(/<!-- wp:query (.+?) -->/g)].map(m=>JSON.parse(m[1]).query);
  assert.deepEqual(queries.map(({perPage,offset})=>[perPage,offset]),[[1,0],[3,1]]);
  assert.equal((home.match(/<!-- wp:post-featured-image /g) || []).length,2);
  assert.equal((home.match(/<!-- wp:post-title /g) || []).length,2);
});
test('편집기와 공개 화면에 배포할 스타일이 CSS 원본과 일치한다', () => {
  const css = readFileSync(new URL('./blocks.css',import.meta.url),'utf8');
  assert.equal(JSON.parse(theme('theme.json')).styles.css, css.trim().replaceAll('\r\n','\n'));
});
const sports = ['running','trail_running','cycling','swimming','triathlon'];
test('대회 후기는 카테고리 순서와 페이지 이동을 유지하고 사진, 원제, 발행일로 목록을 구성한다', () => {
  const file = 'templates/category-race-review.html';
  const page = theme(existsSync(new URL('./endurohub-blog/'+file,import.meta.url)) ? file : 'templates/archive.html');
  const query = JSON.parse(page.match(/<!-- wp:query (.+?) -->/)[1]).query;
  assert.equal(query.inherit, true);
  const item = page.split('<!-- wp:post-template -->')[1].split('<!-- /wp:post-template -->')[0];
  assert.match(item, /wp:post-featured-image .*"isLink":true/);
  assert.match(item, /wp:post-title .*"isLink":true/);
  assert.match(item, /wp:post-date /);
  assert.doesNotMatch(item, /wp:post-terms|wp:post-excerpt|eh-home-text/);
  for (const block of ['query-pagination-previous','query-pagination-numbers','query-pagination-next','query-no-results']) {
    assert.ok(page.includes('<!-- wp:'+block+' '),block);
  }
});
test('모든 후기에 썸네일 열을 두고 PC 첫 두 편만 대형 사진으로 배치한다', () => {
  const css = JSON.parse(theme('theme.json')).styles.css.split('/* Race reviews')[1];
  const [desktop,mobile] = css.split('@media(max-width:760px)');
  assert.doesNotMatch(css, /figure[^{]*\{[^}]*display:\s*none/);
  assert.match(desktop, /\.eh-review-list \.wp-block-post:has\(figure\) \{ grid-template-columns:\d+px minmax\(0,1fr\) auto/);
  assert.match(desktop, /@media\(min-width:761px\)[\s\S]*> li:nth-child\(-n\+2\) \{\s*grid-column:span 1/);
  assert.match(mobile, /\.eh-review-list \.wp-block-post:has\(figure\) \{ grid-template-columns:minmax\(0,1fr\) min\(/);
});
test('모바일 후기 전체는 같은 크기의 사진을 오른쪽에 두고 글의 왼쪽 시작점을 맞춘다', () => {
  const rules = JSON.parse(theme('theme.json')).styles.css.split('/* Race reviews')[1].split('@media(max-width:760px)')[1];
  assert.doesNotMatch(rules, /:first-child/);
  assert.match(rules, /\.eh-review-list figure\s*\{[^}]*grid-column:2;[^}]*grid-row:1\s*\/\s*3/);
  assert.match(rules, /\.eh-review-list figure img\s*\{[^}]*aspect-ratio:4\/3/);
});
test('후기 목록 제목만 모바일에서 짧은 제목으로 전환한다', () => {
  const page = theme('templates/category-race-review.html');
  assert.match(page, /wp:post-title .*"className":"eh-review-title"/);
  const [desktop,mobile] = JSON.parse(theme('theme.json')).styles.css.split('/* Race reviews')[1].split('@media(max-width:760px)');
  assert.match(desktop, /\.eh-review-list \.mobile-title \{ display:none/);
  assert.match(mobile, /\.eh-review-list \.mobile-title \{ display:inline/);
  assert.match(mobile, /\.eh-review-list \.full-title \{ display:none/);
});
test('글 편집기와 REST에서 동일한 홈 문구 두 필드를 권한 확인 후 저장한다', () => {
  const php = theme('functions.php');
  assert.ok(php.includes("register_post_meta('post'"),'post meta registration');
  for (const key of ['_eh_home_title','_eh_home_excerpt']) assert.ok(php.includes(key));
  for (const item of ['show_in_rest','sanitize_text_field','edit_post','wp_verify_nonce','add_meta_box','update_post_meta','delete_post_meta']) {
    assert.ok(php.includes(item), item);
  }
});
test('홈 전용 문구는 첫 화면의 제목 두 곳과 대표 글 요약에만 지정한다', () => {
  const home = theme('templates/front-page.html');
  for (const [block, count] of [['post-title',2],['post-excerpt',1]]) {
    const markers = [...home.matchAll(new RegExp('<!-- wp:'+block+' (.+?) /-->','g'))];
    assert.equal(markers.filter(m=>JSON.parse(m[1]).className==='eh-home-text').length,count,block);
  }
  for (const name of ['single','archive','search']) assert.ok(!theme('templates/'+name+'.html').includes('eh-home-text'));
  const php = theme('functions.php');
  assert.ok(php.includes('render_block_core/post-title') && php.includes('render_block_core/post-excerpt'));
  assert.doesNotMatch(php,/add_filter\(\s*['"]the_title['"]/);
});
test('홈 하단에서 접수 중인 전체 대회와 종목별 대회로 바로 이동한다', () => {
  const page = theme('templates/front-page.html');
  const strip = page.split('class="alignwide race-strip"')[1]?.split('</section>')[0] ?? '';
  const links = [...strip.matchAll(/href="([^"]+)"/g)].map(m=>new URL(m[1].replaceAll('&amp;', '&')));
  assert.deepEqual(links.map(url=>url.searchParams.get('sport')), [...sports,null]);
  for (const url of links) {
    assert.equal(url.origin+url.pathname,'https://www.endurohub.kr/races');
    assert.equal(url.searchParams.get('status'),'registration_open');
    assert.equal(url.searchParams.get('period'),'upcoming');
  }
});
test('일정의 다섯 종목은 각각 본 서비스의 해당 종목 검색으로 연결된다', () => {
  const page = theme('templates/category-race-schedule.html');
  const links = [...page.matchAll(/href="(https:\/\/www\.endurohub\.kr\/races[^"]*)"/g)]
    .map(match => new URL(match[1].replaceAll('&amp;', '&')));
  assert.deepEqual(links.map(url=>url.searchParams.get('sport')).filter(Boolean),sports);
  const open = links.find(url=>url.searchParams.has('status'));
  assert.equal(open.searchParams.get('status'),'registration_open');
  assert.equal(open.searchParams.get('period'),'upcoming');
});
test('훈련 팁은 다섯 종목별 글과 전체 목록을 선택할 수 있다', () => {
  const page = theme('templates/category-training-tips.html');
  assert.match(page,/\[eh_training\]/);
  const php = theme('functions.php');
  for (const sport of sports) assert.ok(php.includes("'"+sport+"'"),sport);
  assert.match(php,/get_the_tags/);
  assert.match(php,/전체/);
});
test('월별 글은 발행일 대신 제목의 연월을 사용하고 연도 선택을 제공한다', () => {
  const page = theme('templates/category-race-schedule.html');
  assert.match(page,/\[eh_schedule\]/);
  const php = theme('functions.php');
  assert.match(php,/name="race_year"/);
  assert.match(php,/월별 대회 모아보기/);
  assert.match(php,/get_the_title/);
  assert.doesNotMatch(php,/get_the_date/);
});
test('제목과 긴 본문, 월별 숫자에 사용할 글꼴을 테마에서 제공한다', () => {
  const settings = JSON.parse(theme('theme.json')).settings.typography;
  const families = settings.fontFamilies.map(item => item.slug);
  assert.deepEqual(families, ['sans','figures']);
  assert.equal(JSON.parse(theme('theme.json')).styles.typography.fontFamily,'var:preset|font-family|sans');
  assert.doesNotMatch(theme('theme.json'), /font-family--serif/);
  const fonts = theme('assets/fonts/fonts.css');
  assert.doesNotMatch(fonts,/Noto Serif KR/);
  for (const family of ['Pretendard Variable','Barlow Condensed']) {
    assert.ok(fonts.includes(family));
  }
  for (const match of fonts.matchAll(/url\(([^)]+)\)/g)) {
    assert.ok(theme('assets/fonts/'+match[1]).length);
  }
  assert.match(theme('functions.php'),/enqueue_block_assets/);
});
