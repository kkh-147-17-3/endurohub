import assert from 'node:assert/strict';
import { before, after, test } from 'node:test';
import { startToolsServer } from './support/tools-server.mjs';

const entries = [
    { name: '5km 금산군민', price: 15000 },
    { name: '5km 타지역', price: 40000, note: '러닝화 제공' },
    { name: '하프', price: 50000 },
];
const guide = {
    heading: '지역별 참가비 비교', summary: '금산군민과 타지역 5km 참가비가 다릅니다.',
    startTime: '09:00:00', cutoff: '06:00:00', operator: '운영 단체',
    checked: '2026-12-13', entries, notes: ['하프 제한시간은 3시간입니다.'],
    sources: [{ label: '대회요강', url: 'https://example.org/guide' }],
};
const race = {
    id: 42, title: '참가 안내 테스트', sport: 'running', sportLabel: '마라톤',
    raceDate: '2027-03-13', raceEndDate: null, startTime: '09:00:00',
    location: '대회장', region: '충남', status: 'registration_open', statusLabel: '접수중',
    daysUntilRace: 90, daysUntilRegistrationEnd: 49, distances: [{ name: '5km', distanceMeter: 5000 }],
    description: '신청과 입금 기한은 접수 시스템 기준입니다.', organizer: '금산군육상연맹',
    officialUrl: 'https://example.org/event', courseImageSrcs: [], giveawayImageSrcs: [],
    registrationStart: '2026-10-29', registrationEnd: '2027-01-31', registrationPhases: [],
    createdAt: '2026-12-13T00:00:00Z', updatedAt: '2026-12-13T00:00:00Z',
    entryGuide: guide, entryFee: entries.map(row => ({ distance: row.name, fee: String(row.price) })),
    minimumCondition: '최저가는 금산군민 5km 기준',
};
let server;
before(async () => {
    server = await startToolsServer({ respond(req, res, { path }) {
        const slug = path.match(/^\/api\/v1\/races\/([a-z]+)\/$/)?.[1];
        if (!slug) return false;
        const extra = slug === 'past' ? {
            status: 'finished', raceEndDate: '2027-03-14', entryGuide: { ...guide, untimed: true, startTime: undefined }
        } : slug === 'closed' ? { status: 'registration_closed' } : {};
        res.end(JSON.stringify({
            race: { ...race, slug, ...extra }, relatedRaces: [], relatedPosts: [], reviews: [],
            reviewStats: { count: 0, average: 0 }, hasReviewed: false, seasonRecords: [],
        }));
        return true;
    } });
});
after(async () => { await server?.close(); });

async function inspect(slug) {
    const response = await fetch(server.baseUrl + '/races/' + slug);
    assert.equal(response.status, 200);
    const html = await response.text();
    const [head, rest] = html.split('</head>');
    const body = rest.split('</main>')[0];
    const event = [...head.matchAll(/<script type="application\/ld\+json">([^<]*)<\/script>/g)]
        .map(match => JSON.parse(match[1])).find(s => s['@type'] === 'SportsEvent');
    return { head, body, event };
}

test('public HTML and event markup retain the conditions on each registration price', async () => {
    const { head, body, event } = await inspect('local');
    assert.ok(head.includes(guide.heading));
    assert.ok(head.includes(guide.summary) && body.includes(guide.summary));
    for (const text of [guide.operator, guide.notes[0], guide.sources[0].url, race.minimumCondition,
        '2026.10.29', '2027.01.31', '06:00', 'href="/races/year/2027"', 'href="#courses"']) {
        assert.ok(body.includes(text), text);
    }
    assert.equal(event.organizer.name, race.organizer);
    assert.equal(event.startDate, '2027-03-13T09:00:00+09:00');
    assert.equal(event.endDate, undefined);
    assert.ok(event.image.includes('/og/races/local'));
    assert.deepEqual(event.offers.map(o => [o.name, o.price]), entries.map(e => [e.name, String(e.price)]));
    for (const offer of event.offers) {
        assert.equal(offer.availability, 'https://schema.org/InStock');
        assert.equal(offer.validFrom, race.registrationStart);
        assert.equal(offer.validThrough, '2027-01-31T06:00:00+09:00');
        assert.equal(offer.priceCurrency, 'KRW');
        assert.ok(body.includes(offer.name) && body.includes(Number(offer.price).toLocaleString('ko-KR') + '원'));
    }
});

test('past and closed fees stay informative without promoting unavailable tickets', async () => {
    const { body, event } = await inspect('past');
    assert.ok(body.includes('공식 기록을 측정하지 않은 행사'));
    assert.equal(event.startDate, '2027-03-13');
    assert.equal(event.endDate, '2027-03-14');
    assert.equal(event.offers, undefined);
    assert.equal((await inspect('closed')).event.offers, undefined);
});
