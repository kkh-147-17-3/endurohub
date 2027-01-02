import type { AuthUser, CalendarResponse, Post, PostListResponse, Race, RaceListResponse, Review, SeasonRecord } from '$lib/types';
import { raceCanonicalPath } from '$lib/seo/race-url';
import type { LayoutData } from '../routes/$types';
import type { NoticeCategory, NoticeListItem } from '../routes/notice/notices';
import { races as samples, sports } from './fixtures';

export const referenceDate = '2026-12-12';
export { member } from './fixtures';

export function layoutData(user: AuthUser | null, date: string): LayoutData {
	const [currentYear, currentMonth] = date.split('-').map(Number);
	return {
		appName: '엔듀로허브', appUrl: 'https://storybook.invalid', currentYear, currentMonth,
		isAdmin: false, user, popup: null, feedbackFormUrl: '', googleAnalyticsId: '',
		kakaoJsKey: '', naverMapClientId: ''
	};
}

const primary: Race = {
	...samples[0], id: 101, slug: 'winter-han-river-half', title: '한강 겨울 하프 마라톤',
	raceDate: '2026-12-13', startTime: '08:30:00', location: '여의도 한강공원 이벤트 광장',
	address: '서울 영등포구 여의동로 330', organizer: '한강 마라톤 운영위원회',
	latitude: 37.5282, longitude: 126.9325, registrationEnd: referenceDate,
	officialUrl: 'https://example.org/race-information',
	description: '<p>여의도 한강공원에서 출발하는 하프 마라톤입니다.</p>',
	distances: [{ name: '하프', fee: 50000, startTime: '08:30:00', cutoff: '3:00:00' }, { name: '10km', fee: 35000, startTime: '08:45:00' }]
};

const otherTitles = [
	'전국 동계 달리기 대회', '서울 북악 트레일런', '도심 야간 러닝 페스티벌', '동해안 사이클 그란폰도',
	'제주 겨울 오픈워터 챌린지', '2026 전국 생활체육 대표 선발 기념 도심 순환 풀코스 마라톤과 시민 건강 달리기 대회',
	'금강 호수공원 10km', '아침햇살 하프 마라톤', '서해안 길따라 트레일 대회', '남산 크리스마스런',
	'전주 송년 마라톤', '제주 동계 철인3종 페스티벌', '탄천 러닝 페스티벌'
];
const sameDay = otherTitles.map((title, index): Race => ({
	...samples[index % samples.length], id: index + 102, slug: `winter-event-${index + 1}`,
	title, raceDate: primary.raceDate, registrationEnd: null, daysUntilRegistrationEnd: null,
	status: index % 3 === 0 ? 'registration_open' : 'registration_closed',
	statusLabel: index % 3 === 0 ? '접수 중' : '접수 마감'
}));
const otherDates = [
	['race-on-reference-day', '기준일 대회', referenceDate],
	['december-mountain-marathon', '산빛 송년 마라톤', '2026-12-20'],
	['first-winter-marathon', '첫 주 동계 마라톤', '2026-12-01'],
	['early-winter-marathon', '겨울맞이 마라톤', '2026-12-05'],
	['october-half', '가을 하프 마라톤', '2026-10-21'],
	['september-trail', '9월 국립공원 트레일런', '2026-09-20']
].map(([slug, title, raceDate], index): Race => ({
	...samples[0], id: index + 200, slug, title, raceDate,
	...(index > 1 && { status: 'finished', statusLabel: '종료' }),
	...(index === 5 && { status: 'cancelled', statusLabel: '대회 취소' })
}));
const races = [otherDates[1], primary, ...sameDay, ...otherDates.filter((_, i) => i !== 1), ...samples];

function groupRaces(datePrefix: string, key: (date: string) => string, source: Race[]) {
	const groups: Record<string, Race[]> = {};
	for (const race of source) {
		if (race.raceDate?.startsWith(datePrefix)) (groups[key(race.raceDate)] ??= []).push(race);
	}
	return groups;
}

export function calendarData(url: URL, today = referenceDate, source = races): CalendarResponse {
	const year = Number(url.searchParams.get('year') ?? today.slice(0, 4));
	const month = Number(url.searchParams.get('month') ?? today.slice(5, 7));
	const prefix = `${year}-${String(month).padStart(2, '0')}`;
	const monthAt = (delta: number) => {
		const date = new Date(year, month - 1 + delta, 1);
		return { year: date.getFullYear(), month: date.getMonth() + 1 };
	};
	return {
		year, month, startOfMonth: `${prefix}-01`, racesGrouped: groupRaces(prefix, (date) => date, source),
		previousMonth: monthAt(-1), nextMonth: monthAt(1), sport: [], region: [],
		sports, regions: ['서울', '경기', '강원', '전남', '부산', '제주']
	};
}

export function yearDataFor(year: number, today = referenceDate, source = races) {
	const groups = groupRaces(`${year}-`, date => String(Number(date.slice(5, 7))), source);
	return { year, archiveYears: [2026, 2025], referenceDate: today, totalCount: Object.values(groups).flat().length, races: groups };
}

export const yearData = yearDataFor(2026);

const reviews: Review[] = [
	{ id: 21, nickname: '한강러너', rating: 4.5, comment: '아침 공기가 맑고 코스 안내도 꼼꼼했습니다. 급수대 간격도 편했어요.',
		completionTime: '1:42:15', courseDifficulty: 'normal', operationSatisfaction: 5, recommendationTags: ['첫 하프', '빠른 코스'],
		createdAt: `${referenceDate}T02:30:00Z`, createdAtFormatted: referenceDate, likeCount: 4, hasLiked: false },
	{ id: 22, nickname: '새벽러너', rating: 4, comment: '후반부에 바람이 많이 불었어요. 출발 구역을 미리 확인하니 편했습니다.',
		createdAt: `${referenceDate}T03:30:00Z`, createdAtFormatted: referenceDate, likeCount: 1, hasLiked: true }
];
const seasonRecords: SeasonRecord[] = [
	{ id: 81, nickname: '한강러너', courseCode: 'half', courseLabel: '하프', time: '1:42:15', pace: '4’51”', date: '2026-12-07', durationSeconds: 6135, me: false },
	{ id: 82, nickname: '새벽러너', courseCode: '10k', courseLabel: '10km', time: '0:50:21', pace: '5’02”', date: '2026-12-08', durationSeconds: 3021, me: false },
	{ id: 83, nickname: '페이스메이커', courseCode: 'half', courseLabel: '하프', time: '1:54:00', pace: '5’24”', date: '2026-12-09', durationSeconds: 6840, me: false }
];
export function raceData(path: string, source = races) {
	const race = source.find((entry) => raceCanonicalPath(entry.slug) === path) ?? primary;
	return {
		race, canonicalRacePath: raceCanonicalPath(race.slug), hasReviewed: false, intro: undefined, firstCardVariant: null,
		reviews: race === primary ? reviews : [], seasonRecords: race === primary ? seasonRecords : [],
		reviewStats: race === primary ? { count: 2, average: 4.25 } : { count: 0, average: 0 },
		relatedRaces: [], relatedPosts: []
	};
}

const notices: NoticeListItem[] = [
	{ id: 2, category: 'event', categoryLabel: '이벤트', title: '스타벅스 카페 아메리카노 T 이벤트', href: '/notice/coffee-coupon-event', date: '2026-09-03', views: 128, pinned: false, urgent: false },
	{ id: 1, category: 'notice', categoryLabel: '공지', title: '서비스 이용 안내', date: '2026-12-01', views: 33, pinned: false, urgent: false }
];
export function noticeData(url: URL) {
	const activeTab = (url.searchParams.get('tab') ?? 'all') as NoticeCategory | 'all';
	return {
		activeTab, notices: activeTab === 'all' ? notices : notices.filter((notice) => notice.category === activeTab),
		counts: { all: 2, notice: 1, racenews: 0, event: 1, urgent: 0 }
	};
}


export function searchData(url: URL, today: string, source = races): RaceListResponse {
	const q = url.searchParams;
	const applied = {
		sport: q.getAll('sport'), region: q.getAll('region'), status: q.getAll('status'),
		name: q.get('name'), distanceCategory: q.getAll('distance_category'),
		monthFrom: q.get('month_from'), monthTo: q.get('month_to')
	};
	const results = source.filter((race) => {
		const date = race.raceDate ?? '';
		const month = date.slice(0, 7);
		return (!applied.name || race.title.includes(applied.name))
			&& (!applied.sport.length || applied.sport.includes(race.sport))
			&& (!applied.region.length || applied.region.includes(race.region ?? ''))
			&& (!applied.status.length || applied.status.includes(race.status)
				|| (applied.status.includes('closing_soon') && race.registrationEnd === today))
			&& (!applied.monthFrom || month >= applied.monthFrom)
			&& (!applied.monthTo || month <= applied.monthTo)
			&& (applied.monthFrom || applied.monthTo || applied.status.includes('finished') || q.get('period') === 'all' || date >= today);
	}).sort((a, b) => (a.raceDate ?? '').localeCompare(b.raceDate ?? ''));
	return {
		count: results.length, next: null, previous: null, results, applied,
		filters: { sports, regions: [...new Set(source.map((r) => r.region).filter((s): s is string => !!s))], distanceCategories: {} }
	};
}

const posts: Post[] = [
	['같이 달릴 한강 러닝 크루를 모집합니다', 'free'],
	['겨울 러닝 복장 추천 부탁해요', 'question']
].map(([title, category], index) => ({
	id: index + 1, title, category, nickname: '한강러너', content: '', contentText: '', images: [], imageSrcs: [],
	viewCount: 32 + index, commentCount: index, likeCount: 3 - index, createdAtFormatted: referenceDate,
	createdAt: `${referenceDate}T03:15:00Z`, updatedAt: `${referenceDate}T03:15:00Z`
}));

export function communityData(url: URL): PostListResponse {
	const search = url.searchParams.get('search');
	const category = url.searchParams.get('category');
	const sort = url.searchParams.get('sort') ?? 'latest';
	const results = posts.filter((p) => (!category || category === p.category) && (!search || p.title.includes(search)));
	if (sort === 'popular') results.sort((a, b) => b.likeCount - a.likeCount);
	return { count: results.length, next: null, previous: null, results, search, category, sort,
		sidebar: { popularPosts: posts, upcomingRaces: [] } };
}
