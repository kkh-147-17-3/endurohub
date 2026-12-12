import type { Race } from './types';

/** The reference day belongs to the upcoming group. Dates are ISO calendar dates in Korea. */
export function splitYearSchedule(races: Race[], referenceDate: string) {
	const upcoming: Race[] = [];
	const past: Race[] = [];
	for (const race of races) {
		if (!race.raceDate) continue;
		const lastDay = race.raceEndDate && race.raceEndDate > race.raceDate ? race.raceEndDate : race.raceDate;
		(lastDay >= referenceDate ? upcoming : past).push(race);
	}
	const byDate = (a: Race, b: Race) => (a.raceDate ?? '').localeCompare(b.raceDate ?? '');
	upcoming.sort(byDate);
	past.sort((a, b) => byDate(b, a));
	return { upcoming, past };
}

/** Prefer the selected tab whenever it still has results after filtering. */
export function schedulePeriod(groups: ReturnType<typeof splitYearSchedule>, requested: string | null, pastYear: boolean) {
	if (requested === 'past' && groups.past.length) return 'past';
	if (requested === 'upcoming' && groups.upcoming.length) return 'upcoming';
	if (!groups.upcoming.length && !groups.past.length && (requested === 'past' || requested === 'upcoming')) return requested;
	return !groups.upcoming.length && (groups.past.length || pastYear) ? 'past' : 'upcoming';
}
