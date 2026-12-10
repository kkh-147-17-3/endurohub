<script lang="ts">
	import YearSchedule from '$lib/components/races/YearSchedule.svelte';
	import PaceCalculator from '$lib/components/Tools/PaceCalculator.svelte';
	import currentComponents from '$lib/styles/eh-components.css?raw';
	import { calendarProps } from './fixtures';

	let { view }: { view: 'year' | 'pace' } = $props();
</script>

{@html `<style data-public-preview>${currentComponents}</style>`}

<div class="eh-public">
	{#if view === 'year'}
		<YearSchedule year={2026} referenceDate="2026-11-07" racesByMonth={{ '11': Object.values(calendarProps.racesGrouped).flat() }} />
	{:else}
		<div class="v-container eh-page"><PaceCalculator compact /></div>
	{/if}
</div>
