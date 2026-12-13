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
    await page.getByRole('button', { name: /내 대회 구간표 만들기/ }).click();
    const plan = page.locator('.plan');
    assert.equal(await plan.locator('table').count(), 0);
    const start = plan.getByLabel('내 출발 시각');
    assert.equal(await start.inputValue(), '08:00');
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
