import assert from 'node:assert/strict';
import { after, before, test } from 'node:test';
import { kstTodayStr } from '../src/lib/date.ts';
import { startToolsServer } from './support/tools-server.mjs';

const today = Date.parse(kstTodayStr());
const date = days => new Date(today + days * 86400000).toISOString().slice(0, 10);
const race = (id, slug, extra = {}) => ({
    id, slug, title: '수원 하프 ' + id, sport: 'running', sportLabel: '마라톤', region: '경기',
    distances: [{ name: '하프', distanceMeter: 21098 }], raceDate: date(45 + id),
    status: 'registration_open', statusLabel: '접수 중', registrationStart: date(-10),
    registrationEnd: date(12), daysUntilRegistrationEnd: 12, ...extra
});
const closed = { status: 'registration_closed', statusLabel: '접수 마감', registrationEnd: date(-1), daysUntilRegistrationEnd: -1 };
const next = race(2, '수원-다음-회차');
const local = [3, 4, 5, 6].map(id => race(id, 'near-' + id));
const other = race(7, 'other');
const away = race(11, 'away', { region: '서울', registrationEnd: date(5), daysUntilRegistrationEnd: 5 });
const localChoice = race(12, 'localchoice');
const relatedRaces = [{ label: '연관 대회', races: [away, localChoice, other] }];
const tail = [race(14, 'seventh'), race(15, 'eighth'), race(16, 'ninth')];
const pastRaces = [-45, -4, 6, 45].map((offset, index) => ({
    id: 20 + index, slug: '지난-수원-마라톤-' + index,
    title: '수원 호수 마라톤 ' + index, raceDate: date(-320 + offset)
}));
const cases = {
    history: { nextEdition: { ...next, ...closed }, nearbyRaces: local.slice(0, 3), pastRaces },
    historyonly: { relatedRaces: [], pastRaces: pastRaces.slice(0, 1) },
    nohistory: { pastRaces: [] },
    combined: {
        nearbyRaces: local.slice(0, 3),
        relatedRaces: [{ label: '연관 대회', races: [away, localChoice, other, ...tail] }]
    },
    ninth: { race: tail[2], relatedRaces: [] },
    swap: { nearbyRaces: [], relatedRaces },
    localchoice: { race: localChoice, relatedRaces: [] },
    away: { race: away, relatedRaces: [] },
    archive: {
        nextEdition: { ...next, ...closed },
        nearbyRaces: [
            race(1, 'self'), race(8, 'closed', closed), race(9, 'review', { scheduleUnderReview: true }),
            local[0], local[0], ...local.slice(1)
        ]
    },
    available: { nextEdition: next, nearbyRaces: local },
    upcoming: { nextEdition: { ...next, status: 'upcoming', registrationStart: date(3), registrationEnd: null } },
    unconfirmed: { nextEdition: { ...next, status: 'upcoming', registrationStart: null, registrationEnd: null } },
    ending: { nextEdition: { ...next, registrationStart: null, registrationEnd: date(0), daysUntilRegistrationEnd: 0 } },
    stale: { nextEdition: { ...next, registrationEnd: date(-2) } },
    disputed: { nextEdition: { ...next, scheduleUnderReview: true } },
    cancelled: { nextEdition: { ...next, status: 'cancelled' } },
    reversed: { nextEdition: { ...next, registrationStart: date(24) } },
    same: { nextEdition: { ...next, slug: 'same' } },
    alone: { nextEdition: null, relatedRaces: [] },
    unsafe: { nextEdition: null },
    full: { nextEdition: null, nearbyRaces: [local[0]] },
    ranked: { nextEdition: null, nearbyRaces: [
        { ...local[0], registrationEnd: date(10), daysUntilRegistrationEnd: 10 },
        { ...local[1], registrationEnd: date(1), daysUntilRegistrationEnd: 1 },
        { ...local[2], registrationEnd: date(0), daysUntilRegistrationEnd: 0 },
    ] },
    empty: { nextEdition: null, nearbyRaces: [] },
    legacy: {}
};

let server;
function startRaceServer(firstCardMode) {
    return startToolsServer({ firstCardMode, respond(_req, res, { path }) {
        const slug = path.match(/^\/api\/v1\/races\/([a-z]+)\/$/)?.[1];
        if (!Object.hasOwn(cases, slug)) return false;
        const source = race(1, slug, slug === 'full' ? closed : {
            status: 'finished', statusLabel: '종료', raceDate: date(-320),
            registrationStart: date(-400), registrationEnd: date(-350), daysUntilRegistrationEnd: null
        });
        source.officialUrl = 'https://example.org/official';
        source.recapUrl = slug === 'unsafe' ? 'javascript:unsafe()' : 'https://example.org/recap';
        res.end(JSON.stringify({
            race: source, relatedRaces: [{ label: '연관 대회', races: [other] }], ...cases[slug],
            reviews: [], reviewStats: { count: 0 }, seasonRecords: []
        }));
        return true;
    } });
}
before(async () => { server = await startRaceServer('ab'); });
after(async () => { await server?.close(); });

async function render(slug, session, app = server) {
    const response = await fetch(app.baseUrl + '/races/' + slug, {
        headers: session ? { cookie: 'ehub_sid=' + session } : {}
    });
    assert.equal(response.status, 200);
    return (await response.text()).replace(/<script\b[^>]*>[\s\S]*?<\/script>/g, '').replace(/<!--[\s\S]*?-->/g, '');
}

function panel(html) {
    const start = html.indexOf('id="race-options"');
    assert.ok(start >= 0, 'the options are visible in the initial HTML');
    assert.ok(start < html.indexOf('id="overview"'));
    assert.ok(start < html.indexOf('id="related"'));
    return html.slice(start, html.indexOf('</section>', start));
}
const links = section => [...section.matchAll(/href="(\/races\/[^"]+)"/g)].map(m => m[1]);
const nextPath = '/races/' + encodeURIComponent(next.slug);

test('all four past races have visible canonical links in the initial HTML after the existing recommendations', async () => {
    const html = await render('history');
    assert.deepEqual(links(panel(html)), [nextPath]);
    const related = html.split('id="related"')[1].split('</section>')[0];
    assert.deepEqual(links(related), ['/races/near-3', '/races/near-4', '/races/near-5']);
    assert.ok(html.indexOf('id="past-races"') > html.indexOf('id="related"'));
    const past = html.split('id="past-races"')[1].split('</section>')[0];
    assert.deepEqual(links(past), pastRaces.map(r => '/races/' + encodeURIComponent(r.slug)));
    for (const r of pastRaces) {
        assert.ok(past.includes(r.title));
        assert.ok(past.includes('datetime="' + r.raceDate + '"'));
    }
    assert.doesNotMatch(past, /nofollow|<details|<button|접수 중|마감 임박/);
});

test('past links work on their own and disappear for empty or older API responses', async () => {
    const html = await render('historyonly');
    assert.doesNotMatch(html, /id="related"/);
    assert.match(html, /id="past-races"/);
    const past = html.split('id="past-races"')[1].split('</section>')[0];
    assert.deepEqual(links(past), ['/races/' + encodeURIComponent(pastRaces[0].slug)]);
    assert.doesNotMatch(await render('nohistory'), /id="past-races"/);
    assert.doesNotMatch(await render('legacy'), /id="past-races"/);
});

test('first card experiment preserves A and promotes the local race only in B without nearby races', async () => {
    for (const [session, first, second] of [
        ['browser-a', 'away', 'localchoice'], ['browser-c', 'localchoice', 'away']
    ]) {
        const html = await render('swap', session);
        const section = html.split('id="related"')[1].split('</section>')[0];
        assert.deepEqual(links(section), ['/races/' + first, '/races/' + second, '/races/other']);
        assert.match(section, /추천순/);
    }
    const response = await fetch(server.baseUrl + '/races/swap', { headers: { cookie: 'ehub_sid=browser-c' } });
    assert.match(response.headers.get('cache-control') ?? '', /private, no-store/);
    assert.doesNotMatch(await response.text(), /browser-c/);
});

test('off keeps the original first card even for a B browser', async t => {
    const off = await startRaceServer('off');
    t.after(() => off.close());
    const html = await render('swap', 'browser-c', off);
    const section = html.split('id="related"')[1].split('</section>')[0];
    assert.match(section, /추천순/);
    assert.deepEqual(links(section), ['/races/away', '/races/localchoice', '/races/other']);
});

test('a closed next edition comes first with three distinct open alternatives after the community', async () => {
    const html = await render('archive');
    const section = panel(html);
    assert.match(section, /다음 회차/);
    assert.match(section, /접수 마감/);
    assert.match(section, /대회 정보 보기/);
    assert.doesNotMatch(section, /접수 안내 보기/);
    assert.deepEqual(links(section), [nextPath]);
    assert.ok(html.indexOf('id="related"') > html.indexOf('id="records"'));
    const related = html.split('id="related"')[1].split('</section>')[0];
    assert.deepEqual(links(related), ['/races/near-3', '/races/near-4', '/races/near-5']);
    assert.match(related, /경기 인근/);
    assert.match(related, /전국/);
    assert.match(related, /마감 임박순/);
    assert.match(related, /대회일순/);
});

test('an open next edition takes precedence over alternatives', async () => {
    const section = panel(await render('available'));
    assert.match(section, /다음 회차/);
    assert.match(section, /접수 중/);
    assert.match(section, /접수 안내 보기/);
    assert.match(section, /접수 기간/);
    for (const d of [next.raceDate, next.registrationStart, next.registrationEnd]) {
        assert.ok(section.includes(`datetime="${d}"`));
    }
    assert.deepEqual(links(section), [nextPath]);
});

test('recommended order keeps the API proximity order and clearly identifies the half course', async () => {
    const html = await render('ranked');
    const section = html.split('id="related"')[1].split('</section>')[0];
    assert.deepEqual(links(section), ['/races/near-3', '/races/near-4', '/races/near-5']);
    assert.match(section, /추천순/);
    assert.match(section, /내일 마감.*오늘 마감/s);
    assert.match(section, /경기<\/span>\s*<span[^>]*>하프/);
});

async function experimentPage(t, session) {
    const { chromium } = await import(process.env.PLAYWRIGHT_MODULE);
    const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE_PATH });
    t.after(() => browser.close());
    const page = await browser.newPage({ locale: 'ko-KR' });
    page.setDefaultTimeout(7000);
    await page.context().addCookies([{ name: 'ehub_sid', value: session, url: server.baseUrl }]);
    const events = [];
    await page.route('**/*', route => {
        const url = new URL(route.request().url());
        if (url.origin !== server.baseUrl) return route.abort();
        if (url.pathname !== '/api/v1/events/') return route.continue();
        events.push(...route.request().postDataJSON());
        return route.fulfill({ status: 202, body: '{}' });
    });
    const placements = kind => events.filter(e => e.event_type === 'recommendation_' + kind).map(e => e.properties);
    async function waitForEvent(kind, position) {
        for (let i = 0; i < 70; i++) {
            const item = placements(kind).find(e => e.position === position);
            if (item) return item;
            await new Promise(resolve => setTimeout(resolve, 100));
        }
        assert.fail('Missing recommendation_' + kind + ' at ' + position + ': ' + JSON.stringify(events));
    }
    return { page, placements, waitForEvent };
}

for (const [session, variant, slug, id, original, days] of [
    ['browser-a', 'A', 'away', '11', 1, 5], ['browser-c', 'B', 'localchoice', '12', 2, 12],
]) {
    test('first card tracking links eligible impressions and clicks in ' + variant, {
        skip: !process.env.PLAYWRIGHT_MODULE,
    }, async t => {
        const { page, waitForEvent, placements } = await experimentPage(t, session);
        await page.goto(server.baseUrl + '/races/swap', { waitUntil: 'networkidle' });
        const first = page.locator('#related li a').first();
        assert.equal(await first.getAttribute('href'), '/races/' + slug);
        await first.click();
        await page.waitForURL(server.baseUrl + '/races/' + slug);
        const click = await waitForEvent('click', 1);
        const impression = await waitForEvent('impression', 1);
        assert.match(impression.list_id ?? '', /^[a-f0-9-]{36}$/);
        assert.deepEqual(impression, {
            surface: 'detail', item_type: 'race', item_id: id, position: 1, strategy: 'related',
            experiment: 'detail_first_v1', variant, eligible: true, scope: 'all', sort: 'recommended',
            list_id: impression.list_id, source_id: '1', original_position: original, days_left: days
        });
        assert.match(click.click_id ?? '', /^[a-f0-9-]{36}$/);
        assert.deepEqual(click, { ...impression, click_id: click.click_id });
        assert.deepEqual(await waitForEvent('arrival', 1), click);
        await page.goBack();
        await page.goForward();
        await page.reload({ waitUntil: 'networkidle' });
        assert.equal(placements('arrival').length, 1);
    });
}

test('manual deadline sort in B uses the earlier deadline and does not attribute that click to the experiment', {
    skip: !process.env.PLAYWRIGHT_MODULE,
}, async t => {
    const { page, waitForEvent, placements } = await experimentPage(t, 'browser-c');
    await page.goto(server.baseUrl + '/races/swap', { waitUntil: 'networkidle' });
    const first = page.locator('#related li a').first();
    await first.scrollIntoViewIfNeeded();
    const initial = await waitForEvent('impression', 1);
    assert.equal(initial.eligible, true);
    await page.getByRole('combobox', { name: '추천 대회 정렬' }).selectOption('마감 임박순');
    assert.equal(await first.getAttribute('href'), '/races/away');
    await first.click();
    await page.waitForURL(server.baseUrl + '/races/away');
    const click = await waitForEvent('click', 1);
    assert.equal(click.eligible, false);
    assert.equal(click.sort, 'deadline');
    assert.notEqual(click.list_id, initial.list_id);
    assert.equal(placements('arrival').length, 0);
    await page.goBack();
    assert.equal(await first.getAttribute('href'), '/races/away');
});

test('nearby races lead nationwide in B and expanded positions 7–9 keep a shared ineligible list', {
    skip: !process.env.PLAYWRIGHT_MODULE,
}, async t => {
    const { page, waitForEvent, placements } = await experimentPage(t, 'browser-c');
    await page.goto(server.baseUrl + '/races/combined', { waitUntil: 'networkidle' });
    const panel = page.locator('#related');
    const cards = panel.locator('li a');
    await cards.first().scrollIntoViewIfNeeded();
    const near = await waitForEvent('impression', 1);
    assert.equal(near.scope, 'nearby');
    assert.equal(near.eligible, false);
    await panel.getByRole('button', { name: '전국' }).click();
    await panel.getByRole('button', { name: '대회 6개 더 보기' }).click();
    assert.deepEqual(await cards.evaluateAll(rows => rows.map(row => row.pathname)), [
        '/races/near-3', '/races/near-4', '/races/near-5', '/races/away', '/races/localchoice',
        '/races/other', '/races/seventh', '/races/eighth', '/races/ninth'
    ]);
    await cards.nth(8).click();
    await page.waitForURL(server.baseUrl + '/races/ninth');
    const click = await waitForEvent('click', 9);
    assert.equal(click.scope, 'all');
    assert.equal(click.eligible, false);
    assert.notEqual(click.list_id, near.list_id);
    assert.deepEqual(await waitForEvent('arrival', 9), click);
    const sameList = placements('impression').filter(p => p.list_id === click.list_id);
    assert.equal(sameList.filter(p => p.position === 1).length, 1);
    for (const position of [7, 8, 9]) {
        const item = sameList.find(p => p.position === position);
        assert.equal(item?.item_id, String(tail[position - 7].id));
        assert.equal(item.original_position, position);
        assert.equal(item.eligible, false);
    }
});

test('region, ordering and expansion update the same list without duplicate races', {
    skip: !process.env.PLAYWRIGHT_MODULE,
}, async t => {
    const { chromium } = await import(process.env.PLAYWRIGHT_MODULE);
    const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE_PATH });
    t.after(() => browser.close());
    const page = await browser.newPage({ viewport: { width: 320, height: 568 }, locale: 'ko-KR' });
    page.setDefaultTimeout(5000);
    await page.route('**/*', route => new URL(route.request().url()).origin === server.baseUrl
        ? route.continue() : route.abort());
    await page.goto(server.baseUrl + '/races/ranked', { waitUntil: 'networkidle' });
    await page.locator('#race-top a[href="#related"]').click();
    const panel = page.locator('#related');
    const paths = () => panel.locator('li a').evaluateAll(links => links.map(link => link.pathname));
    const ordering = panel.getByRole('combobox', { name: '추천 대회 정렬' });
    assert.equal(await ordering.inputValue(), '추천순');
    assert.deepEqual(await paths(), ['/races/near-3', '/races/near-4', '/races/near-5']);
    await ordering.selectOption('마감 임박순');
    assert.deepEqual(await paths(), ['/races/near-5', '/races/near-4', '/races/near-3']);
    await panel.getByRole('button', { name: '전국' }).click();
    await panel.getByRole('button', { name: '대회 1개 더 보기' }).click();
    await panel.getByRole('combobox', { name: '추천 대회 정렬' }).selectOption('대회일순');
    assert.deepEqual(await paths(), ['/races/near-3', '/races/near-4', '/races/near-5', '/races/other']);
    await panel.getByRole('button', { name: '경기 인근' }).click();
    assert.deepEqual(await paths(), ['/races/near-3', '/races/near-4', '/races/near-5']);
    assert.equal(await panel.getByRole('button', { name: '접기' }).count(), 0);
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
});

test('a closed race with no successor links to nearby entries after the community', async () => {
    const html = await render('full');
    assert.doesNotMatch(html, /id="race-options"/);
    const top = html.split('id="race-top"')[1].split('</section>')[0];
    assert.match(top, /href="#related"/);
    assert.doesNotMatch(top, /near-3/);
    assert.deepEqual(links(html.split('id="related"')[1].split('</section>')[0]), ['/races/near-3']);
});

test('empty or older responses keep ordinary related races without an empty panel', async () => {
    for (const slug of ['legacy', 'empty']) {
        const html = await render(slug);
        assert.doesNotMatch(html, /id="race-options"/);
        assert.match(html, /id="related"/);
        assert.match(html, /href="\/races\/other"/);
    }
});

test('the archive separates the original organizer and recap from next registration', async () => {
    const html = await render('available');
    const top = html.slice(html.indexOf('id="race-top"'), html.indexOf('id="race-options"'));
    assert.match(top, /대회 종료.*대회일/s);
    assert.match(top, /href="https:\/\/example\.org\/official"[^>]*>주최 측 홈페이지/);
    assert.match(top, /href="https:\/\/example\.org\/recap"[^>]*>대회 후기/);
    assert.doesNotMatch(panel(html), /example\.org|지난 대회/);
    assert.equal((html.match(/href="https:\/\/example\.org\/official"/g) ?? []).length, 1);
    assert.doesNotMatch(html, /접수하기|집결지 확인|다음 회차 일정은 아직/);
    assert.doesNotMatch(await render('unsafe'), /unsafe\(\)|대회 후기 ↗/);
    assert.doesNotMatch(await render('full'), /지난 대회 자료|다음 회차 일정은 아직/);
});

test('a partial timetable distinguishes start, deadline and an unconfirmed entry', async () => {
    const upcoming = panel(await render('upcoming'));
    assert.match(upcoming, /접수 예정/);
    assert.match(upcoming, /접수 시작일/);
    assert.ok(upcoming.includes(`datetime="${date(3)}"`));
    assert.doesNotMatch(upcoming, /접수 중|마감일/);
    const ending = panel(await render('ending'));
    assert.match(ending, /오늘 마감/);
    assert.match(ending, /접수 마감일/);
    assert.ok(ending.includes(`datetime="${date(0)}"`));
    const unknown = panel(await render('unconfirmed'));
    assert.match(unknown, /접수 일정 확인 필요/);
    assert.match(unknown, /대회 정보 보기/);
    assert.doesNotMatch(unknown, /접수 중|접수 안내 보기|NaN/);
    assert.match(panel(await render('stale')), /접수 마감/);
});

test('missing, disputed, cancelled, reversed or self links never advertise an edition', async () => {
    for (const slug of ['empty', 'disputed', 'cancelled', 'reversed', 'same']) {
        const html = await render(slug);
        assert.doesNotMatch(html, /id="race-options"/);
        assert.match(html, /다음 회차 일정은 아직 확인되지 않았습니다/);
        assert.match(html, /href="#related"/);
    }
    const html = await render('alone');
    assert.doesNotMatch(html, /href="#related"/);
    assert.match(html, /href="\/running"[^>]*>마라톤 대회 일정 보기/);
});
