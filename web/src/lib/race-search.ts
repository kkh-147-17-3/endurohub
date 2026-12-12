import type { RaceListResponse } from './types';

type Filters = RaceListResponse['applied'];
export type SearchPeriod = 'all' | 'upcoming' | 'range';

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
