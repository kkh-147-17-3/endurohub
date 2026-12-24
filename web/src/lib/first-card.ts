import type { Race } from './types';

export type FirstCardContext = {
	experiment: 'detail_first_v1';
	variant: 'A' | 'B';
	eligible: boolean;
	scope: 'nearby' | 'all';
	sort: 'recommended' | 'deadline' | 'date';
	list_id: string;
	source_id: string;
	original_position: number;
	days_left?: number;
	click_id?: string;
};

export function rankFirstCard(
	races: Race[], region: string | null | undefined, today: string, variant: 'A' | 'B' | null
) {
	const unchanged = { races, eligible: false };
	const first = races[0];
	if (!variant || !region || region === '기타' || !first?.region || first.region === '기타' || first.region === region)
		return unchanged;
	// Both inputs are KST calendar dates. Calendar-day comparisons must not depend on the server TZ.
	const start = Date.parse(today);
	const days = (race: Race) => {
		if (race.status !== 'registration_open' || race.scheduleUnderReview || race.registrationReview ||
			!race.registrationEnd || (race.registrationStart && race.registrationStart > today)) return NaN;
		return (Date.parse(race.registrationEnd) - start) / 86_400_000;
	};
	const left = days(first);
	if (!(left >= 1 && left <= 7) || races.some(race => days(race) === 0)) return unchanged;
	const index = races.findIndex(race => race.region === region && days(race) >= 8);
	const eligible = index > 0;
	if (!eligible || variant !== 'B') return { races, eligible };
	return { races: [races[index], ...races.slice(0, index), ...races.slice(index + 1)], eligible };
}
