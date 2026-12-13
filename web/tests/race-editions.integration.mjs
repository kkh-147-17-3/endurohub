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
        res.end(JSON.stringify({
            race: source, ...cases[slug], relatedRaces: [{ label: '연관 대회', races: [other] }],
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
    assert.deepEqual(links(section), [nextPath, '/races/near-3', '/races/near-4', '/races/near-5']);
});

test('an open next edition takes precedence over alternatives', async () => {
    const section = panel(await render('available'));
    assert.match(section, /다음 회차/);
    assert.match(section, /접수 중/);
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
