import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { after, before, test } from 'node:test';
import { startToolsServer } from './support/tools-server.mjs';
import { Resvg } from '@resvg/resvg-js';

const origin = 'https://www.endurohub.kr';
const sample = {
    id: 1, slug: '한강-봄마라톤', title: '2027 서울 한강 봄 마라톤 & 전국 동호인과 함께 달리는 가족 건강 달리기 특별 대회',
    sport: 'running', sportLabel: '마라톤', raceDate: '2027-04-10', region: '서울', location: '테스트광장',
    status: 'registration_open', statusLabel: '접수 중', daysUntilRegistrationEnd: 3,
    distances: [{ name: '10km', distanceMeter: 10000, fee: 30000 }],
};
const races = [sample, { ...sample, slug: '확인중', scheduleUnderReview: true },
    { ...sample, slug: '취소', status: 'cancelled', statusLabel: '대회 취소' }];

const weekend = { ...sample, slug: '주말', raceEndDate: '2027-04-11',
    location: '서울특별시 영등포구 여의도 한강공원 이벤트광장 출발선' };
const crossYear = { ...sample, slug: '연말', raceDate: '2027-12-31', raceEndDate: '2028-01-01' };
const photoPath = '/storage/finish.jpeg?size=full&ref=42';
let server;
before(async () => {
    server = await startToolsServer({ respond(req, res, { path }) {
        if (path === '/api/v1/races/') {
            res.end(JSON.stringify({ count: 0, results: [], filters: { sports: [], regions: [], distanceCategories: {} },
                applied: { sport: [], region: [], distanceCategory: [], status: [] } }));
        } else if (path === '/api/v1/notices/') {
            res.end(JSON.stringify({ data: [], counts: { all: 0, notice: 0, racenews: 0, event: 0, urgent: 0 } }));
        } else if (path === '/api/v1/posts/') {
            res.end(JSON.stringify({ count: 0, results: [] }));
        } else if (path === '/api/v1/posts/1/' || path === '/api/v1/posts/2/') {
            const id = Number(path.split('/')[4]);
            res.end(JSON.stringify({ post: { id, title: '한강 마라톤 후기', nickname: '러너',
                content: '완주 사진', contentText: '완주 사진', createdAt: '2027-04-10T02:00:00Z',
                viewCount: 0, commentCount: 0, likeCount: 0, imageSrcs: id === 1 ? [photoPath] : ['https://', 'data:,invalid'] } }));
        } else if (path === '/api/v1/races/year/2027/') {
            res.end(JSON.stringify({ year: 2027, totalCount: 1, races: { 4: [sample] } }));
        } else if (path === '/api/v1/races/calendar/') {
            const query = new URL(req.url, 'http://fixture.local').searchParams;
            res.end(JSON.stringify({ year: Number(query.get('year')), month: Number(query.get('month')),
                sports: [], regions: [], racesGrouped: {}, previousMonth: null, nextMonth: null }));
        } else {
            const race = [...races, weekend, crossYear].find(r => decodeURIComponent(path) === '/api/v1/races/' + r.slug + '/');
            if (!race) return false;
            res.end(JSON.stringify({ race, relatedRaces: [], relatedPosts: [], reviews: [],
                reviewStats: { count: 0, average: 0 }, hasReviewed: false, seasonRecords: [] }));
        }
        return true;
    } });
});
after(async () => { await server?.close(); });

async function metadata(path) {
    const url = new URL(path, server.baseUrl);
    url.searchParams.set('utm_source', 'share');
    const response = await fetch(url);
    assert.equal(response.status, 200, path);
    const head = (await response.text()).split('</head>')[0];
    const meta = {};
    for (const [tag] of head.matchAll(/<meta\b[^>]*>/g)) {
        const entry = tag.match(/\b(property|name)="((?:og|twitter):[^"]+)"/);
        if (!entry) continue;
        const [, attribute, key] = entry;
        assert.equal(attribute, key.startsWith('og:') ? 'property' : 'name', key);
        assert.ok(!Object.hasOwn(meta, key), path + ' duplicate ' + key);
        meta[key] = tag.match(/\bcontent="([^"]*)"/)?.[1]?.replaceAll('&amp;', '&');
    }
    if (path === '/timeline') {
        assert.match(head, /<meta name="robots" content="noindex/);
        assert.doesNotMatch(head, /rel="canonical"/);
    } else if (!path.includes('?')) assert.ok(head.includes('rel="canonical" href="' + origin + path + '"'));
    assert.equal(meta['og:url'], origin + path);
    assert.equal(meta['og:locale'], 'ko_KR');
    assert.equal(meta['og:site_name'], '엔듀로허브');
    assert.ok(meta['og:type']);
    assert.equal(meta['twitter:card'], 'summary_large_image');
    for (const field of ['title', 'description', 'image', 'image:alt']) {
        assert.ok(meta['og:' + field]?.trim(), path + ' missing ' + field);
        assert.equal(meta['twitter:' + field], meta['og:' + field]);
    }
    return meta;
}

async function preview(path) {
    const meta = await metadata(path);
    assert.equal(meta['og:image:type'], 'image/png');
    assert.equal(meta['og:image:width'], '1200');
    assert.equal(meta['og:image:height'], '630');
    const image = new URL(meta['og:image']);
    assert.equal(image.origin, origin);
    assert.ok(image.searchParams.get('v'));
    // Resolve the advertised card on the fixture server, never on production.
    const card = await fetch(server.baseUrl + image.pathname + image.search);
    assert.equal(card.status, 200, image.pathname);
    assert.match(card.headers.get('content-type') ?? '', /^image\/png\b/);
    const png = Buffer.from(await card.arrayBuffer());
    assert.equal(png.toString('hex', 0, 8), '89504e470d0a1a0a');
    assert.equal(png.toString('ascii', 12, 16), 'IHDR');
    assert.deepEqual([png.readUInt32BE(16), png.readUInt32BE(20)], [1200, 630]);
    assert.equal(png.toString('ascii', png.length - 8, png.length - 4), 'IEND');
    // Decode just the top-left brand area, including on dynamically rendered race cards.
    const crop = new Resvg(`<svg xmlns="http://www.w3.org/2000/svg" width="80" height="64">
        <image x="-68" y="-40" width="1200" height="630" href="data:image/png;base64,${png.toString('base64')}"/>
    </svg>`, { font: { loadSystemFonts: false } }).render().pixels;
    let green = 0;
    for (let i = 0; i < crop.length; i += 4) {
        if (crop[i] < 100 && crop[i + 1] > 170 && crop[i + 2] < 165) green++;
    }
    assert.ok(green > 500, image.pathname + ' 리본 심벌 누락');
    return { meta, image, hash: createHash('sha256').update(png).digest('hex') };
}

test('public menus advertise distinct, accessible sharing cards', async () => {
    const pages = ['/', '/calendar?month=4&year=2025', '/races', '/races?compare=1', '/races/year/2027', '/timeline', '/community', '/notice', '/tools',
        '/tools/pace-calculator', '/tools/vo2max', '/tools/race-predictor', '/tools/training-plan', '/running-terms',
        '/running', '/swimming', '/trail-running', '/cycling', '/triathlon'];
    const hashes = new Set();
    for (const path of pages) {
        const { meta, hash } = await preview(path);
        if (path === '/races/year/2027') assert.match(meta['og:title'], /2027/);
        assert.ok(!hashes.has(hash), path + ' repeated a different page’s card');
        hashes.add(hash);
    }
});

test('posts preserve uploaded photos without guessing dimensions and fall back to a community card', async () => {
    const photo = await metadata('/posts/1');
    assert.equal(photo['og:type'], 'article');
    assert.equal(photo['og:image'], origin + photoPath);
    for (const field of ['type', 'width', 'height']) assert.ok(!Object.hasOwn(photo, 'og:image:' + field));
    const fallback = await preview('/posts/2');
    assert.equal(fallback.meta['og:type'], 'article');
    assert.equal(fallback.image.pathname, '/images/og-community.png');
});

test('Korean slugs are encoded once and cards distinguish open, unverified and cancelled races', async () => {
    const hashes = new Set();
    for (const race of races) {
        const path = '/races/' + encodeURIComponent(race.slug);
        const { meta, image, hash } = await preview(path);
        assert.equal(image.pathname, '/og' + path);
        assert.equal(meta['og:title'], race.title);
        assert.ok(meta['og:image:alt'].includes(race.title));
        for (const text of [meta['og:description'], meta['og:image:alt']]) {
            if (race.scheduleUnderReview || race.status === 'cancelled') {
                assert.match(text, race.scheduleUnderReview ? /확인|검토/ : /취소/);
                assert.doesNotMatch(text, /테스트광장|4월\s*10일|04[./-]10|접수 중/);
            } else {
                assert.match(text, /테스트광장/);
                assert.match(text, /4월\s*10일/);
            }
        }
        hashes.add(hash);
    }
    assert.equal(hashes.size, races.length);
});

test('multi-day previews keep both dates and the full venue in sharing metadata', async () => {
    const { meta } = await preview('/races/' + encodeURIComponent(weekend.slug));
    assert.ok(meta['og:image:alt'].includes('2027년 4월 10일(토)~11일(일)'));
    assert.ok(meta['og:description'].includes(weekend.location));
    assert.ok(meta['og:image:alt'].includes(weekend.location));
    const year = await preview('/races/' + encodeURIComponent(crossYear.slug));
    assert.ok(year.meta['og:image:alt'].includes('2027년 12월 31일(금)~2028년 1월 1일(토)'));
});
