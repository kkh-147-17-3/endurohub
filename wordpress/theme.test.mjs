import {test} from 'node:test';
import {readFileSync} from 'node:fs';
import assert from 'node:assert/strict';
const theme = file => readFileSync(new URL('./endurohub-blog/'+file,import.meta.url),'utf8');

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
