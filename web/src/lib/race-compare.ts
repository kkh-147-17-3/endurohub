import type { Distance, Race } from './types';

export const MAX_COMPARISONS = 3;

export interface ComparisonItem {
	race: Race;
	course: number;
}

export function toggleRace(items: ComparisonItem[], race: Race): ComparisonItem[] {
	if (items.some((item) => item.race.id === race.id)) {
		return items.filter((item) => item.race.id !== race.id);
	}
	if (items.length >= MAX_COMPARISONS) return items;
	return [...items, { race, course: 0 }];
}

export function refreshCourse(item: ComparisonItem, current: Race): number {
	if (item.course < 0) return -1;
	// A shared course that could not be resolved still needs an explicit choice.
	if (item.course < 0 && current.distances?.length) return -1;
	const previous = item.race.distances?.[item.course];
	if (!previous || !current.distances) return 0;
	const sameCourse = (course?: Distance) => !!course
		&& course.name === previous.name && course.distanceMeter === previous.distanceMeter;
	if (sameCourse(current.distances[item.course])) return item.course;
	return current.distances.findIndex(sameCourse);
}

export function comparisonHref(url: URL, enabled: boolean): string {
	const query = new URLSearchParams(url.search);
	if (enabled) query.set('compare', '1');
	else query.delete('compare');
	return url.pathname + (query.size ? '?' + query : '');
}

export function datesOverlap(a: Race, b: Race): boolean {
	if (a.scheduleUnderReview || b.scheduleUnderReview) return false;
	if (!a.raceDate || !b.raceDate || a.status === 'cancelled' || b.status === 'cancelled') return false;
	return a.raceDate <= (b.raceEndDate || b.raceDate) && b.raceDate <= (a.raceEndDate || a.raceDate);
}

export function courseLabel(course: Distance, index: number, courses: Distance[] = []): string {
	const km = course.distanceMeter && course.distanceMeter > 0 ? course.distanceMeter / 1000 + 'km' : '';
	const name = course.name?.trim();
	const matches = courses.filter(c => c.name?.trim() === name);
	if (matches.length > 1 && km && matches.filter(c => c.distanceMeter === course.distanceMeter).length === 1) {
		return name ? name + ' (' + km + ')' : km;
	}
	if (matches.length > 1) return (name || km || '코스') + ' ' + (index + 1);
	return name || km || '코스 ' + (index + 1);
}

export function displayCourseName(sport: Race['sport'], name: string) {
	return sport === 'running' && /^21\.0975\s*(km|k|㎞)$/i.test(name?.trim() ?? '')
		? '하프 (' + name + ')' : name;
}

export function courseDistanceDetail(label: string, meters: Distance['distanceMeter']) {
	// Preserve published precision, e.g. 21.0975km can be stored as 21098 m.
	if (!meters || meters <= 0 || /\d\s*(?:km?|m|㎞|킬로|미터)/i.test(label)) return '';
	return meters < 1000 ? `${meters}m` : `${meters / 1000}km`;
}

export function feeText(fee: Distance['fee']): string {
	if (fee == null || !Number.isFinite(fee) || fee < 0) return '미확인';
	return fee === 0 ? '무료' : fee.toLocaleString('ko-KR') + '원';
}

export function comparisonFees(race: Race, course?: Distance) {
	if (!course) return [];
	if (course.feeOptions?.length) return course.feeOptions;
	const entries = race.entryGuide?.entries;
	if (!entries?.length) return [];
	// Some single-course guides list ticket types without repeating their distance.
	if (race.distances?.length === 1 && entries.every(entry => entry.meters == null)) return entries;
	const meters = course.distanceMeter;
	if (!meters || race.distances?.filter(row => row.distanceMeter === meters).length !== 1) return [];
	return entries.filter(entry => entry.meters === meters);
}

export function officialSite(value: Race['officialUrl']): string | null {
	if (!value) return null;
	try {
		const url = new URL(value);
		return ['http:', 'https:'].includes(url.protocol) && url.hostname.includes('.') ? url.href : null;
	} catch {
		return null;
	}
}

// Course rows have no persistent ID. Keep a short identity check in the URL,
// so an updated ordering or a removed course never points at an unrelated fee.
function courseKey(course: Distance, courses: Distance[]): string {
	const duplicate = courses.some(other => other !== course
		&& other.name === course.name && other.distanceMeter === course.distanceMeter);
	const identity = JSON.stringify(duplicate
		? [course.name, course.distanceMeter, course.fee, course.startTime, course.cutoff]
		: [course.name, course.distanceMeter]);
	let hash = 2166136261;
	for (let i = 0; i < identity.length; i++) {
		hash = Math.imul(hash ^ identity.charCodeAt(i), 16777619);
	}
	return (hash >>> 0).toString(36);
}

type SharedPick = { id: number; index: number; key: string };

export function comparisonPath(items: ComparisonItem[]): string | null {
	if (items.length < 2 || items.length > MAX_COMPARISONS) return null;
	const tokens: string[] = [];
	for (const { race, course } of items) {
		const courses = race.distances ?? [];
		if (!courses.length) tokens.push(String(race.id));
		else if (courses[course]) tokens.push([race.id, course, courseKey(courses[course], courses)].join('.'));
		else return null;
	}
	const picks = tokens.join('-');
	return parseComparison(picks) ? '/races/compare/' + picks : null;
}

export function parseComparison(picks: string): SharedPick[] | null {
	if (picks.length > 100) return null;
	const tokens = picks.split('-');
	if (tokens.length < 2 || tokens.length > MAX_COMPARISONS) return null;
	const selected: SharedPick[] = [];
	for (const token of tokens) {
		const parts = /^([1-9]\d{0,15})(?:\.(0|[1-9]\d{0,3})\.([a-z0-9]{1,7}))?$/.exec(token);
		if (!parts) return null;
		const id = Number(parts[1]);
		if (!Number.isSafeInteger(id) || selected.some(pick => pick.id === id)) return null;
		selected.push({ id, index: Number(parts[2] ?? 0), key: parts[3] ?? '' });
	}
	return selected;
}

export function resolveComparison(picks: SharedPick[], results: Race[], aliases: Record<string, number>): ComparisonItem[] {
	const items: ComparisonItem[] = [];
	for (const { id, index, key } of picks) {
		const race = results.find(row => row.id === (aliases[id] ?? id));
		if (!race || items.some(item => item.race.id === race.id)) continue;
		const courses = race.distances ?? [];
		let course = !key && !courses.length ? 0 : -1;
		if (key) {
			const matches = (row: Distance) => courseKey(row, courses) === key;
			course = courses[index] && matches(courses[index]) ? index : courses.findIndex(matches);
		}
		items.push({ race, course });
	}
	return items;
}
