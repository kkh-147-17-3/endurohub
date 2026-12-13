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
const cases = {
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
    empty: { nextEdition: null, nearbyRaces: [] },
    legacy: {}
};

let server;
before(async () => {
    server = await startToolsServer({ respond(_req, res, { path }) {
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
});
after(async () => { await server?.close(); });

async function render(slug) {
    const response = await fetch(server.baseUrl + '/races/' + slug);
    assert.equal(response.status, 200);
    return (await response.text()).replace(/<script\b[^>]*>[\s\S]*?<\/script>/g, '').replace(/<!--[\s\S]*?-->/g, '');
}

function panel(html) {
    const start = html.indexOf('id="race-options"');
    assert.ok(start >= 0, 'the options are visible in the initial HTML');
    assert.ok(start < html.indexOf('id="courses"'));
    assert.ok(start < html.indexOf('id="related"'));
    return html.slice(start, html.indexOf('</section>', start));
}
const links = section => [...section.matchAll(/href="(\/races\/[^"]+)"/g)].map(m => m[1]);
const nextPath = '/races/' + encodeURIComponent(next.slug);

test('a closed next edition comes first, followed by at most three distinct open alternatives', async () => {
    const section = panel(await render('archive'));
    assert.match(section, /다음 회차/);
    assert.match(section, /접수 마감/);
    assert.match(section, /대회 정보 보기/);
    assert.doesNotMatch(section, /접수 안내 보기/);
    assert.deepEqual(links(section), [nextPath, '/races/near-3', '/races/near-4', '/races/near-5']);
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

test('a closed race with no successor still offers nearby entries at the top', async () => {
    const section = panel(await render('full'));
    assert.deepEqual(links(section), ['/races/near-3']);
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
    assert.match(top, /지난 대회일/);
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
