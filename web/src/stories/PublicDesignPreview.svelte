<script lang="ts">
	import PaceCalculator from '$lib/components/Tools/PaceCalculator.svelte';
	import currentComponents from '$lib/styles/eh-components.css?raw';
	import CapsulePreview from './CapsulePreview.svelte';
	import { calendarProps, comparisonDate } from './fixtures';

	interface Props {
		view: 'year' | 'tools' | 'pace' | 'pace-page' | 'vdot' | 'predictor' | 'plan' | 'glossary';
	}

	let { view }: Props = $props();
	const referenceDate = comparisonDate.slice(0, 10);
	const novemberRaces = Object.values(calendarProps.racesGrouped).flat();
	const schedule = {
		year: 2026, archiveYears: [2026, 2025], referenceDate, totalCount: novemberRaces.length, races: { '11': novemberRaces }
	};
</script>

{#if view === 'pace'}
	{@html `<style data-public-preview>${currentComponents}</style>`}
	<div class="eh-public"><div class="v-container eh-page"><PaceCalculator compact /></div></div>
{:else}
	<CapsulePreview {schedule} toolDate={referenceDate} />
{/if}
