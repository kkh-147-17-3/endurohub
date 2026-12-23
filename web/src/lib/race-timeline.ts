import type { Race, TimelineEvent } from './types';

interface Item {
	date: string;
	label: string;
	at?: string | null;
	detail?: string;
	source?: string;
	bold?: boolean;
}

export function raceTimeline(race: Pick<Race, 'registrationStart' | 'registrationEnd' | 'registrationPhases' |
	'raceDate' | 'raceEndDate'>, events: TimelineEvent[], now = Date.now()) {
	const items: Item[] = events.map(e => ({
		date: e.day, at: e.at, label: e.label, detail: e.detail, source: e.source
	}));
	for (const [kind, day, label] of [
		['open', race.registrationStart, '접수 오픈'],
		['close', race.registrationEnd, '접수 마감']
	] as const) {
		if (day && !events.some(e => e.general && e.kind === kind && e.day === day)) {
			items.push({ date: day, label });
		}
	}
	for (const phase of race.registrationPhases ?? []) {
		if (phase.start) items.push({ date: phase.start, label: phase.label + ' 시작' });
		if (phase.end) items.push({ date: phase.end, label: phase.label + ' 마감' });
	}
	const multi = race.raceDate && race.raceEndDate && race.raceEndDate > race.raceDate;
	if (race.raceDate) items.push({ date: race.raceDate, label: multi ? '대회 시작' : '대회일', bold: true });
	if (multi && race.raceEndDate) items.push({ date: race.raceEndDate, label: '대회 종료', bold: true });

	const key = (item: Item) => item.date + 'T' + (item.at ?? '00:00');
	let assigned = false;
	return items.sort((a, b) => key(a).localeCompare(key(b))).map(item => {
		const done = Date.parse(item.date + 'T' + (item.at || '23:59') + ':59.999+09:00') < now;
		const current = !done && !assigned;
		if (current) assigned = true;
		return { ...item, current, done };
	});
}
