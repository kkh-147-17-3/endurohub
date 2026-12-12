import { error, redirect } from '@sveltejs/kit';
import { calendarRequest } from '$lib/seo/calendar-url';
import type { PageServerLoad } from './$types';
import { apiFetch } from '$lib/api';
import { kstTodayStr } from '$lib/date';
import type { RegistrationFeed } from '$lib/registration-feed';
import type { CalendarResponse, RecommendationsResponse } from '$lib/types';

export const load: PageServerLoad = async ({ url, locals, untrack, depends, setHeaders }) => {
	depends('home:registrations');
	// Changing a client-side filter or day must not refetch the whole month.
	url.searchParams.getAll('year');
	url.searchParams.getAll('month');
	const request = untrack(() => calendarRequest(url, kstTodayStr()));
	if (!request) error(404, '유효하지 않은 연도 또는 월입니다.');
	if (request.redirectTo) redirect(request.status, request.redirectTo);
	const { year, month } = request;
	const params: Record<string, string | string[]> = { year, month };

	// The calendar stays usable if the optional personalized request fails or stalls.
	setHeaders({ 'cache-control': 'private, no-store' });
	const authToken = locals.authToken || undefined;
	const [calendar, registrations, recommendations] = await Promise.all([
		apiFetch<CalendarResponse>('/races/calendar/', { authToken }, params),
		apiFetch<RegistrationFeed>('/home/today/', { signal: AbortSignal.timeout(1200) }).catch(() => null),
		apiFetch<RecommendationsResponse>('/races/recommendations/', {
			authToken,
			sessionId: locals.sessionId,
			userAgent: locals.userAgent,
			signal: AbortSignal.timeout(1200)
		}, { compact: 1 }).catch(() => null)
	]);
	return { ...calendar, registrations, recommendations };
};
