import type { Race, Sport } from './types';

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

/** Count a multi-day race once, in its start month. The list below the
 * overview still keeps cancellations and disputed records for reference. */
export function summarizeYear(racesByMonth: Record<string, Race[]>) {
	const counts = new Map<Sport, number>();
	let cancelled = 0;
	let underReview = 0;
	let total = 0;
	const months = Array.from({ length: 12 }, (_, index) => {
		const month = index + 1;
		let count = 0;
		let cancellations = 0;
		for (const race of racesByMonth[month] ?? []) {
			if (!race.raceDate || race.scheduleUnderReview) {
				underReview++;
			} else if (race.status === 'cancelled') {
				cancellations++;
				cancelled++;
			} else {
				count++;
				total++;
				counts.set(race.sport, (counts.get(race.sport) ?? 0) + 1);
			}
		}
		return { month, count, cancellations };
	});
	const sports = [...counts].map(([sport, count]) => ({ sport, count }))
		.sort((a, b) => b.count - a.count || a.sport.localeCompare(b.sport, 'en'));
	return { total, months, sports, cancelled, underReview };
}
