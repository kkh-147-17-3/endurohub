import type { PageServerLoad } from './$types';
import { apiFetch } from '$lib/api';
import { kstTodayStr } from '$lib/date';
import { courseLabel } from '$lib/race-compare';
import { planCourses } from '$lib/tools/race-pace';
import type { RaceListResponse } from '$lib/types';

export const load: PageServerLoad = async () => {
	const today = kstTodayStr();
	const races: { slug: string; title: string; date: string; region: string; courses: string[] }[] = [];
	let loaded = 0;
	for (let page = 1; ; page++) {
		const data = await apiFetch<RaceListResponse>('/races/', {}, {
			sport: 'running', upcoming: 'true', per_page: 100, page
		});
		for (const race of data.results) {
			if (!race.slug || !race.raceDate) continue;
			const courses = race.publishedCourses ?? race.distances ?? [];
			const options = planCourses(race, courses, today);
			if (!options.length) continue;
			races.push({
				slug: race.slug, title: race.title, date: race.raceDate, region: race.region ?? '',
				courses: options.map(({ index }) => courseLabel(courses[index], index, courses))
			});
		}
		loaded += data.results.length;
		if (!data.next || !data.results.length || loaded >= data.count) break;
	}
	return { races };
};
