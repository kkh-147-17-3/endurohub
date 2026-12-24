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
        const slug = decodeURIComponent(path).match(/^\/api\/v1\/races\/([a-z가-힣-]+)\/$/)?.[1];
        if (!slug) return false;
        if (slug === 'missing' || slug === 'down') {
            res.writeHead(slug === 'missing' ? 404 : 503).end('{}');
            return true;
        }
        const extra = slug === 'options' ? {
            entryGuide: undefined, minimumCondition: undefined, entryFee: [{distance:'10km',fee:'50000'}],
            registrationEndTime:'12:00:00', gatheringTime:'08:30:00',
            distances:[{name:'10km', fee:50000, feeOptions:[
                {name:'긴팔 티셔츠', price:50000, general:true, giveaways:['완주메달']},
                {name:'마라톤화', price:99000, general:true}
            ]}]
        } : slug === 'timing' ? {
            entryGuide:undefined, registrationReview:true, registrationEnd:null, startTimeReview:true, startTime:null,
            status:'upcoming'
        } : slug === 'past' ? {
            status: 'finished', raceEndDate: '2027-03-14', entryGuide: { ...guide, untimed: true, startTime: undefined }
        } : slug === 'closed' ? { status: 'registration_closed' }
            : slug === 'disputed' ? { scheduleUnderReview: true } : {};
        res.end(JSON.stringify({
            canonicalSlug: slug === 'duplicate' ? 'local' : undefined,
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

test('only public, self-canonical race documents can be recovered on first load', async () => {
    const { body } = await inspect('local');
    assert.match(body, /id="race-top"[^>]*data-ssr-race="\/races\/local"/);
    for (const [slug, status, headers] of [
        ['missing', 404], ['down', 503], ['duplicate', 200], ['disputed', 200],
        ['local', 200, { cookie: 'auth_token=personal' }],
    ]) {
        const response = await fetch(server.baseUrl + '/races/' + slug, { headers });
        assert.equal(response.status, status);
        const html = await response.text();
        assert.doesNotMatch(html, /data-ssr-race=/);
        if (status >= 400) {
            const head = html.split('</head>')[0];
            assert.match(head, /<meta name="robots" content="noindex"/);
            assert.doesNotMatch(head, /rel="canonical"/);
        }
    }
});

test('a missing detail route chunk preserves only public race information and native links', {
    skip: !process.env.PLAYWRIGHT_MODULE,
}, async t => {
    const { chromium } = await import(process.env.PLAYWRIGHT_MODULE);
    const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE_PATH });
    t.after(() => browser.close());
    const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
    page.setDefaultTimeout(8000);
    const path = '/races/' + encodeURIComponent('금산-테스트');
    const html = await (await fetch(server.baseUrl + path)).text();
    const nodes = html.match(/node_ids:\s*\[([\d,\s]+)\]/);
    assert.ok(nodes);
    const chunk = '/nodes/' + nodes[1].split(',').at(-1).trim() + '.';
    let simulateMissing = true;
    let blocked = 0;
    await page.route('**/*', route => {
        const url = new URL(route.request().url());
        if (url.origin !== server.baseUrl) return route.abort();
        if (simulateMissing && url.pathname.includes(chunk) && url.pathname.endsWith('.js')) {
            blocked++;
            return route.fulfill({ status: 404, contentType: 'text/plain', body: 'Not found' });
        }
        return route.continue();
    });

    const response = await page.goto(server.baseUrl + path);
    assert.equal(response.status(), 200);
    const reload = page.getByRole('link', { name: '페이지를 새로고침하세요.' });
    await reload.waitFor();
    assert.ok(blocked > 0);
    assert.ok((await page.title()).includes(guide.heading));
    assert.equal(await page.locator('head link[rel="canonical"]').getAttribute('href'), 'https://www.endurohub.kr' + path);
    assert.equal(await page.locator('head meta[content*="noindex" i]').count(), 0);
    assert.equal(await page.locator('main h1').innerText(), race.title);
    assert.ok((await page.locator('#overview').innerText()).includes(guide.summary));
    assert.ok((await page.locator('#courses').innerText()).includes('15,000원'));
    assert.equal(await page.locator('#race-top a[href="/races/year/2027"]').count(), 1);
    assert.equal(await page.locator('#courses a').getAttribute('href'), guide.sources[0].url);
    assert.equal(await page.locator('#race-top a[href="https://example.org/event"]').count(), 1);
    assert.equal(await page.locator('#race-top button, #guest-save-hint').count(), 0,
        'unavailable sharing and favorites actions should be absent from the recovered header');
    assert.equal(await page.locator('main button:enabled, main form, #reviews, #records, [data-ssr-race]').count(), 0);

    // Once assets are available again the reload link must fetch a fresh, interactive document.
    simulateMissing = false;
    await reload.click();
    await page.locator('#reviews').waitFor({ state: 'attached' });
    await page.locator('[data-ssr-race]').waitFor({ state: 'detached' });
    assert.equal(await reload.count(), 0);
    assert.ok(await page.locator('#race-info button:enabled').count());
});

test('공식 요강의 선택형 요금과 집결 및 마감 시각을 상세에 표시한다', async () => {
    const {body} = await inspect('options');
    for (const value of ['마라톤화','99,000원','긴팔 티셔츠','완주메달','08:30','12:00']) {
        assert.ok(body.includes(value), value);
    }
    const timing = await inspect('timing');
    assert.ok(timing.body.includes('접수 확인 필요'));
    assert.ok(!timing.body.includes('신청하기'));
});
