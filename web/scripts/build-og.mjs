// Run npm run build:og after changing the social artwork or the light palette.
import { readFile, writeFile } from 'node:fs/promises';
import { createRenderer } from '../src/lib/og/render.ts';

const src = new URL('../src/lib/', import.meta.url);
const asset = name => readFile(new URL(name, src), 'utf8');
const font = async name => (await readFile(new URL('og/fonts/Pretendard-' + name + '.otf', src))).buffer;
const render = createRenderer(await asset('styles/eh-tokens.css'), {
	logo: await asset('../../static/brand/endurohub-logo-color.svg'),
	calendar: await asset('og/art/calendar.svg'),
	running: await asset('og/art/runner.svg'),
	trail_running: await asset('og/art/trail.svg'),
	triathlon: await asset('og/art/triathlon.svg'),
	cycling: await asset('og/art/cycling.svg'),
	swimming: await asset('og/art/swimming.svg')
}, await font('Regular'), await font('Bold'));

const cards = [
	['image', 'home', '전국 대회', '캘린더', '마라톤부터 철인3종까지'],
	['running', 'running', '마라톤', '대회 일정', '5km부터 풀코스까지'],
	['trail-running', 'trail_running', '트레일러닝', '대회 일정', '지역별 코스와 접수 정보'],
	['cycling', 'cycling', '자전거', '대회 일정', '그란폰도부터 업힐까지'],
	['swimming', 'swimming', '수영', '대회 일정', '실내 수영부터 오픈워터까지'],
	['triathlon', 'triathlon', '철인3종', '대회 일정', '스프린트부터 장거리까지'],
	['calendar', 'calendar', '월별 대회', '캘린더', '날짜와 종목으로 찾기'],
	...[2025, 2026, 2027, 2028].map(year => ['schedule-' + year, 'calendar', year + '년', '대회 일정', '개최지와 코스, 참가비']),
	['search', 'search', '전국 대회', '검색', '종목과 지역, 거리로 찾기'],
	['compare', 'compare', '관심 대회', '비교하기', '일정과 코스, 참가비를 한눈에'],
	['community', 'community', '엔듀로허브', '커뮤니티', '대회 후기와 훈련 이야기'],
	['notice', 'notice', '엔듀로허브', '공지사항', '서비스 소식과 이벤트 안내'],
	['timeline', 'timeline', '나의 시즌', '타임라인', '관심 대회부터 완주 기록까지'],
	['tools', 'tools', '러닝', '도구 모음', '페이스 계산부터 훈련 계획까지'],
	['pace-calculator', 'watch', '마라톤', '페이스 계산기', '목표 시간에 맞춘 구간별 페이스'],
	['vo2max', 'gauge', '러닝 기록', 'VDOT 계산기', '거리별 동등 기록 비교'],
	['race-predictor', 'predictor', '마라톤', '기록 예측기', '내 기록으로 보는 예상 완주 시간'],
	['training-plan', 'plan', '마라톤', '훈련 플랜', '주차별로 보는 16주 훈련 예시'],
	['running-terms', 'terms', '러닝', '용어 사전', '페이스부터 인터벌까지']
];

const sports = new Set(['home', 'running', 'cycling', 'swimming', 'triathlon', 'trail_running']);
for (const [slug, key, first, second, subtitle] of cards) {
	const scene = !sports.has(key)
		? { scene: 'menu', illustration: await asset('og/art/' + key + '.svg') }
		: { scene: key };
	const png = await render({ ...scene, headline: [first, second], subtitle });
	await writeFile(new URL('../static/images/og-' + slug + '.png', import.meta.url), png);
}
console.log('Generated ' + cards.length + ' EnduroHub share images (1200 × 630).');

if (process.argv.includes('--blog')) {
	const blog = await render({ scene: 'home', headline: ['엔듀로허브', '블로그'], subtitle: '대회 후기와 일정, 훈련 팁' });
	await writeFile(new URL('../../wordpress/endurohub-blog/assets/brand/og-blog.png', import.meta.url), blog);
}
