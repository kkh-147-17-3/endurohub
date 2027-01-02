import type { Race, RaceListResponse } from './types';

export type CalendarView = 'cal' | 'list' | 'map';

export const REGISTRATION_STATUSES = [
	{ value: 'registration_open', label: '접수 중' },
	{ value: 'closing_soon', label: '마감 임박' },
	{ value: 'upcoming', label: '접수 예정' },
	{ value: 'registration_closed', label: '접수 마감' },
	{ value: 'cancelled', label: '대회 취소' },
	{ value: 'finished', label: '종료' }
];

export interface CalendarFilters {
	sports: string[];
	regions: string[];
	distances?: string[];
	name: string;
	openOnly: boolean;
	statuses?: string[];
	view: CalendarView;
}

// The original one-click calendar and its Storybook comparisons still use openOnly.
export function calendarStatuses(filters: CalendarFilters): string[] {
	return filters.openOnly ? ['registration_open'] : filters.statuses ?? [];
}

function statusSelection(values: string[]) {
	const statuses = [...new Set(values.filter(value => REGISTRATION_STATUSES.some(item => item.value === value)))];
	const openOnly = statuses.length === 1 && statuses[0] === 'registration_open';
	return openOnly || !statuses.length ? { openOnly } : { openOnly, statuses };
}

// A scraped table header is not a location, even if older calendar data contains it.
export function isRegion(value: string | null): value is string {
	return !!value?.trim() && value.trim() !== '지역';
}

type Distances = RaceListResponse['filters']['distanceCategories'];

export function distanceOptions(sports: string[], categories: Distances) {
	if (sports.length !== 1) return [];
	const [sport] = sports;
	// Nested API keys are camel-cased, while sport values are preserved.
	return categories[sport] ?? (sport === 'trail_running' ? categories.trailRunning : undefined) ?? [];
}

export function selectedDistances(sports: string[], values: string[], categories?: Distances) {
	if (sports.length !== 1 || !values.length) return [];
	const allowed = categories && distanceOptions(sports, categories);
	return [...new Set(values.filter(value => value && (!allowed || allowed.some(option => option.value === value))))];
}

export function readCalendarFilters(
	params: URLSearchParams,
	available: string[] | RaceListResponse['filters'],
	defaultView: CalendarView = 'cal'
): CalendarFilters {
	const view = params.get('view');
	const availableSports: string[] = Array.isArray(available) ? available : available.sports.map(sport => sport.value);
	const sports = [...new Set(params.getAll('sport').filter(sport => availableSports.includes(sport)))];
	const distances = selectedDistances(sports, params.getAll('distance_category'), Array.isArray(available) ? undefined : available.distanceCategories);
	// Only the historical Storybook comparison opts in to the previous map view.
	return {
		sports,
		...(distances.length ? { distances } : {}),
		regions: [...new Set(params.getAll('region').filter(isRegion))],
		name: (params.get('name') ?? '').trim(),
		...statusSelection(params.getAll('status')),
		view: view === 'cal' || view === 'list' || (view === 'map' && defaultView === 'map') ? view : defaultView
	};
}

/** Keep the date and other navigation parameters when changing discovery controls. */
export function calendarFilterParams(
	current: URLSearchParams,
	filters: CalendarFilters,
	defaultView: CalendarView = 'cal'
): URLSearchParams {
	const params = new URLSearchParams(current);
	for (const key of ['sport', 'region', 'name', 'status', 'distance_category', 'view']) params.delete(key);
	for (const sport of filters.sports) params.append('sport', sport);
	for (const region of filters.regions) params.append('region', region);
	if (filters.name.trim()) params.set('name', filters.name.trim());
	for (const status of calendarStatuses(filters)) params.append('status', status);
	if (filters.sports.length === 1) {
		for (const distance of filters.distances ?? []) params.append('distance_category', distance);
	}
	if (filters.view !== defaultView) params.set('view', filters.view);
	return params;
}

export function canRegister(race: Race): boolean {
	return race.status === 'registration_open' && !race.scheduleUnderReview && !race.registrationReview;
}

function matchesStatus(race: Race, status: string): boolean {
	if (status === 'closing_soon') {
		const days = race.daysUntilRegistrationEnd;
		return canRegister(race) && days != null && days >= 0 && days <= 7;
	}
	if ((race.scheduleUnderReview || race.registrationReview) && (status === 'registration_open' || status === 'registration_closed')) return false;
	return race.status === status;
}

export function matchesCalendarFilters(race: Race, filters: CalendarFilters): boolean {
	const statuses = calendarStatuses(filters);
	return (
		(filters.sports.length === 0 || filters.sports.includes(race.sport)) &&
		(!filters.distances?.length || filters.distances.some(value => race.distanceCategoryValues?.includes(value))) &&
		(filters.regions.length === 0 || filters.regions.includes(race.region ?? '')) &&
		(!filters.name || race.title.normalize('NFKC').toLocaleLowerCase('ko').includes(
			filters.name.normalize('NFKC').toLocaleLowerCase('ko')
		)) &&
		(!statuses.length || statuses.some(status => matchesStatus(race, status)))
	);
}

export function monthlyCalendarCards(grouped: Record<string, Race[]>, filters: CalendarFilters, year: number, month: number): Race[] {
	const prefix = `${year}-${String(month).padStart(2, '0')}-`;
	const seen = new Set<number>();
	return Object.values(grouped).flat().filter(race => race.id && race.title && race.slug && race.raceDate?.startsWith(prefix)
		&& !race.scheduleUnderReview && race.status !== 'cancelled' && matchesCalendarFilters(race, filters))
		.sort((a, b) => (a.raceDate ?? '').localeCompare(b.raceDate ?? '') || a.id - b.id)
		.filter(race => !seen.has(race.id) && !!seen.add(race.id)).slice(0, 3);
}

/** 좁은 달력 셀에서 대회 이름이 먼저 보이도록 앞뒤 연도와 회차를 뺀다. */
export function calendarCellTitle(title: string): string {
	const name = title
		.replace(/(^|\s)제\s?\d+회(?=\s|$)/g, '$1 ')
		.trim()
		.replace(/^20\d{2}(?:년(?=\s|$)|(?=[\s가-힣]))|\s20\d{2}년?$/g, '')
		.replace(/\s+/g, ' ').trim();
	return name && !/^20\d{2}년?$/.test(name) ? name : title;
}

export function hasCalendarFilters(filters: CalendarFilters): boolean {
	return !!filters.name || filters.regions.length > 0 || calendarStatuses(filters).length > 0 || filters.sports.length > 0;
}

export function filteredCalendarDays(racesGrouped: Record<string, Race[]>, filters: CalendarFilters) {
	const days = new Map<number, Race[]>();
	for (const [date, races] of Object.entries(racesGrouped)) {
		const filtered = races.filter((race) => !race.scheduleUnderReview && matchesCalendarFilters(race, filters));
		if (filtered.length) days.set(Number(date.slice(-2)), filtered);
	}
	return days;
}

/** A new filter may make a pinned day empty. Leave the date alone when changing views or clearing filters. */
export function applyCalendarFilters(
	current: URLSearchParams,
	filters: CalendarFilters,
	changes: Partial<CalendarFilters>,
	racesGrouped: Record<string, Race[]>,
	defaultView: CalendarView = 'cal'
): URLSearchParams {
	const next = { ...filters, ...changes };
	if (changes.sports && !changes.distances && (next.sports.length !== 1 || next.sports[0] !== filters.sports[0])) {
		next.distances = [];
	}
	const params = calendarFilterParams(current, next, defaultView);
	if (params.has('day') && !changes.view && hasCalendarFilters(next)) {
		const days = filteredCalendarDays(racesGrouped, next);
		if (days.size && !days.has(Number(params.get('day')))) params.delete('day');
	}
	return params;
}

export function raceSearchHref(filters: CalendarFilters, period: 'upcoming' | 'all' = 'all'): string {
	const params = calendarFilterParams(new URLSearchParams(), { ...filters, view: 'cal' });
	params.set('period', period);
	return `/races${params.size ? `?${params}` : ''}`;
}

/** Restore the calendar position, but use the search conditions the visitor sees now. */
export function monthlySearchHref(source: string | null, applied: RaceListResponse['applied']): string {
	const [path, query] = (readCalendarReturn(source) ?? '/').split('?');
	const position = new URLSearchParams(query);
	const params = calendarFilterParams(position, {
		name: applied.name ?? '',
		sports: applied.sport,
		distances: applied.distanceCategory,
		regions: applied.region.filter(isRegion),
		...statusSelection(applied.status),
		view: position.get('view') === 'list' ? 'list' : 'cal'
	});
	return `${path}${params.size ? `?${params}` : ''}`;
}

/** Keep the chosen day first when possible. Empty days lead to the next meeting or the last available one. */
export function calendarListDay(days: Iterable<number>, day: number): number | undefined {
	const populated = [...days].sort((a, b) => a - b);
	return populated.find((value) => value >= day) ?? populated.at(-1);
}

export function calendarKeyDay(key: string, day: number, daysInMonth: number): number | undefined {
	switch (key) {
		case 'ArrowRight': return Math.min(day + 1, daysInMonth);
		case 'ArrowLeft': return Math.max(day - 1, 1);
		case 'ArrowDown': return day + 7 <= daysInMonth ? day + 7 : day;
		case 'ArrowUp': return day > 7 ? day - 7 : day;
		case 'Home': return 1;
		case 'End': return daysInMonth;
	}
}

// Calendar links stay shareable without embedding the referring page in a race URL.
// Do not intercept modified clicks (open in new tab, save link, etc.).
export function isCalendarNavigation(event: MouseEvent): boolean {
	return !event.defaultPrevented && event.button === 0 &&
		!event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey;
}

/** Accept only links to a calendar on this site, including its search parameters. */
export function readCalendarReturn(value: string | null): string | null {
	if (!value) return null;
	const queryStart = value.indexOf('?');
	const path = queryStart === -1 ? value : value.slice(0, queryStart);
	if (path !== '/' && path !== '/calendar') return null;
	if (value.includes('#')) return null;
	return value;
}
