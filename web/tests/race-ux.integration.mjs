import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { kstTodayStr } from '../src/lib/date.ts';
import { startToolsServer } from './support/tools-server.mjs';

const sample = {
    id: 1, slug: 'winter', title: '겨울 마라톤', sport: 'running', sportLabel: '마라톤',
    status: 'registration_open', daysUntilRegistrationEnd: 4, registrationEnd: '2026-12-16',
    raceDate: '2026-12-26', startTime: '08:00:00', region: '서울', location: '평화광장',
    officialUrl: 'https://example.org/', distances: [{ name: '10km', distanceMeter: 10000 }],
    createdAt: '2026-10-10T00:00:00Z', updatedAt: '2026-10-11T00:00:00Z'
};
const earlyBird = { type: 'early', label: '얼리버드', start: '2000-11-02', end: '2000-11-15' };
const fixtures = [
    sample,
    ...[true, false].map((confirmed, i) => ({
        ...sample, id: 150 + i, slug: 'official-' + i, scheduleUnderReview: true,
        officialConfirmation: {
            date: true, location: true, url: 'https://example.org/event/42',
            courses: confirmed ? [{ name: '18km', fee: 29800 }, { name: '10km', fee: 29800 }] : undefined,
        },
        courseImageSrcs: ['/images/course-map.jpg'],
    })),
    { ...sample, id: 15, slug: 'race-day-only', registrationEnd: null, registrationPhases: null },
    { ...sample, id: 16, slug: 'undated', registrationPhases: [{ ...earlyBird, start: null, end: null }] },
    { ...sample, id: 17, slug: 'additional', registrationPhases: [
        { type: 'additional', label: '추가 접수', start: '2026-12-12', end: null },
    ] },
    { ...sample, id: 18, slug: 'phases', registrationStart: '2026-12-01', registrationEnd: '2026-12-30',
        raceDate: '2027-01-10', registrationPhases: [
            { type: 'early', label: '얼리버드 접수', start: '2026-12-02', end: '2026-12-08' },
            { type: 'additional', label: '추가 접수', start: '2026-12-26', end: '2026-12-29' },
        ] },
    { ...sample, id: 19, slug: 'new-year-phase', registrationEnd: '2027-01-15', raceDate: '2027-01-31',
        registrationPhases: [{ ...earlyBird, start: '2026-12-29', end: '2027-01-02' }] },
    { ...sample, id: 20, slug: 'ongoing-phase', registrationEnd: '2099-01-15', raceDate: '2099-02-01',
        registrationPhases: [{ ...earlyBird, label: '얼리버드 접수', end: kstTodayStr() }] },
    { ...sample, id: 21, slug: 'priority-first', registrationStart: '2099-05-21', registrationEnd: '2099-05-31',
        raceDate: '2099-09-20', registrationPhases: [
            { type: 'additional', label: '추가 접수', start: null, end: '2099-06-03' },
            { type: 'general', label: '본접수', start: '2099-05-21', end: null },
            { type: 'early', label: '우선접수', start: '2099-05-11', end: '2099-05-15' },
        ] },
    { ...sample, id: 12, slug: 'timeline', registrationStart: '2000-11-01', registrationEnd: '2099-01-01',
        registrationPhases: [earlyBird], raceDate: '2099-01-20', raceEndDate: '2099-01-21' },
    { ...sample, id: 13, slug: 'today', registrationEnd: kstTodayStr(), raceDate: '2099-10-10',
        registrationPhases: [{ ...earlyBird, start: null }] },
    { ...sample, id: 11, slug: 'registration', registrationStart: '2026-11-05', registrationPhases: [],
        courseSurface: '포장도로', description: '출발 30분 전까지 도착해 주세요.', minimumCondition: '만 18세 이상' },
    { ...sample, id: 8, slug: 'forecast', weatherForecast: {
        condition: '맑음', conditionIcon: '☀️',
        raceWindow: { condition: '약한 눈', conditionIcon: '🌨️', tempMin: -3.5, tempMax: 0, rainProbMax: 0, wind: '북서풍 3.2 m/s' },
    } },
    { ...sample, id: 9, slug: 'daily', weatherForecast: { condition: '맑음', conditionIcon: '☀️' } },
    { ...sample, id: 10, slug: 'common-start', distances: [
        { name: '10km', distanceMeter: 10000, startTime: '08:00' },
        { name: '5km', distanceMeter: 5000, startTime: '08:00:00' },
    ] },
    { ...sample, id: 764, slug: 'partial-fees', distances: [
        { name: '42.195km', distanceMeter: 42195 },
        { name: '10km', distanceMeter: 10000, fee: 60000 },
        { name: '5km', distanceMeter: 5000, fee: 40000 },
    ], entryFee: [{ distance: '10km', fee: '60000' }, { distance: '5km', fee: '40000' }] },
    { ...sample, id: 14, slug: 'same-time-fees', distances: [
        { name: '하프', distanceMeter: 21098, startTime: '08:00', fee: 50000 },
        { name: '10km', distanceMeter: 10000, startTime: '08:00:00', fee: 30000 },
    ] },
    { ...sample, id: 7, slug: 'waves', distances: [
        { name: '10km', distanceMeter: 10000, startTime: '08:00' },
        { name: '10km', distanceMeter: 10000, startTime: '11:00' },
    ] },
    { ...sample, id: 6, slug: 'multiday', raceEndDate: '2026-12-28' },
    ...['trail-schedule', 'trail-official', 'trail-review'].map((slug, i) => ({
        ...sample, id: 301 + i, slug, title: '장수 트레일', sport: 'trail_running', sportLabel: '트레일러닝',
        raceDate: '2027-04-03', raceEndDate: '2027-04-04', startTime: '07:00:00',
        distances: [{ name: 'JTR 20' }, { name: 'JTR 5' }], scheduleUnderReview: slug === 'trail-review',
        description: slug === 'trail-official' ? '' :
            '대회장과 코스별 이동 안내입니다. '.repeat(9) + 'JTR 20은 4월 3일 11:00, JTR 5는 4월 4일 10:00에 출발합니다.'
    })),
    { ...sample, id: 2, slug: 'cancelled', title: '한강런', status: 'cancelled',
        registrationPhases: [earlyBird], titleFromSlug: true, officialUrl: null, sourceUrl: 'https://example.org/list' },
    { ...sample, id: 3, slug: 'review', scheduleUnderReview: true, latitude: 35, longitude: 127,
        registrationPhases: [earlyBird], address: '미확인 주소', location: '미확인 장소', weatherForecast: { condition: '비', tempMax: 24, tempMin: 21 } },
    { ...sample, id: 4, slug: 'with-address', address: '서울 마포구 월드컵로 251', latitude: 37, longitude: 127,
        parking: '평화의공원 주차장', courseImageSrcs: ['/images/course-map.jpg'] },
    { ...sample, id: 5, slug: 'courses', distances: [
        { name: '21.0975km', distanceMeter: 21098, startTime: '08:15:00', cutoff: '2시간 30분', fee: 55000 },
        { name: '가족 걷기', distanceMeter: 3000, fee: 0 },
        { name: '10K', distanceMeter: 10000, fee: null },
    ] },
];
const calls = [];
let server;
before(async () => {
    // Exercise the venue embed locally. mobilePage blocks every external request.
    process.env.PUBLIC_KAKAO_JAVASCRIPT_KEY = 'fixture-map-key';
    server = await startToolsServer({ respond(req, res, { path }) {
        if (path === '/api/v1/races/') {
            const q = new URL(req.url, 'http://fixture.local').searchParams;
            calls.push(q);
            let results = q.get('name') === sample.title
                ? ['phases', 'winter', 'multiday', 'review'].map(slug => fixtures.find(race => race.slug === slug))
                : q.get('period') === 'all' ? fixtures.filter(race => race.slug === 'cancelled') : [];
            if (q.get('name') === '마감순') {
                // The public API sorts by deadline before pagination only for closing_soon=true.
                results = [
                    { ...sample, id: 31, slug: 'soonest', title: '여수 대회', raceDate: '2027-03-27',
                        registrationEnd: '2026-12-29', daysUntilRegistrationEnd: 1 },
                    { ...sample, id: 32, slug: 'later', title: '인천 대회', raceDate: '2027-04-11',
                        registrationEnd: '2026-12-30', daysUntilRegistrationEnd: 2 },
                    { ...sample, id: 33, slug: 'together', title: '대전 대회', raceDate: '2027-04-18',
                        registrationEnd: '2026-12-30', daysUntilRegistrationEnd: 2 },
                ];
                if (q.get('closing_soon') !== 'true') results.reverse();
            }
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

test('search opens on upcoming dates with only a search field and one filter button', async () => {
    const { body } = await render('/races');
    assert.equal(calls.at(-1).get('period'), null);
    assert.match(body, /type="search"/);
    const main = body.split('<main')[1].split('</main>')[0];
    assert.equal(main.match(/aria-haspopup="dialog"[^>]*>[\s\S]*?필터\s*<\/button>/g)?.length, 1);
    assert.ok(!main.includes('<select') && !main.includes('상세 조건') && !main.includes('조건 초기화'));
    assert.ok(!main.includes('검색 기간'));
    await render('/races?name=한강런');
    assert.equal(calls.at(-1).get('period'), null);
});

test('search requests nearest race dates first in list and comparison mode', async () => {
    for (const path of ['/races?name=겨울 마라톤', '/races?name=겨울 마라톤&compare=1']) {
        const { body } = await render(path);
        const main = body.split('<main')[1].split('</main>')[0];
        const slugs = [...main.matchAll(/href="\/races\/([^"/?]+)"/g)].map(match => match[1]);
        assert.deepEqual({ ordering: calls.at(-1).get('ordering'), slugs }, {
            ordering: 'race_date', slugs: ['winter', 'multiday', 'phases', 'review'],
        }, path);
    }
    for (const path of ['/races', '/races?region=서울&period=upcoming&page=2', '/races?month_from=2026-12']) {
        await render(path);
        assert.equal(calls.at(-1).get('ordering'), 'race_date', path);
    }
});

test('closing soon shortcut preserves the current search, resets pagination and never replaces a status', async () => {
    function shortcut(body) {
        return body.split('<main')[1].split('</main>')[0]
            .match(/<a\b[^>]*href="([^"]+)"[^>]*>마감 임박<\/a>/)?.[1];
    }
    assert.equal(shortcut((await render('/races')).body), '/races?status=closing_soon');
    const { body } = await render('/races?region=서울&region=경기&sport=running&name=바다&period=upcoming&page=2&compare=1');
    const target = new URL(shortcut(body), server.baseUrl);
    assert.deepEqual(target.searchParams.getAll('region'), ['서울', '경기']);
    assert.equal(target.searchParams.get('sport'), 'running');
    assert.equal(target.searchParams.get('name'), '바다');
    assert.equal(target.searchParams.get('period'), null);
    assert.equal(target.searchParams.get('status'), 'closing_soon');
    assert.equal(target.searchParams.get('compare'), '1');
    assert.equal(target.searchParams.has('page'), false);
    for (const status of ['closing_soon', 'upcoming', 'registration_closed']) {
        assert.equal(shortcut((await render('/races?status=' + status)).body), undefined);
    }
});

test('closing soon alone orders the search and comparison by deadline before pagination', async () => {
    for (const mode of ['', '&compare=1']) {
        const n = calls.length;
        const { body } = await render('/races?name=마감순&region=서울&status=closing_soon&page=2' + mode);
        assert.equal(calls.length, n + 1);
        const query = calls.at(-1);
        assert.equal(query.get('closing_soon'), 'true');
        assert.deepEqual(query.getAll('status'), ['closing_soon']);
        assert.equal(query.get('page'), '2');
        assert.equal(query.get('region'), '서울');
        const main = body.split('<main')[1].split('</main>')[0];
        assert.match(main, /href="\/races\/soonest"[\s\S]*href="\/races\/later"/);
        const first = main.match(/href="\/races\/soonest"[^>]*>([\s\S]*?)<\/a>/)[1];
        assert.match(first, /<time[^>]+datetime="2026-12-29"[\s\S]*접수 마감/);
        assert.match(first, /datetime="2027-03-27"[^<]*<\/time> 개최/);
        assert.match(main, /<h3[^>]*>\s*<time[^>]+datetime="2026-12-30"[^<]*<span[^>]*>[^<]*<\/span><\/time> 접수 마감<\/h3>/);
        assert.doesNotMatch(main, /1개 대회/);
    }
    const { body } = await render('/races?name=마감순&status=closing_soon&status=upcoming');
    assert.equal(calls.at(-1).has('closing_soon'), false);
    assert.equal(calls.at(-1).get('ordering'), 'race_date');
    assert.match(body, /href="\/races\/soonest"[\s\S]*href="\/races\/later"/);
});

test('closing soon reads its dates out as registration deadlines on PC as on phones', {
    skip: !process.env.PLAYWRIGHT_MODULE,
}, async t => {
    const page = await mobilePage(t);
    for (const mode of ['', '&compare=1']) {
        await page.goto(server.baseUrl + '/races?name=마감순&status=closing_soon' + mode, { waitUntil: 'networkidle' });
        const race = page.getByRole('main').getByRole('link').filter({ hasText: '여수 대회' });
        for (const width of [390, 1172]) {
            await page.setViewportSize({ width, height: 844 });
            const name = (await race.ariaSnapshot()).match(/link "([^"]*)"/)?.[1];
            assert.match(name ?? '', /^2026\.12\.29 \(화\) 접수 마감 여수 대회 .*2027\.03\.27 \(토\) 개최/, width + 'px' + mode);
        }
    }
});

test('closing search filters with X discards the draft and reopening starts at the applied conditions', {
    skip: !process.env.PLAYWRIGHT_MODULE,
}, async t => {
    const page = await mobileSearch(t);
    await page.goto(server.baseUrl + '/races?compare=1&page=3&region=경기&name=한강런', { waitUntil: 'networkidle' });
    const original = page.url();
    const history = await page.evaluate(() => window.history.length);
    const dialog = await openSearchFilters(page);
    const region = dialog.getByRole('button', { name: /^지역/ });
    const seoul = dialog.getByRole('button', { name: '서울', exact: true });
    await region.click();
    await seoul.click();
    await dialog.getByRole('button', { name: '서울', exact: true, pressed: true }).waitFor();
    assert.equal(page.url(), original, 'selecting 서울 must not run a search');
    await dialog.getByRole('button', { name: '필터 닫기' }).click();
    await dialog.waitFor({ state: 'hidden' });
    assert.equal(page.url(), original);
    assert.equal(await page.evaluate(() => window.history.length), history);
    const main = page.getByRole('main');
    assert.equal(await main.getByRole('searchbox').inputValue(), '한강런');
    assert.equal(await main.getByRole('button', { name: '서울 해제' }).count(), 0);
    assert.equal(await main.getByRole('button', { name: '경기 해제' }).count(), 1);
    await openSearchFilters(page);
    await region.click();
    assert.equal(await seoul.getAttribute('aria-pressed'), 'false');
    assert.equal(await dialog.getByRole('button', { name: '경기', exact: true }).getAttribute('aria-pressed'), 'true');
});

test('one search filter dialog keeps inactive choices inside and exposes each applied condition once', {
    skip: !process.env.PLAYWRIGHT_MODULE,
}, async t => {
    const page = await mobileSearch(t);
    await page.setViewportSize({ width: 320, height: 568 });
    await page.goto(server.baseUrl + '/races?region=서울&region=경기', { waitUntil: 'networkidle' });
    const main = page.getByRole('main');
    assert.equal(await main.getByRole('button', { name: '필터', exact: true }).count(), 1);
    assert.equal(await main.getByRole('combobox').count(), 0);
    assert.equal(await main.getByRole('navigation', { name: '검색 기간' }).count(), 0);
    assert.equal(await main.getByText('조건 초기화').count(), 0);
    const selected = main.getByRole('group', { name: '선택한 조건' });
    assert.equal(await selected.getByRole('button').count(), 3);
    const dialog = await openSearchFilters(page);
    const sports = dialog.getByRole('button', { name: /^종목/ });
    assert.equal(await sports.count(), 1, 'the sheet starts with one row for each condition');
    assert.equal(await sports.getAttribute('aria-expanded'), 'false');
    assert.equal(await dialog.getByRole('button', { name: '트레일러닝', exact: true }).count(), 0);
    const original = page.url();
    await sports.click();
    await dialog.getByRole('button', { name: '트레일러닝', exact: true }).click();
    await dialog.getByRole('button', { name: /^거리/ }).click();
    assert.equal(await sports.getAttribute('aria-expanded'), 'false');
    await dialog.getByRole('button', { name: '20km 이하', exact: true }).click();
    assert.equal(page.url(), original);
    await dialog.getByRole('button', { name: '결과 보기', exact: true }).click();
    await dialog.waitFor({ state: 'hidden' });
    const committed = new URL(page.url());
    assert.equal(committed.searchParams.get('sport'), 'trail_running');
    assert.equal(committed.searchParams.get('distance_category'), 'short');
    assert.deepEqual(committed.searchParams.getAll('region'), ['서울', '경기']);
    assert.equal(await selected.getByRole('button').count(), 5);
    const header = await page.getByRole('banner').boundingBox();
    const conditions = await selected.boundingBox();
    assert.ok(conditions.y >= header.y + header.height, 'selected values stay in view above the results');
    assert.ok(conditions.x >= 0 && conditions.x + conditions.width <= 320);
    assert.ok((await main.getByRole('heading', { name: '다가오는 대회' }).boundingBox()).y < 500);
    await openSearchFilters(page);
    assert.equal(await dialog.getByRole('button', { name: /^거리/ }).getAttribute('aria-expanded'), 'false');
    await dialog.getByRole('button', { name: /^개최 기간/ }).click();
    await dialog.getByRole('combobox', { name: '시작월' }).waitFor();
    await page.keyboard.press('Escape');
    await dialog.waitFor({ state: 'hidden' });
    await selected.getByRole('button', { name: '트레일러닝 해제' }).click();
    await page.waitForURL(url => !url.searchParams.has('sport'));
    assert.deepEqual(new URL(page.url()).searchParams.getAll('region'), ['서울','경기']);
    assert.equal(await selected.getByRole('button').count(), 3);
    assert.equal(await main.getByRole('button', { name: '필터', exact: true }).count(), 1);
});

test('reset stays inside the search draft until results are confirmed', {
    skip: !process.env.PLAYWRIGHT_MODULE,
}, async t => {
    const page = await mobileSearch(t);
    const path = '/races?compare=1&region=서울&sport=trail_running&distance_category=short&name=겨울&status=registration_open&page=2';
    await page.goto(server.baseUrl + path, { waitUntil: 'networkidle' });
    const original = page.url();
    const input = page.getByRole('searchbox');
    const dialog = await openSearchFilters(page);
    await dialog.getByText('초기화', { exact: true }).click();
    assert.equal(await dialog.isVisible(), true, 'reset should leave the sheet open');
    assert.equal(page.url(), original);
    assert.equal(await dialog.getByRole('button', { name: /^지역.*전국/ }).count(), 1);
    assert.equal(await dialog.getByRole('button', { name: /^종목.*전체 종목/ }).count(), 1);
    assert.equal(await dialog.getByRole('button', { name: /^거리/ }).count(), 0);
    assert.equal(await dialog.getByRole('button', { name: /^접수 상태.*전체/ }).count(), 1);
    await dialog.getByRole('button', { name: '필터 닫기' }).click();
    await dialog.waitFor({ state: 'hidden' });
    assert.equal(page.url(), original);
    assert.equal(await input.inputValue(), '겨울');
    assert.equal(await page.getByRole('group', { name: '선택한 조건' }).getByRole('button').count(), 5);
    await openSearchFilters(page);
    await dialog.getByText('초기화', { exact: true }).click();
    await dialog.getByRole('button', { name: '결과 보기', exact: true }).click();
    await page.waitForURL(server.baseUrl + '/races?compare=1');
    await dialog.waitFor({ state: 'hidden' });
    assert.equal(await input.inputValue(), '');
    assert.equal(await page.getByRole('button', { name: '오늘 이후 해제' }).count(), 1);
});

test('search previews only the count and commits the final combination in one navigation', {
    skip: !process.env.PLAYWRIGHT_MODULE,
}, async t => {
    const page = await mobileSearch(t);
    const previews = [];
    await page.route(url => url.pathname === '/api/v1/races/', route => {
        const params = new URL(route.request().url()).searchParams;
        previews.push(params);
        return route.fulfill({ json: { count: params.has('distance_category') ? 1 : 12 } });
    });
    await page.goto(server.baseUrl + '/races?region=경기&compare=1&name=이전&page=2', { waitUntil: 'networkidle' });
    const initial = page.url();
    const searches = calls.length;
    const main = page.getByRole('main');
    await main.getByRole('searchbox').fill('  한강 & 달리기  ');
    const dialog = await openSearchFilters(page);
    await dialog.getByRole('button', { name: /^지역/ }).click();
    await dialog.getByRole('button', { name: '서울', exact: true }).click();
    await dialog.getByRole('button', { name: '결과 12개 보기' }).waitFor();
    await dialog.getByRole('button', { name: /^종목/ }).click();
    await dialog.getByRole('button', { name: '트레일러닝', exact: true }).click();
    await dialog.getByRole('button', { name: /^거리/ }).click();
    await dialog.getByRole('button', { name: '20km 이하', exact: true }).click();
    await dialog.getByRole('button', { name: '결과 1개 보기' }).waitFor();
    assert.equal(page.url(), initial);
    assert.equal(calls.length, searches);
    const preview = previews.at(-1);
    assert.equal(preview.get('count_only'), '1');
    assert.equal(preview.get('period'), null);
    assert.equal(preview.get('name'), '한강 & 달리기');
    assert.deepEqual(preview.getAll('region'), ['경기', '서울']);
    assert.equal(preview.get('sport'), 'trail_running');
    assert.equal(preview.get('distance_category'), 'short');
    for (const key of ['page', 'compare']) assert.equal(preview.has(key), false);
    await dialog.getByRole('button', { name: '결과 1개 보기' }).click();
    await dialog.waitFor({ state: 'hidden' });
    assert.equal(calls.length, searches + 1);
    const committed = new URL(page.url()).searchParams;
    assert.equal(committed.get('compare'), '1');
    assert.equal(committed.get('name'), '한강 & 달리기');
    assert.deepEqual(committed.getAll('region'), ['경기', '서울']);
    for (const key of ['page', 'count_only']) assert.equal(committed.has(key), false);
    await page.goBack();
    await page.waitForURL(initial);
    // Popstate restores the address before the server data and chip list.
    await page.waitForFunction(() => document.querySelector('input[type="search"]')?.value === '이전');
    assert.equal(await main.getByRole('button', { name: '서울 해제' }).count(), 0);
    assert.equal(await main.getByRole('button', { name: '경기 해제' }).count(), 1);
});

test('a zero draft expands across all dates using the latest choices and never publishes the intermediate period', {
    skip: !process.env.PLAYWRIGHT_MODULE,
}, async t => {
    const page = await mobileSearch(t);
    const path = '/races?region=경기&compare=1&page=3&name=겨울';
    await page.goto(server.baseUrl + path, { waitUntil: 'networkidle' });
    const original = page.url();
    const before = calls.length;
    const dialog = await openSearchFilters(page);
    for (const [label, choice] of [['지역', '서울'], ['종목', '트레일러닝'], ['거리', '20km 이하'], ['접수 상태', '접수 중'], ['개최 기간', '이번 달']]) {
        await dialog.getByRole('button', { name: new RegExp('^' + label) }).click();
        await dialog.getByRole('button', { name: choice, exact: true }).click();
    }
    const expand = dialog.getByRole('link', { name: '전체 기간에서 찾기' });
    await expand.waitFor();
    const href = new URL(await expand.getAttribute('href'), server.baseUrl);
    assert.equal(page.url(), original);
    assert.equal(calls.length, before);
    assert.deepEqual(href.searchParams.getAll('region'), ['경기', '서울']);
    assert.deepEqual(Object.fromEntries(href.searchParams), {
        region: '서울', sport: 'trail_running', distance_category: 'short', status: 'registration_open',
        name: '겨울', period: 'all', compare: '1'
    });
    await expand.click();
    await page.waitForURL(href.href);
    await dialog.waitFor({ state: 'hidden' });
    await page.goBack();
    await page.waitForURL(original);
});

test('dismissing during a slow preview cannot change a later draft, and failed counts still allow applying', {
    skip: !process.env.PLAYWRIGHT_MODULE,
}, async t => {
    const page = await mobileSearch(t);
    let release;
    const wait = new Promise(resolve => { release = resolve; });
    t.after(() => release());
    let previews = 0;
    await page.route(url => url.pathname === '/api/v1/races/', async route => {
        if (++previews === 1) {
            await wait;
            await route.fulfill({ json: { count: 234 } }).catch(() => {});
        } else {
            await route.fulfill({ status: 503, json: { detail: 'unavailable' } });
        }
    });
    await page.goto(server.baseUrl + '/races?region=경기', { waitUntil: 'networkidle' });
    const original = page.url();
    const dialog = await openSearchFilters(page);
    await dialog.getByRole('button', { name: /^지역/ }).click();
    const pending = page.waitForRequest(req => new URL(req.url()).searchParams.has('count_only'));
    await dialog.getByRole('button', { name: '서울', exact: true }).click();
    await dialog.getByRole('button', { name: '결과 확인 중' }).waitFor();
    await pending;
    await dialog.getByRole('button', { name: '필터 닫기' }).click();
    await dialog.waitFor({ state: 'hidden' });
    assert.equal(page.url(), original);
    await openSearchFilters(page);
    await dialog.getByRole('button', { name: /^접수 상태/ }).click();
    await dialog.getByRole('button', { name: '접수 중', exact: true }).click();
    await dialog.getByText('결과 수를 미리 확인할 수 없습니다.').waitFor();
    release();
    assert.equal(page.url(), original);
    await dialog.getByRole('button', { name: '결과 보기', exact: true }).click();
    await page.waitForURL(url => url.searchParams.get('status') === 'registration_open');
    assert.deepEqual(new URL(page.url()).searchParams.getAll('region'), ['경기']);
});

test('a chosen search period appears once and can be removed without reopening the sheet', {
    skip: !process.env.PLAYWRIGHT_MODULE,
}, async t => {
    const page = await mobileSearch(t);
    await page.goto(server.baseUrl + '/races?compare=1&region=서울&region=경기&period=upcoming&page=3', { waitUntil: 'networkidle' });
    const main = page.getByRole('main');
    const input = main.getByRole('searchbox');
    const upcoming = main.getByRole('button', { name: '오늘 이후 해제' });
    assert.equal(await upcoming.count(), 1);
    assert.equal(await input.getAttribute('placeholder'), '대회명 검색');
    await input.fill('  한강런  ');
    await upcoming.click();
    await page.waitForURL(url => url.searchParams.get('period') === 'all');
    const params = new URL(page.url()).searchParams;
    assert.deepEqual(params.getAll('region'), ['서울', '경기']);
    assert.equal(params.get('name'), '한강런');
    assert.equal(params.get('compare'), '1');
    assert.equal(params.has('page'), false);
    assert.equal(await upcoming.count(), 0);
    assert.equal(await main.getByRole('dialog').count(), 0);
    assert.equal(await input.getAttribute('placeholder'), '전체 기간 대회명 검색');
});

test('closing a different period restores the saved range and remembers the typed keyword', {
    skip: !process.env.PLAYWRIGHT_MODULE,
}, async t => {
    const page = await mobileSearch(t);
    const year = Number(kstTodayStr().slice(0, 4)) + 1;
    await page.goto(server.baseUrl + '/races?region=경기&name=한강&month_from=' + year + '-01&month_to=' + year + '-03&page=2', { waitUntil: 'networkidle' });
    const original = page.url();
    const input = page.getByRole('searchbox');
    await input.fill('  봄 대회  ');
    const dialog = await openSearchFilters(page);
    const period = dialog.getByRole('button', { name: /^개최 기간/ });
    await period.click();
    await dialog.getByText('오늘 이후', { exact: true }).click();
    await dialog.getByRole('button', { name: /^개최 기간.*오늘 이후/ }).waitFor();
    assert.equal(page.url(), original, 'period shortcuts must stay in the draft');
    await dialog.getByRole('button', { name: '필터 닫기' }).click();
    await dialog.waitFor({ state: 'hidden' });
    assert.equal(await input.inputValue(), '  봄 대회  ');
    assert.equal(page.url(), original);
    await openSearchFilters(page);
    await period.click();
    const from = dialog.getByRole('combobox', { name: '시작월' });
    const to = dialog.getByRole('combobox', { name: '종료월' });
    assert.equal(await from.inputValue(), year + '-01');
    assert.equal(await to.inputValue(), year + '-03');
    await dialog.getByRole('button', { name: '3개월', exact: true }).click();
    await from.selectOption(year + '-04');
    await to.selectOption(year + '-05');
    await page.keyboard.press('Escape');
    await dialog.waitFor({ state: 'hidden' });
    assert.equal(page.url(), original);
    assert.equal(await input.inputValue(), '  봄 대회  ');
    assert.equal(await page.getByRole('button', { name: year + '.01 – ' + year + '.03 해제' }).count(), 1);
});

test('the upcoming selection survives a keyword search and reset', {
    skip: !process.env.PLAYWRIGHT_MODULE,
}, async t => {
    const page = await mobileSearch(t);
    await page.goto(server.baseUrl + '/races', { waitUntil: 'networkidle' });
    const main = page.getByRole('main');
    const dialog = await openSearchFilters(page);
    await dialog.getByRole('button', { name: /^개최 기간/ }).click();
    assert.equal(await dialog.getByRole('button', { name: '오늘 이후', exact: true }).getAttribute('aria-pressed'), 'true');
    await dialog.getByRole('button', { name: '오늘 이후', exact: true }).click();
    assert.equal(new URL(page.url()).searchParams.has('period'), false);
    await dialog.getByRole('button', { name: /^결과 (?:[\d,]+개 )?보기$/ }).click();
    await page.waitForURL(url => url.searchParams.get('period') !== 'all');
    await main.getByRole('button', { name: '오늘 이후 해제' }).waitFor();
    await main.getByRole('searchbox').fill('  한강런  ');
    await main.getByRole('button', { name: '검색', exact: true }).click();
    await page.waitForURL(url => url.searchParams.get('name') === '한강런');
    assert.equal(new URL(page.url()).searchParams.get('period'), null);
    await main.getByText('오늘 이후 검색 조건에 맞는 대회가 없습니다.').waitFor();
    await openSearchFilters(page);
    await dialog.getByRole('button', { name: '초기화', exact: true }).click();
    assert.equal(new URL(page.url()).searchParams.get('period'), null);
    await dialog.getByRole('button', { name: /^결과 (?:[\d,]+개 )?보기$/ }).click();
    await page.waitForURL(server.baseUrl + '/races');
    await dialog.waitFor({ state: 'hidden' });
    assert.equal(await main.getByRole('searchbox').inputValue(), '');
    assert.equal(await main.getByRole('button', { name: '오늘 이후 해제' }).count(), 1);
    await main.getByText('오늘 이후 검색 조건에 맞는 대회가 없습니다.').waitFor();
});

async function openSearchFilters(page) {
    await page.getByRole('button', { name: '필터', exact: true }).click();
    const dialog = page.getByRole('dialog', { name: '대회 필터' });
    await dialog.waitFor();
    return dialog;
}

async function mobilePage(t, options = {}) {
    const { chromium } = await import(process.env.PLAYWRIGHT_MODULE);
    const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE_PATH });
    t.after(() => browser.close());
    const page = await browser.newPage({ viewport: { width: 390, height: 844 }, locale: 'ko-KR', ...options });
    page.setDefaultTimeout(5000);
    await page.route('**/*', route => new URL(route.request().url()).origin === server.baseUrl
        ? route.continue() : route.abort());
    return page;
}

async function mobileSearch(t) {
    const page = await mobilePage(t);
    // The built app runs without the production /api reverse proxy.
    await page.route(url => url.pathname === '/api/v1/races/', route => {
        const params = new URL(route.request().url()).searchParams;
        return route.fulfill({ json: { count: params.get('period') === 'all' ? 1 : 0 } });
    });
    return page;
}

test('focusing the race name shows one focus ring around the search bar', {
    skip: !process.env.PLAYWRIGHT_MODULE,
}, async t => {
    const page = await mobileSearch(t);
    await page.goto(server.baseUrl + '/races', { waitUntil: 'networkidle' });
    const input = page.getByRole('searchbox', { name: '대회명' });
    await input.click();
    const rings = await input.evaluate(field => ({
        input: getComputedStyle(field).boxShadow,
        bar: getComputedStyle(field.parentElement).boxShadow,
    }));
    assert.notEqual(rings.bar, 'none');
    assert.equal(rings.input, 'none');

    await page.keyboard.press('Shift+Tab');
    const submit = page.getByRole('search').getByRole('button', { name: '검색', exact: true });
    assert.notEqual(await submit.evaluate(button => getComputedStyle(button).boxShadow), 'none');
    assert.equal(await input.evaluate(field => getComputedStyle(field.parentElement).boxShadow), 'none');
});

test('search broadens the same query to the archive without creating duplicate race URL variants', async () => {
    const result = await render('/races?name=한강런&region=서울&region=경기&compare=1&period=upcoming');
    assert.equal(calls.at(-1).has('period'), false);
    assert.match(result.body, /aria-label="오늘 이후 해제"/);
    assert.match(result.body, /placeholder="대회명 검색"/);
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
    assert.match(archive.body, /2026\.12\.26/);
    await render('/races?period=all&month_from=2026-11');
    assert.equal(calls.at(-1).has('period'), false);
});
test('empty search filters open all dates without losing distance or repeated regions', {
    skip: !process.env.PLAYWRIGHT_MODULE,
}, async t => {
    const page = await mobileSearch(t);
    await page.goto(server.baseUrl + '/races?name=한강런&sport=trail_running&distance_category=short&region=서울&region=경기&month_from=2027-01&page=3', { waitUntil: 'networkidle' });
    const dialog = await openSearchFilters(page);
    const expand = dialog.getByRole('link', { name: '전체 기간에서 찾기' });
    const href = await expand.getAttribute('href');
    assert.ok(href, 'an empty interval has an all-dates action inside the advanced filters');
    const all = new URL(href, server.baseUrl);
    assert.deepEqual([...all.searchParams], [
        ['name', '한강런'], ['sport', 'trail_running'], ['distance_category', 'short'],
        ['region', '서울'], ['region', '경기'], ['period', 'all']
    ]);
    assert.equal(await dialog.getByText('결과 0개 보기').count(), 0);
    await expand.click();
    await page.waitForURL(all.href);
    await dialog.waitFor({ state: 'hidden' });
    await openSearchFilters(page);
    await dialog.getByRole('button', { name: '결과 1개 보기' }).click();
    await dialog.waitFor({ state: 'hidden' });
});
test('changing the search period or a filter uses the current typed name, including clearing it', {
    skip: !process.env.PLAYWRIGHT_MODULE,
}, async t => {
    const page = await mobileSearch(t);
    await page.goto(server.baseUrl + '/races?name=old&region=서울&region=경기&page=3', { waitUntil: 'networkidle' });
    const main = page.getByRole('main');
    const input = main.getByRole('searchbox');
    await input.fill('  겨울 & 봄  ');
    const dialog = await openSearchFilters(page);
    await dialog.getByRole('button', { name: /^개최 기간/ }).click();
    await dialog.getByRole('button', { name: '오늘 이후', exact: true }).click();
    assert.equal(new URL(page.url()).searchParams.has('period'), false);
    await dialog.getByRole('button', { name: /^결과 (?:[\d,]+개 )?보기$/ }).click();
    await page.waitForURL(url => url.searchParams.get('name') === '겨울 & 봄');
    await dialog.waitFor({ state: 'hidden' });
    assert.equal(await input.inputValue(), '겨울 & 봄');
    assert.equal(new URL(page.url()).searchParams.get('name'), '겨울 & 봄');
    assert.equal(new URL(page.url()).searchParams.has('page'), false);
    await input.fill('  한강런  ');
    await main.getByRole('button', { name: '경기 해제' }).click();
    await page.waitForURL(url => url.searchParams.getAll('region').length === 1);
    assert.deepEqual(Object.fromEntries(new URL(page.url()).searchParams), {
        name: '한강런', region: '서울'
    });
    await input.fill('');
    await main.getByRole('link', { name: '전체 기간에서 다시 찾기' }).click();
    await page.waitForURL(url => url.searchParams.get('period') === 'all');
    assert.equal(new URL(page.url()).searchParams.has('name'), false);
    assert.equal(await input.inputValue(), '');
});

test('name-only retry also follows edits made while the empty result is visible', {
    skip: !process.env.PLAYWRIGHT_MODULE,
}, async t => {
    const page = await mobileSearch(t);
    await page.goto(server.baseUrl + '/races?compare=1&name=서울&region=경기&period=upcoming', { waitUntil: 'networkidle' });
    const input = page.getByRole('searchbox');
    const retry = page.getByRole('link', { name: '대회명만으로 다시 찾기' });
    await input.fill('  봄 & 겨울  ');
    const query = new URL(await retry.getAttribute('href'), server.baseUrl).searchParams;
    assert.deepEqual(Object.fromEntries(query), { compare: '1', name: '봄 & 겨울', period: 'all' });
    await input.fill('');
    assert.equal(await retry.count(), 0);
});

test('search filter chips clear individual values without opening details or losing the comparison', {
    skip: !process.env.PLAYWRIGHT_MODULE,
}, async t => {
    const page = await mobileSearch(t);
    const path = '/races?compare=1&name=서울런&sport=trail_running&region=서울&region=경기&status=registration_open&distance_category=short&month_from=2027-01&month_to=2027-02&page=3';
    await page.goto(server.baseUrl + path, { waitUntil: 'networkidle' });
    const main = page.getByRole('main');
    const chip = label => main.getByRole('button', { name: label + ' 해제', exact: true });
    for (const label of ['서울', '경기', '트레일러닝', '접수 중', '20km 이하', '2027.01 – 2027.02']) {
        assert.equal(await chip(label).isVisible(), true, label + ' is visible and removable');
    }
    await chip('서울').click();
    await page.waitForURL(url => url.searchParams.getAll('region').length === 1);
    assert.deepEqual(Object.fromEntries(new URL(page.url()).searchParams), {
        compare: '1', name: '서울런', sport: 'trail_running', region: '경기', status: 'registration_open',
        distance_category: 'short', month_from: '2027-01', month_to: '2027-02'
    });
    await chip('2027.01 – 2027.02').click();
    await page.waitForURL(url => !url.searchParams.has('month_from') && !url.searchParams.has('month_to'));
    assert.equal(await main.getByRole('button', { name: '오늘 이후 해제' }).count(), 1);
    assert.equal(await main.getByRole('searchbox').getAttribute('placeholder'), '대회명 검색');
    await chip('접수 중').click();
    await page.waitForURL(url => !url.searchParams.has('status'));
    await chip('20km 이하').click();
    await page.waitForURL(url => !url.searchParams.has('distance_category'));
    assert.equal(new URL(page.url()).searchParams.get('sport'), 'trail_running');
    await chip('트레일러닝').click();
    await page.waitForURL(url => !url.searchParams.has('sport'));
    await main.getByRole('button', { name: '대회명 지우기' }).click();
    await page.waitForURL(url => !url.searchParams.has('name'));
    assert.equal(await main.getByRole('searchbox').inputValue(), '');
    assert.deepEqual(Object.fromEntries(new URL(page.url()).searchParams), { compare: '1', region: '경기' });
    assert.equal(await main.getByRole('dialog').count(), 0);
});

test('trail distances and region choices from the calendar remain visible on search', async () => {
    const { body } = await render('/races?sport=trail_running&distance_category=short&region=기타&region=지역&month_to=2027-01');
    assert.match(body, /placeholder="대회명 검색"/);
    assert.deepEqual(calls.at(-1).getAll('region'), ['기타']);
    assert.match(body, /aria-label="기타 해제"/);
    assert.match(body, /<button[^>]*aria-label="20km 이하 해제"[^>]*>\s*<span[^>]*>20km 이하<\/span>/);
    assert.match(body, /aria-label="2027\.01까지 해제"/);
});

test('the detail timeline is hidden unless a separate registration phase has a date', async () => {
    for (const slug of ['registration', 'winter', 'race-day-only', 'undated', 'multiday']) {
        const { body } = await render('/races/' + slug);
        const main = body.split('<main')[1].split('</main>')[0];
        assert.equal(main.includes('id="timeline"'), false, slug);
        assert.doesNotMatch(main, /<h2[^>]*>타임라인<\/h2>/, slug);
        assert.match(main, /datetime="2026-12-26"/, slug);
    }
    const additional = (await render('/races/additional')).body.split('id="timeline"')[1].split('</section>')[0];
    assert.match(additional, /datetime="2026-12-12".*추가 접수/s);
});

test('the timeline orders milestones by published day before highlighting the next registration phase', async () => {
    const { body } = await render('/races/priority-first');
    const schedule = body.split('id="timeline"')[1].split('</section>')[0];
    const entries = schedule.match(/<li\b[^>]*>[\s\S]*?<\/li>/g);
    assert.deepEqual(entries.map(row => row.match(/datetime="([^"]+)"/)[1]), [
        '2099-05-11', '2099-05-21', '2099-05-21', '2099-05-31', '2099-06-03', '2099-09-20',
    ]);
    assert.match(entries[0], /aria-current="step".*2099-05-15.*우선접수.*다음 일정/s);
    assert.match(entries[1], /접수 시작/);
    assert.match(entries[2], /본접수/);
    assert.match(entries[4], /마감.*추가 접수/s);
});

test('each registration phase shows its own start and deadline together within one timeline item', async () => {
    const { body } = await render('/races/phases');
    const schedule = body.split('id="timeline"')[1].split('</section>')[0];
    const entries = schedule.match(/<li\b[^>]*>[\s\S]*?<\/li>/g);
    assert.equal(entries.length, 5);
    for (const [label, start, end] of [
        ['얼리버드 접수', '2026.12.02 (수)', '2026.12.08 (화)'],
        ['추가 접수', '2026.12.26 (토)', '2026.12.29 (화)'],
    ]) {
        const item = entries.find(entry => entry.includes(label));
        assert.ok(item, label);
        const times = [...item.matchAll(/<time\b[^>]*datetime="([^"]+)"[^>]*>([^<]+)<\/time>/g)];
        assert.deepEqual(times.map(([, date, text]) => [date, text]), [start, end].map(text =>
            [text.slice(0, 10).replaceAll('.', '-'), text]), label);
        assert.ok(item.includes('시작') && item.includes('마감'), label);
    }
    assert.match(entries[0], /접수 시작/);
    assert.match(entries[3], /접수 마감/);
    assert.match(entries[4], /대회일/);
});

test('a registration phase crossing New Year includes the year even when the main deadline and race are in January', async () => {
    const { body } = await render('/races/new-year-phase');
    const schedule = body.split('id="timeline"')[1].split('</section>')[0];
    assert.match(schedule, /2026\.12\.29 \(화\).*2027\.01\.02 \(토\)/s);
});

test('only the published phase boundary is shown when the other date is missing', async () => {
    for (const [slug, phase, shown, missing] of [
        ['additional', '추가 접수', '시작', '마감'],
        ['today', '얼리버드', '마감', '시작'],
    ]) {
        const { body } = await render('/races/' + slug);
        const schedule = body.split('id="timeline"')[1].split('</section>')[0];
        const row = schedule.match(/<li\b[^>]*>[\s\S]*?<\/li>/g).find(item => item.includes(phase));
        assert.equal(row.match(/<time\b/g)?.length, 1);
        assert.ok(row.includes(shown) && !row.includes(missing), slug);
    }
});

test('an ongoing phase retains both dates and its status without overlap on narrow screens', {
    skip: !process.env.PLAYWRIGHT_MODULE,
}, async t => {
    const page = await mobilePage(t);
    await page.goto(server.baseUrl + '/races/ongoing-phase', { waitUntil: 'networkidle' });
    const row = page.locator('#timeline li[aria-current="step"]');
    assert.equal(await row.count(), 1);
    assert.match(await row.innerText(), /얼리버드 접수.*진행 중/s);
    assert.equal(await row.locator('time').count(), 2);
    assert.equal(await row.locator('time').last().getAttribute('datetime'), kstTodayStr());
    for (const width of [320, 375, 1024]) {
        await page.setViewportSize({ width, height: 844 });
        assert.ok(await row.evaluate(node => {
            const [dates, title] = Array.from(node.children, child => child.getBoundingClientRect());
            const [start, end] = Array.from(node.querySelectorAll('time'), time => time.getBoundingClientRect());
            return start.bottom <= end.top && dates.right <= title.left &&
                Array.from(node.querySelectorAll('div, span')).every(el => el.scrollWidth <= el.clientWidth) &&
                document.documentElement.scrollWidth <= window.innerWidth;
        }), 'registration dates, name and status fit at ' + width);
    }
});

test('the timeline shows weekdays and highlights only the current or next milestone for active races', async () => {
    const timeline = async slug => (await render('/races/' + slug)).body.split('id="timeline"')[1].split('</section>')[0];
    const schedule = await timeline('timeline');
    assert.match(schedule, /<ol\b/);
    const entries = schedule.match(/<li\b[^>]*>[\s\S]*?<\/li>/g);
    assert.equal(entries.length, 5);
    assert.match(entries[0], /2000\.11\.01 \(수\).*접수 시작/s);
    assert.match(entries[1], /2000\.11\.02 \(목\).*얼리버드/s);
    assert.match(entries[2], /aria-current="step".*2099\.01\.01 \(목\).*접수 마감.*다음 일정/s);
    assert.match(entries[3], /대회 시작/);
    assert.match(entries[4], /대회 종료/);
    assert.equal(entries.filter(row => row.includes('aria-current="step"')).length, 1);
    const today = await timeline('today');
    assert.match(today, /datetime="2000-11-15".*얼리버드/s);
    assert.match(today, /aria-current="step".*접수 마감.*오늘/s);
    const cancelled = await timeline('cancelled');
    assert.match(cancelled, /취소 전 일정/);
    assert.doesNotMatch(cancelled, /aria-current|다음 일정|오늘/);
    assert.doesNotMatch((await render('/races/review')).body, /id="timeline"/);
});

test('basic information contains both published registration dates, entry terms and race notes together', async () => {
    const { body } = await render('/races/registration');
    const main = body.split('<main')[1].split('</main>')[0];
    const basics = main.split('id="overview"')[1].split('</section>')[0];
    assert.match(basics, /대회 기본정보/);
    const period = basics.match(/접수 기간<\/dt>\s*<dd[^>]*>(.*?)<\/dd>/s)?.[1] ?? '';
    assert.match(period, /datetime="2026-11-05"[^>]*>2026\.11\.05 \(목\).*~.*datetime="2026-12-16"[^>]*>2026\.12\.16 \(수\)/s);
    assert.match(main.split('id="overview"')[0], /<dt[^>]*>참가비<\/dt>\s*<dd[^>]*>(?:<!--.*?-->|\s)*미확인/s);
    for (const fact of ['만 18세 이상', '포장도로', '출발 30분 전까지 도착해 주세요.']) {
        assert.ok(basics.includes(fact), fact);
    }
    assert.doesNotMatch(main, /접수 시작일|접수 마감일|<h2[^>]*>\s*(?:참가 안내|상세 안내)\s*<\/h2>/);
    const endOnly = (await render('/races/winter')).body.split('id="overview"')[1].split('</section>')[0];
    assert.doesNotMatch(endOnly, /접수 시작일/);
    assert.match(endOnly, /접수 마감일/);
    for (const slug of ['cancelled', 'review']) {
        const inactive = (await render('/races/' + slug)).body.split('id="overview"')[1].split('</section>')[0];
        assert.doesNotMatch(inactive, /접수 기간|접수 시작일|접수 마감일/);
    }
});

test('registration is directly accessible beside the heart for common and staggered starts', {
    skip: !process.env.PLAYWRIGHT_MODULE,
}, async t => {
    const page = await mobilePage(t);
    await page.setViewportSize({ width: 320, height: 568 });
    const main = page.getByRole('main');
    for (const [slug, name] of [
        ['with-address', '참가비 확인 및 접수 ↗'],
        ['waves', '참가비 확인 및 접수 ↗'],
        ['courses#start-time', '참가 신청하기 ↗'],
    ]) {
        await page.goto(server.baseUrl + '/races/' + slug, { waitUntil: 'networkidle' });
        assert.equal(await main.getByRole('tab').count(), 0, slug);
        const register = main.getByRole('link', { name, exact: true });
        assert.equal(await register.count(), 1);
        assert.equal(await register.getAttribute('href'), sample.officialUrl);
        assert.equal(await register.getAttribute('target'), '_blank');
        assert.ok(await register.evaluate(link => {
            const box = link.getBoundingClientRect();
            return box.top >= 0 && box.bottom <= innerHeight && link.contains(
                document.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2)
            );
        }), slug + ' must leave registration in view and tappable');
        assert.ok(await main.locator('#start-time').isVisible());
        assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    }
});

test('the course and its start time are paired inline without a second timetable', async () => {
    const { body } = await render('/races/courses');
    const main = body.split('<main')[1].split('</main>')[0];
    assert.equal(main.includes('role="tablist"'), false);
    assert.equal(main.includes('role="tabpanel"'), false);
    const overview = main.split('id="overview"')[1].split('</section>')[0];
    assert.ok(overview.includes('id="start-time"'));
    assert.ok(overview.match(/<tr\b[^>]*>(?:(?!<\/tr>)[\s\S])*21\.0975km(?:(?!<\/tr>)[\s\S])*08:15/));
    assert.equal(main.match(/08:15/g)?.length, 1);
});

test('one labelled heart button saves and removes a race across reloads', {
    skip: !process.env.PLAYWRIGHT_MODULE,
}, async t => {
    const page = await mobilePage(t, { isMobile: true, hasTouch: true });
    await page.goto(server.baseUrl + '/races/waves', { waitUntil: 'networkidle' });
    const main = page.getByRole('main');
    // Voice control finds the button by the words it shows. aria-pressed carries the state.
    const save = main.getByRole('button', { name: '관심 저장', exact: true, pressed: false });
    const remove = main.getByRole('button', { name: '관심 저장됨', exact: true, pressed: true });
    assert.equal(await save.count(), 1);
    assert.equal((await save.innerText()).trim(), '관심 저장');
    // Small buttons grow to 40px on touch screens (docs/design-audit/endurohub-design-system-proposal.md).
    assert.ok(await save.evaluate(button => button.offsetWidth >= 44 && button.offsetHeight >= 40));
    assert.equal(await save.locator('svg').getAttribute('fill'), 'none');
    await save.click();
    assert.equal(await remove.count(), 1);
    assert.equal((await remove.innerText()).trim(), '관심 저장됨');
    assert.equal(await remove.locator('svg').getAttribute('fill'), 'currentColor');
    await page.reload({ waitUntil: 'networkidle' });
    await remove.click();
    await page.reload({ waitUntil: 'networkidle' });
    assert.equal(await save.count(), 1);
});

test('race information includes the venue, parking, map and course without a venue tab or repeated rows', async () => {
    const { body } = await render('/races/with-address');
    const main = body.split('<main')[1].split('</main>')[0];
    assert.equal(main.includes('id="location-tab"'), false, 'the venue is part of race information');
    const info = main.split('id="race-info"')[1].split('id="reviews"')[0];
    assert.ok(info.includes('id="location"'));
    assert.ok(info.includes('id="course-map"') && info.includes('/images/course-map.jpg'));
    assert.ok(info.includes('https://map.kakao.com/link/map/') && info.includes('지도에서 보기'));
    for (const value of ['평화광장', '서울 마포구 월드컵로 251', '평화의공원 주차장']) {
        const text = main.replace(/<[^>]+>/g, ' ');
        assert.equal(text.split(value).length - 1, 1, value);
    }
});

test('venue keeps a usable directions link without an empty map if the SDK fails to load', {
    skip: !process.env.PLAYWRIGHT_MODULE,
}, async t => {
    const page = await mobilePage(t);
    const map = page.locator('#detail-kakao-map');
    const directions = page.getByRole('link', { name: '지도에서 보기 ↗' });
    const sdk = 'https://dapi.kakao.com/v2/maps/sdk.js';
    const failed = page.waitForEvent('requestfailed', req => req.url().startsWith(sdk));
    await page.goto(server.baseUrl + '/races/with-address', { waitUntil: 'networkidle' });
    await failed;
    assert.ok(await directions.isVisible());
    assert.ok(await map.isHidden(), 'the timeline should follow the address without a blank frame');

    await page.route(sdk + '**', route => route.fulfill({ contentType: 'application/javascript', body:
        'window.kakao = { maps: { load: callback => callback(), LatLng: class {}, Marker: class {}, ' +
        'Map: class { constructor(node) { node.textContent = "지도"; } }, InfoWindow: class { open() {} } } };'
    }));
    await page.reload({ waitUntil: 'networkidle' });
    assert.equal(await map.innerText(), '지도');
    assert.ok(await map.isVisible());
    assert.ok(await directions.isVisible());
});

test('direct visits keep the fallback, registration deadline, and only meaningful venue panels', async () => {
    const { body } = await render('/races/winter');
    assert.match(body, /‹ 대회 검색/);
    assert.match(body, /마감 D-4/);
    assert.doesNotMatch(body, /접수 마감 D-/, 'an open race must not read as already closed');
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
test('partial course fees show the known range only together with the unconfirmed courses', async () => {
    const { body } = await render('/races/partial-fees');
    const main = body.split('<main')[1].split('</main>')[0];
    for (const label of ['42.195km', '미확인', '60,000원', '40,000원']) assert.ok(main.includes(label), label);
    const summary = main.split('id="overview"')[0].replace(/<[^>]*>/g, ' ').replace(/\s+/g, ' ');
    assert.match(summary, /참가비 40,000 ~ 60,000원 일부 종목 미확인 종목별 참가비 보기/);
});
test('complete course fees and the save action are visible in the race summary', async () => {
    const { body } = await render('/races/same-time-fees');
    const hero = body.split('id="race-top"')[1].split('id="overview"')[0];
    assert.match(hero, /30,000 ~ 50,000원/);
    assert.equal((hero.match(/>관심 저장</g) ?? []).length, 1);
    assert.ok(hero.indexOf('>관심 저장<') < hero.indexOf('rd-profile'));
});
test('official confirmation shows only verified facts while registration is under review', async () => {
    for (const i of [0, 1]) {
        const { head, body } = await render('/races/official-' + i);
        const main = body.split('<main')[1].split('</main>')[0];
        assert.ok(main.includes('평화광장') && main.includes('datetime="2026-12-26"'));
        assert.ok(main.includes('https://example.org/event/42'));
        assert.doesNotMatch(main, /08:00|접수하기|마감 D-|2026-12-16/);
        assert.doesNotMatch(head, /"SportsEvent"/);
        for (const term of ['18km', '10km', '29,800', 'id="course-map"']) {
            assert.equal(main.includes(term), i === 0, term);
        }
    }
});
test('unconfirmed races do not publish a map, registration CTA, offer or misleading schedule', async () => {
    const { head, body } = await render('/races/review');
    assert.match(body, /대회 정보 확인 필요/);
    assert.doesNotMatch(body, /class="rd-cancel-notice/, 'a race under review must not use the cancellation notice');
    assert.doesNotMatch(body, /마감 D-|접수하기|참가비 확인 및 접수|지도에서 보기|대회 시간대 날씨|미확인 장소|미확인 주소|08:00/);
    assert.doesNotMatch(head, /"SportsEvent"/);
});
test('multi-day trail links to the visible course schedule without implying one shared start', async () => {
    const { body } = await render('/races/trail-schedule');
    const top = body.split('id="race-top"')[1].split('</section>')[0];
    assert.match(top, /2027\.04\.03 .*~.*2027\.04\.04/s);
    assert.ok(top.includes('id="start-time"') && top.includes('href="#description"'));
    assert.ok(top.includes('코스별 출발일') && !top.includes('07:00'));
    const description = body.split('id="description"')[1].split('</section>')[0];
    assert.ok(description.includes('JTR 5는 4월 4일 10:00'));
    assert.ok(!description.includes('rd-ov-desc--clamp') && !description.includes('더보기'));
    const official = (await render('/races/trail-official')).body.split('id="race-top"')[1].split('</section>')[0];
    assert.ok(!official.includes('href="#description"') && !official.includes('07:00'));
    assert.match(official, /코스별 출발일.*href="https:\/\/example.org\/?"/s);
    const uncertain = (await render('/races/trail-review')).body.split('id="race-top"')[1].split('</section>')[0];
    assert.ok(!uncertain.includes('코스별 출발일') && !uncertain.includes('07:00'));
});

test('a single distinct start stays in the summary with no tabs, including the original start-time anchor', async () => {
    for (const slug of ['winter', 'with-address', 'common-start']) {
        const { body } = await render('/races/' + slug);
        const main = body.split('<main')[1].split('</main>')[0];
        assert.equal(main.includes('role="tablist"'), false, slug);
        assert.equal(main.includes('role="tabpanel"'), false, slug);
        const summary = main.split('id="race-top"')[1].split('</section>')[0];
        assert.ok(summary.includes('id="start-time"') && summary.includes('08:00'), slug);
    }
});
test('common times and wave starts are printed once, keeping per-course fees and distances in the basics', async () => {
    for (const slug of ['common-start', 'waves', 'same-time-fees']) {
        const { body } = await render('/races/' + slug);
        const main = body.split('<main')[1].split('</main>')[0];
        const visible = main.replace(/<[^>]+>/g, ' ');
        assert.equal(visible.match(/08:00/g)?.length, 1, slug);
        assert.doesNotMatch(visible, /종목별 참가 안내/);
        if (slug === 'waves') assert.equal(visible.match(/11:00/g)?.length, 1);
        if (slug === 'same-time-fees') {
            const basics = main.split('id="overview"')[1].split('</section>')[0];
            assert.match(basics, /하프.*21\.098km.*50,000원.*10km.*30,000원/s);
            assert.equal(visible.match(/50,000원/g)?.length, 2);
        }
    }
});
test('the summary lists one distance and both start groups for a wave start', async () => {
    const { body } = await render('/races/waves');
    assert.equal(body.includes('id="start-time-tab"'), false);
    assert.equal(body.match(/id="start-time"/g)?.length, 1);
    assert.match(body, /<dt\b[^>]*>종목<\/dt><dd\b[^>]*>10km<\/dd>/);
    assert.match(body, /<dt\b[^>]*>출발 시간<\/dt><dd\b[^>]*>08:00, 11:00<\/dd>/);
});
test('guests can save before logging in and choose whether to transfer favorites afterwards', async () => {
    const { body } = await render('/races/winter');
    assert.match(body, /로그인 없이 이 브라우저에 저장할 수 있습니다/);
    assert.match(body, /관심 저장/);
    const login = (await render('/auth/login?next=%2Fmypage%2Ffavorites')).body;
    assert.match(login, /이 브라우저에 저장한 대회를 계정으로 옮겨 주세요/);
    assert.match(login, /href="\/mypage\/favorites"/);
    assert.doesNotMatch((await render('/auth/login')).body, /관심 대회를 다른 기기에서도 보려면/);
});

test('empty favorites quote the save button as the race page shows it', async () => {
    const hero = (await render('/races/winter')).body.split('id="race-top"')[1];
    const [, label] = hero.match(/<button\b[^>]*aria-pressed="false"[^>]*>(?:(?!<\/button>)[\s\S])*<span[^>]*>([^<]+)<\/span>/);
    const favorites = (await render('/mypage/favorites', 'member')).body;
    assert.match(favorites, new RegExp('대회 상세에서 ‘' + label + '’을 누르면'));
});

test('course guide keeps the published distance, start times and distinct fee states', async () => {
    const { body } = await render('/races/courses');
    const guide = body.match(/<section id="courses"[^>]*>([\s\S]*?)<\/section>/)?.[1];
    assert.ok(guide);
    const rows = [...guide.matchAll(/<tr\b[^>]*>([\s\S]*?)<\/tr>/g)]
        .map(([, row]) => row.replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim());
    assert.deepEqual(rows, [
        '코스 출발 제한 시간 참가비',
        '하프 (21.0975km) 출발 08:15 제한 시간 2시간 30분 55,000원',
        '가족 걷기 3km 출발 08:00 제한 시간 — 무료',
        '10K 출발 08:00 제한 시간 — 미확인'
    ]);
    const simple = (await render('/races/winter')).body.split('id="courses"')[1].split('</div>')[0];
    assert.match(simple, /10km/);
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
    assert.deepEqual([...calls.at(-1)], [['ordering', 'race_date'], ['name', '겨울']]);
    const multi = await render('/races/multiday');
    assert.match(multi.body, /datetime="2026-12-26"[\s\S]*datetime="2026-12-28"/);
    assert.match(multi.body.split('id="race-top"')[1].split('</section>')[0], /2026\.12\.26 \(토\).*2026\.12\.28 \(월\)/s);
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
