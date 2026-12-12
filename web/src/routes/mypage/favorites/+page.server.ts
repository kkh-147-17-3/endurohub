import type { PageServerLoad } from './$types';
import { apiFetch } from '$lib/api';
import type { PaginatedResponse, Race } from '$lib/types';

export const load: PageServerLoad = async ({ url, locals, parent }) => {
	if (!locals.authToken || !(await parent()).user) {
		return { count: 0, results: [] as Race[], previous: null, next: null };
	}

	const params: Record<string, string> = {};
	const page = url.searchParams.get('page');
	if (page) params.page = page;

	const data = await apiFetch<PaginatedResponse<Race>>(
		'/me/favorites/races/',
		{ authToken: locals.authToken },
		params
	);

	return { ...data };
};
