import { error, redirect } from '@sveltejs/kit';
import { calendarRequest } from '$lib/seo/calendar-url';
import type { PageServerLoad } from './$types';
import { apiFetch } from '$lib/api';
import { kstTodayStr } from '$lib/date';
import type { CalendarResponse } from '$lib/types';

export const load: PageServerLoad = async ({ url, locals, untrack }) => {
	// Changing a client-side filter or day must not refetch the whole month.
	url.searchParams.getAll('year');
	url.searchParams.getAll('month');
	const request = untrack(() => calendarRequest(url, kstTodayStr()));
	if (!request) error(404, '유효하지 않은 연도 또는 월입니다.');
	if (request.redirectTo) redirect(request.status, request.redirectTo);
	const { year, month } = request;
	const params: Record<string, string | string[]> = { year, month };

	const data = await apiFetch<CalendarResponse>(
		'/races/calendar/',
		{ authToken: locals.authToken || undefined },
		params
	);
	return {
		...data,
		canonicalCalendarPath: request.canonical,
		emptyArchive: !Object.values(data.racesGrouped).some((races) => races.length)
	};
};
