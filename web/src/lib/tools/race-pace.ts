import type { Distance, Race } from '../types';

type PlanRace = Pick<Race, 'sport' | 'raceDate' | 'startTime' | 'scheduleUnderReview' | 'status'>;

export interface PlanGoal {
	km: number;
	seconds: number;
}

export function matchesPlanDistance(meters: number, km: number) {
	// A half marathon can be published as 21,097.5 m or stored as whole metres.
	return meters === km * 1000 || meters === Math.round(km * 1000);
}

function clock(value?: string | null) {
	const match = /^([01]?\d|2[0-3]):([0-5]\d)(?::([0-5]\d))?$/.exec(value?.trim() ?? '');
	if (!match) return '';
	const seconds = match[3] && match[3] !== '00' ? ':' + match[3] : '';
	return match[1].padStart(2, '0') + ':' + match[2] + seconds;
}

export function planCourses(race: PlanRace, courses: Distance[], today: string) {
	if (race.sport !== 'running' || race.scheduleUnderReview || !race.raceDate || race.raceDate < today ||
		race.status === 'cancelled' || race.status === 'finished') return [];

	return courses.flatMap((course, index) => {
		const meters = course?.distanceMeter;
		if (meters == null || !Number.isFinite(meters) || meters <= 0) return [];
		const specific = course.startTime?.trim();
		// A wave description is not a clock. Never replace it silently with the race start.
		const start = clock(specific || race.startTime);
		return [{ index, meters, start, fromRace: !!start && !specific }];
	});
}

function expectedClock(start: number, elapsed: number) {
	const seconds = start + elapsed;
	const days = Math.floor(seconds / 86400);
	const prefix = days === 0 ? '' : days === 1 ? '다음 날 ' : days + '일 후 ';
	const hms = [Math.floor(seconds / 3600) % 24, Math.floor(seconds / 60) % 60, seconds % 60];
	return prefix + hms.map(n => String(n).padStart(2, '0')).join(':');
}

export function planSplits(meters: number, seconds: number, start: string) {
	if (!Number.isFinite(meters) || meters <= 0 || !Number.isSafeInteger(seconds) || seconds <= 0 ||
		!Number.isSafeInteger(seconds + 86400) || (start && !clock(start))) return [];
	const [h, m, s = 0] = clock(start).split(':').map(Number);
	const offset = h * 3600 + m * 60 + s;
	// Keep the card readable for short courses and ultras alike. Use the actual
	// finish, including courses stored as 21,098 m, exactly once.
	const step = meters <= 1000 ? 200 : meters <= 10000 ? 1000 : meters <= 50000 ? 5000
		: Math.ceil(meters / 100000) * 10000;
	const points: number[] = [];
	for (let at = step; at < meters; at += step) points.push(at);
	if (meters === 42195) points.splice(4, 0, 21097.5);
	points.push(meters);
	return points.map(at => {
		const finish = at === meters;
		const elapsed = finish ? seconds : Math.round(seconds * (at / meters));
		const label = finish ? '결승' : at === 21097.5 ? '하프' : at < 1000 ? at + ' m' : at / 1000 + ' km';
		return { label, elapsed, expected: start ? expectedClock(offset, elapsed) : '' };
	});
}

export interface PaceCard {
	race: string;
	date: string;
	course: string;
	start: string;
	goal: string;
	pace: string;
	rows: { label: string; elapsed: string; expected: string }[];
	highlight: number;
}

export function planText(card: PaceCard) {
	return [
		card.race,
		[card.date, card.course, card.start && card.start + ' 출발'].filter(Boolean).join('  '),
		'목표 ' + card.goal + '  /  ' + card.pace + '/km',
		'',
		card.start ? '지점  /  누적 시간  /  예상 통과 시각' : '지점  /  누적 시간',
		...card.rows.map((row, i) => [row.label, row.elapsed, row.expected, i === card.highlight && '★ 응원 지점'].filter(Boolean).join('  ')),
		'',
		'일정한 페이스를 가정한 예상치입니다.',
		'엔듀로허브'
	].join('\n');
}
