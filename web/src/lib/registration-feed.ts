import type { Race } from './types';

type RegistrationRace = Pick<Race, 'id' | 'title' | 'slug' | 'sportLabel' | 'region' | 'registrationStart' | 'registrationEnd' | 'status'>;
export type RegistrationFeed = {
	date: string;
	opening: RegistrationRace[];
	closing: RegistrationRace[];
	nextOpening: RegistrationRace[];
	nextClosing: RegistrationRace[];
};

export function registrationRows(feed: RegistrationFeed | null, today: string) {
	type Entry = { race: RegistrationRace; day: string; action: '시작' | '마감' | '시작·마감' };
	if (feed?.date !== today) return [];
	const entries = new Map<string, Entry>();
	for (const key of ['closing', 'opening', 'nextClosing', 'nextOpening'] as const) {
		if (!Array.isArray(feed[key])) continue;
		const closes = key === 'closing' || key === 'nextClosing';
		for (const race of feed[key]) {
			if (!race?.title || !race.slug || !['registration_open', 'upcoming'].includes(race.status)) continue;
			const day = closes ? race.registrationEnd : race.registrationStart;
			if (!day || day < today || !Number.isFinite(Date.parse(day))) continue;
			const id = day + '-' + race.id;
			const action = race.registrationStart === race.registrationEnd ? '시작·마감' : closes ? '마감' : '시작';
			entries.set(id, { race, day, action });
		}
	}
	return [...entries.values()].sort((a, b) => a.day.localeCompare(b.day));
}
