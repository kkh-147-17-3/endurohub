import type { Race } from '$lib/types';
import {
	arenaDistLabel,
	arenaFeeRange,
	arenaFeeShort,
	arenaShortDate
} from '$lib/arena';
import { dsSport, dsBadgeStatus, type DsSport, type DsBadgeStatus } from './meta';
import type { Spec } from './EventCard.svelte';

export interface EventCardProps {
	sport: DsSport;
	title: string;
	date: string;
	location: string;
	status: DsBadgeStatus;
	statusLabel?: string;
	specs: Spec[];
	href: string;
	note?: string;
}

/** Build full date label "2026.05.14" from a Race. */
function fullDate(race: Race): string {
	if (!race.raceDate) return '미정';
	const parts = race.raceDate.split('-');
	if (parts.length < 3) return race.raceDate;
	return `${parts[0]}.${parts[1]}.${parts[2]}`;
}

/**
 * Map a Race onto DS EventCard props. `note` includes the curation note
 * (used by row cards); `compactDate` uses the short MM.DD form.
 */
export function raceToEventCard(
	race: Race,
	opts: { compactDate?: boolean; note?: string } = {}
): EventCardProps {
	const daysToClose = race.daysUntilRegistrationEnd;
	const reviewing = race.scheduleUnderReview && race.status !== 'cancelled';
	const pendingEntry = race.registrationReview && race.status !== 'cancelled' && race.status !== 'finished';
	const status = reviewing || pendingEntry ? 'closing' : dsBadgeStatus(race.status, daysToClose);
	let statusLabel: string | undefined;
	if (reviewing) {
		statusLabel = '일정 확인 필요';
	} else if (pendingEntry) {
		statusLabel = '접수 확인 필요';
	} else if (race.status === 'finished') {
		statusLabel = '종료';
	} else if (status === 'closing' && daysToClose != null) {
		statusLabel = daysToClose === 0 ? '오늘 마감' : `마감 D-${daysToClose}`;
	}

	const distance = arenaDistLabel(race);
	const { min, max } = arenaFeeRange(race);
	const specs: Spec[] = [];
	if (distance && distance !== '—') specs.push({ label: '거리', value: distance });
	if (min != null) {
		specs.push({
			label: '참가비',
			value: max !== min ? `${arenaFeeShort(min)}~` : arenaFeeShort(min)
		});
	}

	return {
		sport: dsSport(race.sport),
		title: race.title,
		date: reviewing ? '' : opts.compactDate ? arenaShortDate(race.raceDate) : fullDate(race),
		location: reviewing ? '' : race.region || race.location || '',
		status,
		statusLabel,
		specs: reviewing ? [] : specs,
		href: `/races/${race.slug}`,
		note: opts.note
	};
}
