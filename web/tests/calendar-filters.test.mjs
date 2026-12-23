import assert from 'node:assert/strict';
import test from 'node:test';
import {
	applyCalendarFilters, calendarFilterParams, calendarKeyDay, calendarListDay, filteredCalendarDays, isCalendarNavigation,
	matchesCalendarFilters, monthlySearchHref, raceSearchHref, readCalendarFilters, readCalendarReturn
} from '../src/lib/calendar-filters.ts';

const sports = ['running', 'cycling'];
const empty = readCalendarFilters(new URLSearchParams(), sports);
const race = { title: '2026 Enduro 하프마라톤', sport: 'running', region: '서울', status: 'registration_open' };

test('shared filter URLs restore valid selections without accepting unknown sports or views', () => {
	const filters = readCalendarFilters(new URLSearchParams('sport=running&sport=unknown&sport=running&region=서울&name=+Enduro+&status=registration_open&view=list'), sports);
	assert.deepEqual(filters, { sports: ['running'], regions: ['서울'], name: 'Enduro', openOnly: true, view: 'list' });
	assert.equal(readCalendarFilters(new URLSearchParams('view=unknown'), sports).view, 'cal');
});

test('all four discovery conditions combine and cancelled races never match open-only', () => {
	const filters = { ...empty, sports: ['running'], regions: ['서울'], name: 'enduro', openOnly: true };
	assert.equal(matchesCalendarFilters(race, filters), true);
	for (const changes of [{ sport: 'cycling' }, { region: '경기' }, { title: '다른 대회' }, { status: 'cancelled' }, { scheduleUnderReview: true }]) {
		assert.equal(matchesCalendarFilters({ ...race, ...changes }, filters), false);
	}
});

test('calendar combines registration statuses like search and includes both closing-soon boundaries', () => {
	const filters = readCalendarFilters(new URLSearchParams('status=closing_soon&status=upcoming&status=upcoming&status=unknown'), sports);
	for (const days of [-1, 0, 7, 8, null]) {
		assert.equal(matchesCalendarFilters({ ...race, daysUntilRegistrationEnd: days }, filters), days === 0 || days === 7);
	}
	assert.equal(matchesCalendarFilters({ ...race, status: 'upcoming' }, filters), true);
	assert.equal(matchesCalendarFilters({ ...race, status: 'cancelled' }, filters), false);
	assert.equal(matchesCalendarFilters({ ...race, scheduleUnderReview: true, daysUntilRegistrationEnd: 2 }, filters), false);
	assert.deepEqual(new URL(raceSearchHref(filters), 'https://example.com').searchParams.getAll('status'), ['closing_soon', 'upcoming']);
	for (const status of ['registration_open', 'registration_closed', 'cancelled', 'finished']) {
		const one = readCalendarFilters(new URLSearchParams({ status }), sports);
		assert.equal(matchesCalendarFilters({ ...race, status }, one), true);
		assert.equal(matchesCalendarFilters({ ...race, status: 'upcoming' }, one), false);
	}
});

test('empty month can expand to all dates without dropping filters or carrying invalid regions', () => {
	const filters = readCalendarFilters(new URLSearchParams('region=지역&region=서울&region=경기&sport=running&status=registration_open&view=list&name=새해일출런'), sports);
	const url = new URL(raceSearchHref(filters, 'all'), 'https://example.com');
	assert.equal(url.searchParams.get('period'), 'all');
	assert.equal(url.searchParams.get('name'), '새해일출런');
	assert.equal(url.searchParams.get('status'), 'registration_open');
	assert.deepEqual(url.searchParams.getAll('region'), ['서울', '경기']);
	assert.equal(url.searchParams.get('sport'), 'running');
	assert.equal(url.searchParams.has('view'), false);
});

test('the calendar keeps matching courses for one sport across the all-dates round trip', () => {
	const href = monthlySearchHref('/calendar?month=3&day=12&distance_category=old&status=cancelled', {
		name: 'Enduro', sport: ['running'], region: ['서울'], status: ['registration_open', 'upcoming'],
		distanceCategory: ['short', 'full']
	});
	const params = new URL(href, 'https://example.com').searchParams;
	assert.deepEqual(params.getAll('distance_category'), ['short', 'full']);
	assert.equal(params.get('month'), '3');
	assert.equal(params.get('day'), '12');
	assert.deepEqual(params.getAll('status'), ['registration_open', 'upcoming']);
	const filters = readCalendarFilters(params, sports);
	for (const [categories, matches] of [[['short'], true], [['half', 'full'], true], [['half'], false], [[], false]]) {
		assert.equal(matchesCalendarFilters({ ...race, distanceCategoryValues: categories }, filters), matches);
	}
	const all = new URL(raceSearchHref(filters), 'https://example.com').searchParams;
	assert.deepEqual(all.getAll('distance_category'), ['short', 'full']);
	assert.equal(all.get('name'), 'Enduro');
	for (const selected of [[], ['running', 'cycling'], ['cycling']]) {
		const changed = applyCalendarFilters(params, filters, { sports: selected }, {});
		assert.equal(changed.has('distance_category'), false);
		assert.deepEqual(changed.getAll('status'), ['registration_open', 'upcoming']);
	}
	for (const query of ['distance_category=short', 'sport=running&sport=cycling&distance_category=full']) {
		const invalid = readCalendarFilters(new URLSearchParams(query), sports);
		assert.equal(matchesCalendarFilters(race, invalid), true);
		assert.equal(raceSearchHref(invalid).includes('distance_category'), false);
	}
});

test('date-group target stays on the selected day or falls forward, then back at month end', () => {
	assert.equal(calendarListDay([26, 5, 13], 26), 26);
	assert.equal(calendarListDay([26, 5, 13], 12), 13);
	assert.equal(calendarListDay([26, 5, 13], 30), 26);
	assert.equal(calendarListDay([], 1), undefined);
});

test('date keys move by day or week inside the displayed month and leave Tab and Enter to the browser', () => {
	for (const [key, day, target] of [
		['ArrowLeft', 12, 11], ['ArrowRight', 12, 13], ['ArrowUp', 12, 5], ['ArrowDown', 12, 19],
		['ArrowRight', 29, 29], ['ArrowLeft', 1, 1], ['ArrowUp', 5, 5], ['ArrowDown', 26, 26],
		['Home', 12, 1], ['End', 12, 29], ['Tab', 12, undefined], ['Enter', 12, undefined]
	]) assert.equal(calendarKeyDay(key, day, 29), target);
});

test('month navigation, refresh and clearing filters retain the selected calendar date and view', () => {
	const current = new URLSearchParams('year=2027&month=2&day=4&name=old&region=경기&status=registration_open');
	const changed = calendarFilterParams(current, { ...empty, name: '한강', view: 'list' });
	assert.equal(changed.get('year'), '2027');
	assert.equal(changed.get('month'), '2');
	assert.equal(changed.get('day'), '4');
	assert.equal(changed.has('region'), false);
	assert.equal(changed.has('status'), false);
	assert.equal(readCalendarFilters(changed, sports).name, '한강');
	assert.equal(readCalendarFilters(changed, sports).view, 'list');
});

test('the list-first calendar can switch to the calendar and back without losing its day', () => {
	const current = new URLSearchParams('day=13');
	const calendar = calendarFilterParams(current, { ...empty, view: 'cal' }, 'list');
	assert.equal(readCalendarFilters(calendar, sports, 'list').view, 'cal');
	const list = calendarFilterParams(calendar, { ...empty, view: 'list' }, 'list');
	assert.equal(readCalendarFilters(list, sports, 'list').view, 'list');
	assert.equal(list.get('day'), '13');
});

test('advanced search carries discovery conditions without restricting to a calendar month or view', () => {
	const href = raceSearchHref({ ...empty, name: '한강 & 서울', regions: ['서울'], openOnly: true, view: 'list' });
	const url = new URL(href, 'https://example.com');
	assert.equal(url.pathname, '/races');
	assert.equal(url.searchParams.get('name'), '한강 & 서울');
	assert.equal(url.searchParams.get('region'), '서울');
	assert.equal(url.searchParams.get('status'), 'registration_open');
	assert.equal(url.searchParams.has('view'), false);
	assert.equal(url.searchParams.has('month'), false);
});

test('a new calendar query unpins an empty day only if another day has a match', () => {
	const params = new URLSearchParams('year=2027&month=1&day=4');
	const groups = {
		'2027-01-04': [{ ...race, region: '경기', title: '호수 달리기', status: 'registration_closed' }],
		'2027-01-15': [race]
	};
	for (const changes of [{ name: '하프' }, { regions: ['서울'] }, { openOnly: true }]) {
		const next = applyCalendarFilters(params, empty, changes, groups);
		assert.equal(next.has('day'), false);
		assert.equal(next.get('month'), '1');
		assert.equal(next.get('year'), '2027');
		assert.deepEqual([...filteredCalendarDays(groups, readCalendarFilters(next, sports)).keys()], [15]);
	}
	for (const changes of [{ name: '호수' }, { name: '결과 없음' }, { sports: ['running'] }]) {
		assert.equal(applyCalendarFilters(params, empty, changes, groups).get('day'), '4');
	}
	assert.equal(params.get('day'), '4');
});

test('switching views and resetting keep a deliberately selected empty day', () => {
	const current = new URLSearchParams('day=7&name=하프');
	const groups = { '2027-01-15': [race] };
	for (const changes of [{ view: 'list' }, { name: '' }]) {
		const next = applyCalendarFilters(current, readCalendarFilters(current, sports), changes, groups);
		assert.equal(next.get('day'), '7');
	}
});

test('the removed map view falls back to the monthly calendar', () => {
	assert.equal(readCalendarFilters(new URLSearchParams('view=map'), sports).view, 'cal');
});

test('return links may retain calendar selections and cannot point off-site', () => {
	assert.equal(readCalendarReturn('/?year=2026&month=11&day=8'), '/?year=2026&month=11&day=8');
	assert.equal(readCalendarReturn('/calendar?view=list&sport=running'), '/calendar?view=list&sport=running');
	for (const external of ['//example.org', 'https://example.org/', '/races', '/calendar/map', '/calendar#fragment']) {
		assert.equal(readCalendarReturn(external), null);
	}
});

test('same-tab calendar state does not interfere with opening or copying a clean URL', () => {
	const click = { button: 0 };
	assert.equal(isCalendarNavigation(click), true);
	for (const modifier of ['defaultPrevented', 'metaKey', 'ctrlKey', 'shiftKey', 'altKey']) {
		assert.equal(isCalendarNavigation({ ...click, [modifier]: true }), false);
	}
	assert.equal(isCalendarNavigation({ button: 1 }), false);
	assert.equal(isCalendarNavigation({ button: 2 }), false);
});
