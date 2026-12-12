import type { LayoutServerLoad } from './$types';
import { apiFetch } from '$lib/api';
import type { HomeCommunityResponse } from '$lib/types';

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

// The latest reviews and finishes are independent of the selected month.
export const load: LayoutServerLoad = ({ locals }) => {
	return apiFetch<HomeCommunityResponse>('/home/community/', {
		clientIp: locals.clientIp,
		authToken: locals.authToken || undefined,
		sessionId: locals.sessionId || undefined,
		userAgent: locals.userAgent || undefined
	})
		.then(normalizeCommunity)
		.catch(() => EMPTY_COMMUNITY);
};
