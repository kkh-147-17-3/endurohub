import assert from 'node:assert/strict';
import test from 'node:test';
import { kstTodayStr } from '../src/lib/date.ts';
import { startToolsServer } from './support/tools-server.mjs';

test('legacy season shows distinct short courses and lets the owner resolve old plans and results', async (t) => {
    const year = Number(kstTodayStr().slice(0, 4));
    const base = { sport: 'swimming', sportLabel: '수영', distances: ['250m', '300m'], region: '서울' };
    const races = [
        { ...base, title: '이전 계획', slug: 'plan', isFavorited: false, userStatus: 'maybe',
            raceDate: (year + 1) + '-05-01', status: 'upcoming' },
        { ...base, title: '이전 기록', slug: 'result', isFavorited: true, userStatus: 'logged',
            raceDate: (year - 1) + '-05-01', status: 'finished', result: { time: '4:00' },
            loggedCode: '300M', courseConfirmationRequired: true },
    ];
    const server = await startToolsServer({ respond(req, res, { path }) {
        if (path !== '/api/v1/me/season/') return false;
        res.end(JSON.stringify({ races, latestYear: year + 1 }));
        return true;
    }});
    t.after(() => server.close());
    async function season(target) {
        const res = await fetch(server.baseUrl + '/timeline?year=' + target, {
            headers: { cookie: 'auth_token=member' },
        });
        assert.equal(res.status, 200);
        return (await res.text()).replace(/<script\b[^>]*>[\s\S]*?<\/script>/g, '');
    }
    const upcoming = await season(year + 1);
    assert.match(upcoming, /250m/);
    assert.match(upcoming, /300m/);
    assert.match(upcoming, /관심 대회로 저장/);
    const previous = await season(year - 1);
    assert.match(previous, /기록 수정에서 완주한 코스를 확인해 주세요/);
});
