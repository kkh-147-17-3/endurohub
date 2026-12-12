import type { PageServerLoad } from './$types';
import { apiFetch } from '$lib/api';
import { favoriteRacesToGoals, pickRunningRecordPrefill } from '$lib/tools';
import { kstTodayStr } from '$lib/date';
import { createPublicTrainingExample, supportsMarathonPlan } from '$lib/tools/public-training-example';
import type { Race, RaceRecordListResponse } from '$lib/types';

async function savedRaces(authToken: string): Promise<Race[]> {
	// A rolling deployment may still serve the paginated endpoint. Request
	// further pages by number, never follow an absolute URL with credentials.
	const races: Race[] = [];
	for (let page = 1; ; page++) {
		const response = await apiFetch<{ count: number; results: Race[]; next?: string | null }>(
			'/me/favorites/races/', { authToken }, { all: 1, per_page: 100, page }
		);
		races.push(...response.results);
		if (!response.next || !response.results.length || races.length >= response.count) return races;
	}
}

// Personal targets are saved road races offering a full marathon. Other
// visitors can explore the fictional model without any account requests.
export const load: PageServerLoad = async ({ locals }) => {
	// The same serialized date anchors SSR and hydration; anonymous visitors need
	// no private endpoints to explore the fictional example.
	const publicExample = createPublicTrainingExample(kstTodayStr());
	if (!locals.authToken) return { prefill: null, goalRaces: [], underReview: false, unavailable: false, signedIn: false, publicExample };

	const [prefill, favorites] = await Promise.all([
		apiFetch<RaceRecordListResponse>('/me/records/', { authToken: locals.authToken })
			.then((res) => pickRunningRecordPrefill(res.records ?? []))
			.catch(() => null),
		savedRaces(locals.authToken).catch(() => null)
	]);

	const goalRaces = favoriteRacesToGoals((favorites ?? []).filter(supportsMarathonPlan));
	const underReview = favorites?.some((race) => race.scheduleUnderReview && race.sport === 'running');
	return { prefill, goalRaces, underReview, unavailable: favorites === null, signedIn: true, publicExample };
};
