import assert from 'node:assert/strict';
import { test } from 'node:test';
import { calendarRequest, calendarPath } from '../src/lib/seo/calendar-url.ts';

test('a rolling month redirect expires and the identical dated URL becomes an archive', () => {
    const url = new URL('https://www.endurohub.kr/calendar?month=12&year=2026');
    const now = calendarRequest(url, '2026-12-31');
    assert.equal(now.status, 302);
    assert.equal(now.redirectTo, '/');
    assert.equal(calendarRequest(url, '2027-01-01').redirectTo, null);
    assert.equal(calendarPath(2027, 1, '2027-01-01'), '/');
    assert.equal(calendarPath(2026, 1, '2027-01-01'), '/calendar?month=1&year=2026');
});
