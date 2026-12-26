import type { Race, RegistrationPhase, TimelineEvent } from './types';

interface Item {
	date: string;
	label: string;
	at?: string | null;
	detail?: string;
	source?: string;
	bold?: boolean;
	phase?: RegistrationPhase;
}

export function raceTimeline(race: Pick<Race, 'registrationStart' | 'registrationEnd' | 'registrationPhases' |
	'raceDate' | 'raceEndDate'>, events: TimelineEvent[], now = Date.now()) {
	if (!events.some(e => !e.general || e.at || e.detail)
		&& !race.registrationPhases?.some(p => p.start || p.end)) return [];
	const items: Item[] = events.map(e => ({
		date: e.day, at: e.at, label: e.label, detail: e.detail, source: e.source
	}));
	for (const [kind, day, label] of [
		['open', race.registrationStart, '접수 시작'],
		['close', race.registrationEnd, '접수 마감']
	] as const) {
		if (day && !events.some(e => e.general && e.kind === kind && e.day === day)) {
			items.push({ date: day, label });
		}
	}
	for (const phase of race.registrationPhases ?? []) {
		const date = phase.start || phase.end;
		if (date) items.push({ date, label: phase.label, phase });
	}
	const multi = race.raceDate && race.raceEndDate && race.raceEndDate > race.raceDate;
	if (race.raceDate) items.push({ date: race.raceDate, label: multi ? '대회 시작' : '대회일', bold: true });
	if (multi && race.raceEndDate) items.push({ date: race.raceEndDate, label: '대회 종료', bold: true });

	const key = (item: Item) => item.date + 'T' + (item.at ?? '00:00');
	let assigned = false;
	const today = new Date(now + 9 * 3600000).toISOString().slice(0, 10);
	return items.sort((a, b) => key(a).localeCompare(key(b))).map(item => {
		const end = item.phase?.end || item.date;
		const done = Date.parse(end.slice(0, 10) + 'T' + (item.at || '23:59') + ':59.999+09:00') < now;
		const current = !done && !assigned;
		if (current) assigned = true;
		const hint = item.date > today ? '다음 일정' : item.date === today ? '오늘' : '진행 중';
		return { ...item, current, done, hint: current ? hint : '' };
	});
}
