import type { PageServerLoad } from './$types';
import { apiFetch } from '$lib/api';
import { kstTodayStr } from '$lib/date';
import type { Race, RaceListResponse } from '$lib/types';

/** Race rows from /me/season/ carry a flat participation/result overlay. */
interface SeasonResponse {
	year: number;
	latestYear?: number;
	races: Race[];
	stats: unknown;
}

export const load: PageServerLoad = async ({ locals, url }) => {
	const isAuthed = !!locals.authToken;
	const seasonToday = kstTodayStr();
	const currentYear = Number(seasonToday.slice(0, 4));
	const requestedYear = Number(url.searchParams.get('year'));
	const year = Number.isInteger(requestedYear) && requestedYear >= 2000 && requestedYear <= 9999
		? requestedYear
		: currentYear;

	let latestYear = currentYear + 1;
	let races: Race[] = [];
	let seasonUnavailable = false;
	let publicRaces: Race[] = [];

	// Personal season data is requested only for signed-in users.
	if (isAuthed) {
		try {
			const data = await apiFetch<SeasonResponse>(
				'/me/season/',
				{ authToken: locals.authToken },
				{ year },
			);
			races = data.races ?? [];
			latestYear = Math.max(latestYear, data.latestYear ?? currentYear);
		} catch {
			seasonUnavailable = true;
		}
	} else {
		try {
			// Filter before pagination, including next year's races already open for entry.
			const period = year === currentYear
				? { status: 'registration_open' }
				: { month_from: year + '-01', month_to: year + '-12' };
			const data = await apiFetch<RaceListResponse>('/races/', {}, { ...period, per_page: year === currentYear ? 12 : 3 });
			publicRaces = data.results.filter((race) => year !== currentYear ||
				(race.status === 'registration_open' && !race.scheduleUnderReview && race.raceDate && race.raceDate >= seasonToday))
				.slice(0, 3);
		} catch {
			// The guest page stays available when public race suggestions are unavailable.
		}
	}

	return {
		races,
		seasonUnavailable,
		publicRaces,
		isAuthed,
		seasonYear: year,
		latestYear,
		currentYear,
		seasonToday,
	};
};
