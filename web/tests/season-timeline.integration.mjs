import assert from 'node:assert/strict';
import { after, before, test } from 'node:test';
import { kstTodayStr } from '../src/lib/date.ts';
import { startToolsServer } from './support/tools-server.mjs';

const today = kstTodayStr();
const year = Number(today.slice(0, 4));
const day = 86_400_000;
const offset = (n) => new Date(Date.parse(today) + n * day).toISOString().slice(0, 10);
const countdown = (date) => 'D-' + (Date.parse(date) - Date.parse(today)) / day;

function race(slug, raceDate, changes = {}) {
    return {
        slug, title: slug, raceDate, sport: 'running', sportLabel: '마라톤', isFavorited: true,
        distances: [{ name: '10km', distanceMeter: 10000 }],
        status: raceDate < today ? 'finished' : 'upcoming',
        userStatus: raceDate < today ? 'unknown' : 'maybe',
        ...changes
    };
}

const first = (year + 1) + '-01-06';
const goal = (year + 1) + '-04-18';
const yesterday = offset(-1);
const seasons = {
    plans: [
        race('later', (year + 1) + '-10-01'),
        race('goal', goal, { mainGoal: true, userStatus: 'confirmed_going' }),
        race('first', first),
        race('uncertain', (year + 1) + '-01-02', { scheduleUnderReview: true, mainGoal: true }),
        race('out-of-scope', year + '-04-21')
    ],
    ongoing: [race('weekend', yesterday, {
        raceEndDate: offset(1), status: 'registration_closed', userStatus: 'confirmed_going'
    })],
    archive: [
        race('older', (year - 1) + '-03-12'),
        race('newer', (year - 1) + '-10-14', {
            userStatus: 'logged', loggedCode: '10K', result: { time: '47:35', pace: '4′45″/km', pb: true }
        })
    ],
    recent: [
        race('recent', yesterday),
        race('cancelled', yesterday, { status: 'cancelled' })
    ]
};

let server;
before(async () => {
    server = await startToolsServer({ respond(req, res, { path, token }) {
        if (path === '/api/v1/races/') res.end(JSON.stringify({ count: 0, results: [] }));
        else if (path === '/api/v1/races/goal/') res.end(JSON.stringify({
            race: seasons.plans.find(r => r.slug === 'goal'), relatedRaces: [], relatedPosts: [], reviews: [],
            seasonRecords: [], hasReviewed: false, reviewStats: { count: 0, average: 0 }
        }));
        else if (path !== '/api/v1/me/season/') return false;
        else if (token === 'expired') res.writeHead(401).end('{}');
        else if (token === 'outage') res.writeHead(503).end('{}');
        else res.end(JSON.stringify({ races: seasons[token] ?? [], latestYear: year + 1 }));
        return true;
    } });
});
after(async () => { await server?.close(); });

async function timeline(selected, token) {
    const headers = token ? { cookie: 'auth_token=' + token } : {};
    const response = await fetch(server.baseUrl + '/timeline?year=' + selected, { headers });
    assert.equal(response.status, 200);
    const html = (await response.text()).match(/<main\b[^>]*>([\s\S]*?)<\/main>/)[1].replace(/<!--[\s\S]*?-->/g, '');
    const text = html.replace(/<[^>]*>/g, ' ').replace(/\s+/g, ' ');
    const links = [...html.matchAll(/href="\/races\/([^"?/#]+)"/g)].map(match => match[1]);
    return { html, text, links };
}

test('the selected season sorts verified races by start date and counts only an explicit goal', async () => {
    const { text, links } = await timeline(year + 1, 'plans');
    assert.deepEqual(links.filter(slug => slug !== 'uncertain'), ['first', 'goal', 'later']);
    assert.ok(links.includes('uncertain'));
    assert.ok(text.includes('다음 대회 ' + countdown(first)));
    assert.ok(text.includes('메인 목표 ' + countdown(goal)));
    assert.doesNotMatch(text, /out-of-scope|기록 입력/);
});

test('a weekend race already underway is neither the next start nor eligible for a result', async () => {
    const { text, links } = await timeline(Number(yesterday.slice(0, 4)), 'ongoing');
    assert.ok(links.includes('weekend'));
    assert.match(text, /진행 중/);
    assert.match(text, /다음 대회 —/);
    assert.match(text, /메인 목표 —/);
    assert.doesNotMatch(text, /기록 입력|기록 남기기|D-0/);
});

test('history is newest first and distinguishes an editable result from a missing one', async () => {
    const { text, links } = await timeline(year - 1, 'archive');
    assert.deepEqual(links, ['newer', 'older']);
    assert.match(text, /47:35.*기록 수정/);
    assert.match(text, /기록 입력/);
    assert.doesNotMatch(text, /기록 남기기/);
});

test('only a recent verified finish in the current season prompts for a result', async () => {
    const selected = Number(yesterday.slice(0, 4));
    const { text } = await timeline(selected, 'recent');
    assert.equal(text.match(/기록 입력/g)?.length, 1);
    // On January 1 yesterday belongs to the archived season.
    assert.equal(text.includes('기록 남기기'), selected === year);
});

function assertGuestSignIn(html, path) {
    const form = [...html.matchAll(/<form\b(?=[^>]*action="\/auth\/login")(?=[^>]*method="get")[^>]*>[\s\S]*?<\/form>/gi)]
        .find(match => match[0].includes('로그인하고 시작하기'));
    assert.ok(form, 'guest login uses a GET form');
    const next = form[0].match(/<input\b(?=[^>]*name="next")(?=[^>]*type="hidden")[^>]*value="([^"]*)"/i);
    assert.equal(next?.[1], path);
    assert.doesNotMatch(html, /href="\/auth\/login\?next=/);
}

test('the default guest season shows its year and annual schedule without year controls', async () => {
    const response = await fetch(server.baseUrl + '/timeline');
    const html = await response.text();
    const main = html.split('<main')[1].split('</main>')[0];
    assert.ok(main.includes(year + ' 시즌'));
    assert.ok(main.includes('href="/races/year/' + year + '"'));
    assert.ok(!main.includes('aria-label="시즌 선택"'));
    assert.ok(!main.includes('선택 연도와 관계없이'));
    const selected = await timeline(year - 1);
    assert.ok(selected.html.includes('aria-label="시즌 선택"'));
});

test('empty, failed and guest seasons retain the requested year with different actions', async () => {
    const selected = year + 1;
    const path = '/timeline?year=' + selected;
    const guest = await timeline(selected);
    assertGuestSignIn(guest.html, path);
    const empty = await timeline(selected, 'empty');
    assert.ok(empty.text.includes(selected + '년에 저장한 대회가 없습니다'));
    const failed = await timeline(selected, 'outage');
    assert.ok(failed.text.includes(selected + '년 시즌 일정을 불러오지 못했습니다'));
    assert.match(failed.text, /다시 불러오기/);
    assert.ok(failed.html.includes('href="' + path + '"'));
    assert.doesNotMatch(failed.text, /저장한 대회가 없습니다/);
});

test('an expired session offers guest sign-in for the same season, not an empty calendar', async () => {
    const selected = year - 1;
    const { html, text } = await timeline(selected, 'expired');
    assertGuestSignIn(html, '/timeline?year=' + selected);
    assert.doesNotMatch(text, /불러오지 못했습니다|저장한 대회가 없습니다/);
});

test('mobile history restores the selected month and status, year links reset both', {
    skip: !process.env.PLAYWRIGHT_MODULE,
}, async t => {
    const { chromium } = await import(process.env.PLAYWRIGHT_MODULE);
    const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE_PATH });
    t.after(() => browser.close());
    const page = await browser.newPage({ viewport: { width: 320, height: 680 } });
    page.setDefaultTimeout(6500);
    await page.context().addCookies([{ name: 'auth_token', value: 'plans', url: server.baseUrl }]);
    await page.route('**/*', route => {
        const url = new URL(route.request().url());
        return url.origin === server.baseUrl ? route.continue() : route.abort();
    });
    // The server-rendered month buttons are visible before the route JS attaches.
    await page.goto(server.baseUrl + '/timeline?year=' + (year + 1), { waitUntil: 'networkidle' });
    const button = name => page.getByRole('button', { name, exact: true });
    const link = name => page.getByRole('link', { name, exact: true });
    await button('4월 대회 1개').click();
    await button('전체 월 보기').waitFor();
    await button('참가 예정').click();
    await page.getByRole('heading', { name: /4월 다가오는 대회/ }).waitFor();
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), 320);
    await link('goal').click();
    await page.waitForURL(server.baseUrl + '/races/goal');
    await page.goBack();
    await page.getByRole('heading', { name: /4월 다가오는 대회/ }).waitFor();
    assert.equal(await button('참가 예정').getAttribute('aria-pressed'), 'true');
    await link('올해').click();
    // This race was outside the next season, but is part of the current year.
    await link('out-of-scope').waitFor();
    assert.equal(await button('전체').getAttribute('aria-pressed'), 'true');
    await link((year + 1) + '년 시즌 보기').click();
    await link('first').waitFor();
    assert.equal(await button('전체').getAttribute('aria-pressed'), 'true');
    assert.equal(await button('4월 대회 1개').getAttribute('aria-pressed'), 'false');
});
