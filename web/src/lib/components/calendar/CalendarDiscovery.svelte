<script lang="ts">
	import { hasCalendarFilters, raceSearchHref, type CalendarFilters } from '$lib/calendar-filters';
	import RemoveFilter from '$lib/components/races/RemoveFilter.svelte';
	import AppliedRaceFilters from '$lib/components/races/AppliedRaceFilters.svelte';
	import { calendarChanges, calendarSelection, type FilterOptions } from '$lib/race-filter-options';

	let { month, filters, options, noMatches, filterButton, onchange }: {
		month: number;
		filters: CalendarFilters;
		options: FilterOptions;
		noMatches: boolean;
		filterButton: HTMLButtonElement | undefined;
		onchange: (changes: Partial<CalendarFilters>) => Promise<void>;
	} = $props();
</script>

{#if hasCalendarFilters(filters)}
	<div class="applied" role="group" aria-label="선택한 조건">
		<AppliedRaceFilters {options} selected={calendarSelection(filters)} fallback={filterButton}
			onchange={changes => onchange(calendarChanges(changes))} />
		{#if filters.name}
			<RemoveFilter label={'“' + filters.name + '”'} ariaLabel={'대회명 ' + filters.name + ' 해제'}
				fallback={filterButton} onremove={() => onchange({ name: '' })} />
		{/if}
	</div>
{/if}

{#if noMatches}
	<section class="eh-panel expand-search">
		<h2><span role="status">{month}월에는 조건에 맞는 대회가 없습니다.</span></h2>
		<a class="eh-btn eh-btn--md eh-btn--signal" href={raceSearchHref(filters, 'all')}>전체 기간에서 찾기</a>
	</section>
{/if}

<style>
	.applied { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: var(--sp-3); }
	.expand-search { display: flex; flex-wrap: wrap; align-items: center; gap: var(--sp-3); padding: var(--sp-5); }
	.expand-search h2 { margin-right: auto; font-size: 16px; font-weight: 700; color: var(--text-strong); text-wrap: balance; }
	@media (max-width: 800px) {
		.expand-search { flex-direction: column; padding: var(--sp-5) var(--sp-4); text-align: center; }
		.expand-search h2 { margin: 0; }
		.expand-search a { width: 100%; }
	}
</style>
