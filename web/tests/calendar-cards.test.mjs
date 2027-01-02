import assert from 'node:assert/strict';
import test from 'node:test';
import * as calendar from '../src/lib/calendar-filters.ts';
test('monthly cards use matching confirmed races in date order without duplicates', () => {
    assert.equal(typeof calendar.monthlyCalendarCards, 'function');
    const race = (id, date, extra = {}) => ({ id, title: `Race ${id}`, slug: `race-${id}`, raceDate: date, sport: 'running', status: 'upcoming', ...extra });
    const grouped = { a: [race(2, '2027-04-20'), race(1, '2027-04-01'), race(3, '2027-04-02', { scheduleUnderReview: true })], b: [race(1, '2027-04-01'), race(4, '2027-04-03', { sport: 'cycling' })] };
    const filters = { sports: ['running'], regions: [], name: '', openOnly: false, view: 'cal' };
    assert.deepEqual(calendar.monthlyCalendarCards(grouped, filters, 2027, 4).map(r => r.id), [1, 2]);
});

test('cancelled races do not appear as confirmed monthly events', () => {
    const filters = { sports: [], regions: [], name: '', openOnly: false, view: 'cal' };
    const race = { id: 1, title: '취소 대회', slug: 'cancelled', raceDate: '2027-04-01', sport: 'running', status: 'cancelled' };
    assert.deepEqual(calendar.monthlyCalendarCards({ day: [race] }, filters, 2027, 4), []);
});

test('calendar cells lead with the race name instead of its year and edition', () => {
    for (const [title, expected] of [
        ['2027 제11회 새봄맞이 한강 마라톤', '새봄맞이 한강 마라톤'],
        ['제21회 여수해양 마라톤대회', '여수해양 마라톤대회'],
        ['2027년 제 3회 대구 대회', '대구 대회'],
        ['2026금산 송년 마라톤', '금산 송년 마라톤'],
        ['2026 3.1절기념 제27회 건강달리기', '3.1절기념 건강달리기'],
        ['버닝런 2027', '버닝런'],
        ['고성 아이언맨 70.3 대회', '고성 아이언맨 70.3 대회'],
        ['2026-2027 시즌 마라톤', '2026-2027 시즌 마라톤'],
        ['20270 챌린지', '20270 챌린지'],
        ['2027 제11회', '2027 제11회']
    ]) assert.equal(calendar.calendarCellTitle?.(title), expected, title);
});
