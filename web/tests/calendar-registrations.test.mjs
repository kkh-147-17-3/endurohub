import test from 'node:test';
import assert from 'node:assert/strict';
import { registrationRows } from '../src/lib/registration-feed.ts';

const date = '2026-12-31';
const start = { id: 1, title: '겨울 달리기', slug: 'winter', status: 'registration_open',
    registrationStart: date, registrationEnd: '2027-01-03' };
const single = { ...start, id: 2, registrationEnd: date };
const tomorrow = { ...start, id: 3, status: 'upcoming', registrationStart: '2027-01-01' };
const data = { date, opening: [start, single], closing: [single], nextOpening: [tomorrow], nextClosing: [start] };

test('the daily schedule merges same-day signups and sorts deadlines across a year boundary', () => {
    assert.deepEqual(registrationRows(data, date).map(r => [r.day, r.action]), [
        [date, '시작·마감'], [date, '시작'], ['2027-01-01', '시작'], ['2027-01-03', '마감']
    ]);
});
test('an unavailable, stale, or cancelled schedule never promotes a race', () => {
    assert.deepEqual(registrationRows(null, date), []);
    assert.deepEqual(registrationRows(data, '2027-01-01'), []);
    assert.deepEqual(registrationRows({ date, opening: [{ ...start, status: 'cancelled' }] }, date), []);
});
