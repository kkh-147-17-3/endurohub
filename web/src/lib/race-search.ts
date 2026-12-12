import type { RaceListResponse } from './types';

type Filters = RaceListResponse['applied'];
export type SearchPeriod = 'all' | 'upcoming' | 'range';

export function validMonthRange(from: string | null, to: string | null): boolean {
	const valid = (value: string | null) => !value || /^[1-9]\d{3}-(?:0[1-9]|1[0-2])$/.test(value);
	return valid(from) && valid(to) && (!from || !to || from <= to);
}

export function changeSearchFilters(applied: Filters, changes: Partial<Filters>): Filters {
	const values = { ...applied, ...changes };
	// The same distance key can mean different distances in different sports.
	if (changes.sport && (changes.sport.length !== 1 || applied.sport.length !== 1 || changes.sport[0] !== applied.sport[0])) {
		values.distanceCategory = [];
	}
	if (values.monthFrom && values.monthTo && values.monthFrom > values.monthTo) {
		if (changes.monthFrom) values.monthTo = null;
		else if (changes.monthTo) values.monthFrom = null;
	}
	return values;
}

export function searchPeriod(filters: Filters, params: URLSearchParams): SearchPeriod {
	if (filters.monthFrom || filters.monthTo) return 'range';
	return filters.status.includes('finished') || params.get('period') === 'all' ? 'all' : 'upcoming';
}

/** A change to the search interval keeps other filters and restarts pagination. */
export function periodHref(url: URL, period: 'all' | 'upcoming'): string {
	const params = new URLSearchParams(url.search);
	for (const key of ['page', 'month_from', 'month_to', 'period']) params.delete(key);
	if (period === 'all') params.set('period', 'all');
	return '/races' + (params.size ? '?' + params : '');
}
