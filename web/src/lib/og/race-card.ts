import type { Race } from '../types';
import { formatDateDay } from '../date';
import { shareImageUrl } from './urls';

function dateLine(start: string, end: string | null) {
	const [year, month, day] = start.split('-').map(Number);
	const first = `${year}년 ${month}월 ${day}일(${formatDateDay(start)})`;
	if (!end || end <= start) return first;

	const [endYear, endMonth, endDay] = end.split('-').map(Number);
	const yearLabel = year === endYear ? '' : endYear + '년 ';
	const monthLabel = year === endYear && month === endMonth ? '' : endMonth + '월 ';
	return `${first}~${yearLabel}${monthLabel}${endDay}일(${formatDateDay(end)})`;
}

const labels = {
	upcoming: '',
	registration_open: '접수 중',
	registration_closed: '접수 마감',
	finished: '대회 종료',
	cancelled: '대회 취소'
} satisfies Record<Race['status'], string>;

// Keep the card, alternative text and Kakao in sync when the schedule changes.
export function racePreview(race: Race) {
	const cancelled = race.status === 'cancelled';
	const review = !cancelled && !!race.scheduleUnderReview;
	const title = race.title.replace(/\s+/g, ' ').trim();
	const sport = race.sportLabel || '대회';
	const status = review ? '일정 확인 필요' : labels[race.status];
	const notice = cancelled ? '주최 측의 취소 공지를 확인하세요'
		: review ? '주최 측에 날짜와 장소를 확인하세요' : '';
	const date = !notice && race.raceDate ? dateLine(race.raceDate, race.raceEndDate) : '';
	const place = notice ? '' : race.location?.trim() || race.region?.trim() || '';
	const whenWhere = [date, place].filter(Boolean).join(', ');
	const courses = (race.publishedCourses ?? race.distances)?.slice(0, 3).map(d => typeof d === 'string' ? d : d.name).filter(Boolean).join(', ');
	const description = notice ? `${status}. ${notice}.`
		: [whenWhere, courses, status].filter(Boolean).join('. ') || sport;
	const alt = [title, sport, status, notice || whenWhere].filter(Boolean).join('. ');

	return { title, sport, status, notice, date, place, description, alt, cancelled,
		open: !notice && race.status === 'registration_open' };
}

export function raceImageUrl(appUrl: string, race: Race): string {
	// Keep Korean slugs encoded exactly once. Refresh cached social artwork when
	// the public schedule or registration state changes, even between revisions.
	const state = race.scheduleUnderReview && race.status !== 'cancelled' ? 'review' : race.status;
	const path = '/og/races/' + encodeURIComponent(race.slug);
	const revision = [state, race.updatedAt].filter(Boolean).join('-');
	return shareImageUrl(appUrl, path, revision);
}
