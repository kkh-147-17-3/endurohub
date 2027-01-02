import assert from 'node:assert/strict';
import { after, before, test } from 'node:test';
import { kstTodayStr } from '../src/lib/date.ts';
import { startToolsServer } from './support/tools-server.mjs';

const [year, currentMonth] = kstTodayStr().split('-').map(Number);

function race(y, month) {
    return {
        id: month, slug: `${y}-${month}월-마라톤`, title: `${month}월 마라톤`,
        raceDate: `${y}-${String(month).padStart(2, '0')}-10`,
        sport: 'running', sportLabel: '마라톤', status: 'upcoming', distances: [], region: month === 1 ? '지역' : '서울'
    };
}

let server;
let editedTitle = '수정 전 마라톤';
before(async () => {
    server = await startToolsServer({ respond(req, res, { path }) {
        if (path === '/api/v1/sitemap/') {
            res.end(JSON.stringify({ races: [], posts: [], calendarMonths: [],
                calendarLastmod: { 2020: '2026-12-10', [year]: '2026-12-10' } }));
            return true;
        }
        const match = path.match(/^\/api\/v1\/races\/year\/(\d{4})\/$/);
        if (!match) return false;
        const y = Number(match[1]);
        if (y === year + 4) {
            const events = Array.from({ length: 25 }, (_, i) => ({ ...race(y, 1), id: i + 1, slug: 'archive-' + (i + 1), title: '대회 ' + (i + 1), raceDate: y + '-01-' + String(i + 1).padStart(2, '0') }));
            res.end(JSON.stringify({ year: y, totalCount: events.length, races: { 1: events } }));
            return true;
        }
        if (y === year + 3) {
            const event = { ...race(y, 1), title: editedTitle };
            res.end(JSON.stringify({ year: y, totalCount: 1, races: { 1: [event] } }));
            return true;
        }
        if (y === year - 2) {
            res.end(JSON.stringify({ year: y, totalCount: 0, races: {} }));
            return true;
        }
        if (y === year - 3) {
            res.writeHead(503).end(JSON.stringify({ detail: 'Service unavailable' }));
            return true;
        }
        if (y === year + 2) {
            const races = {
                1: [race(y, 1), { ...race(y, 1), id: 9, slug: '검토중', scheduleUnderReview: true }],
                2: [{ ...race(y, 2), status: 'cancelled' }],
                3: [{ ...race(y, 3), raceEndDate: y + '-04-01', sport: 'swimming' }],
            };
            res.end(JSON.stringify({ year: y, totalCount: 4, races }));
            return true;
        }
        const months = y === year ? Array.from({ length: 12 }, (_, i) => i + 1) : [currentMonth];
        res.end(JSON.stringify({
            year: y, totalCount: months.length,
            publicMonths: [y - 1 + '-12', y + '-01', y + '-12', y + 1 + (y === year ? '-01' : '-06')],
            races: Object.fromEntries(months.map((month) => [month, [race(y, month)]]))
        }));
        return true;
    } });
});
after(async () => { await server?.close(); });

async function schedule(y, query = '') {
    const response = await fetch(`${server.baseUrl}/races/year/${y}${query}`);
    assert.equal(response.status, 200);
    return (await response.text()).split('class="v-container eh-page year-page')[1].split('</main>')[0];
}

test('annual pages link to all populated archive years even when the year has upcoming races', async () => {
    const html = await schedule(year);
    assert.ok(links(html).includes('/races/year/2020'));
    assert.ok(!links(html).includes('/races/year/2021'));
});

test('month tiles select the list while their calendar links remain distinct', async () => {
    const html = await schedule(year);
    const overview = html.split('id="year-overview-title"')[1].split('</nav>')[0];
    assert.equal((overview.match(/<button\b[^>]*aria-label="\d+월 대회 목록 보기"/g) ?? []).length, 12);
    assert.equal(links(overview).length, 12);
    assert.match(overview, /달력 보기/);
});

function links(html) {
    return [...html.matchAll(/<a\b[^>]*\bhref="([^"]*)"/g)].map((m) => m[1].replaceAll('&amp;', '&'));
}

test('long monthly schedules show twenty rows per page while preserving each archive link once', async () => {
    const y = year + 4;
    for (const [query, expected] of [['?month=1', 20], ['?month=1&page=2', 5]]) {
        const html = await schedule(y, query);
        const results = html.split('<section id="year-results"')[1].split('</section>')[0];
        assert.equal(links(results).filter(h => h.startsWith('/races/archive-')).length, expected);
        const all = links(html).filter(h => h.startsWith('/races/archive-'));
        assert.equal(all.length, 25);
        assert.equal(new Set(all).size, 25);
        assert.ok(results.includes(query.includes('page=2') ? '21–25 / 25' : '1–20 / 25'));
    }
});

test('anonymous yearly HTML reflects an API correction on the next request', async () => {
    assert.match(await schedule(year + 3), /수정 전 마라톤/);
    editedTitle = '수정 후 마라톤';
    const refreshed = await schedule(year + 3);
    assert.match(refreshed, /수정 후 마라톤/);
    assert.doesNotMatch(refreshed, /수정 전 마라톤/);
});

test('annual HTML links every race exactly once and uses the canonical calendar path for each month', async () => {
    for (const query of ['', '?month=all&period=past', '?month=2&period=upcoming']) {
        const html = await schedule(year, query);
        const raceLinks = links(html.split('<section id="year-results"')[1]).filter((href) => href.startsWith('/races/'));
        const calendars = links(html.split('id="year-overview-title"')[1].split('</nav>')[0]);
        assert.equal(raceLinks.length, 12);
        assert.equal(calendars.length, 12);
        for (let month = 1; month <= 12; month++) {
            assert.ok(raceLinks.includes('/races/' + encodeURIComponent(race(year, month).slug)));
            assert.equal(calendars[month - 1],
                month === currentMonth ? '/' : `/calendar?month=${month}&year=${year}`);
        }
    }
});

test('empty months are skipped and the same month last year never links to the home page', async () => {
    const html = await schedule(year - 1);
    const calendars = links(html.split('id="year-overview-title"')[1].split('</nav>')[0]);
    assert.deepEqual(calendars, [`/calendar?month=${currentMonth}&year=${year - 1}`]);
    assert.doesNotMatch(html, /<details\b/);
});

test('the year overview counts by sport and start month without presenting uncertain dates as confirmed', async () => {
    const y = year + 2;
    const html = await schedule(y);
    const overview = html.split('id="year-overview-title"')[1].split('</section>')[0];
    const text = overview.replace(/<[^>]*>/g, ' ').replace(/\s+/g, ' ');
    assert.match(html.split('</header>')[0], /연간 2개/);
    assert.doesNotMatch(text, /연간 2개/);
    assert.doesNotMatch(html, /목록 2개|결과 2개|aria-label="(?:이전|다음) 달"/);
    assert.equal(links(html.split('id="year-results"')[1].split('</section>')[0]).length, 2);
    const exceptions = html.split('id="year-exceptions-title"')[1]?.split('</section>')[0] ?? '';
    assert.match(exceptions, /대회 취소/);
    assert.match(exceptions, /일정 확인 필요/);
    assert.deepEqual(links(exceptions).sort(), ['검토중', `${y}-2월-마라톤`].map(s => '/races/' + encodeURIComponent(s)).sort());
    assert.ok(!html.includes('id="year-others-title"'), 'no confirmed race is left over');
    assert.match(text, /마라톤 1개/);
    assert.match(text, /수영 1개/);
    assert.match(text, /취소 1개, 일정 확인 필요 1개는 아래 ‘취소·일정 확인 필요’에서/);
    assert.match(text, /1월 1개 달력 보기 2월 취소 달력 보기 3월 1개 달력 보기 4월 미등록/);
    assert.equal((text.match(/미등록/g) ?? []).length, 9);
    assert.deepEqual(links(overview), [1, 2, 3].map(m => `/calendar?month=${m}&year=${y}`));
    assert.equal(links(html).filter(h => h === '/races/' + encodeURIComponent('검토중')).length, 1);
});

test('filtered results do not append unrelated races', async () => {
    const html = await schedule(year, '?sport=running');
    assert.doesNotMatch(html, /year-overview-title/);
    assert.deepEqual(links(html.split('<section id="year-results"')[1]).filter((href) => href.startsWith('/races/')),
        ['/races/' + encodeURIComponent(race(year, currentMonth).slug)]);
});

test('year navigation links to populated years and keeps unfiltered boundary months on the calendar', async () => {
    const december = await schedule(year, '?month=12');
    const nav = december.split('aria-label="연도별 대회 일정"')[1].split('</nav>')[0];
    assert.deepEqual(links(nav), ['/races/year/' + (year + 1), '/races/year/' + (year - 1), '/races/year/2020']);
    assert.ok(links(december).includes('/calendar?month=1&year=' + (year + 1)));
    assert.ok(!links(december).some(path => path.startsWith('/races?month_from=')));
    const january = await schedule(year + 1, '?month=1');
    assert.ok(links(january).includes('/races/year/' + year));
    assert.ok(links(january).includes(currentMonth === 12 ? '/' : '/calendar?month=12&year=' + year));
    // A year with races later on can still have an empty January.
    const sparse = await schedule(year + 1, '?month=12');
    assert.ok(links(sparse).includes('/races/year/' + (year + 2)));
    assert.ok(!links(sparse).includes('/calendar?month=1&year=' + (year + 2)));
    assert.ok(links(sparse).includes('/races?month_from=' + (year + 2) + '-01&month_to=' + (year + 2) + '-01'));
    assert.ok(links(await schedule(year + 2)).includes('/races/year/2020'));
});

test('December retains valid filters when searching the following January', async () => {
    const response = await fetch(`${server.baseUrl}/races/year/${year}?month=12&sport=running&region=서울`);
    assert.equal(response.status, 200);
    const html = await response.text();
    assert.ok(html.includes(`${year + 1}년 1월 보기`));
    assert.doesNotMatch(html, /<option[^>]*value="지역"/);
    assert.ok(links(html).includes('/races/year/2020'));
    const href = links(html).find((link) => link.startsWith('/races?month_from='));
    const month = (year + 1) + '-01';
    assert.deepEqual(Object.fromEntries(new URL(href, server.baseUrl).searchParams), {
        month_from: month, month_to: month, sport: 'running', region: '서울'
    });
});

test('past tab falls back when filters leave future races only, with the right year highlighted', async () => {
    const future = await schedule(year + 1, '?period=past&sport=running');
    assert.match(future, /다가오는 대회/);
    assert.doesNotMatch(future, /조건에 맞는 대회가 없습니다/);
    const previous = await (await fetch(server.baseUrl + '/races/year/' + (year - 1))).text();
    const nav = previous.split('</nav>')[0];
    assert.doesNotMatch(nav, /<a[^>]*(?:aria-current="page"[^>]*href="\/races\/year\/|href="\/races\/year\/[^"]+"[^>]*aria-current="page")/);
});

test('year HTML can be recovered only from real indexable schedules', async () => {
    for (const y of [year, year + 1]) {
        const path = '/races/year/' + y;
        const response = await fetch(server.baseUrl + path);
        assert.equal(response.status, 200);
        const html = await response.text();
        const head = html.split('</head>')[0];
        assert.equal(response.headers.has('x-robots-tag'), false);
        assert.doesNotMatch(head, /noindex/i);
        assert.deepEqual([...head.matchAll(/rel="canonical" href="([^"]+)"/g)].map(m => m[1]),
            ['https://www.endurohub.kr' + path]);
        assert.ok(html.includes('data-ssr-year="' + y + '"'));
        assert.ok(html.includes('id="year-results"'));
        assert.match(html, /class="(?:race-row|archive)\b/);
    }
});

test('nonexistent years and outages retain the server status and noindex', async () => {
    for (const [y, status] of [[year - 2, 404], ['bad-year', 404], [year - 3, 503]]) {
        const response = await fetch(server.baseUrl + '/races/year/' + y, { redirect: 'manual' });
        assert.equal(response.status, status);
        const html = await response.text();
        const head = html.split('</head>')[0];
        assert.match(head, /<meta name="robots" content="noindex"/);
        assert.doesNotMatch(head, /rel="canonical"/);
        assert.doesNotMatch(html, /data-ssr-year/);
    }
});

test('a failed yearly route import leaves the canonical schedule readable in Chromium', {
    skip: !process.env.PLAYWRIGHT_MODULE,
}, async (t) => {
    const { chromium } = await import(process.env.PLAYWRIGHT_MODULE);
    const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE_PATH });
    t.after(() => browser.close());
    const page = await browser.newPage();
    const path = '/races/year/' + year;
    const html = await (await fetch(server.baseUrl + path)).text();
    // Use the built page's route id. Changes to other routes can renumber nodes.
    const nodes = html.match(/node_ids:\s*\[([\d,\s]+)\]/);
    assert.ok(nodes);
    const chunk = '/nodes/' + nodes[1].split(',').at(-1).trim() + '.';
    let blocked = 0;
    await page.route('**/*', route => {
        const url = new URL(route.request().url());
        if (url.origin !== server.baseUrl) return route.abort();
        if (url.pathname.includes(chunk) && url.pathname.endsWith('.js')) {
            blocked++;
            return route.abort();
        }
        return route.continue();
    });
    await page.goto(server.baseUrl + path);
    await page.getByText('필터를 사용하려면', { exact: false }).first().waitFor({ timeout: 7000 });
    assert.ok(blocked > 0);
    assert.equal(await page.title(), year + '년 마라톤 대회 일정과 접수 정보 - 엔듀로허브');
    assert.deepEqual(await page.locator('head link[rel="canonical"]').evaluateAll(els => els.map(el => el.href)),
        ['https://www.endurohub.kr' + path]);
    assert.equal(await page.locator('head meta[content*="noindex" i]').count(), 0);
    const hrefs = await page.locator('.year-page a[href^="/races/"]').evaluateAll(els =>
        els.map(el => el.getAttribute('href')));
    for (let month = 1; month <= 12; month++) {
        const target = '/races/' + encodeURIComponent(race(year, month).slug);
        assert.equal(hrefs.filter(href => href === target).length, 1);
    }
    assert.equal(await page.locator('.year-page button:enabled, .year-page select:enabled').count(), 0);
});
