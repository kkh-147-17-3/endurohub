import assert from 'node:assert/strict';
import test from 'node:test';
import { startToolsServer } from './support/tools-server.mjs';

const race = {
    id: 709, title: '2026 쿨밸리트레일레이스', raceDate: '2026-07-18', sport: 'trail_running',
    sportLabel: '트레일러닝', status: 'finished', statusLabel: '종료', location: '장수종합경기장',
    distances: [], courseImageSrcs: [], giveawayImageSrcs: [], description: '기존 공지입니다.',
    aiSummary: '원래 있던 요약입니다.', registrationPhases: [], region: '전북',
};

async function detail(t, overrides = {}) {
    const server = await startToolsServer({ respond(req, res, { path }) {
        if (path !== '/api/v1/races/example/') return false;
        res.end(JSON.stringify({
            race: { ...race, slug: 'example', ...overrides },
            relatedRaces: [], relatedPosts: [], reviews: [], reviewStats: { count: 0, average: 0 },
            seasonRecords: [], hasReviewed: false,
        }));
        return true;
    } });
    t.after(() => server.close());
    const response = await fetch(server.baseUrl + '/races/example');
    assert.equal(response.status, 200);
    return (await response.text()).split('</main>')[0];
}

test('the race introduction and its primary sources accompany the existing text in public HTML', async t => {
    const html = await detail(t);
    assert.ok(html.includes('기존 공지입니다.') && html.includes('원래 있던 요약입니다.'));
    assert.ok(html.includes('사두봉 능선'));
    assert.ok(html.includes('href="https://rocknrun.kr/coolvalleytrailrace_info"'));
    assert.ok(html.includes('href="https://rocknrun.kr/coolvalleytrailrace_course"'));
});

test('a changed race date cannot reuse the introduction for the first day', async t => {
    const html = await detail(t, { raceDate: '2026-07-19' });
    assert.ok(!html.includes('사두봉 능선'));
    assert.ok(!html.includes('coolvalleytrailrace_course'));
});

for (const overrides of [
    { title: '다른 행사' }, { sport: 'running' }, { scheduleUnderReview: true }, { status: 'cancelled' },
]) {
    test(`suppress the introduction for ${JSON.stringify(overrides)}`, async t => {
        const html = await detail(t, overrides);
        assert.ok(!html.includes('사두봉 능선'));
        assert.ok(!html.includes('coolvalleytrailrace_course'));
    });
}
