import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { startToolsServer } from './support/tools-server.mjs';

const sample = {
    id: 1, slug: 'winter', title: '겨울 마라톤', sport: 'running', sportLabel: '마라톤',
    status: 'registration_open', daysUntilRegistrationEnd: 4, registrationEnd: '2026-12-16',
    raceDate: '2026-12-26', startTime: '08:00:00', region: '서울', location: '평화광장',
    officialUrl: 'https://example.org/', distances: [{ name: '10km', distanceMeter: 10000 }],
    createdAt: '2026-10-10T00:00:00Z', updatedAt: '2026-10-11T00:00:00Z'
};
const fixtures = [
    sample,
    { ...sample, id: 18, slug: 'phases', raceDate: '2027-01-10' },
    { ...sample, id: 8, slug: 'forecast', weatherForecast: {
        condition: '맑음', conditionIcon: '☀️',
        raceWindow: { condition: '약한 눈', conditionIcon: '🌨️', tempMin: -3.5, tempMax: 0, rainProbMax: 0, wind: '북서풍 3.2 m/s' },
    } },
    { ...sample, id: 9, slug: 'daily', weatherForecast: { condition: '맑음', conditionIcon: '☀️' } },
    { ...sample, id: 7, slug: 'waves', distances: [
        { name: '10km', distanceMeter: 10000, startTime: '08:00' },
        { name: '10km', distanceMeter: 10000, startTime: '11:00' },
    ] },
    { ...sample, id: 6, slug: 'multiday', raceEndDate: '2026-12-28' },
    { ...sample, id: 2, slug: 'cancelled', title: '한강런', status: 'cancelled',
        titleFromSlug: true, officialUrl: null, sourceUrl: 'https://example.org/list' },
    { ...sample, id: 3, slug: 'review', scheduleUnderReview: true, latitude: 35, longitude: 127,
        address: '미확인 주소', location: '미확인 장소', weatherForecast: { condition: '비', tempMax: 24, tempMin: 21 } },
    { ...sample, id: 4, slug: 'with-address', address: '서울 마포구 월드컵로 251', latitude: 37, longitude: 127 },
    { ...sample, id: 5, slug: 'courses', distances: [
        { name: '21.0975km', distanceMeter: 21098, startTime: '08:15:00', cutoff: '2시간 30분', fee: 55000 },
        { name: '가족 걷기', distanceMeter: 3000, fee: 0 },
        { name: '10K', distanceMeter: 10000, fee: null },
    ] },
];
const calls = [];
let server;
before(async () => {
    server = await startToolsServer({ respond(req, res, { path }) {
        if (path === '/api/v1/races/') {
            const q = new URL(req.url, 'http://fixture.local').searchParams;
            calls.push(q);
            const results = q.get('name') === sample.title
                ? ['phases', 'winter', 'multiday', 'review'].map(slug => fixtures.find(race => race.slug === slug))
                : q.get('period') === 'all' ? fixtures.filter(race => race.slug === 'cancelled') : [];
            res.end(JSON.stringify({
                count: results.length, results, filters: { regions: ['서울', '지역'], sports: [{ value: 'trail_running', label: '트레일러닝' }],
                    distanceCategories: { trailRunning: [{ value: 'short', label: '20km 이하' }] } },
                applied: { region: q.getAll('region'), sport: q.getAll('sport'), status: q.getAll('status'), name: q.get('name'), distanceCategory: q.getAll('distance_category'),
                    monthFrom: q.get('month_from'), monthTo: q.get('month_to') },
            }));
            return true;
        }
        const race = fixtures.find(item => path === '/api/v1/races/' + item.slug + '/');
        if (!race) return false;
        res.end(JSON.stringify({ race, relatedRaces: [], relatedPosts: [], reviews: [], reviewStats: {count: 0, average: 0},
            hasReviewed: false, seasonRecords: [] }));
        return true;
    }});
});
after(async () => { await server?.close(); });
async function render(path, token) {
    const r = await fetch(server.baseUrl + path, { headers: token ? { cookie: 'auth_token=' + token } : {} });
    assert.equal(r.status, 200);
    const html = await r.text();
    return { head: html.split('</head>')[0], body: html.split('<body')[1].split('</body>')[0].replace(/<script\b[^>]*>[\s\S]*?<\/script>/g, '').replace(/<!--[\s\S]*?-->/g, '').replaceAll('&amp;', '&') };
}

test('search keeps the latest race dates first in the list and comparison mode', async () => {
    for (const path of ['/races?name=겨울 마라톤', '/races?name=겨울 마라톤&compare=1']) {
        const { body } = await render(path);
        const main = body.split('<main')[1].split('</main>')[0];
        const slugs = [...main.matchAll(/href="\/races\/([^"/?]+)"/g)].map(match => match[1]);
        assert.deepEqual({ ordering: calls.at(-1).get('ordering'), slugs }, {
            ordering: '-race_date', slugs: ['phases', 'winter', 'multiday', 'review'],
        }, path);
    }
    for (const path of ['/races', '/races?region=서울&period=upcoming&page=2', '/races?month_from=2026-12']) {
        await render(path);
        assert.equal(calls.at(-1).get('ordering'), '-race_date', path);
    }
});

async function mobilePage(t) {
    const { chromium } = await import(process.env.PLAYWRIGHT_MODULE);
    const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE_PATH });
    t.after(() => browser.close());
    const page = await browser.newPage({ viewport: { width: 390, height: 844 }, locale: 'ko-KR' });
    page.setDefaultTimeout(5000);
    await page.route('**/*', route => new URL(route.request().url()).origin === server.baseUrl
        ? route.continue() : route.abort());
    return page;
}

test('focusing the race name shows one focus ring around the search bar', {
    skip: !process.env.PLAYWRIGHT_MODULE,
}, async t => {
    const page = await mobilePage(t);
    await page.goto(server.baseUrl + '/races', { waitUntil: 'networkidle' });
    const input = page.getByRole('searchbox', { name: '대회명' });
    await input.click();
    const rings = await input.evaluate(field => ({
        input: getComputedStyle(field).boxShadow,
        bar: getComputedStyle(field.parentElement).boxShadow,
    }));
    assert.notEqual(rings.bar, 'none');
    assert.equal(rings.input, 'none');

    await page.keyboard.press('Tab');
    const submit = page.getByRole('search').getByRole('button', { name: '검색', exact: true });
    assert.notEqual(await submit.evaluate(button => getComputedStyle(button).boxShadow), 'none');
    assert.equal(await input.evaluate(field => getComputedStyle(field.parentElement).boxShadow), 'none');
});

test('search broadens the same query to the archive without creating duplicate race URL variants', async () => {
    const result = await render('/races?name=한강런&region=서울&region=경기&compare=1');
    assert.match(result.body, /오늘 이후 대회명 검색/);
    assert.doesNotMatch(result.body, /value="지역"/);
    const all = result.body.match(/href="([^"]+)"[^>]*>전체 기간에서 다시 찾기</)?.[1];
    assert.ok(all);
    const query = new URL(all, server.baseUrl).searchParams;
    assert.equal(query.get('name'), '한강런');
    assert.equal(query.get('compare'), '1');
    const archive = await render(all);
    assert.equal(calls.at(-1).get('period'), 'all');
    assert.deepEqual(calls.at(-1).getAll('region'), ['서울','경기']);
    assert.match(archive.body, /전체 기간 대회명 검색/);
    assert.match(archive.body, /href="\/races\/cancelled"/);
    assert.match(archive.body, /결과 1개 보기/);
    assert.match(archive.body, /2026\.12\.26/);
    await render('/races?period=all&month_from=2026-11');
    assert.equal(calls.at(-1).has('period'), false);
});
test('trail distances and region choices from the calendar remain visible on search', async () => {
    const { body } = await render('/races?sport=trail_running&distance_category=short&region=기타&region=지역&month_to=2027-01');
    assert.deepEqual(calls.at(-1).getAll('region'), ['기타']);
    assert.match(body, /value="기타"/);
    assert.match(body, /<span>20km 이하<\/span>/);
    assert.match(body, /2027\.01까지/);
});

test('direct visits keep the fallback, registration deadline, and only meaningful venue panels', async () => {
    const { body } = await render('/races/winter');
    assert.match(body, /‹ 대회 검색/);
    assert.match(body, /마감 D-4/);
    assert.match(body, /참가비 확인 및 접수/);
    assert.doesNotMatch(body, /id="location"/);
    assert.match(body, /주최 측에서 집결지 확인/);
    assert.match((await render('/races/with-address')).body, /지도에서 보기/);
});
test('weather pairs the race-window condition with its emoji and falls back to the daily forecast', async () => {
    const { body } = await render('/races/forecast');
    assert.match(body, /🌨️.*약한 눈.*-3\.5°~0°.*강수 0%.*북서풍 3\.2 m\/s/s);
    assert.doesNotMatch(body, /☀️/);
    assert.match((await render('/races/daily')).body, /☀️.*맑음/s);
    assert.doesNotMatch((await render('/races/winter')).body, /대회 시간대 날씨/);
});
test('cancelled events keep identity, explain missing refund notices and distinguish the source', async () => {
    const { body } = await render('/races/cancelled');
    assert.match(body, /한강런/);
    assert.match(body, /기존 주소에서 가져온 이름/);
    assert.match(body, /확인된 환불 공지가 없습니다/);
    assert.match(body, /대회 정보 출처 보기/);
    assert.doesNotMatch(body, /마감 D-|접수하기|주최 측 홈페이지/);
});
test('unconfirmed races do not publish a map, registration CTA, offer or misleading schedule', async () => {
    const { head, body } = await render('/races/review');
    assert.match(body, /대회 정보 확인 필요/);
    assert.doesNotMatch(body, /마감 D-|접수하기|참가비 확인 및 접수|지도에서 보기|대회 시간대 날씨|미확인 장소|미확인 주소|08:00/);
    assert.doesNotMatch(head, /"SportsEvent"/);
});
test('the summary lists one distance and both start groups for a wave start', async () => {
    const { body } = await render('/races/waves');
    assert.match(body, /<dt\b[^>]*>종목<\/dt><dd\b[^>]*>10km<\/dd>/);
    assert.match(body, /<dt\b[^>]*>출발 시간<\/dt><dd\b[^>]*>08:00, 11:00<\/dd>/);
});
test('guests can save before logging in and choose whether to transfer favorites afterwards', async () => {
    const { body } = await render('/races/winter');
    assert.match(body, /로그인 없이 이 브라우저에 저장할 수 있어요/);
    assert.match(body, /관심 대회 저장/);
    const login = (await render('/auth/login?next=%2Fmypage%2Ffavorites')).body;
    assert.match(login, /이 브라우저에 저장한 대회를 계정으로 옮겨 주세요/);
    assert.match(login, /href="\/mypage\/favorites"/);
    assert.doesNotMatch((await render('/auth/login')).body, /관심 대회를 다른 기기에서도 보려면/);
});

test('course guide keeps the published distance, start times and distinct fee states', async () => {
    const { body } = await render('/races/courses');
    const guide = body.match(/<section id="courses"[^>]*>([\s\S]*?)<\/section>/)?.[1];
    assert.ok(guide);
    const rows = [...guide.matchAll(/<tr\b[^>]*>([\s\S]*?)<\/tr>/g)]
        .map(([, row]) => row.replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim());
    assert.deepEqual(rows, [
        '코스 출발 제한 시간 참가비',
        '21.0975km 출발 08:15 제한 시간 2시간 30분 55,000원',
        '가족 걷기 3km 출발 08:00 제한 시간 — 무료',
        '10K 출발 08:00 제한 시간 — 미확인'
    ]);
    const simple = (await render('/races/winter')).body.split('id="courses"')[1].split('</section>')[0];
    assert.doesNotMatch(simple, /참가비|출발|제한 시간|10K/);
    assert.doesNotMatch((await render('/races/review')).body, /id="courses"/);
});

test('mixed registration filters, invalid months and multi-day schedules have accurate labels', async () => {
    const mixed = await render('/races?status=closing_soon&status=finished');
    assert.match(mixed.body, /<h2[^>]*>검색 결과<\/h2>/);
    assert.doesNotMatch(mixed.head, /마감 임박 대회/);
    assert.match((await render('/races?status=closing_soon')).head, /마감 임박 대회/);
    const invalid = await render('/races?name=겨울&month_from=2026-13&page=3');
    assert.match(invalid.body, /잘못된 개최월 지우기/);
    assert.deepEqual([...calls.at(-1)], [['ordering', '-race_date'], ['name', '겨울']]);
    const multi = await render('/races/multiday');
    assert.match(multi.body, /datetime="2026-12-26"[\s\S]*datetime="2026-12-28"/);
    assert.match(multi.body, /대회 종료/);
});

test('unconfirmed race uses an independent preview with no confirmed schedule or registration metadata', async () => {
    const { head } = await render('/races/review');
    assert.match(head, /og\/races\/review\?v=review-/);
    const response = await fetch(server.baseUrl + '/og/races/review');
    assert.equal(response.status, 200);
    assert.equal(response.headers.get('content-type'), 'image/png');
    assert.match(response.headers.get('cache-control'), /must-revalidate/);
    assert.ok((await response.arrayBuffer()).byteLength > 1000);
});
