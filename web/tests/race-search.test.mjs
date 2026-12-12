import assert from 'node:assert/strict';
import { test } from 'node:test';
import { periodHref, searchPeriod } from '../src/lib/race-search.ts';

test('all dates resets page and month limits but keeps comparison and repeated search fields', () => {
    const url = new URL('https://example.test/races?compare=1&name=한강런&region=서울&region=경기&month_from=2026-12&month_to=2027-01&page=2');
    const all = new URL(periodHref(url, 'all'), url);
    assert.deepEqual([...all.searchParams], [['compare','1'], ['name','한강런'], ['region','서울'], ['region','경기'], ['period','all']]);
    assert.equal(searchPeriod({ status: [] }, all.searchParams), 'all');
    assert.equal(searchPeriod({ status: [], monthFrom: '2026-09' }, all.searchParams), 'range');
    const upcoming = new URL(periodHref(all, 'upcoming'), url);
    assert.equal(searchPeriod({ status: [] }, upcoming.searchParams), 'upcoming');
    assert.equal(searchPeriod({ status: ['finished'] }, upcoming.searchParams), 'all');
});
