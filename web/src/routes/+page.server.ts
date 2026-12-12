import { error, redirect } from '@sveltejs/kit';
import { calendarRequest } from '$lib/seo/calendar-url';
import type { PageServerLoad } from './$types';
import { apiFetch } from '$lib/api';
import { kstTodayStr } from '$lib/date';
import type { CalendarResponse, HomeCommunityResponse } from '$lib/types';

const EMPTY_COMMUNITY: HomeCommunityResponse = {
	recentReviews: [],
	recentRecords: []
};

function normalizeCommunity(value: unknown): HomeCommunityResponse {
	if (!value || typeof value !== 'object') return EMPTY_COMMUNITY;
	const data = value as Partial<HomeCommunityResponse>;
	return {
		recentReviews: Array.isArray(data.recentReviews) ? data.recentReviews : [],
		recentRecords: Array.isArray(data.recentRecords) ? data.recentRecords : []
	};
}

export const load: PageServerLoad = async ({ url, locals, untrack }) => {
	// Changing a client-side filter or day must not refetch the whole month.
	url.searchParams.getAll('year');
	url.searchParams.getAll('month');
	const request = untrack(() => calendarRequest(url, kstTodayStr()));
	if (!request) error(404, '유효하지 않은 연도 또는 월입니다.');
	if (request.redirectTo) redirect(request.status, request.redirectTo);
	const { year, month } = request;
	const params: Record<string, string | string[]> = { year, month };

	const communityRequest = apiFetch<HomeCommunityResponse>('/home/community/', {
		clientIp: locals.clientIp,
		authToken: locals.authToken || undefined,
		sessionId: locals.sessionId || undefined,
		userAgent: locals.userAgent || undefined
	})
		.then(normalizeCommunity)
		.catch(() => EMPTY_COMMUNITY);

	const [calendar, community] = await Promise.all([
		apiFetch<CalendarResponse>(
			'/races/calendar/',
			{ authToken: locals.authToken || undefined },
			params
		),
		communityRequest
	]);

	return { ...calendar, ...community };
};
