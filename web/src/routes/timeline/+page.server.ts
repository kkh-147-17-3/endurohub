import { isHttpError } from '@sveltejs/kit';
import type { SeasonEntry } from '$lib/season';
import type { PageServerLoad } from './$types';
import { apiFetch } from '$lib/api';
import { kstTodayStr } from '$lib/date';
import type { Race, RaceListResponse } from '$lib/types';

/** Race rows from /me/season/ carry a flat participation/result overlay. */
interface SeasonResponse {
	year: number;
	latestYear?: number;
	races: SeasonEntry[];
	stats: unknown;
}

export const load: PageServerLoad = async ({ locals, url }) => {
	let isAuthed = !!locals.authToken;
	const seasonToday = kstTodayStr();
	const currentYear = Number(seasonToday.slice(0, 4));
	const requestedYear = Number(url.searchParams.get('year'));
	const year = Number.isInteger(requestedYear) && requestedYear >= 2000 && requestedYear <= 9999
		? requestedYear
		: currentYear;

	let latestYear = currentYear + 1;
	let seasonUnavailable = false;
	let races: SeasonEntry[] = [];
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
		} catch (cause) {
			// An expired session can still browse public suggestions and sign in again.
			if (isHttpError(cause, 401) || isHttpError(cause, 403)) isAuthed = false;
			else seasonUnavailable = true;
		}
	}
	if (!isAuthed) {
		try {
			// Filter before pagination, including next year's races already open for entry.
			const period = year === currentYear
				? { status: 'registration_open' }
				: { month_from: `${year}-01`, month_to: `${year}-12` };
			const data = await apiFetch<RaceListResponse>('/races/', {}, { ...period, per_page: year === currentYear ? 12 : 3 });
			publicRaces = data.results.filter((race) => year !== currentYear ||
				(race.status === 'registration_open' && !race.scheduleUnderReview && race.raceDate && race.raceDate >= seasonToday))
				.slice(0, 3);
		} catch {
			seasonUnavailable = true;
		}
	}

	return {
		races,
		publicRaces,
		isAuthed,
		seasonUnavailable,
		seasonYear: year,
		explicitYear: url.searchParams.has('year'),
		latestYear,
		currentYear,
		seasonToday,
	};
};
