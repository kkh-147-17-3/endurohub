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
	return params.get('period') === 'upcoming' && !filters.status.includes('finished') ? 'upcoming' : 'all';
}

export function monthRangeLabel(applied: Filters): string {
	const { monthFrom, monthTo } = applied;
	if (monthFrom && monthFrom === monthTo) return monthFrom.replace('-', '.');
	if (!monthTo) return monthFrom ? monthFrom.replace('-', '.') + '부터' : '';
	if (!monthFrom) return monthTo.replace('-', '.') + '까지';
	return monthFrom.replace('-', '.') + ' – ' + monthTo.replace('-', '.');
}

function filterParams(values: Filters): URLSearchParams {
	const params = new URLSearchParams();
	for (const key of ['region', 'sport', 'status'] as const) {
		for (const value of values[key] ?? []) params.append(key, value);
	}
	if (values.sport?.length === 1) {
		for (const value of values.distanceCategory ?? []) params.append('distance_category', value);
	}
	if (values.name) params.set('name', values.name);
	if (values.monthFrom) params.set('month_from', values.monthFrom);
	if (values.monthTo) params.set('month_to', values.monthTo);
	return params;
}

export function searchHref(values: Filters, period: SearchPeriod, comparing = false): string {
	const params = filterParams(values);
	if (comparing) params.set('compare', '1');
	if (!values.monthFrom && !values.monthTo && period === 'upcoming' && !values.status.includes('finished')) {
		params.set('period', 'upcoming');
	}
	return '/races' + (params.size ? '?' + params : '');
}

/** The API defaults to upcoming. Count previews never paginate or record a search. */
export function searchCountPath(values: Filters, period: SearchPeriod): string {
	const params = filterParams(values);
	if (period === 'all') params.set('period', 'all');
	params.set('count_only', '1');
	return '/races/?' + params;
}

/** A change to the search interval keeps other filters and restarts pagination. */
export function periodHref(url: URL, period: 'all' | 'upcoming', nameDraft?: string): string {
	const params = new URLSearchParams(url.search);
	for (const key of ['page', 'month_from', 'month_to', 'period']) params.delete(key);
	if (nameDraft !== undefined) {
		params.delete('search');
		if (nameDraft.trim()) params.set('name', nameDraft.trim());
		else params.delete('name');
	}
	params.set('period', period);
	return '/races?' + params;
}
