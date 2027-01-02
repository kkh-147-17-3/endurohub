import assert from 'node:assert/strict';
import { before, after, test } from 'node:test';
import { startToolsServer } from './support/tools-server.mjs';
import { kstTodayStr } from '../src/lib/date.ts';

const archiveYear = Number(kstTodayStr().slice(0, 4)) - 1;

const slug = '2026-화순-테스트마라톤';
const title = '2026 화순 테스트마라톤';
const path = `/races/${encodeURIComponent(slug)}`;
const canonical = `https://www.endurohub.kr${path}`;
const race = {
    id: 87, slug, title, sport: 'running', sportLabel: '마라톤',
    raceDate: '2027-12-01', raceEndDate: null, startTime: '09:00:00',
    location: '공식 대회장', address: null, region: '전남',
    latitude: null, longitude: null, status: 'upcoming', statusLabel: '개최 예정',
    daysUntilRace: 365, daysUntilRegistrationEnd: null,
    distances: [{ name: '10km', distanceMeter: 10000, fee: 30000 }],
    description: '참가자가 확인할 공식 안내를 제공하는 주소 통합 검증용 대회입니다.',
    organizer: '테스트 주최자', officialUrl: 'https://example.org/',
    registrationStart: null, registrationEnd: null, registrationPhases: [],
    courseImageSrcs: [], giveawayImageSrcs: [],
    createdAt: '2026-11-15T00:00:00Z', updatedAt: '2026-11-15T00:00:00Z',
    isFavorited: false, isVerified: false, viewCount: 0,
};
let server;
let forwardedMethod;
before(async () => {
    server = await startToolsServer({ respond(req, res, { path: requestPath }) {
        if (requestPath === '/api/v1/sitemap/') {
            res.end(JSON.stringify({
                races: [
                    { ...race, updatedAt: '2026-12-14T08:23:22+09:00' },
                    { slug: 'guide', updatedAt: '2026-12-13T00:00:00Z', lastmod: '2026-12-17' },
                ],
                posts: [], notices: [],
                calendarMonths: [{ year: archiveYear, month: 2 }, { year: archiveYear, month: 3 }],
                calendarLastmod: { [archiveYear]: '2026-12-17', [archiveYear + '-02']: '2026-12-14', 2020: '2026-12-10' },
            }));
            return true;
        }
        if (!requestPath.startsWith('/api/v1/races/')) return false;
        forwardedMethod = req.headers['x-forwarded-method'];
        // Django decodes the path once. Retain this boundary to exercise the
        // second decoding that legacy, double-encoded public URLs depend on.
        const identifier = decodeURIComponent(requestPath.slice('/api/v1/races/'.length, -1));
        if (identifier === 'temporarily-unavailable') {
            res.writeHead(503).end(JSON.stringify({ detail: 'Service unavailable' }));
        } else if (identifier === 'missing-payload') {
            res.end(JSON.stringify({}));
        } else if (identifier === 'waves' || identifier === 'unconfirmed-venue') {
            const changes = identifier === 'waves' ? {
                publishedCourses: [{ name: '공식 11K', startTime: '11:00', fee: 80000 },
                    { name: '키즈런 600m', startTime: '09:30', fee: 30000 }], startTime: null,
            } : { location: '미정', address: null };
            res.end(JSON.stringify({ race: { ...race, slug: identifier, ...changes }, relatedRaces: [],
                relatedPosts: [], reviews: [], reviewStats: { count: 0 }, seasonRecords: [] }));
        } else if (identifier === 'secondary') {
            res.end(JSON.stringify({ race: { ...race, slug: identifier, id: 88, description: '안내 <b>원문</b> 🏃' },
                canonicalSlug: slug, relatedRaces: [], relatedPosts: [], reviews: [],
                reviewStats: { count: 0, average: 0 }, hasReviewed: false, seasonRecords: [] }));
        } else if (identifier === 'last-year') {
            res.end(JSON.stringify({ race: { ...race, slug: identifier, raceDate: '2026-04-11', status: 'finished', statusLabel: '종료' },
                googleNoindex: true, relatedRaces: [], relatedPosts: [], reviews: [],
                reviewStats: { count: 0, average: 0 }, hasReviewed: false, seasonRecords: [] }));
        } else if ([slug, '87', 'previous-slug'].includes(identifier)) {
            res.end(JSON.stringify({ race, relatedRaces: [], relatedPosts: [], reviews: [],
                reviewStats: { count: 0, average: 0 }, hasReviewed: false, seasonRecords: [] }));
        } else {
            res.writeHead(404).end(JSON.stringify({ detail: 'Not found' }));
        }
        return true;
    } });
});
after(async () => { await server?.close(); });

function headOf(html) { return html.split('</head>')[0]; }
function assertCanonical(html, url = canonical) {
    const head = headOf(html);
    const links = [...head.matchAll(/<link\b[^>]*rel="canonical"[^>]*>/g)];
    assert.equal(links.length, 1);
    assert.ok(links[0][0].includes(`href="${url}"`));
    assert.match(head, new RegExp(`property="og:url" content="${url}"`));
    assert.equal(/name="robots"[^>]*content="[^"]*noindex/.test(head), false);
    const schemas = [...head.matchAll(/<script type="application\/ld\+json">([^<]*)<\/script>/g)]
        .map((match) => JSON.parse(match[1]));
    assert.equal(schemas.find((schema) => schema['@type'] === 'SportsEvent').url, url);
    assert.equal(schemas.find((schema) => schema['@type'] === 'BreadcrumbList').itemListElement.at(-1).item, url);
}

test('the public timetable and share preview use the reviewed course list', async () => {
    const html = await (await fetch(server.baseUrl + '/races/waves')).text();
    assert.match(headOf(html), /공식 11K, 키즈런 600m/);
    const table = html.split('aria-label="종목별 참가 안내"')[1].split('</table>')[0];
    assert.match(table, /공식 11K.*?11:00.*?80,000원.*?키즈런 600m.*?09:30.*?30,000원/s);
    assert.doesNotMatch(table, /10km/);
});

test('an unknown venue keeps the page and breadcrumb without an incomplete event', async () => {
    const response = await fetch(server.baseUrl + '/races/unconfirmed-venue');
    assert.equal(response.status, 200);
    const head = headOf(await response.text());
    assert.doesNotMatch(head, /"SportsEvent"|미정에서/);
    assert.match(head, /"BreadcrumbList"/);
});

test('a reviewed secondary keeps its detail but only the preferred URL is promoted', async () => {
    const response = await fetch(server.baseUrl + '/races/secondary', { redirect: 'manual' });
    assert.equal(response.status, 200);
    const html = await response.text();
    assert.ok(headOf(html).includes(`rel="canonical" href="${canonical}"`));
    assert.ok(headOf(html).includes(`property="og:url" content="${canonical}"`));
    assert.doesNotMatch(headOf(html), /"@type":"SportsEvent"/);
    assert.ok(html.includes(`href="${path}"`));
    assert.ok(html.includes('안내 &lt;b>원문&lt;/b> 🏃') || html.includes('안내 &lt;b&gt;원문&lt;/b&gt; 🏃'));
});

test('a past race left out of Google keeps its page and every other signal', async () => {
    const googlebot = /<meta name="googlebot" content="noindex"\s*\/?>/g;
    const response = await fetch(server.baseUrl + '/races/last-year');
    assert.equal(response.status, 200);
    assert.equal(response.headers.get('x-robots-tag'), null);
    const html = await response.text();
    assert.equal(headOf(html).match(googlebot)?.length, 1);
    // The same checks as an indexed page: own canonical, no general noindex, event and breadcrumb data.
    assertCanonical(html, 'https://www.endurohub.kr/races/last-year');
    assert.ok(html.includes(race.description));
    assert.doesNotMatch(headOf(await (await fetch(server.baseUrl + path)).text()), /name="googlebot"/);
});

test('unchanged sitemap revalidates without minting visitor sessions', async () => {
    const url = server.baseUrl + '/sitemap.xml';
    const response = await fetch(url);
    assert.equal(response.status, 200);
    assert.equal(response.headers.get('set-cookie'), null);
    const etag = response.headers.get('etag');
    assert.match(etag, /^"[a-f0-9]{64}"$/);
    await response.text();
    for (const tag of [etag, 'W/' + etag, '"outdated"']) {
        const res = await fetch(url, { headers: { 'if-none-match': tag } });
        assert.equal(res.status, tag === '"outdated"' ? 200 : 304);
        assert.equal(res.headers.get('set-cookie'), null);
        assert.equal(res.headers.get('etag'), etag);
        assert.equal((await res.text()).length === 0, res.status === 304);
    }
});

test('sitemap includes the public race plan tool', async () => {
    const xml = await (await fetch(server.baseUrl + '/sitemap.xml')).text();
    assert.match(xml, /<loc>https:\/\/www\.endurohub\.kr\/tools\/race-plan<\/loc>/);
});

test('sitemap lists populated years outside the monthly window without adding their months', async () => {
    const xml = await (await fetch(server.baseUrl + '/sitemap.xml')).text();
    assert.ok(xml.includes('<loc>https://www.endurohub.kr/races/year/2020</loc>'));
    assert.ok(!xml.includes('year=2020</loc>'));
    assert.ok(!xml.includes('/races/year/2021</loc>'));
});

test('a HEAD probe of a race is distinguished from a page view during SSR', async () => {
    const head = await fetch(server.baseUrl + path, { method: 'HEAD' });
    assert.equal(head.status, 200);
    assert.equal(forwardedMethod, 'HEAD');
    const page = await fetch(server.baseUrl + path);
    assert.equal(page.status, 200);
    assert.ok(page.headers.get('set-cookie')?.includes('ehub_sid='));
    assert.equal(forwardedMethod, undefined);
});

test('sitemap dates match the Korean day and distinguish a year, a month and a reviewed guide', async () => {
    const xml = await (await fetch(server.baseUrl + '/sitemap.xml')).text();
    const entries = xml.split('<url>').map(fragment => fragment.split('</url>')[0]);
    function lastmod(path) {
        const entry = entries.find(row => row.includes('<loc>https://www.endurohub.kr' + path + '</loc>'));
        assert.ok(entry, path);
        return entry.match(/<lastmod>([^<]+)<\/lastmod>/)?.[1];
    }
    assert.equal(lastmod(path), '2026-12-14');
    assert.equal(lastmod('/races/guide'), '2026-12-17');
    assert.equal(lastmod('/races/year/' + archiveYear), '2026-12-17');
    assert.equal(lastmod('/calendar?month=2&amp;year=' + archiveYear), '2026-12-14');
    assert.equal(lastmod('/calendar?month=3&amp;year=' + archiveYear), undefined);
});

test('representative race has one canonical shared by metadata, schema and sitemap', async () => {
    const response = await fetch(`${server.baseUrl}${path}`);
    assert.equal(response.status, 200);
    const html = await response.text();
    assert.ok(html.includes(title));
    assertCanonical(html);
    const sitemap = await (await fetch(`${server.baseUrl}/sitemap.xml`)).text();
    assert.ok(sitemap.includes(`<loc>${canonical}</loc>`));
    assert.equal(sitemap.includes('/races/87'), false);
    assert.equal(sitemap.includes('/races/previous-slug'), false);
});

test('old ID, renamed slug and encoding variants each redirect once to the same race', async () => {
    const variants = [
        '/races/87', '/races/previous-slug',
        `/races/${encodeURIComponent(encodeURIComponent(slug))}`,
        path.replace(/%[\dA-F]{2}/g, (escape) => escape.toLowerCase()),
        path.replace('2026', '%32%30%32%36'),
    ];
    for (const variant of variants) {
        const alias = await fetch(`${server.baseUrl}${variant}`, { redirect: 'manual' });
        assert.equal(alias.status, 301, variant);
        assert.equal(alias.headers.get('location'), path, variant);
        const target = await fetch(`${server.baseUrl}${alias.headers.get('location')}`, { redirect: 'manual' });
        assert.equal(target.status, 200, variant);
        const html = await target.text();
        assert.ok(html.includes(title));
        assertCanonical(html);
    }
});

test('ignored and tracking query parameters keep the clean representative canonical', async () => {
    const response = await fetch(`${server.baseUrl}${path}?utm_source=test&page=2&region=seoul`);
    assert.equal(response.status, 200);
    assertCanonical(await response.text());
});

test('missing races remain 404 and do not redirect to another race or the home page', async () => {
    const response = await fetch(`${server.baseUrl}/races/never-existed`, { redirect: 'manual' });
    assert.equal(response.status, 404);
    assert.equal(response.headers.get('location'), null);
    assert.equal((await response.text()).includes(`<h1>${title}</h1>`), false);
});

test('upstream outages remain temporary errors without a false redirect or deletion', async () => {
    // The GET client propagates a non-OK upstream status. A malformed
    // successful response is instead rejected by the page loader as 502.
    for (const [id, status] of [['temporarily-unavailable', 503], ['missing-payload', 502]]) {
        const response = await fetch(`${server.baseUrl}/races/${id}`, { redirect: 'manual' });
        assert.equal(response.status, status);
        assert.equal(response.headers.get('location'), null);
    }
});
