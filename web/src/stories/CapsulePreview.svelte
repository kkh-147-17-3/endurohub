<script lang="ts">
	import { onMount } from 'svelte';
	import { page } from '$app/state';
	import { calendarPath } from '$lib/seo/calendar-url';
	import type { HomeCommunityResponse } from '$lib/types';
	import type { LayoutData } from '../routes/$types';
	import RootLayout from '../routes/+layout.svelte';
	import CalendarLayout from '../routes/(calendar)/+layout.svelte';
	import Home from '../routes/(calendar)/+page.svelte';
	import Search from '../routes/races/+page.svelte';
	import Season from '../routes/timeline/+page.svelte';
	import Community from '../routes/community/+page.svelte';
	import { reviews, records } from './fixtures';
	import Calendar from '../routes/(calendar)/calendar/+page.svelte';
	import RaceDetail from '../routes/races/[slug]/+page.svelte';
	import YearSchedule from '../routes/races/year/[year]/+page.svelte';
	import Notice from '../routes/notice/+page.svelte';
	import { coffeeEventPhase } from '../routes/notice/notices';
	import ToolRoutesPreview from './ToolRoutesPreview.svelte';
	import currentComponents from '$lib/styles/eh-components.css?raw';
	import { calendarData, raceData, yearData, noticeData, referenceDate, searchData, communityData } from './capsule-fixtures';
	import { scrollToPreviewAnchor } from './preview-navigation';

	let {
		schedule = yearData,
		toolDate = referenceDate,
		activity = { recentReviews: reviews, recentRecords: records }
	}: { schedule?: typeof yearData; toolDate?: string; activity?: HomeCommunityResponse } = $props();
	const layout = $derived(page.data as LayoutData);
	const path = $derived(page.url.pathname);
	onMount(() => {
		const hadTabbar = document.body.classList.contains('has-tabbar');
		document.body.classList.add('has-tabbar');
		if (path === '/') scrollToPreviewAnchor(page.url);
		return () => { if (!hadTabbar) document.body.classList.remove('has-tabbar'); };
	});
</script>

{@html `<style data-public-preview>${currentComponents}</style>`}
<div class="capsule-preview">
	<RootLayout data={layout}>
		{#if path === '/' || path === '/calendar'}
			{@const data = { ...layout, ...calendarData(page.url), ...activity }}
			<CalendarLayout {data}>
				{#if path === '/'}
					<Home data={{
						...data, registrations: null,
						recommendations: {
							type: 'popular', reason: null,
							races: Object.values(data.racesGrouped).flat().filter(race =>
								race.status === 'registration_open' && (race.raceDate ?? '') > referenceDate
							).slice(0, 6)
						}
					}} />
				{:else}
					<Calendar data={{
						...data,
						canonicalCalendarPath: calendarPath(data.year, data.month, referenceDate),
						emptyArchive: !Object.keys(data.racesGrouped).length
					}} />
				{/if}
			</CalendarLayout>
		{:else if path === '/races'}
			<Search data={{ ...layout, ...searchData(page.url, toolDate), invalidMonth: false }} />
		{:else if path === '/timeline'}
			<Season data={{ ...layout, isAuthed: !!layout.user, seasonYear: layout.currentYear, latestYear: layout.currentYear + 1, seasonUnavailable: false,
				seasonToday: toolDate, races: [], publicRaces: searchData(page.url, toolDate).results.slice(0, 3) }} />
		{:else if path === '/community'}
			<Community data={{ ...layout, ...communityData(page.url) }} />
		{:else if path.startsWith('/races/year/')}
			<YearSchedule data={{ ...layout, ...schedule }} />
		{:else if path.startsWith('/races/')}
			{#key path}<RaceDetail data={{ ...layout, ...raceData(path) }} form={null} />{/key}
		{:else if path === '/notice'}
			<Notice data={{ ...layout, ...noticeData(page.url), coffeePhase: coffeeEventPhase(referenceDate) }} />
		{:else}
			<ToolRoutesPreview {path} {layout} referenceDate={toolDate} />
		{/if}
	</RootLayout>
</div>

<style>
	.capsule-preview { display: flex; flex-direction: column; min-height: 100vh; }
</style>
