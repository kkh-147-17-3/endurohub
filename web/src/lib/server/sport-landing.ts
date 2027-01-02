import { apiFetch } from '$lib/api';
import { getSportLanding } from '$lib/seo/sport-landing';
import type { RaceListResponse } from '$lib/types';

export async function loadSportLanding(path: string, locals: App.Locals): Promise<{
	content: ReturnType<typeof getSportLanding>;
	races: RaceListResponse['results'];
	total: number;
	openTotal: number | null;
}> {
	const content = getSportLanding(path);
	const auth = {
		sessionId: locals.sessionId || undefined,
		authToken: locals.authToken || undefined,
		userAgent: locals.userAgent || undefined,
	};
	const [upcoming, open] = await Promise.all([
		apiFetch<RaceListResponse>('/races/', auth, { sport: content.sport, upcoming: 'true' }),
		apiFetch<RaceListResponse>('/races/', auth, {
			sport: content.sport, status: 'registration_open', ordering: 'race_date', per_page: 20,
		}).catch(() => null),
	]);

	// The first chronological page alone can miss open races on later dates.
	const unique = new Map([...(open?.results ?? []), ...upcoming.results].map(race => [race.id, race]));
	const races = [...unique.values()].toSorted((a, b) => {
		const issue = Number(!a.raceDate || a.scheduleUnderReview === true) - Number(!b.raceDate || b.scheduleUnderReview === true);
		if (issue) return issue;
		const priority = Number(b.status === 'registration_open') - Number(a.status === 'registration_open');
		return priority || (a.raceDate ?? '').localeCompare(b.raceDate ?? '');
	}).slice(0, 20);
	return { content, races, total: upcoming.count, openTotal: open?.count ?? null };
}
