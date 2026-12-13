import test from 'node:test';
import assert from 'node:assert/strict';
import {
    favoriteRacesToGoals, fmtTime, paceTarget, pickRunningRecordPrefill, readPaceTime,
} from '../src/lib/tools.ts';
import { supportsMarathonPlan } from '../src/lib/tools/public-training-example.ts';
import { glossaryTerms, glossaryMatches, glossarySearchKey } from '../src/lib/tools/glossary-data.ts';

test('an unverified date cannot be offered as a goal', () => {
    const race = { sport: 'running', status: 'upcoming', daysUntilRace: 90, raceDate: '2027-02-27',
        distances: [{ distanceMeter: 42195 }], scheduleUnderReview: true };
    assert.equal(supportsMarathonPlan(race), false);
    assert.deepEqual(favoriteRacesToGoals([race]), []);
});

test('legacy rounded and precise course codes keep the original half marathon time', () => {
    const record = { sport: 'running', distance: '하프코스', durationSeconds: 6300 };
    for (const courseCode of ['21.1K', '21097.5M', '21098M@deadbeef', '']) {
        const prefill = pickRunningRecordPrefill([{ ...record, courseCode }]);
        assert.equal(prefill.distKm, 21.0975);
        assert.equal(paceTarget(prefill.distKm, prefill.timeSec, 21.0975).seconds, 6300);
    }
    assert.equal(pickRunningRecordPrefill([{ ...record, distanceMeter: 5000, courseCode: '10K' }]).distKm, 5);
    assert.equal(pickRunningRecordPrefill([{ ...record, distanceMeter: 21098, courseCode: '21.1K' }]).label, '하프코스 · 1:45:00');
    assert.equal(pickRunningRecordPrefill([{ ...record, distance: '일반부', courseCode: '42.2K' }]).distKm, 42.195);
});

test('a calculated short split is not an ambiguous manual hours/minutes typo', () => {
    const target = paceTarget(42.195, 2700, 5);
    assert.equal(fmtTime(target.seconds), '4:42');
    assert.deepEqual(readPaceTime('4:42', 5, target), { seconds: 282 });
    assert.ok(readPaceTime('4:42', 5).suggestion);
    assert.ok(readPaceTime('4:43', 5, target).error);
    assert.ok(readPaceTime('4:42', 5, { ...target, sourceSeconds: 3000 }).error);
});

test('plain and subscript VO2max queries return the same glossary terms', () => {
    const results = (input) => glossaryTerms.filter(t => glossaryMatches(t, glossarySearchKey(input)));
    assert.ok(results('VO2max').length > 0);
    assert.deepEqual(results(' VO2Max '), results('VO₂max'));
});
