import test from 'node:test';
import assert from 'node:assert/strict';
import { matchesPlanDistance, planCourses, planSplits, planText } from '../src/lib/tools/race-pace.ts';

test('a transferred goal matches the measured distance including a half marathon stored in metres', () => {
    assert.equal(matchesPlanDistance(10000, 10), true);
    assert.equal(matchesPlanDistance(5000, 10), false);
    assert.equal(matchesPlanDistance(9999, 10), false);
    assert.equal(matchesPlanDistance(21097.5, 21.0975), true);
    assert.equal(matchesPlanDistance(21098, 21.0975), true);
    assert.equal(matchesPlanDistance(21000, 21.0975), false);
});

const race = { sport: 'running', raceDate: '2027-03-01', startTime: '08:00:00', status: 'registration_closed' };
const options = [
    { name: '공식 홈페이지 참고' }, { name: '10K', distanceMeter: 10000, startTime: '8:25:00' },
    { name: '하프', distanceMeter: 21098 }, { distanceMeter: -1 }, { distanceMeter: NaN },
    { name: '5K', distanceMeter: 5000, startTime: '그룹별 상이' },
];

test('plan eligibility requires an active scheduled road race and measured course', () => {
    const eligible = planCourses(race, options, race.raceDate);
    assert.deepEqual(eligible, [
        { index: 1, meters: 10000, start: '08:25', fromRace: false },
        { index: 2, meters: 21098, start: '08:00', fromRace: true },
        { index: 5, meters: 5000, start: '', fromRace: false },
    ]);
    for (const override of [{ raceDate: null }, { status: 'cancelled' }, { status: 'finished' },
        { sport: 'trail_running' }, { sport: 'cycling' }, { scheduleUnderReview: true }]) {
        assert.deepEqual(planCourses({ ...race, ...override }, options, '2027-01-01'), []);
    }
    assert.deepEqual(planCourses(race, options, '2027-03-02'), []);
    assert.equal(planCourses({ ...race, startTime: '08:02:05' }, options, '2027-01-01')[1].start, '08:02:05');
});

test('calculate from the unrounded pace and include exactly one finish at the actual distance', () => {
    const half = planSplits(21097.5, 6135, '08:00');
    assert.deepEqual(half[1], { label: '10 km', elapsed: 2908, expected: '08:48:28' });
    assert.deepEqual(half.at(-1), { label: '결승', elapsed: 6135, expected: '09:42:15' });
    assert.equal(planSplits(21098, 6135, '08:00').length, 5);
    assert.equal(planSplits(42195, 12600, '08:00')[4].expected, '09:45:00');
    for (const meters of [400, 1000, 5000, 8400, 10000, 13300, 42195, 100000, 150000]) {
        const rows = planSplits(meters, 20000, '');
        assert.ok(rows.length <= 10);
        assert.equal(rows.at(-1).elapsed, 20000);
        assert.equal(rows.filter(row => row.label === '결승').length, 1);
        assert.ok(rows.every(row => row.expected === ''));
    }
});

test('manual start, successive midnights, and invalid inputs are unambiguous', () => {
    assert.equal(planSplits(5000, 1200, '23:59:05')[0].expected, '다음 날 00:03:05');
    assert.equal(planSplits(100000, 90000, '23:00').at(-1).expected, '2일 후 00:00:00');
    for (const bad of [[0, 1, ''], [5000, 0, ''], [1000, NaN, ''], [5000, 1800, '24:00'], [1000, 15, '10:60']]) {
        assert.deepEqual(planSplits(...bad), []);
    }
});

test('plain text export retains the meeting point, date and times without profile fields', () => {
    const card = {
        race: '봄 마라톤', course: '10K', goal: '50분', pace: '5:00', date: '2027-04-15',
        start: '08:00', highlight: 0, rows: [
            { label: '5 km', elapsed: '25:00', expected: '08:25:00' },
            { label: '결승', elapsed: '50:00', expected: '08:50:00' }
        ], user: 'private', email: 'secret', url: 'https://wrong.invalid'
    };
    const text = planText(card);
    assert.match(text, /봄 마라톤\n2027-04-15  10K  08:00 출발/);
    assert.match(text, /5 km  25:00  08:25:00  ★ 응원 지점/);
    assert.doesNotMatch(text, /private|secret|wrong/);
    assert.doesNotMatch(planText({ ...card, start: '', rows: [{ label: '결승', elapsed: '50:00', expected: '' }] }),
        /예상 통과 시각|출발/);
});
