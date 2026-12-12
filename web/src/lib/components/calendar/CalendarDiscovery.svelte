<script lang="ts">
	import { raceSearchHref, type CalendarFilters } from '$lib/calendar-filters';
	import Button from '$lib/components/eh/Button.svelte';
	import Select from '$lib/components/eh/Select.svelte';

	let { month, filters, regions, onapply }: {
		month: number;
		filters: CalendarFilters;
		regions: string[];
		onapply: (changes: Partial<CalendarFilters>) => void;
	} = $props();

	let nameDraft = $derived(filters.name);
	const multiRegion = $derived(filters.regions.length > 1);
	const regionOptions = $derived([
		{ value: '', label: '전국' },
		...regions.map((name) => ({ value: name, label: name })),
		...(multiRegion ? [{ value: '__selected', label: filters.regions.length + '개 지역' }] : [])
	]);
</script>

<section class="eh-panel discovery" aria-label={month + '월 대회 검색'}>
	<form class="discovery-search" role="search" onsubmit={(event) => {
		event.preventDefault();
		onapply({ name: nameDraft.trim() });
	}}>
		<div class="eh-search">
			<svg class="eh-search__icon" aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="11" cy="11" r="7" /><path d="m16.5 16.5 4 4" /></svg>
			<input type="search" name="name" aria-label="대회명" placeholder="대회명을 입력하세요" bind:value={nameDraft} />
		</div>
		<Button type="submit" variant="signal">검색</Button>
	</form>
	<div class="discovery-options">
		<div class="region-field">
			<span aria-hidden="true">지역</span>
			<Select ariaLabel="지역" options={regionOptions} value={multiRegion ? '__selected' : (filters.regions[0] ?? '')} onchange={(event) => {
				const value = (event.target as HTMLSelectElement).value;
				if (value !== '__selected') onapply({ regions: value ? [value] : [] });
			}} />
		</div>
		<label class="open-filter">
			<input type="checkbox" checked={filters.openOnly} onchange={(event) => onapply({ openOnly: event.currentTarget.checked })} />
			접수 가능한 대회만
		</label>
		<a class="more-search" href={raceSearchHref(filters)}>상세 검색</a>
	</div>
</section>

<style>
	.discovery { padding: var(--sp-5); }
	.discovery-search { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: var(--sp-2); }
	.discovery-search :global(.eh-search) { min-width: 0; height: 46px; }
	.discovery-search :global(.eh-btn) { height: 46px; min-width: 80px; }
	.discovery-options { display: flex; align-items: center; flex-wrap: wrap; gap: 4px 10px; margin-top: var(--sp-3); color: var(--text-muted); font-size: 13px; }
	.region-field { display: flex; align-items: center; gap: var(--caption-gap); font-weight: 600; }
	.region-field :global(.eh-select) { font-size: 13px; min-height: 40px; }
	.open-filter { display: flex; align-items: center; gap: 6px; min-height: 44px; cursor: pointer; }
	.open-filter input { width: 16px; height: 16px; accent-color: var(--accent); }
	.more-search { margin-left: auto; display: inline-flex; align-items: center; min-height: 40px; color: var(--text-accent); font-weight: 700; text-decoration: none; }
	.more-search:hover { text-decoration: underline; }
	@media (max-width: 800px) {
		.discovery { padding: 14px; }
		.discovery-search :global(.eh-search), .discovery-search :global(.eh-btn) { height: 44px; }
		.discovery-search :global(.eh-btn) { min-width: 60px; padding-inline: 14px; }
		.discovery-options { font-size: 12px; margin-top: var(--sp-2); }
	}
	@media (max-width: 360px) {
		.discovery-options { gap: 0 6px; }
		.region-field { gap: 5px; }
	}
</style>
