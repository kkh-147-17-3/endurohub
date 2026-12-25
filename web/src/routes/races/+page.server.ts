import type { PageServerLoad } from './$types';
import { apiFetch } from '$lib/api';
import { isRegion, selectedDistances } from '$lib/calendar-filters';
import { validMonthRange } from '$lib/race-search';
import type { RaceListResponse } from '$lib/types';

export const load: PageServerLoad = async ({ url, locals }) => {
	const params: Record<string, string | string[]> = { ordering: '-race_date' };

	const sport = url.searchParams.getAll('sport');
	if (sport.length > 0) params.sport = sport;

	const region = url.searchParams.getAll('region').filter(isRegion);
	if (region.length > 0) params.region = region;

	const status = url.searchParams.getAll('status');
	if (status.length > 0) params.status = status;

	const name = url.searchParams.get('name');
	if (name) params.name = name;

	const search = url.searchParams.get('search');
	if (search) params.name = search;

	const distanceCategory = url.searchParams.getAll('distance_category');
	if (sport.length === 1 && distanceCategory.length > 0) params.distance_category = distanceCategory;

	const monthFrom = url.searchParams.get('month_from');
	const monthTo = url.searchParams.get('month_to');
	const invalidMonth = !validMonthRange(monthFrom, monthTo);
	if (!invalidMonth && monthFrom) params.month_from = monthFrom;
	if (!invalidMonth && monthTo) params.month_to = monthTo;
	// The API defaults to upcoming only. The search tab includes past races by default.
	if (!params.month_from && !params.month_to && url.searchParams.get('period') !== 'upcoming') params.period = 'all';

	const page = url.searchParams.get('page');
	if (page && !invalidMonth) params.page = page;

	const data = await apiFetch<RaceListResponse>('/races/', {
		sessionId: locals.sessionId || undefined,
		authToken: locals.authToken || undefined,
		userAgent: locals.userAgent || undefined,
	}, params);
	const { applied, filters } = data;
	const distances = selectedDistances(applied.sport, applied.distanceCategory ?? [], filters.distanceCategories);
	return { ...data, applied: { ...applied, distanceCategory: distances }, invalidMonth };
};
