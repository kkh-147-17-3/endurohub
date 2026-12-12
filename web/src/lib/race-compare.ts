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
	const previous = item.race.distances?.[item.course];
	if (!previous || !current.distances) return 0;
	const sameCourse = (course?: Distance) => !!course
		&& course.name === previous.name && course.distanceMeter === previous.distanceMeter;
	if (sameCourse(current.distances[item.course])) return item.course;
	return Math.max(0, current.distances.findIndex(sameCourse));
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

export function feeText(fee: Distance['fee']): string {
	if (fee == null || !Number.isFinite(fee) || fee < 0) return '미확인';
	return fee === 0 ? '무료' : fee.toLocaleString('ko-KR') + '원';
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
