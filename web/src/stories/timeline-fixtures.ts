import { daysUntil, type SeasonEntry } from '$lib/season';
import type { Sport } from '$lib/types';
import { races } from './fixtures';

export const timelineToday = '2026-10-13';
export type TimelineRace = SeasonEntry;

// Mirror the API's accounts.courses.finish_metric when saving a sample result.
export function finishMetric(sport: Sport, distanceKm: number, duration: number) {
	if (!distanceKm || !duration || sport === 'triathlon') return '';
	if (sport === 'cycling') return (distanceKm * 3600 / duration).toFixed(1) + ' km/h';
	const swimming = sport === 'swimming';
	const pace = Math.round(duration / distanceKm / (swimming ? 10 : 1));
	return Math.floor(pace / 60) + '′' + String(pace % 60).padStart(2, '0') + '″/' + (swimming ? '100m' : 'km');
}

function event(id: number, title: string, raceDate: string, fields: Partial<TimelineRace>): TimelineRace {
	const sample = races.find(race => race.sport === (fields.sport ?? 'running'))!;
	const registrationEnd = fields.registrationEnd ?? null;
	const status = fields.status ?? ((fields.raceEndDate ?? raceDate) < timelineToday ? 'finished'
		: registrationEnd && registrationEnd >= timelineToday ? 'registration_open' : 'registration_closed');
	const labels = { finished: '종료', registration_open: '접수 중', registration_closed: '접수 마감',
		upcoming: '접수 예정', cancelled: '대회 취소' };
	return {
		...sample, id, title, slug: 'season-' + id, url: '/races/season-' + id,
		raceDate, raceEndDate: null, daysUntilRace: daysUntil(raceDate, timelineToday),
		registrationStart: null, registrationEnd,
		daysUntilRegistrationEnd: registrationEnd ? daysUntil(registrationEnd, timelineToday) : null,
		status, statusLabel: labels[status], isRegistrationOpen: status === 'registration_open',
		plannedCodes: fields.loggedCode ? [fields.loggedCode] : [],
		isFavorited: true, ...fields
	};
}

// These examples span three seasons. Search, details and the timeline share the same slugs.
export const timelineRaces: TimelineRace[] = [
	event(400, '춘천 호반 그란폰도', '2025-06-22', {
		sport: 'cycling', userStatus: 'logged', loggedCode: '100K',
		result: { time: '4:00:00', pace: '25.0 km/h', public: false }
	}),
	event(401, '한강 가을 마라톤', '2025-10-19', {
		userStatus: 'logged', loggedCode: '10K', result: { time: '53:10', pace: '5′19″/km', public: true }
	}),
	event(402, '서울숲 봄맞이 달리기', '2026-04-12', {
		location: '서울숲', userStatus: 'logged', loggedCode: '10K', result: { time: '48:20', pace: '4′50″/km', pb: true, public: true }
	}),
	event(403, '송정 오픈워터 챌린지', '2026-08-23', {
		sport: 'swimming', userStatus: 'logged', loggedCode: '3K',
		result: { time: '58:30', pace: '1′57″/100m', public: false }
	}),
	event(404, '한강 가을 하프 마라톤', '2026-10-11', { userStatus: 'unknown' }),
	event(405, '북한산 능선 트레일 30K', '2026-10-24', {
		sport: 'trail_running', userStatus: 'confirmed_going', plannedCodes: ['30K'],
		registrationEnd: '2026-10-05', note: '출발 전 필수 장비 검사 7시까지'
	}),
	event(406, '춘천 호수 그란폰도', '2026-11-01', {
		sport: 'cycling', userStatus: 'maybe', registrationEnd: '2026-10-16'
	}),
	event(407, '서울 가을 마라톤', '2026-11-15', {
		userStatus: 'confirmed_going', plannedCodes: ['21097.5M'], mainGoal: true,
		registrationEnd: '2026-10-23', note: '목표 기록 1시간 45분'
	}),
	event(408, '한강 겨울 10K', '2026-12-13', {
		userStatus: 'maybe', registrationEnd: '2026-11-15', distances: [{ name: '10K', distanceMeter: 10000, fee: 30000 }]
	}),
	event(409, '제주 철인3종 페스티벌', '2026-10-25', {
		sport: 'triathlon', userStatus: 'confirmed_going', plannedCodes: ['올림픽'], status: 'cancelled'
	}),
	event(410, '가평 산길 트레일런', '2026-11-22', {
		sport: 'trail_running', location: '가평종합운동장', userStatus: 'maybe', scheduleUnderReview: true, status: 'upcoming'
	}),
	event(411, '새해 첫 한강 달리기', '2027-01-10', {
		userStatus: 'maybe', status: 'upcoming'
	})
];
