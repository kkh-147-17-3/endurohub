<script lang="ts">
	import { hasCalendarFilters, raceSearchHref, type CalendarFilters } from '$lib/calendar-filters';
	import Select from '$lib/components/eh/Select.svelte';
	import RemoveFilter from '$lib/components/races/RemoveFilter.svelte';
	import AppliedRaceFilters from '$lib/components/races/AppliedRaceFilters.svelte';
	import { calendarChanges, calendarSelection, type FilterOptions } from '$lib/race-filter-options';
	import { sportLabels } from '$lib/race';

	interface Props {
		month: number;
		filters: CalendarFilters;
		options?: FilterOptions;
		noMatches?: boolean;
		filterButton?: HTMLButtonElement;
		onchange?: (changes: Partial<CalendarFilters>) => Promise<void>;
		regions?: string[];
		onapply?: (changes: Partial<CalendarFilters>) => void;
		mode?: 'all' | 'quick' | 'chips';
		totalCount?: number;
		sportCounts?: Record<string, number>;
	}

	let {
		month, filters, options, noMatches = false, filterButton, onchange,
		regions = [], onapply, mode = 'all', totalCount, sportCounts
	}: Props = $props();
	let nameDraft = $derived(filters.name);
	const showQuick = $derived(mode === 'all' || mode === 'quick');
	const showChips = $derived(mode === 'all' || mode === 'chips');
	const visibleSports = $derived(
		options?.sports.filter((sport) => !sportCounts || (sportCounts[sport.value] ?? 0) > 0 || filters.sports.includes(sport.value)) ?? []
	);
</script>

{#if onapply}
	<section class="legacy-discovery" aria-label="이 달 대회 검색과 빠른 필터">
		<form onsubmit={(event) => { event.preventDefault(); onapply?.({ name: nameDraft.trim() }); }}><label>{month}월 대회 찾기<input type="search" bind:value={nameDraft} /></label><button type="submit">검색</button></form>
		<Select label="지역" value={filters.regions[0] ?? ''} options={[{value:'', label:'전국'}, ...regions.map(value => ({value, label:value}))]} onchange={(event) => { const value = (event.currentTarget as HTMLSelectElement).value; onapply?.({ regions: value ? [value] : [] }); }} />
		<label><input type="checkbox" checked={filters.openOnly} onchange={(event) => onapply?.({ openOnly: event.currentTarget.checked })} />접수 중만 보기</label>
	</section>
{:else if options && onchange}
	{#if showQuick}
	<div class="quick-filters" class:inline={mode === 'quick'} aria-label="빠른 필터">
		<div class="quick-sports" role="group" aria-label="종목 선택">
			<button type="button" aria-pressed={filters.sports.length === 0} onclick={() => onchange?.({ sports: [], distances: [] })}>
				전체{#if totalCount != null}<span class="pill-count eh-data">{totalCount}</span>{/if}
			</button>
			{#each visibleSports as sport (sport.value)}
				{@const count = sportCounts?.[sport.value]}
				<button type="button" aria-pressed={filters.sports.includes(sport.value)} onclick={() => onchange?.({ sports: filters.sports.includes(sport.value) ? filters.sports.filter(value => value !== sport.value) : [...filters.sports, sport.value] })}>
					{sportLabels[sport.value] ?? sport.label}{#if count}<span class="pill-count eh-data">{count}</span>{/if}
				</button>
			{/each}
		</div>
		<label><input type="checkbox" checked={filters.openOnly} onchange={(event) => onchange?.({ openOnly: event.currentTarget.checked, statuses: [] })} /> 접수 중만</label>
	</div>
	{/if}
	{#if showChips && hasCalendarFilters(filters)}
	<div class="applied" role="group" aria-label="선택한 조건">
		<AppliedRaceFilters {options} selected={calendarSelection(filters)} fallback={filterButton}
			onchange={changes => onchange(calendarChanges(changes))} />
		{#if filters.name}
			<RemoveFilter label={`“${filters.name}”`} ariaLabel={`대회명 ${filters.name} 해제`}
				fallback={filterButton} onremove={() => onchange({ name: '' })} />
		{/if}
	</div>
	{/if}
{/if}

{#if showChips && noMatches}
	<section class="eh-panel expand-search">
		<h2><span role="status">{month}월에는 조건에 맞는 대회가 없습니다.</span></h2>
		<a class="eh-btn eh-btn--md eh-btn--signal" href={raceSearchHref(filters, 'all')}>전체 기간에서 찾기</a>
	</section>
{/if}

<style>
	.legacy-discovery { display: flex; flex-wrap: wrap; gap: var(--sp-3); padding: var(--sp-5); border: var(--border-hair); }
	.applied { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: var(--sp-3); }
	.quick-filters { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: var(--sp-2); margin-bottom: var(--sp-3); }
	.quick-filters.inline { margin-bottom: 0; justify-content: flex-end; }
	.quick-sports {
		display: inline-flex; flex-wrap: wrap; gap: 2px; padding: 3px;
		background: var(--surface-card); border: var(--border-hair); border-radius: var(--r-2);
	}
	.quick-sports button {
		display: inline-flex; align-items: center; gap: 4px;
		padding: 5px 10px; border: 1px solid transparent; border-radius: 6px;
		font-size: var(--text-xs); font-weight: 600; color: var(--text-muted); cursor: pointer; white-space: nowrap;
	}
	.pill-count { font-size: var(--text-xs); opacity: 0.78; }
	.quick-sports button:hover { color: var(--text-strong); background: var(--paper-100); }
	.quick-sports button[aria-pressed="true"] { background: var(--accent-tint); border-color: var(--accent-border); color: var(--text-accent); }
	.quick-sports button[aria-pressed="true"] .pill-count { opacity: 1; }
	.quick-filters label {
		display: inline-flex; align-items: center; gap: 6px; padding: 6px 11px; min-height: 36px;
		background: var(--surface-card); border: var(--border-hair); border-radius: var(--r-2);
		font-size: var(--text-xs); font-weight: 600; color: var(--text-body); white-space: nowrap; cursor: pointer;
	}
	.quick-filters input[type="checkbox"] { accent-color: var(--accent); }
	.expand-search { display: flex; flex-wrap: wrap; align-items: center; gap: var(--sp-3); padding: var(--sp-5); }
	.expand-search h2 { margin-right: auto; font-size: 16px; font-weight: 700; color: var(--text-strong); text-wrap: balance; }
	@media (max-width: 768px) {
		.quick-filters, .quick-filters.inline { flex-wrap: nowrap; justify-content: space-between; min-width: 0; }
		.quick-sports { flex: 0 1 auto; min-width: 0; flex-wrap: nowrap; overflow-x: auto; scrollbar-width: none; }
		.quick-sports button { flex: none; min-height: 40px; }
		.quick-filters label { flex: none; min-height: 40px; }
		.expand-search { flex-direction: column; padding: var(--sp-5) var(--sp-4); text-align: center; }
		.expand-search h2 { margin: 0; }
		.expand-search a { width: 100%; }
	}
</style>
