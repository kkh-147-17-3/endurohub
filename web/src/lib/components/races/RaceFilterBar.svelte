<script lang="ts">
	import { navigating, page } from '$app/state';
	import { tick } from 'svelte';
	import { changeSearchFilters, searchPeriod } from '$lib/race-search';
	import { isRegion } from '$lib/calendar-filters';
	import { sportLabels } from '$lib/race';
	import { goto } from '$app/navigation';
	import { Button, FilterChip, Select } from '$lib/components/eh';
	import RaceSearchBar from './RaceSearchBar.svelte';
	import { kstTodayStr } from '$lib/date';
	import type { RaceListResponse } from '$lib/types';

	let { filters, applied, count }: Pick<RaceListResponse, 'filters' | 'applied' | 'count'> = $props();
	let expanded = $state(false);
	const panelId = $props.id();
	let toggleButton: HTMLButtonElement;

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
		{ key: 'status', label: '접수 상태', empty: '접수 상태', options: STATUSES }
	] as const);
	const appliedName = $derived(applied.name ?? '');
	let nameDraft = $derived(appliedName);
	// Combine quick successive choices while the previous navigation is still loading.
	let pending = $state.raw<RaceListResponse['applied'] | null>(null);
	const selection = $derived(pending ?? applied);
	const distanceSelection = $derived(selection.distanceCategory ?? []);
	const availableDistances = $derived.by(() => {
		if (selection.sport.length !== 1) return [];
		const [sport] = selection.sport;
		// The API renderer may camel-case nested dictionary keys, but sport values stay unchanged.
		return filters.distanceCategories[sport] ?? (sport === 'trail_running' ? filters.distanceCategories.trailRunning : null) ?? [];
	});
	const filterSummary = $derived(fields.flatMap(({ key, options }) => {
		const values = selection[key];
		if (!values.length) return [];
		return [{
			text: options.filter(o => values.includes(o.value)).map(o => o.label).join(', '),
			single: values.length === 1
		}];
	}));
	const distances = $derived(availableDistances.filter(d => distanceSelection.includes(d.value)));
	const filterCount = $derived(filterSummary.length + Number(distances.length > 0)
		+ Number(!!(applied.monthFrom || applied.monthTo)));
	const hasFilters = $derived(!!(period === 'all' || applied.name || applied.monthFrom || applied.monthTo
		|| selection.sport.length || selection.region.length || selection.status.length || distanceSelection.length));
	const [year, month] = kstTodayStr().split('-').map(Number);
	function monthAt(offset: number): string {
		const date = new Date(year, month - 1 + offset, 1);
		return date.getFullYear() + '-' + String(date.getMonth() + 1).padStart(2, '0');
	}
	const currentMonth = monthAt(0);
	const defaultMonths = Array.from({ length: 24 }, (_, i) => monthAt(i + 1 - month));
	// An adjacent year link can select a month outside the default two years.
	const months = $derived.by(() => {
		const values = new Set(defaultMonths);
		if (applied.monthFrom) values.add(applied.monthFrom);
		if (applied.monthTo) values.add(applied.monthTo);
		return [...values].sort().map(value => ({ value, label: value.replace('-', '.') }));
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
		const values = changeSearchFilters(selection, { name: nameDraft.trim(), ...changes });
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
		return navigate(values, '/races' + (params.size ? '?' + params : ''));
	}

	function resetFilters() {
		nameDraft = '';
		return navigate({
			region: [], sport: [], status: [], distanceCategory: [],
			name: null, monthFrom: null, monthTo: null
		}, comparing ? '/races?compare=1' : '/races');
	}

	function navigate(values: RaceListResponse['applied'], href: string) {
		pending = values;
		return goto(href, { noScroll: true, keepFocus: true })
			.finally(() => { if (pending === values) pending = null; });
	}
</script>

<svelte:window onkeydown={(event) => {
	if (expanded && event.key === 'Escape' && !event.defaultPrevented && !event.isComposing
		&& (event.target === toggleButton || document.getElementById(panelId)?.contains(event.target as Node))) {
		expanded = false;
		toggleButton.focus();
	}
}} />

<section class="eh-panel filterbar" aria-label="대회 필터">
	<RaceSearchBar bind:value={nameDraft} label="대회명" onsearch={(name) => apply({ name })}
		placeholder={period === 'all' ? '전체 기간 대회명 검색' : period === 'range' ? '기간 내 대회명 검색' : '오늘 이후 대회명 검색'}>
		{#snippet prefix()}
			<div class="quick-fields">
				{#each fields as field (field.key)}
					{@const values = selection[field.key]}
					{@const multiple = values.length > 1}
					<Select ariaLabel={field.label} options={[
						{ value: '', label: field.empty },
						...field.options,
						...(multiple ? [{ value: '__selected', label: values.length + '개 선택' }] : [])
					]} value={multiple ? '__selected' : (values[0] ?? '')} onchange={(event) => {
						const value = (event.target as HTMLSelectElement).value;
						if (value !== '__selected') apply({ [field.key]: value ? [value] : [] });
					}} />
				{/each}
			</div>
		{/snippet}
		<button type="button" class="eh-btn eh-btn--md eh-btn--secondary filter-toggle" bind:this={toggleButton}
			aria-expanded={expanded} aria-controls={panelId} onclick={() => expanded = !expanded}>
			<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" aria-hidden="true">
				<path d="M3 7h4m5 0h9M3 17h9m5 0h4" /><circle cx="9.5" cy="7" r="2.5" /><circle cx="14.5" cy="17" r="2.5" />
			</svg>
			상세 조건{#if filterCount}<span class="eh-data">{filterCount}</span>{/if}
		</button>
	</RaceSearchBar>

	{#if hasFilters}
		<div class="advanced-controls">
			{#if !expanded}
				<div class="filter-summary">
					{#each filterSummary as item}<span class:compact-only={item.single}>{item.text}</span>{/each}
					{#each distances as distance}<span>{distance.label}</span>{/each}
				</div>
			{/if}
			<button type="button" onclick={resetFilters}>조건 초기화</button>
		</div>
	{/if}

	<div id={panelId} class="advanced" hidden={!expanded}>
		<div class="advanced-fields">
			{#each fields as field (field.key)}
				<fieldset>
					<legend>{field.label} 복수 선택</legend>
					<div class={field.key === 'sport' ? 'chips sport-filters' : 'chips'}>
						{#if field.key === 'sport'}
							<FilterChip selected={!selection.sport.length} onclick={() => apply({ sport: [] })}>전체 종목</FilterChip>
						{/if}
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
	</div>
</section>

<style>
	.filterbar { padding: var(--sp-4); }
	.quick-fields { display: flex; flex: none; gap: var(--sp-2); }
	.quick-fields :global(.eh-select) { font-size: 14px; }
	.quick-fields :global(.eh-select-wrap) { width: 120px; }
	.quick-fields :global(.eh-select-wrap:first-child) { width: 108px; }
	.filter-toggle { flex: none; padding-inline: var(--sp-4); }
	.filter-toggle[aria-expanded=true] { color: var(--text-accent); }
	.advanced-controls { display: flex; align-items: center; gap: var(--sp-3); margin-top: var(--sp-1); }
	.advanced-controls > button {
		display: inline-flex; min-height: 40px; align-items: center; flex: none; margin-left: auto;
		color: var(--text-accent); font-size: 13px; font-weight: 600;
	}
	.advanced-controls > button:hover { text-decoration: underline; text-underline-offset: 4px; }
	.filter-summary { display: flex; flex-wrap: wrap; gap: 4px var(--sp-3); font-size: 13px; color: var(--text-body); overflow-wrap: anywhere; }
	.compact-only, .show-results { display: none; }
	.advanced { margin-top: var(--sp-3); padding-top: var(--sp-4); border-top: var(--border-hair); }
	.advanced-controls + .advanced { margin-top: 0; }
	.advanced-fields { display: grid; gap: var(--sp-4); }
	fieldset { min-width: 0; }
	legend { margin-bottom: var(--field-gap); font-size: 14px; font-weight: 600; color: var(--text-strong); }
	fieldset p { color: var(--text-muted); font-size: 13px; }
	.chips { display: flex; flex-wrap: wrap; gap: 8px; }
	.months { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: var(--sp-3); margin-top: var(--sp-3); max-width: 360px; }
	@media (max-width: 899px) {
		.quick-fields { display: none; }
		.compact-only { display: inline; }
		.filterbar { padding: var(--sp-3); }
		.chips :global(.eh-chip) { min-height: 40px; }
		.sport-filters { display: grid; grid-template-columns: repeat(6, minmax(0, 1fr)); }
		.sport-filters :global(.eh-chip) {
			justify-content: center; height: 44px; min-width: 0; padding-inline: var(--sp-1); font-size: 14px;
		}
		.advanced-fields :global(:is(button,select)) { scroll-margin-block: 72px 144px; }
		.show-results {
			display: block; position: sticky; bottom: calc(var(--tabbar-height) + env(safe-area-inset-bottom, 0px));
			background: var(--surface-card); padding-block: var(--sp-2); margin-top: var(--sp-3); z-index: 2;
		}
	}
	@media (max-width: 639px) {
		.sport-filters { grid-template-columns: repeat(3, minmax(0, 1fr)); }
	}
	@media (max-width: 600px) {
		.filter-toggle { padding-inline: var(--sp-3); font-size: 13px; }
	}
	@media (max-width: 389px) {
		.filter-toggle svg { display: none; }
	}
	@media (max-width: 374px) {
		.filterbar { padding: var(--sp-2); }
		.filter-toggle { padding-inline: var(--sp-2); }
	}
</style>
