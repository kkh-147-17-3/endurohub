<script lang="ts">
	import { page } from '$app/state';
	import { tick } from 'svelte';
	import { changeSearchFilters, monthRangeLabel, periodHref, searchHref, searchPeriod } from '$lib/race-search';
	import AppliedRaceFilters from './AppliedRaceFilters.svelte';
	import { goto } from '$app/navigation';
	import RaceFilterButton from './RaceFilterButton.svelte';
	import SearchConditions from './SearchConditions.svelte';
	import RemoveFilter from './RemoveFilter.svelte';
	import type { RaceListResponse } from '$lib/types';

	let { filters, applied, count, nameDraft = $bindable() }:
		Pick<RaceListResponse, 'filters' | 'applied' | 'count'> & { nameDraft: string } = $props();
	let open = $state(false);
	let searchBox = $state<HTMLInputElement>();
	const period = $derived(searchPeriod(applied, page.url.searchParams));
	const rangeLabel = $derived(monthRangeLabel(applied));

	async function showResults(target: string | null, name: string) {
		if (target) await goto(target, { noScroll: true, keepFocus: true });
		nameDraft = name;
		open = false;
		await tick();
		const results = document.getElementById('race-results');
		results?.focus({ preventScroll: true });
		results?.scrollIntoView({ block: 'nearest' });
	}

	const comparing = $derived(page.url.searchParams.get('compare') === '1');
	const hasChips = $derived(!!(rangeLabel || period === 'upcoming' || applied.region.length || applied.sport.length
		|| applied.distanceCategory?.length || applied.status.length));

	function apply(changes: Partial<RaceListResponse['applied']> = {}) {
		const values = changeSearchFilters({ ...applied, name: nameDraft.trim() }, changes);
		return goto(searchHref(values, period, comparing), { noScroll: true, keepFocus: true });
	}
</script>

<section aria-label="대회 필터">
	<form class="search" onsubmit={(event) => {
		event.preventDefault();
		apply();
	}} role="search">
		<div class="eh-search">
			<button type="submit" class="search-submit" aria-label="검색">
				<svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="11" cy="11" r="7" /><path d="m16.5 16.5 4 4" /></svg>
			</button>
			<input type="search" name="name" bind:this={searchBox} bind:value={nameDraft} enterkeyhint="search"
				placeholder={period === 'all' ? '전체 기간 대회명 검색' : '대회명 검색'} aria-label="대회명" />
			{#if nameDraft || applied.name}
				<button type="button" class="clear-name" aria-label="대회명 지우기" onclick={() => {
					nameDraft = '';
					searchBox?.focus();
					if (applied.name) apply();
				}}>
					<svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="m6 6 12 12M18 6 6 18" /></svg>
				</button>
			{/if}
		</div>
		<RaceFilterButton onclick={() => open = true} />
	</form>

	{#if hasChips}
		<div class="chips applied" role="group" aria-label="선택한 조건">
			{#if rangeLabel}
				<RemoveFilter label={rangeLabel} fallback={searchBox} onremove={() => apply({ monthFrom: null, monthTo: null })} />
			{:else if period === 'upcoming'}
				<RemoveFilter label="오늘 이후" fallback={searchBox}
					onremove={() => goto(periodHref(page.url, 'all', nameDraft), { noScroll: true, keepFocus: true })} />
			{/if}
			<AppliedRaceFilters options={filters} selected={applied} fallback={searchBox} onchange={apply} />
		</div>
	{/if}

	{#if open}
		<SearchConditions {filters} {applied} {count} {period} {nameDraft} {comparing}
			onapply={showResults} onclose={() => open = false} />
	{/if}
</section>

<style>
	.search { display: grid; grid-template-columns: minmax(0, 1fr) auto; align-items: center; gap: var(--sp-3); }
	.eh-search { height: 46px; min-width: 0; gap: 0; padding-inline: 0 2px; }
	.eh-search input::-webkit-search-cancel-button { display: none; }
	.search-submit, .clear-name { display: grid; place-items: center; flex: none; width: 44px; height: 44px; color: var(--text-muted); }
	.search-submit:hover, .clear-name:hover { color: var(--text-accent); }
	.applied { margin-top: var(--sp-3); }
	.chips { display: flex; flex-wrap: wrap; gap: 6px; }
</style>
