import assert from 'node:assert/strict';
import test from 'node:test';
import { startToolsServer } from './support/tools-server.mjs';

const race = {
    id: 709, title: '2026 쿨밸리트레일레이스', raceDate: '2026-07-18', sport: 'trail_running',
    sportLabel: '트레일러닝', status: 'finished', statusLabel: '종료', location: '장수종합경기장',
    distances: [], courseImageSrcs: [], giveawayImageSrcs: [], description: '기존 공지입니다.',
    aiSummary: '원래 있던 요약입니다.', registrationPhases: [], region: '전북',
};

const intro = {
    text: '주최 측 자료를 확인해 쓴 소개입니다.',
    sources: ['https://example.org/info', 'https://example.org/course'],
};

async function detail(t, extra = {}) {
    const server = await startToolsServer({ respond(req, res, { path }) {
        if (path !== '/api/v1/races/example/') return false;
        res.end(JSON.stringify({
            race: { ...race, slug: 'example' },
            relatedRaces: [], relatedPosts: [], reviews: [], reviewStats: { count: 0, average: 0 },
            seasonRecords: [], hasReviewed: false, ...extra,
        }));
        return true;
    } });
    t.after(() => server.close());
    const response = await fetch(server.baseUrl + '/races/example');
    assert.equal(response.status, 200);
    return (await response.text()).split('</main>')[0];
}

test('the race introduction and its primary sources accompany the existing text in public HTML', async t => {
    const html = await detail(t, { intro });
    assert.ok(html.includes('기존 공지입니다.') && html.includes('원래 있던 요약입니다.'));
    assert.ok(html.includes(intro.text));
    for (const source of intro.sources) assert.ok(html.includes(`href="${source}"`), source);
});

// The API decides which edition an introduction belongs to (races/tests/test_introductions.py).
test('a race without a reviewed introduction keeps only its own text', async t => {
    const html = await detail(t);
    assert.ok(html.includes('기존 공지입니다.') && html.includes('원래 있던 요약입니다.'));
    assert.ok(!html.includes('주최 측 자료'));
});
