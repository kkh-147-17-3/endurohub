import assert from 'node:assert/strict';
import test from 'node:test';
import { toggleRace, refreshCourse, courseLabel, datesOverlap, feeText, comparisonFees, officialSite, comparisonHref, comparisonPath, parseComparison, resolveComparison } from '../src/lib/race-compare.ts';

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
    assert.equal(refreshCourse({ ...item, course: -1 }, item.race), -1);
    assert.equal(refreshCourse(item, { distances: [ten, five] }), 0);
    assert.equal(refreshCourse(item, { distances: null }), 0);
    const mixed = { distances: [{ fee: 0 }, { fee: 10000 }] };
    assert.equal(refreshCourse({ race: mixed, course: 1 }, mixed), 1);
});

test('reviewed tickets without a distance apply only to a single selected course', () => {
    const trail = { name: '19km', distanceMeter: 19000 };
    const entries = [{ name: '19km 당일권', price: 50000 }, { name: '19km 1박 2일권', price: 70000 }];
    const race = { distances: [trail], entryGuide: { entries } };
    assert.deepEqual(comparisonFees(race, trail), entries);
    assert.deepEqual(comparisonFees(race, undefined), []);
    assert.deepEqual(comparisonFees({ ...race, distances: [trail, { distanceMeter: 10000 }] }, trail), []);
    const other = { ...race, entryGuide: { entries: [{ name: '다른 코스', meters: 10000, price: 20000 }] } };
    assert.deepEqual(comparisonFees(other, trail), []);
});

test('comparison links carry only public choices and restore the chosen course after reordering', () => {
    const five = { name: '개인', distanceMeter: 5000, fee: 20000 };
    const ten = { name: '개인', distanceMeter: 10000, fee: 30000 };
    const race = { id: 15, distances: [five, ten], title: '비공개', isFavorited: true };
    const other = { id: 21, distances: [] };
    const items = [{ race: other, course: 0 }, { race, course: 1 }];
    const path = comparisonPath(items);
    assert.match(path, /^\/races\/compare\/21-15\.1\.[0-9a-z]+$/);
    assert.notEqual(path, comparisonPath([items[0], { race, course: 0 }]));
    const picks = parseComparison(path.split('/').pop());
    const updated = { id: 16, distances: [{ ...ten, fee: 35000 }, five], isFavorited: false };
    assert.deepEqual(resolveComparison(picks, [updated, other], { 15: 16 }), [
        items[0], { race: updated, course: 0 },
    ]);
    const missingCourse = resolveComparison(picks, [{ ...race, distances: [five] }, other], {});
    assert.equal(missingCourse[1].course, -1);
    assert.equal(comparisonPath(missingCourse), null);
    assert.deepEqual(resolveComparison(picks, [other], { 15: 21 }), [items[0]]);
    assert.deepEqual(resolveComparison(picks, [other], {}), [items[0]]);
});

test('same-named divisions at the same distance stay distinct, even if the order changes', () => {
    const adult = { name: '개인', distanceMeter: 5000, fee: 20000 };
    const child = { ...adult, fee: 10000 };
    const race = { id: 1, distances: [adult, child] };
    const other = { id: 2 };
    const path = comparisonPath([{ race, course: 1 }, { race: other, course: 0 }]);
    const picks = parseComparison(path.split('/').pop());
    const reversed = { ...race, distances: [child, adult] };
    assert.equal(resolveComparison(picks, [reversed, other], {})[0].course, 0);
    assert.equal(resolveComparison(picks, [{ ...race, distances: [adult] }, other], {})[0].course, -1);
});

test('comparison links reject malformed, repeated or excessive identifiers', () => {
    for (const picks of ['1', '1-1', '0-1', '1-2-3-4', '1.3-2', '01-2', '1-2.10000.test', '2.2.aaaa-2',
        '1,2', '1-2/3', '1-2?name=foo', '1-9007199254740992', '1-2.0.' + '0'.repeat(100)]) {
        assert.equal(parseComparison(picks), null, picks);
    }
    assert.equal(parseComparison('1-2-3').length, 3);
    assert.equal(comparisonPath([]), null);
    assert.equal(comparisonPath([{ race: { id: 1 } }, { race: { id: 1 } }]), null);
});
