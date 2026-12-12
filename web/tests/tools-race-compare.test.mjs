import assert from 'node:assert/strict';
import test from 'node:test';
import { toggleRace, refreshCourse, courseLabel, datesOverlap, feeText, officialSite, comparisonHref } from '../src/lib/race-compare.ts';

test('comparison retains order and course, limits to three and toggles by race id across pages', () => {
    const rows = [1, 2, 3, 4].map(id => ({ id, title: '마라톤' }));
    const items = rows.reduce(toggleRace, []);
    assert.deepEqual(items.map(x => x.race.id), [1, 2, 3]);
    items[1].course = 1;
    const changed = toggleRace(toggleRace(items, { ...rows[0] }), rows[3]);
    assert.deepEqual(changed.map(x => [x.race.id, x.course]), [[2, 1], [3, 0], [4, 0]]);
});

test('compare preserves all search filters and pagination on entry and exit', () => {
    const base = new URL('https://example.org/races?sport=running&sport=cycling&page=2');
    const href = comparisonHref(base, true);
    assert.equal(href, '/races?sport=running&sport=cycling&page=2&compare=1');
    assert.equal(comparisonHref(new URL(href, base), false), base.pathname + base.search);
    assert.equal(comparisonHref(new URL('/mypage/favorites?compare=1', base), false), '/mypage/favorites');
});

test('overlap uses inclusive dates and skips unknown dates and cancellations', () => {
    const first = { raceDate: '2027-04-03', raceEndDate: '2027-04-04' };
    const second = { raceDate: '2027-04-04' };
    assert.ok(datesOverlap(first, second));
    assert.ok(datesOverlap(second, first));
    assert.ok(datesOverlap(second, second));
    assert.ok(!datesOverlap(first, { raceDate: '2027-04-05' }));
    assert.ok(!datesOverlap(first, { raceDate: null }));
    assert.ok(!datesOverlap({ ...first, status: 'cancelled' }, second));
    assert.ok(!datesOverlap({ ...first, scheduleUnderReview: true }, second));
    assert.ok(!datesOverlap(first, { ...second, scheduleUnderReview: true }));
});

test('course pricing distinguishes unknown from free and keeps division names', () => {
    assert.equal(feeText(0), '무료');
    assert.equal(feeText(35000), '35,000원');
    for (const fee of [null, undefined, NaN, -1]) assert.equal(feeText(fee), '미확인');
    assert.equal(courseLabel({ name: '10K 학생부', distanceMeter: 10000 }, 0), '10K 학생부');
    assert.equal(courseLabel({ distanceMeter: 84900 }, 0), '84.9km');
    assert.equal(courseLabel({}, 1), '코스 2');
});

test('official website links are restricted to full HTTP(S) URLs', () => {
    assert.equal(officialSite('https://example.org/race'), 'https://example.org/race');
    for (const link of [null, 'javascript:alert(1)', '/races', 'https://invalid', 'ftp://example.org/']) {
        assert.equal(officialSite(link), null);
    }
});

test('reloading a list preserves distinct divisions, including duplicate or missing names', () => {
    const ten = { distanceMeter: 10000, name: '개인' };
    const five = { distanceMeter: 5000, name: '개인' };
    const item = { race: { distances: [five, ten] }, course: 1 };
    assert.equal(courseLabel(five, 0, [five, ten]), '개인 (5km)');
    assert.equal(courseLabel(ten, 1, [five, ten]), '개인 (10km)');
    assert.notEqual(courseLabel(ten, 0, [ten, ten]), courseLabel(ten, 1, [ten, ten]));
    assert.equal(refreshCourse(item, item.race), 1);
    assert.equal(refreshCourse(item, { distances: [ten, five] }), 0);
    assert.equal(refreshCourse(item, { distances: null }), 0);
    const mixed = { distances: [{ fee: 0 }, { fee: 10000 }] };
    assert.equal(refreshCourse({ race: mixed, course: 1 }, mixed), 1);
});
