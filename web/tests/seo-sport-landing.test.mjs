import assert from 'node:assert/strict';
import test from 'node:test';
import { getSportLanding, sportMetadata } from '../src/lib/seo/sport-landing.ts';

const race = (raceDate, extra = {}) => ({ raceDate, status: 'upcoming', ...extra });

test('sport titles and descriptions use displayed editions even before January', () => {
    const meta = sportMetadata(getSportLanding('/running'), [
        race('2027-01-20'), race('2026-12-30'), race('2027-01-10'),
        race('2028-01-01', { scheduleUnderReview: true }), race('2029-02-29'),
        race('2025-02-02', { status: 'finished' }), race('2030-01-01', { status: 'cancelled' }),
    ]);
    assert.match(meta.title, /마라톤 대회 일정 2026·2027 —/);
    assert.match(meta.description, /^2026·2027년 국내 마라톤/);
    const one = sportMetadata(getSportLanding('/cycling'), [race('2027-04-02')]);
    assert.match(one.title, /자전거 대회 일정 2027 —/);
    assert.match(one.description, /^2027년 국내 자전거/);
});

test('an empty or unconfirmed sport does not promise current-year races', () => {
    for (const rows of [[], [race(null), race('2029-05-01', { scheduleUnderReview: true })]]) {
        const meta = sportMetadata(getSportLanding('/swimming'), rows);
        assert.match(meta.title, /수영 대회/);
        assert.doesNotMatch(meta.title + meta.description, /\d{4}|\{year\}/);
        assert.match(meta.description, /지난 대회/);
    }
});
