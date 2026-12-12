import type { PageServerLoad } from './$types';
import { apiFetch } from '$lib/api';
import { kstTodayStr } from '$lib/date';
import type { Race, RaceListResponse } from '$lib/types';

/** Race rows from /me/season/ carry a flat participation/result overlay. */
interface SeasonResponse {
	year: number;
	races: Race[];
	stats: unknown;
}

export const load: PageServerLoad = async ({ locals, url }) => {
	const isAuthed = !!locals.authToken;
	const seasonToday = kstTodayStr();
	const currentYear = Number(seasonToday.slice(0, 4));
	const requestedYear = Number(url.searchParams.get('year'));
	const year = Number.isInteger(requestedYear) && requestedYear >= 2000 && requestedYear <= currentYear
		? requestedYear
		: currentYear;

	let races: Race[] = [];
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
		} catch {
			races = [];
		}
	} else {
		try {
			const data = await apiFetch<RaceListResponse>('/races/', {}, {
				month_from: year === currentYear ? seasonToday.slice(0, 7) : year + '-01',
				month_to: year + '-12'
			});
			publicRaces = data.results
				.filter((race) => race.raceDate && (year !== currentYear || race.raceDate >= seasonToday))
				.slice(0, 3);
		} catch {
			// The guest page stays available when public race suggestions are unavailable.
		}
	}

	return {
		races,
		publicRaces,
		isAuthed,
		seasonYear: year,
		currentYear,
		seasonToday,
	};
};
