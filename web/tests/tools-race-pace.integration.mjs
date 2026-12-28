import assert from 'node:assert/strict';
import { test } from 'node:test';
import { startToolsServer } from './support/tools-server.mjs';

test('race-specific pace card updates after edits, shares only current values and respects cancellation', {
    skip: !process.env.PLAYWRIGHT_MODULE,
}, async t => {
    const server = await startToolsServer({ respond(_req, res, { path }) {
        if (path !== '/api/v1/races/plan/') return false;
        res.end(JSON.stringify({
            race: {
                id: 7, slug: 'plan', title: '호수 달리기', raceDate: '2099-05-02',
                sport: 'running', sportLabel: '러닝', status: 'upcoming', statusLabel: '예정',
                startTime: '08:00:00', distances: [
                    { name: '하프', distanceMeter: 21097.5 },
                    { name: '10km', distanceMeter: 10000, startTime: '08:20:00' },
                ]
            }, relatedRaces: [], reviews: [], reviewStats: { count: 0 }, seasonRecords: []
        }));
        return true;
    } });
    t.after(() => server.close());
    const { chromium } = await import(process.env.PLAYWRIGHT_MODULE);
    const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE_PATH });
    t.after(() => browser.close());
    const page = await browser.newPage({ viewport: { width: 320, height: 780 } });
    page.setDefaultTimeout(8000);
    await page.route('**/*', route => new URL(route.request().url()).origin === server.baseUrl
        ? route.continue() : route.abort());
    await page.addInitScript(() => {
        Object.defineProperty(navigator, 'clipboard', { value: { writeText: async text => { window.copied = text; } } });
        navigator.canShare = () => true;
        navigator.share = async data => {
            if (window.cancelShare) throw new DOMException('cancel', 'AbortError');
            window.shared = data.files?.[0]?.type ?? data.text;
        };
    });
    await page.goto(server.baseUrl + '/races/plan');
    const launch = page.getByRole('button', { name: /구간표 만들기/ });
    assert.equal(await launch.count(), 1);
    assert.equal(await launch.getAttribute('aria-expanded'), 'false');
    const illustration = launch.locator('img[src="/images/tools/running.svg"]');
    await illustration.scrollIntoViewIfNeeded();
    assert.ok(await illustration.isVisible());
    await illustration.click();
    const plan = page.locator('.plan');
    assert.equal(await plan.locator('table').count(), 0);
    const start = plan.getByLabel('내 출발 시각');
    assert.equal(await start.inputValue(), '08:00');
    await plan.getByRole('button', { name: '목표 완주 시간', exact: true }).click();
    for (const [unit, value] of [['시간', '1'], ['분', '42'], ['초', '15']]) {
        await plan.getByLabel('목표 완주 시간 ' + unit, { exact: true }).fill(value);
    }
    await plan.getByRole('button', { name: '10 km 응원 지점' }).click();
    assert.match(await plan.locator('.hero').innerText(), /08:48:28/);
    const download = page.waitForEvent('download');
    await plan.getByRole('button', { name: '이미지 저장' }).click();
    assert.match((await download).suggestedFilename(), /[.]png$/);
    const share = plan.getByRole('button', { name: '구간표 공유' });
    await share.click();
    assert.equal(await page.evaluate(() => window.shared), 'image/png');
    await page.evaluate(() => { window.cancelShare = true; });
    await share.click();
    assert.equal(await plan.locator('textarea').count(), 0);
    assert.equal(await page.evaluate(() => window.copied), undefined);
    await plan.getByLabel('참가 코스').selectOption('1');
    assert.equal(await start.inputValue(), '08:20');
    assert.equal(await plan.locator('table').count(), 0);
    await plan.getByText('5:00/km', { exact: true }).click();
    await start.fill('23:50');
    await page.evaluate(() => { navigator.share = undefined; });
    await share.click();
    const copied = await page.evaluate(() => window.copied);
    assert.match(copied, /다음 날 00:40:00/);
    assert.doesNotMatch(copied, /08:48:28|하프|응원 지점/);
    await start.fill('');
    assert.equal(await plan.locator('thead th').count(), 2);
    await page.evaluate(() => { navigator.clipboard.writeText = async () => { throw Error(); }; });
    await share.click();
    assert.match(await plan.getByLabel('복사할 구간표').inputValue(), /결승  50:00/);
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= 320));
});

test('only explicit transfer fills matching courses and a different course requires a new goal', {
    skip: !process.env.PLAYWRIGHT_MODULE,
}, async t => {
    const server = await startPlanServer();
    t.after(() => server.close());
    const { chromium } = await import(process.env.PLAYWRIGHT_MODULE);
    const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE_PATH });
    t.after(() => browser.close());
    const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
    await page.route('**/*', route => new URL(route.request().url()).origin === server.baseUrl
        ? route.continue() : route.abort());
    await page.goto(server.baseUrl + '/tools', { waitUntil: 'networkidle' });
    const send = page.getByRole('button', { name: '이 기록으로 구간표 만들기' });
    assert.equal(await send.count(), 0);
    await page.getByRole('button', { name: '페이스 계산', exact: true }).click();
    await send.click();
    await page.waitForURL(server.baseUrl + '/tools/race-plan');
    assert.match(await page.locator('.picker').innerText(), /10km 50:00/);
    await page.getByRole('link', { name: /한강 달리기/ }).click();
    await page.waitForURL(server.baseUrl + '/races/river#pace-plan');
    const minutes = page.getByLabel('목표 페이스 분');
    const seconds = page.getByLabel('목표 페이스 초');
    const course = page.locator('.plan select');
    assert.equal(await minutes.inputValue(), '05');
    assert.equal(await seconds.inputValue(), '00');
    await course.selectOption({ index: 1 });
    assert.equal(await minutes.inputValue(), '');
    assert.equal(await seconds.inputValue(), '');
    assert.match(await page.locator('.plan').innerText(), /5km 목표를 직접 입력/);
    assert.equal(await page.locator('.plan .presets button').count(), 0);
    await page.getByRole('button', { name: '목표 완주 시간', exact: true }).click();
    assert.equal(await page.locator('.plan .presets button').count(), 0);
    await page.getByRole('button', { name: '목표 페이스', exact: true }).click();
    await minutes.fill('06');
    await seconds.fill('00');
    assert.match(await page.locator('.estimate').innerText(), /30:00/);
    await course.selectOption({ index: 0 });
    assert.match(await page.locator('.estimate').innerText(), /50:00/);
});

const planRace = {
    id: 71, slug: 'river', title: '한강 달리기', raceDate: '2099-05-02', region: '서울',
    sport: 'running', sportLabel: '러닝', status: 'upcoming', statusLabel: '예정',
    startTime: '08:00:00', distances: [
        { name: '10K', distanceMeter: 10000 },
        { name: '5K', distanceMeter: 5000, startTime: '08:30:00' },
    ],
};
const planRaces = [
    planRace,
    { ...planRace, id: 72, slug: 'cancelled', status: 'cancelled' },
    { ...planRace, id: 73, slug: 'past', raceDate: '2000-01-01' },
    { ...planRace, id: 74, slug: 'missing', distances: [{ name: '미정' }] },
    { ...planRace, id: 75, slug: 'review', scheduleUnderReview: true },
    { ...planRace, id: 76, slug: 'park', title: '호수공원 마라톤', region: '경기',
        distances: [], publishedCourses: [{ name: '하프', distanceMeter: 21097.5 }] },
];

function startPlanServer() {
    return startToolsServer({ respond(req, res, { path }) {
        if (path === '/api/v1/races/') {
            const query = new URL(req.url, 'http://fixture.local').searchParams;
            const first = query.get('page') === '1';
            res.end(JSON.stringify({
                count: planRaces.length, next: first ? '?page=2' : null,
                results: first ? planRaces.slice(0, 3) : planRaces.slice(3)
            }));
            return true;
        }
        const race = planRaces.find(item => path === '/api/v1/races/' + item.slug + '/');
        if (!race) return false;
        res.end(JSON.stringify({ race, relatedRaces: [], reviews: [], reviewStats: { count: 0 }, seasonRecords: [] }));
        return true;
    } });
}

test('race plan accepts a custom pace and preserves the exact finish when switching modes', {
    skip: !process.env.PLAYWRIGHT_MODULE,
}, async t => {
    const server = await startPlanServer();
    t.after(() => server.close());
    const { chromium } = await import(process.env.PLAYWRIGHT_MODULE);
    const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE_PATH });
    t.after(() => browser.close());
    const page = await browser.newPage({ viewport: { width: 1280, height: 960 } });
    page.setDefaultTimeout(6000);
    await page.route('**/*', route => new URL(route.request().url()).origin === server.baseUrl
        ? route.continue() : route.abort());
    await page.goto(server.baseUrl + '/races/river#pace-plan');
    const plan = page.locator('.plan');
    await plan.getByLabel('내 출발 시각').waitFor();
    const button = name => plan.getByRole('button', { name, exact: true });
    assert.equal(await button('목표 페이스').count(), 1);
    await button('목표 페이스').click();
    const minutes = plan.getByLabel('목표 페이스 분');
    const seconds = plan.getByLabel('목표 페이스 초');
    await minutes.fill('05');
    await seconds.fill('15');
    const finish = plan.locator('tbody tr').last();
    assert.deepEqual(await finish.locator('td').allTextContents(), ['52:30', '08:52:30']);
    await t.test('pace and finish highlights use condensed figures while split times stay tabular', async () => {
        for (const field of [minutes, seconds, plan.locator('.estimate strong'), plan.locator('.hero strong'), plan.locator('time')]) {
            assert.match(await field.evaluate(el => getComputedStyle(el).fontFamily), /^"Barlow Condensed"/);
        }
        const split = await finish.locator('td').first().evaluate(el => {
            const style = getComputedStyle(el);
            return { family: style.fontFamily, numbers: style.fontVariantNumeric };
        });
        assert.match(split.family, /^"Pretendard Variable"/);
        assert.equal(split.numbers, 'tabular-nums');
    });
    await button('목표 완주 시간').click();
    const goalSeconds = plan.getByLabel('목표 완주 시간 초', { exact: true });
    assert.equal(await goalSeconds.inputValue(), '30');
    await goalSeconds.fill('33');
    await button('목표 페이스').click();
    assert.equal(await seconds.inputValue(), '15');
    assert.deepEqual(await finish.locator('td').allTextContents(), ['52:33', '08:52:33']);

    await t.test('quick picks and steps carry across minutes and refresh the preview', async () => {
        for (const text of ['4:00', '4:30', '5:00', '5:30', '6:00', '6:30', '7:00']) {
            assert.equal(await button(text).count(), 1, text);
        }
        await button('5:00').click();
        for (const [step, m, s, end] of [
            ['−5초', '04', '55', '49:10'], ['+10초', '05', '05', '50:50'],
            ['−10초', '04', '55', '49:10'], ['+5초', '05', '00', '50:00']
        ]) {
            await button(step).click();
            assert.equal(await minutes.inputValue(), m);
            assert.equal(await seconds.inputValue(), s);
            assert.equal(await finish.locator('td').first().innerText(), end);
            assert.ok((await plan.getByRole('status').filter({ hasText: '예상 완주 시간' }).innerText()).includes(end));
        }
    });

    await t.test('invalid pace hides stale splits and identifies the field to correct', async () => {
        await seconds.fill('60');
        assert.equal(await seconds.getAttribute('aria-invalid'), 'true');
        assert.match(await plan.getByRole('alert').innerText(), /00~59/);
        assert.equal(await plan.locator('table').count(), 0);
        await minutes.fill('0');
        await seconds.fill('59');
        assert.equal(await minutes.getAttribute('aria-invalid'), 'true');
        assert.equal(await button('+5초').isDisabled(), true);
        await minutes.fill('1');
        await seconds.fill('00');
        assert.equal(await button('−5초').isDisabled(), true);
        assert.equal(await button('+5초').isEnabled(), true);
        assert.equal(await finish.locator('td').first().innerText(), '10:00');
    });

    await t.test('desktop columns stack on mobile with access to all intermediate splits', async () => {
        await button('5:00').click();
        const table = plan.getByRole('table');
        const field = await seconds.boundingBox();
        assert.ok(field.x + field.width <= (await table.boundingBox()).x);
        const middle = button('5 km 응원 지점');
        assert.ok(await middle.isVisible());
        for (const width of [390, 320]) {
            await page.setViewportSize({ width, height: 844 });
            assert.ok((await seconds.boundingBox()).y < (await table.boundingBox()).y);
            assert.ok(await plan.evaluate(node => node.scrollWidth <= node.clientWidth));
            assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
            assert.equal(await middle.isVisible(), false);
            assert.ok(await finish.isVisible());
            await button('구간 7개 더 보기').click();
            assert.ok(await middle.isVisible());
            await button('중간 구간 접기').click();
        }
    });
});

test('the picker and detail button offer the same eligible races, including later pages', async t => {
    const server = await startPlanServer();
    t.after(() => server.close());
    const load = async path => {
        const res = await fetch(server.baseUrl + path);
        assert.equal(res.status, 200, path);
        return (await res.text()).replace(/<script\b[^>]*>[\s\S]*?<\/script>/g, '');
    };
    const picker = await load('/tools/race-plan');
    for (const { slug } of planRaces) {
        const eligible = ['river', 'park'].includes(slug);
        assert.equal(picker.includes('/races/' + slug + '#pace-plan'), eligible, slug);
        const detail = await load('/races/' + slug);
        const main = detail.match(/<main\b[^>]*>([\s\S]*?)<\/main>/)[1];
        assert.equal(main.match(/구간표 만들기/g)?.length ?? 0, eligible ? 1 : 0, slug);
        assert.equal(detail.includes('id="pace-plan"'), eligible, slug);
    }
});

test('tool menu opens the inline race plan and edits survive reviewing the race start time', {
    skip: !process.env.PLAYWRIGHT_MODULE,
}, async t => {
    const server = await startPlanServer();
    t.after(() => server.close());
    const { chromium } = await import(process.env.PLAYWRIGHT_MODULE);
    const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE_PATH });
    t.after(() => browser.close());
    const page = await browser.newPage({ viewport: { width: 1280, height: 820 } });
    page.setDefaultTimeout(8000);
    await page.route('**/*', route => new URL(route.request().url()).origin === server.baseUrl
        ? route.continue() : route.abort());
    await page.goto(server.baseUrl + '/tools');
    await page.locator('.tool-head').getByRole('link', { name: '구간표 만들기' }).click();
    const search = page.getByRole('searchbox', { name: '대회명 또는 지역' });
    await search.fill('검색결과없음');
    await page.getByRole('button', { name: '전체 대회 보기' }).click();
    assert.equal(await page.locator('.picker li').count(), 2);
    await search.fill('호수 공원');
    assert.equal(await page.locator('.picker li').count(), 1);
    await search.fill('서울');
    await page.getByRole('link', { name: /한강 달리기/ }).click();
    await page.waitForURL('**/races/river#pace-plan');
    const launch = page.locator('#pace-plan');
    const start = page.getByLabel('내 출발 시각');
    await start.waitFor();
    assert.equal(await start.inputValue(), '08:00');
    assert.equal(await page.getByLabel('목표 페이스 분').inputValue(), '');
    assert.equal(await launch.getAttribute('aria-expanded'), 'true');
    assert.ok(await launch.evaluate(node => {
        const box = node.getBoundingClientRect();
        return document.activeElement === node && box.top >= document.querySelector('.eh-nav').getBoundingClientRect().bottom
            && box.bottom < innerHeight;
    }));
    await page.reload();
    await start.waitFor();
    await start.fill('08:25');
    await page.getByRole('button', { name: '구간표 접기' }).click();
    assert.equal(await start.isVisible(), false);
    await page.locator('#start-time').scrollIntoViewIfNeeded();
    assert.ok((await page.locator('#start-time').innerText()).includes('08:00'));
    assert.equal(await page.getByRole('tab', { name: '출발 시간' }).count(), 0);
    await page.setViewportSize({ width: 320, height: 780 });
    await launch.click();
    await start.waitFor();
    assert.equal(await start.inputValue(), '08:25');
    assert.ok(await launch.evaluate(node => {
        const box = node.getBoundingClientRect();
        const plan = document.getElementById(node.getAttribute('aria-controls')).getBoundingClientRect();
        return document.activeElement === node && box.bottom <= plan.top && plan.top < innerHeight
            && document.documentElement.scrollWidth <= innerWidth;
    }));
    await page.getByRole('button', { name: '메뉴', exact: true }).click();
    await page.getByRole('dialog', { name: '전체 메뉴' }).getByRole('link', { name: '구간표 만들기' }).click();
    await search.waitFor();
});
