<script lang="ts">
	import { page } from '$app/state';
	import { tick } from 'svelte';
	import { changeSearchFilters, monthRangeLabel, periodHref, searchHref, searchPeriod } from '$lib/race-search';
	import AppliedRaceFilters from './AppliedRaceFilters.svelte';
	import { goto } from '$app/navigation';
	import RaceFilterButton from './RaceFilterButton.svelte';
	import SearchConditions from './SearchConditions.svelte';
	import RemoveFilter from './RemoveFilter.svelte';
	import { sportLabels } from '$lib/race';
	import type { RaceListResponse } from '$lib/types';

	interface Props extends Pick<RaceListResponse, 'filters' | 'applied' | 'count'> {
		nameDraft: string;
	}

	let { filters, applied, count, nameDraft = $bindable() }: Props = $props();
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
	const closingHref = $derived(searchHref(
		{ ...applied, name: nameDraft.trim(), status: ['closing_soon'] }, period, comparing
	));
	const hasChips = $derived(!!(rangeLabel || period === 'upcoming' || applied.region.length || applied.sport.length
		|| applied.distanceCategory?.length || applied.status.length));
	const openOnly = $derived(applied.status.length === 1 && applied.status[0] === 'registration_open');
	const sportItems = $derived(filters.sports ?? []);

	function toggleSport(value: string) {
		const next = applied.sport.includes(value)
			? applied.sport.filter((s) => s !== value)
			: [value];
		return apply({ sport: next, distanceCategory: [] });
	}

	function apply(changes: Partial<RaceListResponse['applied']> = {}) {
		const values = changeSearchFilters({ ...applied, name: nameDraft.trim() }, changes);
		return goto(searchHref(values, period, comparing), { noScroll: true, keepFocus: true });
	}
</script>

<section class="eh-panel filter-panel" aria-label="대회 필터">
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
		<button type="submit" class="eh-btn eh-btn--signal eh-btn--md search-btn">검색</button>
	</form>

	<div class="quick-row">
		<div class="quick-left">
			{#if sportItems.length}
				<div class="quick-sports" role="group" aria-label="종목 빠른 선택">
					<button type="button" aria-pressed={applied.sport.length === 0} onclick={() => apply({ sport: [], distanceCategory: [] })}>전체</button>
					{#each sportItems as sport (sport.value)}
						<button type="button" aria-pressed={applied.sport.includes(sport.value)} onclick={() => toggleSport(sport.value)}>
							{sportLabels[sport.value as keyof typeof sportLabels] ?? sport.label}
						</button>
					{/each}
				</div>
			{/if}
			<label class="open-check">
				<input type="checkbox" checked={openOnly} onchange={(event) => apply({ status: event.currentTarget.checked ? ['registration_open'] : [] })} />
				접수 중만
			</label>
		</div>
		<div class="quick-right">
			{#if !applied.status.length}
				<a class="closing-link" href={closingHref} data-sveltekit-preload-data="off">마감 임박</a>
			{/if}
			<a class="period-pill" href={periodHref(page.url, period === 'upcoming' ? 'all' : 'upcoming', nameDraft)} data-sveltekit-noscroll>
				기간: {period === 'upcoming' ? '다가오는 대회' : period === 'range' ? (rangeLabel ?? '지정 기간') : '전체 기간'}
			</a>
		</div>
	</div>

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
	.filter-panel { padding: var(--sp-3) var(--sp-4); margin-bottom: var(--sp-4); display: grid; grid-template-columns: minmax(0, 1fr); gap: var(--sp-3); }
	.search { display: flex; align-items: center; gap: var(--sp-2); }
	.search .eh-search { flex: 1; }
	.search-btn { flex: none; min-width: 68px; }
	.quick-row { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: var(--sp-2) var(--sp-3); }
	.quick-left, .quick-right { display: flex; align-items: center; flex-wrap: wrap; gap: var(--sp-2); }
	.quick-sports {
		display: inline-flex; flex-wrap: wrap; gap: 2px; padding: 3px;
		background: var(--bg-section); border: var(--border-hair); border-radius: var(--r-pill);
	}
	.quick-sports button {
		padding: 4px 10px; border-radius: var(--r-pill); font-size: var(--text-xs); font-weight: 600;
		color: var(--text-muted); cursor: pointer; white-space: nowrap;
	}
	.quick-sports button:hover { color: var(--text-strong); }
	.quick-sports button[aria-pressed="true"] { background: var(--accent); color: #fff; }
	.open-check {
		display: inline-flex; align-items: center; gap: 6px; padding: 5px 10px;
		border: var(--border-hair); border-radius: var(--r-2); background: var(--bg-section);
		font-size: var(--text-xs); font-weight: 600; color: var(--text-body); cursor: pointer; white-space: nowrap;
	}
	.open-check input { accent-color: var(--accent); }
	.closing-link {
		display: inline-flex; align-items: center; min-height: 32px; padding: 0 10px;
		border: var(--border-hair); border-radius: var(--r-2);
		font-size: var(--text-xs); font-weight: 700; white-space: nowrap; color: var(--text-accent); text-decoration: none;
	}
	.closing-link:hover { border-color: var(--accent-border); background: var(--accent-tint); }
	.period-pill {
		display: inline-flex; align-items: center; min-height: 32px; padding: 0 10px;
		border: var(--border-hair); border-radius: var(--r-2); background: var(--bg-section);
		font-size: var(--text-xs); font-weight: 600; color: var(--text-muted); text-decoration: none; white-space: nowrap;
	}
	.period-pill:hover { color: var(--text-strong); border-color: var(--line); }
	@media (max-width: 600px) {
		.filter-panel { padding: var(--sp-3); }
		.search-btn { display: none; }
		.quick-left { flex: 1 0 100%; min-width: 0; flex-wrap: nowrap; }
		.quick-sports { flex: 0 1 auto; min-width: 0; flex-wrap: nowrap; overflow-x: auto; scrollbar-width: none; }
		.quick-sports button { flex: none; min-height: 40px; }
		.open-check, .closing-link, .period-pill { flex: none; min-height: 40px; }
	}
	.eh-search { height: 42px; min-width: 0; gap: 0; padding-inline: 0 2px; background: var(--bg-section); }
	.eh-search input::-webkit-search-cancel-button { display: none; }
	.search-submit, .clear-name { display: grid; place-items: center; flex: none; width: 40px; height: 40px; color: var(--text-muted); }
	.search-submit:hover, .clear-name:hover { color: var(--text-accent); }
	.applied { padding-top: var(--sp-2); border-top: var(--border-hair); }
	.chips { display: flex; flex-wrap: wrap; gap: 6px; }
</style>
