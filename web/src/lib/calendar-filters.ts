import type { Race } from './types';

export type CalendarView = 'cal' | 'list' | 'map';

export interface CalendarFilters {
	sports: string[];
	regions: string[];
	name: string;
	openOnly: boolean;
	view: CalendarView;
}

export function readCalendarFilters(
	params: URLSearchParams,
	availableSports: string[],
	defaultView: CalendarView = 'cal'
): CalendarFilters {
	const view = params.get('view');
	// Only the historical Storybook comparison opts in to the previous map view.
	return {
		sports: [...new Set(params.getAll('sport').filter((sport) => availableSports.includes(sport)))],
		regions: [...new Set(params.getAll('region').filter(Boolean))],
		name: (params.get('name') ?? '').trim(),
		openOnly: params.getAll('status').includes('registration_open'),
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
	for (const key of ['sport', 'region', 'name', 'status', 'view']) params.delete(key);
	for (const sport of filters.sports) params.append('sport', sport);
	for (const region of filters.regions) params.append('region', region);
	if (filters.name.trim()) params.set('name', filters.name.trim());
	if (filters.openOnly) params.set('status', 'registration_open');
	if (filters.view !== defaultView) params.set('view', filters.view);
	return params;
}

export function matchesCalendarFilters(race: Race, filters: CalendarFilters): boolean {
	return (
		(filters.sports.length === 0 || filters.sports.includes(race.sport)) &&
		(filters.regions.length === 0 || filters.regions.includes(race.region ?? '')) &&
		(!filters.name || race.title.normalize('NFKC').toLocaleLowerCase('ko').includes(
			filters.name.normalize('NFKC').toLocaleLowerCase('ko')
		)) &&
		(!filters.openOnly || race.status === 'registration_open')
	);
}

export function hasCalendarFilters(filters: CalendarFilters): boolean {
	return !!filters.name || filters.regions.length > 0 || filters.openOnly || filters.sports.length > 0;
}

export function filteredCalendarDays(racesGrouped: Record<string, Race[]>, filters: CalendarFilters) {
	const days = new Map<number, Race[]>();
	for (const [date, races] of Object.entries(racesGrouped)) {
		const filtered = races.filter((race) => matchesCalendarFilters(race, filters));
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
	const params = calendarFilterParams(current, next, defaultView);
	if (params.has('day') && !changes.view && hasCalendarFilters(next)) {
		const days = filteredCalendarDays(racesGrouped, next);
		if (days.size && !days.has(Number(params.get('day')))) params.delete('day');
	}
	return params;
}

export function raceSearchHref(filters: CalendarFilters): string {
	const params = calendarFilterParams(new URLSearchParams(), { ...filters, view: 'cal' });
	return `/races${params.size ? `?${params}` : ''}`;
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
