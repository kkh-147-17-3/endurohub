import type { Race } from './types';

/** The reference day belongs to the upcoming group. Dates are ISO calendar dates in Korea. */
export function splitYearSchedule(races: Race[], referenceDate: string) {
	const upcoming: Race[] = [];
	const past: Race[] = [];
	for (const race of races) {
		if (!race.raceDate) continue;
		(race.raceDate >= referenceDate ? upcoming : past).push(race);
	}
	const byDate = (a: Race, b: Race) => (a.raceDate ?? '').localeCompare(b.raceDate ?? '');
	upcoming.sort(byDate);
	past.sort((a, b) => byDate(b, a));
	return { upcoming, past };
}
