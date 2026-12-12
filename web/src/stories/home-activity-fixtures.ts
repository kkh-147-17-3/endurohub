import type { HomeCommunityResponse } from '$lib/types';

export function homeActivityScenarios({ recentReviews: reviews, recentRecords: records }: HomeCommunityResponse) {
	const populatedActivity: HomeCommunityResponse = {
		recentReviews: reviews,
		recentRecords: records.map((record) => ({ ...record, me: false }))
	};

	const extendedActivity: HomeCommunityResponse = {
		recentReviews: [
			...populatedActivity.recentReviews,
			{
				id: 103, nickname: '자전거여행', rating: 4,
				comment: '오르막이 길었지만 정상에서 내려다본 풍경이 좋았습니다. 급수대 위치를 미리 확인하고 출발하니 페이스를 조절하기 편했어요.',
				createdAt: '2026-11-04T09:00:00Z', createdAtFormatted: '2026.11.04', likeCount: 2, hasLiked: false,
				race: records[2].race
			},
			{
				id: 104, nickname: '주말러너', rating: 5,
				comment: '첫 하프였는데 출발 구역 안내가 쉬웠고 마지막까지 응원이 이어져 힘이 났어요.',
				createdAt: '2026-11-03T09:00:00Z', createdAtFormatted: '2026.11.03', likeCount: 1, hasLiked: false,
				race: reviews[0].race
			}
		],
		recentRecords: [
			...populatedActivity.recentRecords,
			{
				...records[0], id: 204, nickname: '주말러너', courseCode: '10k', courseLabel: '10K',
				time: '0:54:12', metricValue: '5′25″/km', durationSeconds: 3252, me: false,
				createdAt: '2026-11-03T10:00:00Z', date: '2026-11-03'
			},
			{
				...records[1], id: 205, nickname: '세번째오르막', time: '3:21:07',
				metricValue: '—', durationSeconds: 12067, createdAt: '2026-11-02T10:00:00Z', date: '2026-11-02'
			}
		]
	};

	const emptyActivity: HomeCommunityResponse = { recentReviews: [], recentRecords: [] };

	const recordsOnlyActivity: HomeCommunityResponse = {
		...emptyActivity, recentRecords: populatedActivity.recentRecords
	};
	return { populatedActivity, extendedActivity, emptyActivity, recordsOnlyActivity };
}
