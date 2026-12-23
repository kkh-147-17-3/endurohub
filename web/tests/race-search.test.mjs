import assert from 'node:assert/strict';
import { test } from 'node:test';
import { periodHref, searchCountPath, searchHref, searchPeriod } from '../src/lib/race-search.ts';

test('a draft preview and confirmed search have the same values and use each endpoint’s period default', () => {
    const filters = {
        region: ['서울', '경기'], sport: ['running'], distanceCategory: ['short', 'half'],
        status: ['registration_open', 'upcoming'], name: '봄 & 겨울', monthFrom: null, monthTo: null
    };
    for (const period of ['all', 'upcoming', 'range']) {
        const draft = period === 'range' ? { ...filters, monthFrom: '2027-01', monthTo: '2027-03' } : filters;
        const preview = new URL(searchCountPath(draft, period), 'https://example.test').searchParams;
        const confirmed = new URL(searchHref(draft, period, true), 'https://example.test').searchParams;
        assert.equal(preview.get('period'), period === 'all' ? 'all' : null);
        assert.equal(confirmed.get('period'), period === 'upcoming' ? 'upcoming' : null);
        assert.equal(preview.get('count_only'), '1');
        assert.equal(confirmed.has('count_only'), false);
        assert.equal(confirmed.get('compare'), '1');
        assert.equal(preview.has('compare'), false);
        assert.deepEqual(preview.getAll('region'), filters.region);
        assert.deepEqual(preview.getAll('distance_category'), filters.distanceCategory);
        assert.deepEqual(preview.getAll('status'), filters.status);
        assert.equal(preview.get('name'), filters.name);
        assert.equal(preview.get('month_from'), draft.monthFrom);
        assert.equal(preview.get('month_to'), draft.monthTo);
        for (const params of [preview, confirmed]) {
            for (const key of ['period', 'count_only', 'compare']) params.delete(key);
        }
        assert.deepEqual([...preview], [...confirmed]);
    }
});

test('search starts on all dates and only limits to upcoming races on explicit selection', () => {
    const url = new URL('https://example.test/races?name=마라톤');
    assert.equal(searchPeriod({ status: [] }, url.searchParams), 'all');
    const upcoming = new URL(periodHref(url, 'upcoming'), url);
    assert.deepEqual([...upcoming.searchParams], [['name', '마라톤'], ['period', 'upcoming']]);
    assert.equal(searchPeriod({ status: [] }, upcoming.searchParams), 'upcoming');
    assert.equal(searchPeriod({ status: [], monthTo: '2027-03' }, upcoming.searchParams), 'range');
});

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

test('distance categories belong to one sport and month limits must be real months', async () => {
    const { changeSearchFilters, validMonthRange } = await import('../src/lib/race-search.ts');
    const filters = { sport: ['running'], distanceCategory: ['short'], region: ['경기'] };
    for (const sport of [['trail_running'], ['running', 'swimming'], []]) {
        assert.deepEqual(changeSearchFilters(filters, { sport }), { ...filters, sport, distanceCategory: [] });
    }
    assert.deepEqual(changeSearchFilters(filters, { status: ['finished'] }).distanceCategory, ['short']);
    assert.ok(validMonthRange('2026-12', '2027-01'));
    assert.ok(validMonthRange(null, '2027-01'));
    for (const month of ['2026-13', '2026-12-31', '2026-00', '2026-2', '0000-02']) {
        assert.equal(validMonthRange(month, null), false);
    }
    assert.equal(validMonthRange('2026-12', '2026-11'), false);
});
