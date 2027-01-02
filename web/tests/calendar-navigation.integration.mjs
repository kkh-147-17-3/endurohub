import assert from 'node:assert/strict';
import { after, before, test } from 'node:test';
import { kstTodayStr } from '../src/lib/date.ts';
import { startToolsServer } from './support/tools-server.mjs';

const [year, month] = kstTodayStr().split('-').map(Number);
const previous = month === 1 ? { year: year - 1, month: 12 } : { year, month: month - 1 };
const archive = '/calendar?month=' + previous.month + '&year=' + previous.year;
const slug = '서울-테스트달리기';
const canonicalRace = '/races/' + encodeURIComponent(slug);
const filters = {
    sports: [{ value: 'running', label: '마라톤' }, { value: 'cycling', label: '사이클' }],
    regions: ['서울', '경기'],
    distanceCategories: {
        running: [{ value: 'short', label: '10km 이하' }, { value: 'half', label: '하프' }],
        cycling: [{ value: 'road', label: '로드' }]
    }
};

let server;
before(async () => {
    server = await startToolsServer({ respond(req, res, { path }) {
        if (path === '/api/v1/home/today/') {
            const date = kstTodayStr();
            res.end(JSON.stringify({ date, opening: [], closing: [{
                id: 8, title: '마감 검증 대회', slug: 'closing-run', status: 'registration_open',
                registrationEnd: date, region: '경기'
            }], nextOpening: [], nextClosing: [] }));
            return true;
        }
        if (path === '/api/v1/home/community/') {
            const race = { id: 2, title: '한강 달리기', slug: 'hangang-run', sport: 'running', raceDate: '2026-04-05' };
            res.end(JSON.stringify({
                recentReviews: [{
                    id: 1, race, nickname: '러너', rating: 5, comment: '강변 코스가 좋았어요.',
                    createdAt: '2026-04-05T12:00:00Z', likeCount: 0, hasLiked: false
                }],
                recentRecords: [{
                    id: 2, race, nickname: '완주자', sport: 'running', courseLabel: '10K', time: '00:48:12'
                }]
            }));
            return true;
        }
        if (path === '/api/v1/races/') {
            const q = new URL(req.url, 'http://fixture.local').searchParams;
            res.end(JSON.stringify({
                results: [], count: 0,
                filters,
                applied: {
                    name: q.get('name'), sport: q.getAll('sport'), region: q.getAll('region'),
                    status: q.getAll('status'), distanceCategory: q.getAll('distance_category'), monthFrom: null, monthTo: null
                }
            }));
            return true;
        }
        if (path !== '/api/v1/races/calendar/') return false;
        const params = new URL(req.url, 'http://fixture.local').searchParams;
        const y = Number(params.get('year')), m = Number(params.get('month'));
        const date = y + '-' + String(m).padStart(2, '0') + '-04';
        const current = y === year && m === month;
        const racesGrouped = { [date]: [{
            id: 1, title: '서울 테스트달리기', slug, raceDate: date, region: '서울',
            sport: 'running', sportLabel: '마라톤', status: 'upcoming', distances: [], distanceCategoryValues: ['short'],
        }] };
        if (y === year - 3) {
            const race = racesGrouped[date][0];
            const later = date.slice(0, -2) + '05';
            racesGrouped[date] = [
                { ...race, slug: 'morning', title: '투데이 마라톤', startTime: '09:00:00' },
                { ...race, id: 2, slug: 'afternoon', title: '노을 마라톤', region: '경기', startTime: '15:00' },
                { ...race, id: 3, slug: 'review-time', startTime: '13:00:00', startTimeReview: true },
                { ...race, id: 4, slug: 'cancelled', startTime: '14:00:00', status: 'cancelled' },
                { ...race, id: 5, slug: 'multi', startTime: '07:00:00', raceEndDate: later },
                { ...race, id: 6, slug: 'staggered', startTime: '08:00:00', distances: [
                    { name: '10km', startTime: '08:00' }, { name: '5km', startTime: '08:30' }
                ] },
                { ...race, id: 7, slug: 'no-start', gatheringTime: '06:30' },
            ];
            racesGrouped[later] = [
                { ...race, id: 8, slug: 'single', raceDate: later, startTime: '10:00' },
                { ...race, id: 9, slug: 'unsure', raceDate: later, startTime: '12:00', scheduleUnderReview: true },
                { ...race, id: 10, slug: 'removed', raceDate: later, startTime: '11:00', status: 'cancelled' },
            ];
        }
        if (y === year - 4) {
            const race = racesGrouped[date][0];
            racesGrouped[date] = ['2027 제11회 새봄맞이 한강 마라톤', '제21회 여수해양 마라톤대회', '2027 대관령 트레일런']
                .map((title, i) => ({ ...race, id: i + 1, slug: 'busy-' + i, title }));
        }
        if (y === year - 2) {
            const later = date.slice(0, -2) + '26';
            racesGrouped[later] = [
                { ...racesGrouped[date][0], id: 2, slug: 'uncertain', title: '장소 검토', raceDate: later,
                    status: 'registration_open', scheduleUnderReview: true, daysUntilRegistrationEnd: 2 },
                { ...racesGrouped[date][0], id: 3, slug: 'confirmed', title: '확인한 대회', raceDate: later,
                    status: 'registration_open', daysUntilRegistrationEnd: 15 },
            ];
        }
        res.end(JSON.stringify({
            year: y, month: m, previousMonth: current ? previous : null,
            publicMonths: [y + '-01', y + '-12', y + 1 + '-02'],
            nextMonth: current ? null : { year, month },
            racesGrouped,
            filters, sports: filters.sports, regions: ['서울', '지역']
        }));
        return true;
    } });
});
after(async () => { await server?.close(); });

async function calendarHtml(path, headers) {
    const response = await fetch(server.baseUrl + path, { headers });
    assert.equal(response.status, 200, path);
    return response.text();
}

async function calendarLinks(path) {
    const html = await calendarHtml(path);
    return [...html.matchAll(/<a\b[^>]*\bhref="([^"]+)"/g)].map((match) => match[1].replaceAll('&amp;', '&'));
}

test('calendar starts with the monthly list collapsed and a month-specific heading', async () => {
    for (const path of ['/', archive]) {
        const main = (await calendarHtml(path)).split('<main')[1].split('</main>')[0];
        const y = path === '/' ? year : previous.year, m = path === '/' ? month : previous.month;
        assert.match(main, new RegExp('<h1[^>]*>' + y + '년 ' + m + '월 대회 일정</h1>'));
        assert.match(main, /<details\b(?=[^>]*id="calendar-list")(?![^>]*\bopen\b)/);
    }
});

test('public pages fit nginx response headers and still preload entry scripts', async () => {
    for (const path of ['/', archive, '/tools']) {
        const response = await fetch(server.baseUrl + path);
        assert.equal(response.status, 200, path);
        const lines = [`HTTP/1.1 ${response.status} ${response.statusText}`,
            ...Array.from(response.headers, ([key, value]) => `${key}: ${value}`), '', ''];
        const bytes = Buffer.byteLength(lines.join('\r\n'));
        assert.ok(bytes < 4096, `${path}: ${bytes} header bytes`);
        const html = await response.text();
        assert.match(response.headers.get('link') ?? '', /immutable\/entry\/[^>]+>; rel="modulepreload"/);
        assert.match(html, /import\("[^"]*immutable\/entry\//);
        assert.match(html, /<link\b[^>]*rel="stylesheet"/);
    }
});

test('the annual navigation promotes 2027 while the calendar keeps its own year', async () => {
    const html = await calendarHtml('/');
    const scheduleYear = Math.max(2027, year);
    const nav = html.split('aria-label="주요 메뉴"')[1].split('</nav>')[0];
    assert.ok(nav.includes(`href="/races/year/${scheduleYear}"`));
    assert.ok(nav.includes(`${scheduleYear} 대회`));
    const main = html.match(/<main\b[^>]*>([\s\S]*?)<\/main>/)?.[1] ?? '';
    assert.match(main, new RegExp(`href="/races/year/${year}"[^>]*>\\s*연간 일정`));
    assert.ok(!main.includes('type="search"'));
    const text = main.replace(/<[^>]*>/g, '');
    assert.ok(text.includes(`${year}년 ${month}월`));
    assert.match(text, /필터/);
});

test('calendar and list keep annual navigation in the month menu only', async () => {
    for (const path of ['/', '/?view=list', '/?sport=running', archive, archive + '&view=list']) {
        const y = path.startsWith('/calendar') ? previous.year : year;
        const main = (await calendarHtml(path)).split('<main')[1].split('</main>')[0];
        assert.ok(!main.includes('aria-label="연도별 대회 일정"'), path);
        const annual = [...main.matchAll(/<a\b[^>]*href="\/races\/year\/(\d+)"[^>]*>/g)];
        assert.deepEqual(annual.map(match => Number(match[1])), [y], path);
        assert.match(annual[0][0], /role="menuitem"/, path);
    }
});

test('day, expanded month, and list links always expose the same clean race path', async () => {
    for (const path of ['/', '/?day=4', archive, archive + '&day=4&view=list&sport=running']) {
        const hrefs = await calendarLinks(path);
        const races = hrefs.filter((href) => href.startsWith(canonicalRace));
        const expectedCount = (path.includes('view=list') ? 1 : 2) + (path.startsWith('/calendar') ? 1 : 0);
        assert.deepEqual(races, Array(expectedCount).fill(canonicalRace));
        assert.ok(!hrefs.some((href) => href.includes('calendar=')));
        if (path.startsWith('/calendar')) {
            const html = await calendarHtml(path);
            const main = html.split('<main')[1].split('</main>')[0];
            assert.ok(main.split('class="eh-panel month-cards')[1]?.includes(`href="${canonicalRace}"`), 'monthly card links to the race');
            assert.ok(main.split('id="calendar-list"')[1]?.split('</details>')[0].includes(`href="${canonicalRace}"`), 'calendar list links to the race');
            if (!path.includes('view=list')) assert.ok(main.split('id="calendar-day"')[1]?.split('</section>')[0].includes(`href="${canonicalRace}"`), 'selected day links to the race');
        }
    }
});

test('month arrows use canonical month paths and carry filters across the home boundary', async () => {
    assert.ok((await calendarLinks('/')).includes(archive));
    const home = await calendarLinks('/?day=4&sport=running&view=list');
    assert.ok(home.includes(archive + '&sport=running&view=list'));
    const previousMonth = await calendarLinks(archive + '&day=4&sport=running&view=list');
    assert.ok(previousMonth.includes('/?sport=running&view=list'));
});

test('home and archive keep date navigation and filters together, with name entry only on search', async () => {
    for (const path of ['/', archive]) {
        const html = await calendarHtml(path + (path === '/' ? '?' : '&')
            + 'day=4&view=list&name=테스트&sport=running&sport=cycling&region=서울&region=경기');
        const main = html.split('<main')[1].split('</main>')[0];
        assert.ok(!main.includes('type="search"'), 'monthly calendars have no search box');
        assert.ok(!main.includes('검색 범위') && !main.includes('전체 기간'));
        assert.ok(main.includes('개최월 선택'));
        assert.ok(main.includes('aria-label="서울 해제"') && main.includes('aria-label="경기 해제"'));
        assert.ok(main.includes('접수 중만'));
        assert.ok(html.includes(canonicalRace), 'the monthly match stays visible');
    }
});

test('empty monthly results offer races across all dates with the same search conditions', async () => {
    for (const path of ['/?day=4', archive + '&view=list']) {
        const html = await calendarHtml(path + '&sport=running&region=서울&name=새해일출런&status=registration_open');
        const monthLabel = path.startsWith(archive) ? previous.month : month;
        assert.ok(!html.includes('type="search"'));
        assert.ok(html.includes(monthLabel + '월에는 조건에 맞는 대회가 없습니다.'));
        const href = html.match(/<a\b[^>]*href="([^"]+)"[^>]*>전체 기간에서 찾기<\/a>/)?.[1];
        assert.ok(href, path);
        const url = new URL(href.replaceAll('&amp;', '&'), server.baseUrl);
        assert.equal(url.pathname, '/races');
        assert.deepEqual(Object.fromEntries(url.searchParams), {
            sport: 'running', region: '서울', name: '새해일출런', status: 'registration_open', period: 'all'
        });
        assert.ok(html.includes('aria-label="접수 중 해제"'));
        assert.ok(!html.includes('조건 초기화'));
        assert.ok(!html.includes('id="calendar-day"'), 'no second empty agenda for a month with zero matches');
        assert.ok(!html.includes('data-day="4"'), 'no empty grid obscuring the next action');
    }
});

test('a deliberately selected empty day still points to results in the same month', async () => {
    const html = await calendarHtml('/?day=6&name=테스트달리기');
    const weekday = new Date(year, month - 1, 6).toLocaleDateString('ko-KR', { weekday: 'long' });
    assert.ok(html.replace(/<[^>]*>/g, '').includes(`${month}월 6일 ${weekday}`));
    assert.ok(html.includes(month + '월 4일 대회 보기'));
    assert.ok(!html.includes('전체 기간에서 찾기'));
});

test('the daily registration feed is discoverable on home without polluting filters or archives', async () => {
    const home = await calendarHtml('/');
    assert.match(home, /href="\/races\/closing-run"/);
    assert.match(home, /오늘 마감/);
    for (const target of [archive, '/?name=달리기', '/?sport=running']) {
        assert.ok(!(await calendarHtml(target)).includes('href="/races/closing-run"'));
    }
});

test('home reserves the favorites update after the calendar for guests and loading members', async () => {
    const guest = await calendarHtml('/');
    const member = await calendarHtml('/', { cookie: 'auth_token=personal' });
    const slot = /<aside[^>]*aria-label="관심 대회 소식"[^>]*>.*?<\/aside>/s;
    for (const [html, busy] of [[guest, false], [member, true]]) {
        const [update] = html.match(slot) ?? [];
        assert.ok(update);
        assert.match(update, new RegExp('aria-busy="' + busy + '"'));
        assert.match(update, /href="\/mypage\/favorites"[^>]*>관심 대회 전체 보기<\/a>/);
        if (!busy) assert.match(update, /대회 상세에서 ‘관심 대회 저장’/);
        else assert.doesNotMatch(update, /관심 대회 저장/);
        const agenda = html.indexOf('id="calendar-day"');
        assert.ok(agenda >= 0 && html.indexOf(update) > agenda);
    }
    for (const path of [archive, '/?sport=running']) {
        assert.doesNotMatch(await calendarHtml(path), slot);
    }
});

test('the calendar shows saving instructions for empty favorites, not saved races or a failed lookup', {
    skip: !process.env.PLAYWRIGHT_MODULE,
}, async t => {
    const page = await mobileCalendar(t);
    await page.context().addCookies([{ name: 'auth_token', value: 'personal', url: server.baseUrl }]);
    const slot = page.getByRole('complementary', { name: '관심 대회 소식' });
    const saved = { title: '저장한 마라톤', slug: 'saved-run', status: 'registration_open',
        registrationEnd: kstTodayStr(), raceDate: kstTodayStr() };
    let response = { json: { results: [] } };
    await page.route(url => url.pathname === '/api/v1/me/favorites/races/', route => route.fulfill(response));
    await page.goto(server.baseUrl + '/', { waitUntil: 'networkidle' });
    assert.match(await slot.innerText(), /관심 대회 저장/);
    response = { json: { results: [saved] } };
    await page.reload({ waitUntil: 'networkidle' });
    assert.equal(await slot.getByRole('link', { name: /저장한 마라톤/ }).count(), 1);
    assert.doesNotMatch(await slot.innerText(), /관심 대회 저장/);
    response = { status: 503, json: { detail: 'unavailable' } };
    await page.reload({ waitUntil: 'networkidle' });
    assert.doesNotMatch(await slot.innerText(), /관심 대회 저장/);
    assert.equal(await slot.getByRole('link', { name: '관심 대회 전체 보기' }).count(), 1);
});

test('both calendar views keep an existing name filter in the zero-result action', async () => {
    for (const view of ['list', 'cal']) {
        const html = await calendarHtml(archive + '&name=missing&sport=running&region=서울&view=' + view);
        assert.ok(!html.includes('검색 범위'));
        assert.ok(html.includes(`${previous.month}월에는 조건에 맞는 대회가 없습니다.`));
        assert.doesNotMatch(html, /<option[^>]*value="지역"/);
        const href = html.match(/<a[^>]*href="([^"]+)"[^>]*>전체 기간에서 찾기<\/a>/)?.[1];
        const url = new URL(href.replaceAll('&amp;', '&'), 'https://example.com');
        assert.equal(url.pathname, '/races');
        assert.deepEqual(Object.fromEntries(url.searchParams), { name: 'missing', sport: 'running', region: '서울', period: 'all' });
    }
});

test('only the selected date is tabbable and the corresponding list group can be focused', async () => {
    const html = await calendarHtml('/?day=4');
    const days = [...html.matchAll(/<button[^>]*\bdata-day="(\d+)"[^>]*>/g)];
    assert.ok(days.length >= 28);
    assert.deepEqual(days.filter(([tag]) => tag.includes('tabindex="0"')).map(([, day]) => day), ['4']);
    assert.match(await calendarHtml('/?view=list&day=4'), /<section[^>]*id="calendar-list-day"[^>]*tabindex="-1"/);
});

test('reviewing a schedule hides its deadline and excludes the race from the actionable count', async () => {
    const path = `/calendar?month=12&year=${year - 2}&day=26&view=list`;
    const html = (await calendarHtml(path)).split('</main>')[0];
    assert.match(html, /정보 확인 필요/);
    assert.doesNotMatch(html, /마감 D-2/);
    assert.match(html, /월 처음으로/);
    const grid = (await calendarHtml(path.replace('view=list', 'view=cal'))).split('</main>')[0];
    const day = grid.match(/<button[^>]*data-day="26"[^>]*>([\s\S]*?)<\/button>/)?.[1] ?? '';
    // The name is composed from the visible day/count and the screen-reader date units.
    assert.match(day.replace(/<[^>]*>|\s/g, ''), /^12월26일대회1개/);
    assert.doesNotMatch(grid.split('id="calendar-list"')[0], /href="\/races\/uncertain"/);
    assert.match(grid, /href="\/races\/uncertain"/);
    const open = (await calendarHtml(path + '&status=registration_open')).split('</main>')[0];
    assert.match(open.replace(/<[^>]*>/g, ''), /1개 대회/);
    assert.doesNotMatch(open, /href="\/races\/uncertain"/);
    assert.match(open, /href="\/races\/confirmed"/);
});

test('same-day calendar choices expose only confirmed shared starts across the agenda and both lists', async () => {
    const url = '/calendar?month=2&year=' + (year - 3) + '&day=4';
    for (const view of ['', '&view=list', '&region=경기']) {
        const html = (await calendarHtml(url + view)).split('<main')[1].split('</main>')[0];
        const starts = [...html.matchAll(/<a\b[^>]*href="\/races\/([^"]+)"[^>]*>([\s\S]*?)<\/a>/g)]
            .flatMap(([, slug, row]) => [...row.matchAll(/<time[^>]*datetime="(\d\d:\d\d)"[^>]*>([^<]*)<\/time>/g)]
                .map(([, time, text]) => [slug, time, text.trim()]));
        const pair = [['morning', '09:00', '09:00 출발'], ['afternoon', '15:00', '15:00 출발']];
        assert.deepEqual(starts, view === '' ? [...pair, ...pair] : view === '&view=list' ? pair : [], view);
    }
});

test('the full month list starts collapsed on home and archive calendars', async () => {
    for (const path of ['/', archive]) {
        const html = await calendarHtml(path);
        const details = html.match(/<details\b[^>]*\bid="calendar-list"[^>]*>/)?.[0];
        assert.doesNotMatch(details ?? '', /\sopen\b/, path);
    }
});

test('recent reviews and finish times appear across months and list views', async () => {
    for (const path of ['/', archive, '/?view=list', archive + '&view=list']) {
        const html = await calendarHtml(path);
        assert.ok(/<p\b[^>]*>강변 코스가 좋았어요\.<\/p>/.test(html), 'missing review on ' + path);
        assert.ok(/<dd\b[^>]*>00:48:12<\/dd>/.test(html), 'missing finish time on ' + path);
    }
});

test('a busy calendar cell previews two race names without years or editions and counts the rest', async () => {
    const html = await calendarHtml('/calendar?month=' + month + '&year=' + (year - 4));
    const cell = html.match(/<button\b[^>]*\bdata-day="4"[\s\S]*?<\/button>/)[0];
    const previews = [...cell.matchAll(/<span\b[^>]*class="day-preview[^>]*title="([^"]*)"[^>]*>([^<]*)</g)];
    assert.deepEqual(previews.map(match => match[2]), ['새봄맞이 한강 마라톤', '여수해양 마라톤대회']);
    assert.deepEqual(previews.map(match => match[1]), ['2027 제11회 새봄맞이 한강 마라톤', '제21회 여수해양 마라톤대회']);
    assert.match(cell, /외 1건/);
});

// Opt in with PLAYWRIGHT_MODULE=playwright (or its absolute ESM path) after npm run build.
async function mobileCalendar(t) {
    const { chromium } = await import(process.env.PLAYWRIGHT_MODULE);
    const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE_PATH });
    t.after(() => browser.close());
    const page = await browser.newPage({ viewport: { width: 390, height: 844 }, locale: 'ko-KR' });
    page.setDefaultTimeout(5000);
    await page.route('**/*', route => new URL(route.request().url()).origin === server.baseUrl
        ? route.continue() : route.abort());
    return page;
}

test('calendar cells wrap race names from tablets up and keep only counts on phones', {
    skip: !process.env.PLAYWRIGHT_MODULE,
}, async t => {
    const page = await mobileCalendar(t);
    for (const [width, visible] of [[390, 0], [600, 0], [601, 2], [820, 2], [900, 2], [1440, 2]]) {
        await page.setViewportSize({ width, height: 900 });
        await page.goto(server.baseUrl + '/calendar?month=' + month + '&year=' + (year - 4));
        const previews = page.locator('.day[data-day="4"] .day-preview:visible');
        assert.equal(await previews.count(), visible, width + 'px');
        for (const preview of await previews.all()) {
            assert.ok(await preview.evaluate(el => {
                const lines = el.getBoundingClientRect().height / parseFloat(getComputedStyle(el).lineHeight);
                return lines < 2.5 && el.scrollWidth <= el.clientWidth;
            }), width + 'px');
        }
        assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), width + 'px');
    }
});

test('calendar and list emphasize dates while keeping race names and weekdays in Pretendard', {
    skip: !process.env.PLAYWRIGHT_MODULE,
}, async t => {
    const page = await mobileCalendar(t);
    await page.goto(server.baseUrl + '/?day=4');
    const family = selector => page.locator(selector).first().evaluate(el => getComputedStyle(el).fontFamily);
    for (const selector of ['.month-select > button', '.day-number', '#calendar-day-title', '#calendar-list h3 time']) {
        assert.match(await family(selector), /^"Barlow Condensed"/, selector);
    }
    assert.ok(await page.evaluate(async () => (await document.fonts.load('700 19px "Barlow Condensed"', '04')).length));
    const style = selector => page.locator(selector).first().evaluate(el => {
        const css = getComputedStyle(el);
        return { size: parseFloat(css.fontSize), weight: Number(css.fontWeight), color: css.color };
    });
    const count = await style('.day:not([aria-pressed="true"]):not(.today) .day-count');
    const date = await style('.day:not([aria-pressed="true"]):not(.today) .day-number');
    assert.ok(count.weight < date.weight, 'race counts should be quieter than dates');
    assert.equal(count.color, (await style('.row-details')).color);
    assert.ok((await style('.day-heading h2')).size < (await style('.calendar-page h1')).size);
    for (const selector of ['#calendar-day-title span', '.row-name', '.row-details', '.day-count']) {
        assert.match(await family(selector), /^"Pretendard Variable"/, selector);
    }
    await page.getByRole('tab', { name: '리스트' }).click();
    await page.waitForURL(url => url.searchParams.get('view') === 'list');
    assert.match(await family('#calendar-list h3 time'), /^"Barlow Condensed"/);
    assert.match(await family('#calendar-list h3 time span'), /^"Pretendard Variable"/);
    assert.ok((await style('#calendar-list h3 time')).size <= (await style('.row-name')).size + 2);
});

for (const [view, path, selector] of [
    ['selected day', '/?day=4', '#calendar-day'],
    ['full month', '/?day=4', '#calendar-list .day-group'],
    ['list view', '/?day=4&view=list', '#calendar-list .day-group'],
]) {
    test(`calendar date and count sit above the race card in ${view}`, {
        skip: !process.env.PLAYWRIGHT_MODULE,
    }, async t => {
        const page = await mobileCalendar(t);
        await page.goto(server.baseUrl + path);
        if (view === 'full month') await page.locator('#calendar-list > summary').click();
        const group = page.locator(selector);
        const heading = group.getByRole('heading');
        const panel = group.locator('.eh-panel');
        const race = panel.getByRole('link', { name: /서울 테스트달리기/ });
        assert.equal(await race.count(), 1);
        if (view === 'list view') assert.equal(await heading.evaluate(el => el.closest('.eh-panel') === null), true);
        if (view === 'selected day') {
            const weekday = new Date(year, month - 1, 4).toLocaleDateString('ko-KR', { weekday: 'long' });
            assert.equal(await heading.innerText(), `${month}월 4일 ${weekday}`);
            assert.equal(await panel.getByRole('heading').count(), 1, 'the day panel opens with its own date');
        }
        const top = (await (view === 'selected day' ? race : panel).boundingBox()).y;
        const count = group.getByText('1개 대회', { exact: true });
        assert.equal(await count.count(), 1);
        for (const label of [heading, count]) {
            const box = await label.boundingBox();
            assert.ok(box.y + box.height < top);
        }
    });
}

test('both tabs use the same ordered filter rows, choices and defaults', {
    skip: !process.env.PLAYWRIGHT_MODULE,
}, async t => {
    const page = await mobileCalendar(t);
    for (const path of ['/', '/races']) {
        await page.goto(server.baseUrl + path, { waitUntil: 'networkidle' });
        await page.getByRole('button', { name: '필터', exact: true }).click();
        const dialog = page.getByRole('dialog', { name: '대회 필터' });
        await dialog.waitFor();
        const rows = dialog.locator('button[aria-expanded]');
        const labels = async () => (await rows.allTextContents()).map(text => text.replace(/\s/g, ''));
        const period = path === '/' ? year + '년' + month + '월' : '오늘이후';
        assert.deepEqual(await labels(), ['개최기간' + period, '지역전국', '종목전체종목', '접수상태전체'], path);
        assert.equal(await dialog.getByRole('checkbox').count(), 0);
        for (const [label, choices] of [
            ['지역', ['전국', '서울', '경기']],
            ['접수 상태', ['전체', '접수 중', '마감 임박', '접수 예정', '접수 마감', '대회 취소', '종료']],
            ['종목', ['전체 종목', '마라톤', '자전거']]
        ]) {
            await dialog.getByRole('button', { name: new RegExp('^' + label) }).click();
            const group = dialog.getByRole('group', { name: label + ' 복수 선택' });
            assert.deepEqual((await group.getByRole('button').allTextContents()).map(text => text.trim()), choices);
            assert.equal(await dialog.locator('button[aria-expanded="true"]').count(), 1);
        }
        await dialog.getByRole('button', { name: '마라톤', exact: true }).click();
        await dialog.getByRole('button', { name: /^거리/ }).waitFor();
        assert.deepEqual(await labels(), ['개최기간' + period, '지역전국', '종목마라톤', '거리전체거리', '접수상태전체']);
        await dialog.getByRole('button', { name: /^거리/ }).click();
        const distances = dialog.getByRole('group', { name: '거리 복수 선택' });
        assert.deepEqual((await distances.getByRole('button').allTextContents()).map(text => text.trim()), ['전체 거리', '10km 이하', '하프']);
        await dialog.getByRole('button', { name: /^종목/ }).click();
        await dialog.getByRole('button', { name: '자전거', exact: true }).click();
        await dialog.getByRole('button', { name: /^거리/ }).waitFor({ state: 'detached' });
        await dialog.getByRole('button', { name: '필터 닫기' }).click();
        await dialog.waitFor({ state: 'hidden' });
        assert.equal(page.url(), server.baseUrl + path);
        assert.equal(await page.getByRole('group', { name: '선택한 조건' }).count(), path === '/races' ? 1 : 0);
        await page.getByRole('button', { name: '필터', exact: true }).click();
        await dialog.waitFor();
        assert.deepEqual(await labels(), ['개최기간' + period, '지역전국', '종목전체종목', '접수상태전체']);
    }
});

test('short mobile sheets reveal the last expanded option above the fixed results action', {
    skip: !process.env.PLAYWRIGHT_MODULE,
}, async t => {
    const page = await mobileCalendar(t);
    await page.setViewportSize({ width: 320, height: 568 });
    await page.emulateMedia({ reducedMotion: 'reduce' });
    for (const path of ['/', '/races']) {
        await page.goto(server.baseUrl + path + '?sport=running', { waitUntil: 'networkidle' });
        await page.getByRole('button', { name: '필터', exact: true }).click();
        const dialog = page.getByRole('dialog', { name: '대회 필터' });
        await dialog.getByRole('button', { name: /^접수 상태/ }).click();
        const last = await dialog.getByRole('button', { name: '종료', exact: true }).boundingBox();
        const reset = await dialog.getByText('초기화', { exact: true }).boundingBox();
        assert.ok(last.y + last.height <= reset.y, path + ' should reveal 종료 without manually scrolling');
        assert.ok(reset.y + reset.height <= 568);
        await dialog.getByRole('button', { name: /^지역/ }).click();
        const first = await dialog.getByRole('button', { name: '전국', exact: true }).boundingBox();
        const close = await dialog.getByRole('button', { name: '필터 닫기' }).boundingBox();
        assert.ok(first.y >= close.y + close.height);
    }
});

test('old links never expose distance codes from other sports as applied filters', async () => {
    for (const path of ['/', '/races']) {
        for (const query of ['distance_category=short', 'sport=running&sport=cycling&distance_category=short',
            'sport=running&distance_category=road', 'sport=running&distance_category=short&distance_category=road']) {
            const html = (await calendarHtml(path + '?' + query)).split('<main')[1].split('</main>')[0];
            assert.doesNotMatch(html, /aria-label="(?:road|short) 해제"/, path + '?' + query);
            const valid = query === 'sport=running&distance_category=short&distance_category=road';
            assert.equal(html.includes('aria-label="10km 이하 해제"'), valid);
            if (path === '/') assert.ok(html.includes(canonicalRace), 'ignored codes must not hide matching calendar races');
        }
    }
});

test('both tabs expose removable chips in sheet order and clear distance when removing the sport', {
    skip: !process.env.PLAYWRIGHT_MODULE,
}, async t => {
    const page = await mobileCalendar(t);
    for (const path of [archive + '&', '/races?period=upcoming&']) {
        await page.goto(server.baseUrl + path + 'sport=running&region=서울&status=registration_open&status=upcoming&distance_category=short',
            { waitUntil: 'networkidle' });
        const selected = page.getByRole('group', { name: '선택한 조건' });
        const prefix = path.startsWith('/races') ? ['오늘 이후'] : [];
        const labels = async () => (await selected.getByRole('button').allTextContents()).map(text => text.trim());
        assert.deepEqual(await labels(), [...prefix, '서울', '마라톤', '10km 이하', '접수 중', '접수 예정']);
        await selected.getByRole('button', { name: '접수 중 해제' }).click();
        await page.waitForURL(url => !url.searchParams.getAll('status').includes('registration_open'));
        assert.deepEqual(await labels(), [...prefix, '서울', '마라톤', '10km 이하', '접수 예정']);
        await selected.getByRole('button', { name: '마라톤 해제' }).click();
        await page.waitForURL(url => !url.searchParams.has('sport'));
        assert.equal(new URL(page.url()).searchParams.has('distance_category'), false);
        assert.deepEqual(await labels(), [...prefix, '서울', '접수 예정']);
    }
});

test('calendar chips remove just one selection and keep the remaining filters, month, day and view', {
    skip: !process.env.PLAYWRIGHT_MODULE,
}, async t => {
    const page = await mobileCalendar(t);
    const path = archive + '&day=4&view=list&region=서울&region=경기&sport=running&sport=cycling&name=테스트&status=registration_open';
    await page.goto(server.baseUrl + path, { waitUntil: 'networkidle' });
    const main = page.getByRole('main');
    const chip = label => main.getByRole('button', { name: label + ' 해제', exact: true });
    for (const label of ['서울', '경기', '마라톤', '자전거', '대회명 테스트']) {
        assert.equal(await chip(label).isVisible(), true, label + ' must be removable without opening the dialog');
    }
    await chip('경기').click();
    await page.waitForURL(url => url.searchParams.getAll('region').length === 1);
    assert.deepEqual(new URL(page.url()).searchParams.getAll('region'), ['서울']);
    const expand = main.getByRole('link', { name: '전체 기간에서 찾기' });
    assert.deepEqual([...new URL(await expand.getAttribute('href'), server.baseUrl).searchParams], [
        ['sport', 'running'], ['sport', 'cycling'], ['region', '서울'], ['name', '테스트'],
        ['status', 'registration_open'], ['period', 'all']
    ]);
    await chip('접수 중').click();
    await main.locator('a[href="' + canonicalRace + '"]').first().waitFor();
    assert.equal(await expand.count(), 0);
    await chip('자전거').click();
    await page.waitForURL(url => url.searchParams.getAll('sport').length === 1);
    await chip('대회명 테스트').click();
    await page.waitForURL(url => !url.searchParams.has('name'));
    assert.deepEqual(Object.fromEntries(new URL(page.url()).searchParams), {
        year: String(previous.year), month: String(previous.month), day: '4', view: 'list', sport: 'running', region: '서울'
    });
    await main.getByRole('button', { name: '필터', exact: true }).click();
    const dialog = page.getByRole('dialog');
    await dialog.getByRole('button', { name: '초기화' }).click();
    await dialog.getByRole('button', { name: '결과 1개 보기' }).click();
    await page.waitForURL(server.baseUrl + archive + '&day=4&view=list');
    assert.equal(await chip('서울').count(), 0);
    await page.goBack();
    await chip('서울').waitFor();
    await chip('마라톤').waitFor();
});

test('a name matching another calendar filter is distinguishable and removable on its own', {
    skip: !process.env.PLAYWRIGHT_MODULE,
}, async t => {
    const page = await mobileCalendar(t);
    await page.goto(server.baseUrl + '/?region=서울&name=서울', { waitUntil: 'networkidle' });
    const selected = page.getByRole('group', { name: '선택한 조건' });
    const region = selected.getByRole('button', { name: '서울 해제', exact: true });
    assert.equal(await region.count(), 1, 'only the region is named 서울 해제');
    const name = selected.getByRole('button', { name: '대회명 서울 해제', exact: true });
    assert.equal((await name.innerText()).trim(), '“서울”');
    await name.click();
    await page.waitForURL(url => !url.searchParams.has('name'));
    assert.equal(new URL(page.url()).searchParams.get('region'), '서울');
    assert.equal(await region.isVisible(), true);
    assert.equal(await selected.getByRole('button').count(), 1);
});

test('keyboard users can keep removing conditions without returning to the top of the page', {
    skip: !process.env.PLAYWRIGHT_MODULE,
}, async t => {
    const page = await mobileCalendar(t);
    await page.goto(server.baseUrl + '/?region=서울&region=경기&sport=running', { waitUntil: 'networkidle' });
    const main = page.getByRole('main');
    const remove = main.getByRole('button', { name: '서울 해제' });
    await remove.focus();
    const focused = () => page.evaluate(() => document.activeElement.getAttribute('aria-label') || document.activeElement.innerText.trim().slice(0, 12));
    await page.keyboard.press('Enter');
    await remove.waitFor({ state: 'detached' });
    assert.equal(await focused(), '경기 해제');
    await page.keyboard.press('Enter');
    await page.waitForURL(url => !url.searchParams.has('region'));
    assert.equal(await focused(), '마라톤 해제');
    await page.keyboard.press('Enter');
    await page.waitForURL(server.baseUrl + '/');
    assert.equal(await focused(), '필터');
});

async function openStatusChoice(dialog) {
    const field = dialog.getByRole('button', { name: /^접수 상태/ });
    if (await field.getAttribute('aria-expanded') !== 'true') await field.click();
    return dialog.getByRole('button', { name: '접수 중', exact: true });
}

test('one filter button opens every calendar condition and only applied values appear outside', {
    skip: !process.env.PLAYWRIGHT_MODULE,
}, async t => {
    const page = await mobileCalendar(t);
    await page.goto(server.baseUrl + archive, { waitUntil: 'networkidle' });
    const main = page.getByRole('main');
    const filter = main.getByRole('button', { name: '필터', exact: true });
    assert.equal(await filter.count(), 1, 'one calendar filter trigger');
    assert.equal(await main.getByRole('button', { name: /^(지역|종목|거리|접수 상태|접수 중|조건 초기화)$/ }).count(), 0);
    assert.equal(await main.getByRole('group', { name: '선택한 조건' }).count(), 0);
    await filter.click();
    const dialog = page.getByRole('dialog', { name: '대회 필터' });
    assert.equal(await dialog.count(), 1, 'both tabs open a dialog named 대회 필터');
    await dialog.getByRole('button', { name: '필터 닫기' }).waitFor();
    for (const [field, choice] of [['지역', '서울'], ['종목', '마라톤']]) {
        await dialog.getByRole('button', { name: new RegExp('^' + field) }).click();
        await dialog.getByRole('button', { name: choice, exact: true }).waitFor();
    }
    await (await openStatusChoice(dialog)).click();
    await dialog.getByRole('button', { name: /월에만 적용/ }).click();
    await page.waitForURL(url => url.searchParams.get('status') === 'registration_open');
    await dialog.waitFor({ state: 'hidden' });
    await page.getByRole('link', { name: '전체 기간에서 찾기' }).waitFor();
    assert.equal(await filter.count(), 1);
    const selected = main.getByRole('group', { name: '선택한 조건' });
    assert.deepEqual(await selected.getByRole('button').allTextContents().then(a => a.map(t => t.trim())), ['접수 중']);
    await selected.getByRole('button', { name: '접수 중 해제' }).click();
    await page.waitForURL(server.baseUrl + archive);
    await page.getByRole('group', { name: /월 달력/ }).waitFor();
});

test('zero preview offers the draft across all dates without committing it to the calendar', {
    skip: !process.env.PLAYWRIGHT_MODULE,
}, async (t) => {
    const page = await mobileCalendar(t);
    const path = archive + '&view=list&day=4&region=서울&region=경기&sport=running&name=서울+테스트';
    await page.goto(server.baseUrl + path, { waitUntil: 'networkidle' });
    await page.getByRole('button', { name: '필터', exact: true }).click();
    const dialog = page.getByRole('dialog', { name: '대회 필터' });
    await dialog.getByRole('button', { name: '결과 1개 보기' }).waitFor();
    await (await openStatusChoice(dialog)).click();
    const expand = dialog.getByRole('link', { name: '전체 기간에서 찾기' });
    assert.equal(await expand.isVisible(), true, 'direct all-dates action when the draft has no matches');
    assert.equal(await dialog.getByRole('button', { name: '결과 0개 보기' }).count(), 0);
    const target = new URL(await expand.getAttribute('href'), server.baseUrl);
    assert.equal(target.pathname, '/races');
    assert.deepEqual([...target.searchParams], [
        ['sport', 'running'], ['region', '서울'], ['region', '경기'], ['name', '서울 테스트'],
        ['status', 'registration_open'], ['period', 'all']
    ]);
    // An unavailable next month must not strand the user on "결과 0개 보기".
    await page.route('**/__data.json*', route => route.abort());
    await dialog.getByRole('button', { name: /^개최 기간/ }).click();
    await dialog.getByRole('button', { name: '다음 달' }).click();
    await dialog.getByRole('alert').waitFor();
    assert.equal(await dialog.getByRole('button', { name: '결과 0개 보기' }).count(), 0);
    assert.equal(await expand.getAttribute('href'), target.pathname + target.search);
    await dialog.getByRole('button', { name: /^개최 기간/ }).click();
    await (await openStatusChoice(dialog)).click();
    await dialog.getByRole('button', { name: '결과 1개 보기' }).waitFor();
    assert.equal(await expand.isVisible(), false);
    await page.keyboard.press('Escape');
    await dialog.waitFor({ state: 'hidden' });
    assert.equal(page.url(), new URL(path, server.baseUrl).href);
});

test('both navigation menus carry calendar filters to search even when the month has matches', async () => {
    for (const path of ['/?', archive + '&']) {
        const html = await calendarHtml(path + 'day=4&view=list&name=테스트&sport=running&sport=cycling&region=서울&region=경기');
        for (const label of ['주요 메뉴', '모바일 주요 메뉴']) {
            const nav = html.split('aria-label="' + label + '"')[1].split('</nav>')[0];
            const href = [...nav.matchAll(/<a\b[^>]*href="([^"]+)"[^>]*>([\s\S]*?)<\/a>/g)]
                .find(match => match[2].replace(/<[^>]+>/g, '').trim() === '검색')?.[1];
            assert.ok(href);
            const url = new URL(href.replaceAll('&amp;', '&'), server.baseUrl);
            assert.equal(url.pathname, '/races');
            assert.deepEqual([...url.searchParams], [
                ['sport', 'running'], ['sport', 'cycling'], ['region', '서울'], ['region', '경기'],
                ['name', '테스트'], ['period', 'all']
            ]);
        }
    }
});

test('expanding an empty month opens search and returns to the original month with the same filters', {
    skip: !process.env.PLAYWRIGHT_MODULE,
}, async (t) => {
    const page = await mobileCalendar(t);
    const path = archive + '&day=4&view=list&region=서울&region=경기&sport=running&status=registration_open&name=북극곰+%26+서울';
    await page.goto(server.baseUrl + path, { waitUntil: 'networkidle' });
    await page.getByRole('link', { name: '전체 기간에서 찾기' }).click();
    await page.waitForURL(url => url.pathname === '/races');
    const params = new URL(page.url()).searchParams;
    assert.equal(params.get('period'), 'all');
    assert.equal(params.get('name'), '북극곰 & 서울');
    assert.equal(params.has('month'), false);
    assert.equal(params.has('year'), false);
    assert.equal(params.has('day'), false);
    assert.equal(params.has('view'), false);
    assert.deepEqual(params.getAll('region'), ['서울', '경기']);
    assert.equal(params.get('sport'), 'running');
    assert.equal(params.get('status'), 'registration_open');
    const main = page.getByRole('main');
    assert.equal(await main.getByRole('searchbox').inputValue(), '북극곰 & 서울');
    assert.equal(await page.getByRole('navigation', { name: '모바일 주요 메뉴' }).getByRole('link', { name: '검색' }).getAttribute('aria-current'), 'page');
    assert.equal(await main.getByRole('link', { name: '전체 기간에서 다시 찾기' }).count(), 0);
    await main.getByRole('link', { name: /월.*캘린더/ }).click();
    await page.waitForURL(url => url.pathname !== '/races');
    const back = new URL(page.url());
    assert.equal(back.pathname, '/calendar');
    const expected = new URL(path, server.baseUrl).searchParams;
    assert.deepEqual([...back.searchParams].sort(), [...expected].sort());
    assert.equal(await page.getByRole('searchbox').count(), 0);
    await main.getByRole('button', { name: '대회명 북극곰 & 서울 해제' }).waitFor();
});

test('new distance and status choices survive the empty calendar, all dates and a return to the month', {
    skip: !process.env.PLAYWRIGHT_MODULE,
}, async t => {
    const page = await mobileCalendar(t);
    await page.goto(server.baseUrl + archive + '&day=4&view=list&region=서울', { waitUntil: 'networkidle' });
    const main = page.getByRole('main');
    await main.getByRole('button', { name: '필터', exact: true }).click();
    const dialog = page.getByRole('dialog', { name: '대회 필터' });
    for (const [field, choices] of [
        ['종목', ['마라톤']], ['거리', ['10km 이하', '하프']], ['접수 상태', ['접수 중', '접수 마감']]
    ]) {
        await dialog.getByRole('button', { name: new RegExp('^' + field) }).click();
        for (const name of choices) await dialog.getByRole('button', { name, exact: true }).click();
    }
    const target = new URL(await dialog.getByRole('link', { name: '전체 기간에서 찾기' }).getAttribute('href'), server.baseUrl);
    assert.deepEqual(target.searchParams.getAll('distance_category'), ['short', 'half']);
    assert.deepEqual(target.searchParams.getAll('status'), ['registration_open', 'registration_closed']);
    await dialog.getByRole('button', { name: /월에만 적용/ }).click();
    await dialog.waitFor({ state: 'hidden' });
    const chips = main.getByRole('group', { name: '선택한 조건' }).getByRole('button');
    const labels = async () => (await chips.allTextContents()).map(label => label.trim());
    const expected = ['서울', '마라톤', '10km 이하', '하프', '접수 중', '접수 마감'];
    assert.deepEqual(await labels(), expected);
    await main.getByRole('link', { name: '전체 기간에서 찾기' }).click();
    await page.waitForURL(target.href);
    assert.deepEqual(await labels(), expected);
    await main.getByRole('button', { name: '하프 해제' }).click();
    await page.waitForURL(url => url.searchParams.getAll('distance_category').length === 1);
    await main.getByRole('link', { name: /월.*캘린더/ }).click();
    await page.waitForURL(url => url.pathname === '/calendar');
    const params = new URL(page.url()).searchParams;
    assert.equal(params.get('day'), '4');
    assert.equal(params.get('view'), 'list');
    assert.equal(params.get('month'), String(previous.month));
    assert.deepEqual(await labels(), expected.filter(label => label !== '하프'));
});

test('returning to this month takes the current input even before pressing search', {
    skip: !process.env.PLAYWRIGHT_MODULE,
}, async (t) => {
    const page = await mobileCalendar(t);
    await page.goto(server.baseUrl + '/races?period=all&name=old&region=서울&sport=running', { waitUntil: 'networkidle' });
    await page.getByRole('searchbox').fill('  테스트달리기  ');
    await page.getByRole('main').getByRole('link', { name: /월.*캘린더/ }).click();
    await page.waitForURL(url => url.pathname === '/');
    assert.deepEqual(Object.fromEntries(new URL(page.url()).searchParams), {
        name: '테스트달리기', sport: 'running', region: '서울'
    });
    await page.getByRole('button', { name: '대회명 테스트달리기 해제' }).waitFor();
    assert.equal(await page.getByRole('link', { name: '전체 기간에서 찾기' }).count(), 0);
});

test('returning to the month start works again after scrolling down the expanded list', {
    skip: !process.env.PLAYWRIGHT_MODULE,
}, async t => {
    const page = await mobileCalendar(t);
    for (const width of [390, 1280]) {
        await page.setViewportSize({ width, height: 440 });
        await page.goto(server.baseUrl + `/calendar?month=12&year=${year - 3}&day=5`, { waitUntil: 'networkidle' });
        await page.getByRole('tab', { name: '리스트' }).click();
        const list = page.locator('section#calendar-list');
        const start = list.getByRole('link', { name: '월 처음으로' });
        await start.click();
        await start.scrollIntoViewIfNeeded();
        const first = list.getByRole('heading').first();
        assert.ok((await first.boundingBox()).y < 0, 'the first date has scrolled off screen');
        await start.click();
        const heading = await first.boundingBox();
        const banner = await page.getByRole('banner').boundingBox();
        assert.ok(heading.y >= banner.y + banner.height && heading.y + heading.height <= 440,
            `the first date should be visible below the header at ${width}px, y=${heading.y}`);
    }
});

test('switching to the list starts at the selected day and keeps earlier races accessible', {
    skip: !process.env.PLAYWRIGHT_MODULE,
}, async t => {
    const page = await mobileCalendar(t);
    const path = `/calendar?month=12&year=${year - 2}&day=26`;
    for (const width of [390, 320, 1180, 1280]) {
        await page.setViewportSize({ width, height: 844 });
        await page.goto(server.baseUrl + path, { waitUntil: 'networkidle' });
        await page.getByRole('tab', { name: '리스트' }).click();
        await page.waitForURL(url => url.searchParams.get('view') === 'list');
        const list = page.locator('section#calendar-list');
        const selected = list.locator('#calendar-list-day');
        await selected.waitFor();
        assert.match(await selected.getByRole('heading').innerText(), /12\.26/);
        assert.equal(await selected.getByRole('link', { name: /확인한 대회.*접수 중.*마감 D-15/ }).count(), 1);
        assert.equal(await list.getByRole('link', { name: /장소 검토.*정보 확인 필요/ }).count(), 1);
        assert.equal(await list.getByRole('link', { name: /서울 테스트달리기.*접수 예정/ }).count(), 1);
        const offset = await selected.evaluate(el => el.getBoundingClientRect().top
            - el.closest('#calendar-list').getBoundingClientRect().top);
        assert.ok(Math.abs(offset) <= 1, `selected day starts the list at ${width}px, offset ${offset}`);
        await list.evaluate(el => { el.scrollTop = 0; });
        assert.equal(await list.evaluate(el => el.scrollTop), 0);
        await list.evaluate(el => { el.scrollTop = el.scrollHeight; });
        await selected.getByRole('link', { name: '월 처음으로' }).click();
        assert.deepEqual(await list.evaluate(el => ({
            top: el.scrollTop, fullyExpanded: el.clientHeight >= el.scrollHeight,
            focused: document.activeElement === el,
        })), { top: 0, fullyExpanded: true, focused: true }, `month start at ${width}px`);
        assert.ok(await list.getByRole('link', { name: /서울 테스트달리기/ }).evaluate(el =>
            el.getBoundingClientRect().top >= el.closest('#calendar-list').getBoundingClientRect().top));
    }
});

test('mobile calendar previews filters, commits only on apply, and preserves month and list view', {
    skip: !process.env.PLAYWRIGHT_MODULE,
}, async (t) => {
    const page = await mobileCalendar(t);
    const path = `/calendar?month=12&year=${year - 2}&day=26`;
    const main = page.getByRole('main');
    const monthPositions = () => main.locator('.month-nav > *').evaluateAll(items => items.map(item => {
        const { x, width } = item.getBoundingClientRect();
        return [x, width];
    }));
    await page.goto(server.baseUrl + path.replace('month=12', 'month=9'), { waitUntil: 'networkidle' });
    await main.getByRole('button', { name: new RegExp(`${year - 2}년 9월`) }).waitFor();
    const september = await monthPositions();
    await page.goto(server.baseUrl + path, { waitUntil: 'networkidle' });
    assert.deepEqual(await monthPositions(), september, 'Month arrows stay in place for two-digit months');
    const details = main.getByRole('button', { name: '필터', exact: true });
    const dialog = page.getByRole('dialog', { name: '대회 필터' });
    const annual = main.getByRole('menuitem', { name: '연간 일정', exact: true });
    assert.equal(await annual.isVisible(), false);
    assert.equal(await main.getByRole('checkbox', { name: /접수 가능/ }).count(), 0);
    // A late selected day must not pull the whole page past the view switch.
    const list = main.getByRole('tab', { name: '리스트' });
    const scrollBefore = await page.evaluate(() => window.scrollY);
    await list.click();
    await page.waitForURL(url => url.searchParams.get('view') === 'list');
    await main.locator('#calendar-list-day').waitFor();
    assert.equal(await page.evaluate(() => window.scrollY), scrollBefore);
    assert.equal(await list.evaluate(tab => tab.getBoundingClientRect().top >= 0), true);
    await main.getByRole('tab', { name: '캘린더' }).click();
    await page.waitForURL(server.baseUrl + path);

    const monthButton = main.getByRole('button', { name: new RegExp(`${year - 2}년 12월`) });
    assert.equal(await monthButton.locator('svg').count(), 0);
    await monthButton.click();
    await annual.waitFor();
    assert.equal(await annual.getAttribute('href'), `/races/year/${year - 2}`);
    await page.keyboard.press('Escape');
    await monthButton.click();
    await main.getByRole('menuitem', { name: '개최월 선택' }).click();
    await dialog.getByRole('button', { name: '다음 달' }).click();
    await dialog.getByRole('button', { name: '결과 1개 보기' }).waitFor();
    assert.equal(page.url(), server.baseUrl + path);
    await page.keyboard.press('Escape');
    await dialog.waitFor({ state: 'hidden' });
    assert.equal(page.url(), server.baseUrl + path);

    const day = main.locator('button[data-day="26"]');
    const top = await day.evaluate(el => el.getBoundingClientRect().top);
    await details.click();
    await (await openStatusChoice(dialog)).click();
    await dialog.getByRole('button', { name: /^종목/ }).click();
    await dialog.getByRole('button', { name: '자전거', exact: true }).waitFor();
    await dialog.getByRole('button', { name: '마라톤', exact: true }).click();
    assert.equal(page.url(), server.baseUrl + path);
    await dialog.getByRole('button', { name: '결과 1개 보기' }).click();
    await page.waitForURL(url => url.searchParams.get('status') === 'registration_open');
    await main.locator('#calendar-day a[href="/races/confirmed"]').waitFor();
    assert.equal(await day.getAttribute('aria-pressed'), 'true');
    await page.waitForFunction(expected => {
        const selected = document.querySelector('button[data-day="26"]');
        return selected && Math.abs(selected.getBoundingClientRect().top - expected) < 2;
    }, top);
    await main.getByRole('tab', { name: '리스트' }).click();
    await page.waitForURL(url => url.searchParams.get('view') === 'list');
    const applied = new URL(page.url());
    assert.equal(applied.searchParams.get('sport'), 'running');
    assert.equal(applied.searchParams.get('status'), 'registration_open');
    assert.equal(applied.searchParams.get('month'), '12');
    assert.equal(applied.searchParams.get('year'), String(year - 2));
    await main.locator('a[href="/races/confirmed"]').first().waitFor();
    assert.equal(await main.locator('a[href="/races/uncertain"]').count(), 0);

    await details.click();
    await dialog.getByRole('button', { name: '초기화' }).click();
    assert.equal(await (await openStatusChoice(dialog)).getAttribute('aria-pressed'), 'false');
    await page.keyboard.press('Escape');
    await dialog.waitFor({ state: 'hidden' });
    assert.equal(page.url(), applied.href);
    await details.click();
    assert.equal(await (await openStatusChoice(dialog)).getAttribute('aria-pressed'), 'true');
    await dialog.getByRole('button', { name: '초기화' }).click();
    await dialog.getByRole('button', { name: '결과 3개 보기' }).click();
    await page.waitForURL(url => !url.searchParams.has('status') && !url.searchParams.has('sport'));
    assert.equal(new URL(page.url()).searchParams.get('view'), 'list');
    await main.locator('a[href="/races/uncertain"]').waitFor();
    await main.getByRole('link', { name: '다음 달', exact: true }).click();
    await page.waitForURL(url => url.pathname === '/' && url.searchParams.get('view') === 'list');
    assert.equal(new URL(page.url()).searchParams.has('day'), false);
});

test('desktop quick filters preserve month and update sport and registration state', {
    skip: !process.env.PLAYWRIGHT_MODULE,
}, async t => {
    const page = await mobileCalendar(t);
    await page.setViewportSize({ width: 1200, height: 900 });
    await page.goto(server.baseUrl + archive, { waitUntil: 'networkidle' });
    const sports = page.getByRole('group', { name: '종목 선택' });
    await sports.getByRole('button', { name: '마라톤' }).click();
    await page.waitForURL(url => url.searchParams.get('sport') === 'running');
    assert.equal(new URL(page.url()).searchParams.get('month'), String(previous.month));
    await page.getByLabel('접수 중만', { exact: true }).check();
    await page.waitForURL(url => url.searchParams.get('status') === 'registration_open');
    assert.match(await page.locator('main').innerText(), /조건에 맞는 대회가 없습니다/);
});
