import assert from 'node:assert/strict';
import { test } from 'node:test';
import { rankFirstCard } from '../src/lib/first-card.ts';

const today = '2026-12-28';
const open = (id, region, registrationEnd, extra = {}) => ({
    id, region, registrationEnd, registrationStart: '2026-12-01', status: 'registration_open', ...extra
});
const closing = open(1, '부산', '2027-01-04');
const home = open(3, '서울', '2027-01-05');

test('both arms qualify at 7 and 8 KST days; only B moves the first local candidate, preserving other ranks', () => {
    const rows = Object.freeze([closing, open(2, '경기', '2027-01-10'), home, open(4, '서울', '2027-01-12')]);
    const a = rankFirstCard(rows, '서울', today, 'A');
    const b = rankFirstCard(rows, '서울', today, 'B');
    assert.equal(a.eligible, true);
    assert.equal(b.eligible, true);
    assert.deepEqual(a.races.map(r => r.id), [1, 2, 3, 4]);
    assert.deepEqual(b.races.map(r => r.id), [3, 1, 2, 4]);
});

test('only a 1–7 day other-region leader versus an 8+ day local option can change', () => {
    const tomorrow = open(5, '경기', '2026-12-29');
    for (const [rows, region = '서울', variant = 'B'] of [
        [[open(1, '부산', today), home]],
        [[closing, home, open(7, '경기', today)]],
        [[open(1, '부산', '2027-01-05'), home]],
        [[tomorrow, open(6, '서울', '2027-01-04')]],
        [[open(1, '서울', '2026-12-29'), home]],
        [[closing, open(3, '기타', '2027-01-05')], '기타'],
        [[{ ...closing, region: null }, home]],
        [[closing, home], null],
        [[closing, home], '서울', null],
        [[], '서울']
    ]) {
        assert.deepEqual(rankFirstCard(rows, region, today, variant), { races: rows, eligible: false });
    }
    assert.equal(rankFirstCard([tomorrow, home], '서울', today, 'B').races[0], home);
});

test('unavailable, disputed, unconfirmed and stale dates are never used for a swap', () => {
    for (const patch of [
        { status: 'upcoming' }, { status: 'registration_closed' }, { scheduleUnderReview: true },
        { registrationReview: true }, { registrationStart: '2026-12-29' },
        { registrationEnd: null }, { registrationEnd: '2026-12-27' }
    ]) {
        for (const rows of [[{ ...closing, ...patch }, home], [closing, { ...home, ...patch }]]) {
            assert.equal(rankFirstCard(rows, '서울', today, 'B').eligible, false);
        }
    }
    const rows = [closing, { ...home, status: 'upcoming', id: 6 }, home];
    assert.equal(rankFirstCard(rows, '서울', today, 'B').races[0], home);
});
