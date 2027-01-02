<script lang="ts">
	import type { ComponentProps } from 'svelte';
	import RaceDetail from '../routes/races/[slug]/+page.svelte';
	import currentComponents from '$lib/styles/eh-components.css?raw';
	import type { Distance, Race, SeasonRecord } from '$lib/types';
	import { races, reviews } from './fixtures';

	interface Props {
		empty?: boolean;
		courses?: Distance[];
		nextEdition?: Race;
		nearbyRaces?: Race[];
	}

	let { empty = false, courses, nextEdition, nearbyRaces }: Props = $props();

	const race = $derived({
		...races[0], distances: courses ?? races[0].distances, raceDate: '2026-11-05', daysUntilRace: -2,
		registrationEnd: '2026-11-01', daysUntilRegistrationEnd: null,
		status: 'finished' as const, statusLabel: '종료', isRegistrationOpen: false
	});
	const raceReviews = reviews.filter((review) => review.race.id === races[0].id);
	const seasonRecords: SeasonRecord[] = [
		{
			id: 301, nickname: '한강러너', courseCode: 'half', courseLabel: '하프',
			time: '1:42:15', pace: '4′51″', date: '2026-11-06', durationSeconds: 6135, me: false
		},
		{
			id: 302, nickname: '새벽러너', courseCode: '10k', courseLabel: '10K',
			time: '50:21', pace: '5′02″', date: '2026-11-07', durationSeconds: 3021, me: false
		},
		{
			id: 303, nickname: '페이스메이커', courseCode: 'half', courseLabel: '하프',
			time: '1:54:00', pace: '5′24″', date: '2026-11-07', durationSeconds: 6840, me: false
		}
	];
	const data: ComponentProps<typeof RaceDetail>['data'] = $derived({
		appName: '엔듀로허브',
		appUrl: 'https://storybook.invalid',
		currentYear: 2026,
		currentMonth: 11,
		kakaoJsKey: '',
		naverMapClientId: '',
		googleAnalyticsId: '',
		feedbackFormUrl: '',
		isAdmin: false,
		user: null,
		popup: null,
		canonicalRacePath: race.url,
		intro: undefined, firstCardVariant: null,
		race, nextEdition, nearbyRaces,
		relatedRaces: [],
		relatedPosts: [],
		reviews: empty ? [] : raceReviews,
		reviewStats: {
			count: empty ? 0 : raceReviews.length,
			average: empty ? 0 : raceReviews[0].rating
		},
		hasReviewed: false,
		seasonRecords: empty ? [] : seasonRecords
	});
</script>

{@html `<style data-public-preview>${currentComponents}</style>`}

<div class="eh-public">
	<RaceDetail {data} form={null} />
</div>
