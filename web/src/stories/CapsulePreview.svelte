<script lang="ts">
	import { onMount } from 'svelte';
	import { page } from '$app/state';
	import { calendarPath } from '$lib/seo/calendar-url';
	import SportLanding from '$lib/components/sports/SportLanding.svelte';
	import { SPORT_LANDINGS } from '$lib/seo/sport-landing';
	import { canRegister } from '$lib/calendar-filters';
	import type { HomeCommunityResponse, Race } from '$lib/types';
	import type { LayoutData } from '../routes/$types';
	import RootLayout from '../routes/+layout.svelte';
	import CalendarLayout from '../routes/(calendar)/+layout.svelte';
	import Home from '../routes/(calendar)/+page.svelte';
	import Search from '../routes/races/+page.svelte';
	import TimelinePreview from './TimelinePreview.svelte';
	import AuthShell from '../routes/auth/+layout.svelte';
	import Login from '../routes/auth/login/+page.svelte';
	import Community from '../routes/community/+page.svelte';
	import { reviews, records } from './fixtures';
	import Calendar from '../routes/(calendar)/calendar/+page.svelte';
	import RaceDetail from '../routes/races/[slug]/+page.svelte';
	import YearSchedule from '../routes/races/year/[year]/+page.svelte';
	import Notice from '../routes/notice/+page.svelte';
	import { coffeeEventPhase } from '../routes/notice/notices';
	import ToolRoutesPreview from './ToolRoutesPreview.svelte';
	import currentComponents from '$lib/styles/eh-components.css?raw';
	import { calendarData, raceData, yearDataFor, noticeData, referenceDate, searchData, communityData } from './capsule-fixtures';
	import { scrollToPreviewAnchor } from './preview-navigation';

	interface Props {
		schedule?: ReturnType<typeof yearDataFor>;
		sportRaces?: Race[];
		seasonScenario?: 'empty' | 'unavailable';
		toolDate?: string;
		activity?: HomeCommunityResponse;
	}

	let {
		schedule,
		sportRaces,
		seasonScenario,
		toolDate = referenceDate,
		activity = { recentReviews: reviews, recentRecords: records }
	}: Props = $props();
	const layout = $derived(page.data as LayoutData);
	const path = $derived(page.url.pathname);
	const sport = $derived(SPORT_LANDINGS.find(item => item.path === path));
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
			{@const data = { ...layout, ...calendarData(page.url, toolDate, sportRaces), ...activity }}
			<CalendarLayout {data}>
				{#if path === '/'}
					<Home data={{
						...data, registrations: null,
						recommendations: {
							type: 'popular', reason: null,
							races: Object.values(data.racesGrouped).flat().filter(race =>
								race.status === 'registration_open' && (race.raceDate ?? '') > toolDate
							).slice(0, 6)
						}
					}} />
				{:else}
					<Calendar data={{
						...data,
						canonicalCalendarPath: calendarPath(data.year, data.month, toolDate),
						emptyArchive: !Object.keys(data.racesGrouped).length
					}} />
				{/if}
			</CalendarLayout>
		{:else if sport}
			{@const data = searchData(new URL(`/races?sport=${sport.sport}`, page.url), toolDate, sportRaces)}
			<SportLanding content={sport} races={data.results} total={data.count}
				openTotal={data.results.filter(canRegister).length} appUrl={layout.appUrl} />
		{:else if path === '/races'}
			<Search data={{ ...layout, ...searchData(page.url, toolDate, sportRaces), invalidMonth: false, latestFirst: false }} />
		{:else if path === '/auth/login'}
			<AuthShell>
				<Login data={{ ...layout, returnTo: page.url.searchParams.get('next') ?? '/', race: null }} form={null} />
			</AuthShell>
		{:else if path === '/timeline'}
			<TimelinePreview {layout} today={toolDate} scenario={seasonScenario}
				races={sportRaces ?? searchData(page.url, toolDate).results} />
		{:else if path === '/community'}
			<Community data={{ ...layout, ...communityData(page.url) }} />
		{:else if path.startsWith('/races/year/')}
			{@const year = Number(path.split('/').pop())}
			{@const annual = schedule?.year === year ? schedule : yearDataFor(year, toolDate, sportRaces)}
			<YearSchedule data={{ ...layout, ...annual }} />
		{:else if path.startsWith('/races/')}
			{#key path}<RaceDetail data={{ ...layout, ...raceData(path, sportRaces) }} form={null} />{/key}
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
