<script lang="ts">
	import { onMount } from 'svelte';
	import { page } from '$app/state';
	import type { LayoutData } from '../routes/$types';
	import RootLayout from '../routes/+layout.svelte';
	import Calendar from '../routes/calendar/+page.svelte';
	import RaceDetail from '../routes/races/[slug]/+page.svelte';
	import YearSchedule from '../routes/races/year/[year]/+page.svelte';
	import Notice from '../routes/notice/+page.svelte';
	import ToolRoutesPreview from './ToolRoutesPreview.svelte';
	import currentComponents from '$lib/styles/eh-components.css?raw';
	import { calendarData, raceData, yearData, noticeData, referenceDate } from './capsule-fixtures';

	let { schedule = yearData, toolDate = referenceDate }: { schedule?: typeof yearData; toolDate?: string } = $props();
	const layout = $derived(page.data as LayoutData);
	const path = $derived(page.url.pathname);
	onMount(() => {
		const hadTabbar = document.body.classList.contains('has-tabbar');
		document.body.classList.add('has-tabbar');
		return () => { if (!hadTabbar) document.body.classList.remove('has-tabbar'); };
	});
</script>

{@html `<style data-public-preview>${currentComponents}</style>`}
<div class="capsule-preview">
	<RootLayout data={layout}>
		{#if path === '/calendar'}
			<Calendar data={{ ...layout, ...calendarData(page.url) }} />
		{:else if path.startsWith('/races/year/')}
			<YearSchedule data={{ ...layout, ...schedule }} />
		{:else if path.startsWith('/races/')}
			{#key path}<RaceDetail data={{ ...layout, ...raceData(path) }} form={null} />{/key}
		{:else if path === '/notice'}
			<Notice data={{ ...layout, ...noticeData(page.url) }} />
		{:else}
			<ToolRoutesPreview {path} {layout} referenceDate={toolDate} />
		{/if}
	</RootLayout>
</div>

<style>
	.capsule-preview { display: flex; flex-direction: column; min-height: 100vh; }
</style>
