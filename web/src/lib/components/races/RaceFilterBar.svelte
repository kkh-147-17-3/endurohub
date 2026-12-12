<script lang="ts">
	import { navigating, page } from '$app/state';
	import { tick } from 'svelte';
	import { searchPeriod } from '$lib/race-search';
	import { isRegion } from '$lib/calendar-filters';
	import { sportLabels } from '$lib/race';
	import { goto } from '$app/navigation';
	import { Button, FilterChip, Select } from '$lib/components/eh';
	import { kstTodayStr } from '$lib/date';
	import type { RaceListResponse } from '$lib/types';

	let { filters, applied, count }: Pick<RaceListResponse, 'filters' | 'applied' | 'count'> = $props();
	let expanded = $state(false);
	const period = $derived(searchPeriod(applied, page.url.searchParams));
	async function showResults() {
		expanded = false;
		await tick();
		const results = document.getElementById('race-results');
		results?.focus({ preventScroll: true });
		results?.scrollIntoView({ block: 'start' });
	}

	const comparing = $derived(page.url.searchParams.get('compare') === '1');
	const STATUSES = [
		{ value: 'registration_open', label: '접수 중' },
		{ value: 'closing_soon', label: '마감 임박' },
		{ value: 'upcoming', label: '접수 예정' },
		{ value: 'registration_closed', label: '접수 마감' },
		{ value: 'cancelled', label: '대회 취소' },
		{ value: 'finished', label: '종료' }
	];
	const fields = $derived([
		{ key: 'region', label: '지역', empty: '전국', options: [...new Set([...filters.regions, ...(applied.region ?? [])].filter(isRegion))].map((r) => ({ value: r, label: r })) },
		{ key: 'sport', label: '종목', empty: '전체 종목', options: filters.sports.map(({value, label}) => ({ value, label: sportLabels[value] ?? label })) },
		{ key: 'status', label: '접수 상태', empty: '전체', options: STATUSES }
	] as const);
	let nameDraft = $derived(applied.name ?? '');
	const selection = $derived({ region: applied.region ?? [], sport: applied.sport ?? [], status: applied.status ?? [] });
	const distanceSelection = $derived(applied.distanceCategory ?? []);
	const availableDistances = $derived.by(() => {
		if (selection.sport.length !== 1) return [];
		const [sport] = selection.sport;
		// The API renderer may camel-case nested dictionary keys, but sport values stay unchanged.
		return filters.distanceCategories[sport] ?? (sport === 'trail_running' ? filters.distanceCategories.trailRunning : null) ?? [];
	});
	const filterSummary = $derived([
		...fields.flatMap(({ key, options }) => selection[key].length > 1
			? [options.filter(o => selection[key].includes(o.value)).map(o => o.label).join(', ')] : []),
		...availableDistances.filter(d => distanceSelection.includes(d.value)).map(d => d.label)
	].filter(Boolean));
	const hasFilters = $derived(!!(period === 'all' || applied.name || applied.monthFrom || applied.monthTo
		|| selection.sport.length || selection.region.length || selection.status.length || distanceSelection.length));
	const [year, month] = kstTodayStr().split('-').map(Number);
	function monthAt(offset: number): string {
		const date = new Date(year, month - 1 + offset, 1);
		return date.getFullYear() + '-' + String(date.getMonth() + 1).padStart(2, '0');
	}
	const currentMonth = monthAt(0);
	const months = Array.from({ length: 24 }, (_, i) => {
		const value = monthAt(i + 1 - month);
		return { value, label: value.replace('-', '.') };
	});
	const presets = $derived([
		{ label: '이번 달', from: currentMonth, to: currentMonth },
		{ label: '3개월', from: currentMonth, to: monthAt(2) },
		{ label: '6개월', from: currentMonth, to: monthAt(5) },
		{ label: '올해', from: year + '-01', to: year + '-12' },
		{ label: '내년', from: (year + 1) + '-01', to: (year + 1) + '-12' },
		{ label: '올해 1월부터', from: year + '-01', to: '' }
	]);

	function toggle(list: string[], value: string): string[] {
		return list.includes(value) ? list.filter((item) => item !== value) : [...list, value];
	}

	function apply(changes: Partial<RaceListResponse['applied']> = {}) {
		const values = { ...applied, ...changes };
		if (values.monthFrom && values.monthTo && values.monthFrom > values.monthTo) {
			// Keep the newly selected boundary and clear the conflicting one.
			if (changes.monthFrom) values.monthTo = null;
			else if (changes.monthTo) values.monthFrom = null;
		}
		const params = new URLSearchParams();
		if (comparing) params.set('compare', '1');
		for (const { key } of fields) {
			for (const value of values[key] ?? []) params.append(key, value);
		}
		if (values.sport?.length === 1) {
			for (const value of values.distanceCategory ?? []) params.append('distance_category', value);
		}
		if (values.name) params.set('name', values.name);
		if (values.monthFrom) params.set('month_from', values.monthFrom);
		if (values.monthTo) params.set('month_to', values.monthTo);
		if (!values.monthFrom && !values.monthTo && page.url.searchParams.get('period') === 'all') {
			params.set('period', 'all');
		}
		return goto('/races' + (params.size ? '?' + params : ''), { noScroll: true, keepFocus: true });
	}
</script>

<section class="eh-panel filterbar" aria-label="대회 필터">
	<form class="search" onsubmit={(event) => {
		event.preventDefault();
		apply({ name: nameDraft.trim() });
	}} role="search">
		<div class="eh-search">
			<svg class="eh-search__icon" aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="11" cy="11" r="7" /><path d="m16.5 16.5 4 4" /></svg>
			<input type="search" name="name" bind:value={nameDraft} placeholder={period === 'all' ? '전체 기간 대회명 검색' : period === 'range' ? '선택한 기간 대회명 검색' : '오늘 이후 대회명 검색'} aria-label="대회명" />
		</div>
		<Button type="submit" variant="signal">검색</Button>
	</form>

	<div class="quick-fields">
		{#each fields as field (field.key)}
			{@const values = selection[field.key]}
			{@const multiple = values.length > 1}
			<Select label={field.label} options={[
				{ value: '', label: field.empty },
				...field.options,
				...(multiple ? [{ value: '__selected', label: values.length + '개 선택' }] : [])
			]} value={multiple ? '__selected' : (values[0] ?? '')} onchange={(event) => {
				const value = (event.target as HTMLSelectElement).value;
				if (value !== '__selected') apply({ [field.key]: value ? [value] : [] });
			}} />
		{/each}
	</div>

	{#if filterSummary.length && !expanded}
		<div class="filter-summary" aria-label="선택한 상세 조건">
			{#each filterSummary as label}<span>{label}</span>{/each}
		</div>
	{/if}
	<div class="advanced-controls">
		<details bind:open={expanded}>
			<summary>상세 조건</summary>
			<div class="advanced-fields">
				{#each fields as field (field.key)}
					<fieldset>
						<legend>{field.label} 복수 선택</legend>
						<div class="chips">
							{#each field.options as option (option.value)}
								<FilterChip selected={selection[field.key].includes(option.value)} onclick={() => apply({ [field.key]: toggle(selection[field.key], option.value) })}>{option.label}</FilterChip>
							{/each}
						</div>
					</fieldset>
				{/each}
				<fieldset>
					<legend>거리</legend>
					{#if availableDistances.length}
						<div class="chips">
							{#each availableDistances as distance (distance.value)}
								<FilterChip selected={distanceSelection.includes(distance.value)} onclick={() => apply({ distanceCategory: toggle(distanceSelection, distance.value) })}>{distance.label}</FilterChip>
							{/each}
						</div>
					{:else}
						<p>종목을 하나 선택하면 거리로 좁힐 수 있습니다.</p>
					{/if}
				</fieldset>
				<fieldset>
					<legend>개최월</legend>
					<div class="chips">
						{#each presets as preset (preset.label)}
							<FilterChip selected={preset.from === (applied.monthFrom ?? '') && preset.to === (applied.monthTo ?? '')} onclick={() => apply({ monthFrom: preset.from, monthTo: preset.to })}>{preset.label}</FilterChip>
						{/each}
					</div>
					<div class="months">
						<Select label="시작월" options={[{ value: '', label: '시작월 선택' }, ...months]} value={applied.monthFrom ?? ''} onchange={(event) => apply({ monthFrom: (event.target as HTMLSelectElement).value })} />
						<Select label="종료월" options={[{ value: '', label: '제한 없음' }, ...months]} value={applied.monthTo ?? ''} onchange={(event) => apply({ monthTo: (event.target as HTMLSelectElement).value })} />
					</div>
				</fieldset>
			</div>
			<div class="show-results">
				<Button variant="signal" fullWidth disabled={!!navigating.to} onclick={showResults}>
					{navigating.to ? '결과 확인 중' : '결과 ' + count.toLocaleString() + '개 보기'}
				</Button>
			</div>
		</details>
		{#if hasFilters}<a href={comparing ? '/races?compare=1' : '/races'} data-sveltekit-noscroll>조건 초기화</a>{/if}
	</div>
</section>

<style>
	.filterbar { padding: var(--sp-5); }
	.show-results { display: none; }
	.search { display: grid; grid-template-columns: minmax(0, 1fr) auto; align-items: center; gap: var(--sp-2); }
	.search :global(.eh-search) { height: 44px; min-width: 0; }
	.search :global(.eh-btn) { min-width: 80px; }
	.quick-fields { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: var(--sp-3); margin-block: var(--sp-3) var(--sp-2); }
	.filter-summary { display: flex; flex-wrap: wrap; gap: 4px var(--sp-3); font-size: 13px; color: var(--text-body); overflow-wrap: anywhere; }
	.advanced-controls { position: relative; display: grid; align-items: start; gap: var(--sp-3); }
	.advanced-controls > a { position: absolute; inset: 0 0 auto auto; padding-block: 6px; font-size: 13px; color: var(--text-accent); font-weight: 700; }
	summary { width: fit-content; padding-block: 6px; padding-right: 8px; color: var(--text-muted); font-size: 13px; font-weight: 600; cursor: pointer; }
	summary:hover { color: var(--text-accent); }
	.advanced-fields { display: grid; gap: var(--sp-4); margin-top: 6px; padding-top: var(--sp-4); border-top: var(--border-hair); }
	fieldset { min-width: 0; }
	legend { margin-bottom: var(--field-gap); font-size: 14px; font-weight: 700; color: var(--text-strong); }
	fieldset p { color: var(--text-muted); font-size: 13px; }
	.chips { display: flex; flex-wrap: wrap; gap: 6px; }
	.months { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: var(--sp-3); margin-top: var(--sp-3); max-width: 360px; }
	@media (max-width: 800px) {
		.filterbar { padding: 14px; }
		.search :global(.eh-btn) { min-width: 60px; padding-inline: 14px; }
		.quick-fields { gap: 8px; }
		summary, .advanced-controls > a { display: inline-flex; min-height: 40px; align-items: center; }
		summary { display: list-item; line-height: 28px; }
		.advanced-fields :global(.eh-chip) { min-height: 40px; }
		.advanced-fields :global(:is(button,select)) { scroll-margin-block: 72px 144px; }
		.show-results {
			display: block; position: sticky; bottom: calc(var(--tabbar-height) + env(safe-area-inset-bottom, 0px));
			background: var(--surface-card); padding-block: var(--sp-2); margin-top: var(--sp-3); z-index: 2;
		}
		.quick-fields :global(.eh-select) { font-size: 13px; }
	}
	@media (max-width: 360px) {
		.quick-fields { grid-template-columns: repeat(2, minmax(0, 1fr)); column-gap: var(--sp-3); }
		.quick-fields :global(.eh-select-wrap:last-child) { grid-column: 1 / -1; }
	}
</style>
