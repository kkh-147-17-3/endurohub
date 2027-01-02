import assert from 'node:assert/strict';
import { before, after, test } from 'node:test';
import { kstTodayStr } from '../src/lib/date.ts';
import { COFFEE_EVENT, coffeeEventPhase } from '../src/routes/notice/notices.ts';
import { startToolsServer } from './support/tools-server.mjs';

const notice = { id: 1, href: COFFEE_EVENT.href, title: '커피 쿠폰', category: 'event', date: '2026·09·03' };
const today = kstTodayStr();
const year = Number(today.slice(0, 4));
const queries = [];
let server;
before(async () => {
    server = await startToolsServer({ respond(req, res, { path, token }) {
        let payload;
        if (path === '/api/v1/races/') {
            const query = new URL(req.url, 'http://fixture.local').searchParams;
            queries.push(query);
            const race = { raceDate: today, sport: 'running', sportLabel: '마라톤', distances: [] };
            const results = query.has('month_from')
                ? [{ ...race, id: 7, slug: 'last', title: '지난 시즌', status: 'finished', raceDate: (year - 1) + '-02-01' }]
                : [
                    { ...race, id: 1, slug: 'closed', title: '마감된 대회', status: 'registration_closed' },
                    { ...race, id: 2, slug: 'check', title: '확인 필요 대회', status: 'registration_open', scheduleUnderReview: true },
                    { ...race, id: 3, slug: 'open', title: '새해 대회', status: 'registration_open', raceDate: (year + 1) + '-01-01' },
                ];
            payload = { results, count: results.length };
        } else if (path === '/api/v1/me/season/') {
            const selected = Number(new URL(req.url, 'http://fixture.local').searchParams.get('year'));
            const race = { sport: 'running', sportLabel: '마라톤', distances: [], raceDate: today,
                registrationEnd: today, status: 'registration_open', userStatus: 'maybe', mainGoal: true };
            const races = selected === year ? [
                { ...race, slug: 'cancelled', title: '취소된 목표', status: 'cancelled', userStatus: 'confirmed_going' },
                { ...race, slug: 'review', title: '검토 중인 목표', scheduleUnderReview: true, region: '검증 전 장소' }
            ] : [
                { ...race, slug: 'saved', title: '기록 있는 대회', scheduleUnderReview: true, userStatus: 'logged',
                    raceDate: selected + '-03-15', loggedCode: '10K', note: '첫 완주', result: { time: '52:30', pace: '', pb: true } },
                { ...race, slug: 'past-cancelled', title: '지난 취소 대회', status: 'cancelled',
                    raceDate: selected + '-03-16', userStatus: 'unknown' }
            ];
            if (token === 'mixed') races.push({ ...race, slug: 'normal', title: '정상 일정', mainGoal: false });
            payload = { year: selected, races };
        } else if (path === '/api/v1/posts/') {
            const post = { createdAt: '2026-09-10T00:00:00Z', nickname: '러너', commentCount: 0, category: 'question' };
            payload = { count: 2, results: [
                { ...post, id: 1, title: '출발 장소 문의', contentText: '위치가 궁금해요' },
                { ...post, id: 2, title: '마라톤 참가', category: 'race_review', commentCount: 4, contentText: '후기 본문' }
            ] };
        } else if (path === '/api/v1/notices/') {
            payload = { counts: { all: 2, notice: 0, racenews: 0, event: 2 }, data: [
                notice, { ...notice, id: 2, href: null, title: '일정 미정 행사' }
            ] };
        } else if (path === '/api/v1/notices/by-slug/coffee-coupon-event/') {
            payload = { notice: { ...notice, comments: [], commentCount: 0 } };
        } else if (path === '/api/v1/rewards/coffee-coupon-event/status/') {
            if (token === 'no-status') {
                res.writeHead(503).end('{}');
                return true;
            }
            const empty = { count: 0, completed: false };
            payload = { completed: false, review: empty, record: empty };
        } else return false;
        res.end(JSON.stringify(payload));
        return true;
    } });
});
after(async () => { await server?.close(); });

async function render(path, token) {
    const headers = token ? { cookie: 'auth_token=' + token } : {};
    const response = await fetch(server.baseUrl + path, { headers });
    assert.equal(response.status, 200, path);
    return (await response.text()).replace(/<script\b[^>]*>[\s\S]*?<\/script>/g, '').replace(/<!--[\s\S]*?-->/g, '');
}

test('guest season filters before pagination and keeps prior years browseable', async () => {
    const html = await render('/timeline');
    assert.equal(queries.at(-1).get('status'), 'registration_open');
    assert.equal(queries.at(-1).has('month_to'), false);
    assert.match(html, /새해 대회/);
    assert.match(html, /지금 접수 중인 대회/);
    assert.match(html, new RegExp(year + ' 시즌'));
    assert.doesNotMatch(html, /선택 연도와 관계없이 표시|aria-label="시즌 선택"/);
    assert.doesNotMatch(html, /마감된 대회|확인 필요 대회/);
    assert.match(html, /href="\/races\?status=registration_open"/);
    const previous = await render('/timeline?year=' + (year - 1));
    assert.match(previous, /지난 시즌/);
    assert.doesNotMatch(previous, /선택 연도와 관계없이 표시/);
    assert.equal(queries.at(-1).has('status'), false);
    assert.equal(queries.at(-1).get('month_to'), (year - 1) + '-12');
});

test('saved cancelled and unverified races are separate from dates, deadlines and goals', async () => {
    const html = await render('/timeline', 'personal');
    assert.match(html, /취소된 목표[\s\S]*?대회 취소/);
    assert.match(html, /검토 중인 목표[\s\S]*?일정 확인 필요/);
    assert.doesNotMatch(html, /검증 전 장소|접수 마감|참가 예정|관심으로|D-\d|기록 입력|race-pin |mnode /);
    assert.match(html, /다음 대회<\/span>\s*<span[^>]+>—/);
    assert.match(html, /메인 목표<\/span>\s*<span[^>]+>—/);

    const mixed = await render('/timeline', 'mixed');
    assert.match(mixed, /다음 대회<\/span>\s*<span[^>]+>D-0/);
    assert.match(mixed, /정상 일정[\s\S]+?접수 마감/);
    assert.equal(mixed.match(/참가 예정으로/g)?.length, 1);
    assert.doesNotMatch(mixed.split('취소되거나 일정 확인이 필요한 대회')[1].split('</section>')[0], /참가 예정|관심으로|접수 마감|D-\d/);
});

test('an archived race with a schedule issue keeps its result and note without prompting for new entries', async () => {
    const html = await render('/timeline?year=' + (year - 1), 'personal');
    assert.match(html, /기록 있는 대회[\s\S]*?10K[\s\S]*?52:30[\s\S]*?첫 완주[\s\S]*?일정 확인 필요[\s\S]*?기록 수정/);
    assert.match(html, /완주 기록<\/span>\s*<span[^>]+>1/);
    assert.match(html, /지난 취소 대회[\s\S]*?대회 취소/);
    assert.doesNotMatch(html, /기록 대기|기록 남기기|기록 입력/);
});

test('every page starts with a link past the menu to its main content', async () => {
    const html = await render('/timeline');
    const first = html.split('<body')[1].match(/<a\b[^>]*>[^<]*/)[0];
    assert.match(first, /href="#main-content"[^>]*>본문으로 건너뛰기/);
    assert.match(html, /<main\b(?=[^>]*id="main-content")(?=[^>]*tabindex="-1")/);
});

test('the site uses one name for cycling', async () => {
    const html = await render('/timeline');
    assert.match(html.split('<footer')[1], /자전거/);
    assert.doesNotMatch(html, /사이클/);
});

test('public lists highlight the entire interactive row without shifting its content', {
    skip: !process.env.PLAYWRIGHT_MODULE,
}, async t => {
    const { chromium } = await import(process.env.PLAYWRIGHT_MODULE);
    const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE_PATH });
    t.after(() => browser.close());
    const page = await browser.newPage({ reducedMotion: 'reduce', colorScheme: 'dark' });
    await page.route('**/*', route => new URL(route.request().url()).origin === server.baseUrl
        ? route.continue() : route.abort());
    for (const [path, selector] of [
        ['/notice', '.notice-row'], ['/community', '.post-row'],
        ['/tools', '.tool-list a'], ['/running-terms', '.term-row']
    ]) {
        await page.goto(server.baseUrl + path);
        const row = page.locator(selector).first();
        await row.scrollIntoViewIfNeeded();
        const before = await row.boundingBox();
        await row.hover({ position: { x: before.width - 10, y: before.height / 2 } });
        await row.evaluate(async el => {
            for (let i = 0; i < 30 && getComputedStyle(el).backgroundColor !== 'rgb(38, 42, 40)'; i++) {
                await new Promise(requestAnimationFrame);
            }
        });
        const style = await row.evaluate(el => {
            const css = getComputedStyle(el);
            return [css.backgroundColor, css.borderRadius, css.paddingLeft, css.paddingRight];
        });
        assert.deepEqual(style, path === '/tools' ? ['rgb(38, 42, 40)', '12px', '16px', '16px'] : ['rgb(38, 42, 40)', '8px', '8px', '8px'], path);
        assert.deepEqual(await row.boundingBox(), before);
    }
});

test('community presents dates, pending questions and reply counts before excerpts', async () => {
    const html = await render('/community');
    assert.match(html, /출발 장소 문의[\s\S]+?<time [\s\S]+?답변 대기[\s\S]+?위치가 궁금해요/);
    assert.match(html, /마라톤 참가[\s\S]+?댓글 4[\s\S]+?후기 본문/);
    assert.equal(html.match(/답변 대기/g)?.length, 1);
});

test('coffee event closes after the last Korean participation day, not on it', () => {
    assert.equal(coffeeEventPhase('2026-09-02'), '예정');
    assert.equal(coffeeEventPhase('2026-09-03'), '진행 중');
    assert.equal(coffeeEventPhase('2026-09-30'), '진행 중');
    assert.equal(coffeeEventPhase('2026-10-01'), '종료');
});

test('only the known event has a date range and guests see the correct phase', async () => {
    const html = await render('/notice?tab=event');
    assert.equal(html.match(/참여 기간/g)?.length, 1);
    assert.match(html, /게시일 2026\.09\.03/);
    assert.match(html, /class="tag tag--event[^"]*"[^>]*>\s*이벤트\s*<\/span>/);
    assert.match(html, new RegExp('class="tag[^"]*"[^>]*>\\s*' + coffeeEventPhase(today) + '\\s*</span>'));
    const all = await render('/notice');
    assert.match(all, /class="tag tag--event[^"]*"[^>]*>\s*이벤트\s*<\/span>/);
    assert.match(all, new RegExp('class="tag[^"]*"[^>]*>\\s*' + coffeeEventPhase(today) + '\\s*</span>'));
    const detail = await render(COFFEE_EVENT.href);
    assert.ok(detail.includes('스타벅스 카페 아메리카노 T 이벤트 ' + coffeeEventPhase(today)));
    assert.equal(detail.includes('src="/coffee-coupon-event.html"'), coffeeEventPhase(today) === '진행 중');
    if (coffeeEventPhase(today) === '종료') {
        assert.match(detail, /이벤트가 종료됐습니다/);
        assert.doesNotMatch(detail, /자동 응모됩니다|참여 방법/);
        const incomplete = await render(COFFEE_EVENT.href, 'personal');
        assert.match(incomplete, /마감 당시의 응모 여부는 여기서 확인할 수 없습니다/);
        assert.match(incomplete, /현재 같은 대회의 리뷰와 완주 기록을 함께 찾을 수 없습니다/);
        assert.doesNotMatch(incomplete, /내 응모 내역|응모 조건을 모두 완료/);
        assert.doesNotMatch(incomplete, /자동으로 응모돼요/);
    }
    const unavailable = await render(COFFEE_EVENT.href, 'no-status');
    assert.match(unavailable, /리뷰와 완주 기록을 불러오지 못했습니다/);
    assert.doesNotMatch(unavailable, /로그인하고 확인하기/);
});

test('pace output retains goal distance and time together', async () => {
    assert.match(await render('/tools/pace-calculator', 'personal'), /10K 목표 기록 50분/);
});
