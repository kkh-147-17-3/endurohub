<script lang="ts">
	import { navigating, page } from '$app/state';
	import { untrack } from 'svelte';
	import { clientApiFetch } from '$lib/api.client';
	import { Button, FilterChip, Select } from '$lib/components/eh';
	import { kstTodayStr } from '$lib/date';
	import { changeSearchFilters, monthRangeLabel, periodHref, searchCountPath, searchHref, type SearchPeriod } from '$lib/race-search';
	import type { RaceListResponse } from '$lib/types';
	import RaceFilterFields from './RaceFilterFields.svelte';
	import RaceFilterSheet from './RaceFilterSheet.svelte';

	type Filters = RaceListResponse['applied'];

	interface Props extends Pick<RaceListResponse, 'filters' | 'applied' | 'count'> {
		period: SearchPeriod;
		nameDraft: string;
		comparing: boolean;
		onapply: (target: string | null, name: string) => Promise<void>;
		onclose: () => void;
	}

	let { filters, applied, count, period, nameDraft, comparing, onapply, onclose }: Props = $props();

	// Each opening owns its choices. Dismissal unmounts them without touching the current search.
	let draft = $state(untrack(() => ({ ...applied, name: nameDraft.trim() })));
	let draftPeriod = $state(untrack(() => period));
	let expanded = $state<string | null>(null);
	const rangeLabel = $derived(monthRangeLabel(draft));
	const target = $derived(searchHref(draft, draftPeriod, comparing));
	const changed = $derived(target !== searchHref(applied, period, comparing));
	let preview = $state.raw<{ target: string; count: number | null }>();
	const total = $derived(!changed ? count : preview?.target === target ? preview.count : undefined);
	const loading = $derived(total === undefined || !!navigating.to);
	const expand = $derived(total === 0 && draftPeriod !== 'all');
	const allDates = $derived(periodHref(changed ? new URL(target, page.url) : page.url, 'all', draft.name));

	$effect(() => {
		if (!changed) return;
		const key = target;
		const path = searchCountPath(draft, draftPeriod);
		const controller = new AbortController();
		// Coalesce rapid choices. Dismissal and newer choices cancel the outstanding preview.
		const timer = setTimeout(async () => {
			let result: number | null = null;
			try {
				const { count } = await clientApiFetch<{ count: number }>(path, {
					signal: AbortSignal.any([controller.signal, AbortSignal.timeout(4000)])
				});
				if (Number.isSafeInteger(count) && count >= 0) result = count;
			} catch {
				// The normal search is still available if the optional count fails.
			}
			if (!controller.signal.aborted) preview = { target: key, count: result };
		}, 150);
		return () => {
			clearTimeout(timer);
			controller.abort();
		};
	});

	function showResults() {
		if (!loading) return onapply(changed ? target : null, draft.name);
	}

	function changeDraft(changes: Partial<Filters>) {
		const next = changeSearchFilters(draft, changes);
		draft = { ...next, name: next.name ?? '' };
		if (next.monthFrom || next.monthTo) draftPeriod = 'range';
		else if (next.status.includes('finished')) draftPeriod = 'all';
		else if (draftPeriod === 'range') draftPeriod = 'upcoming';
	}

	function choosePeriod(next: 'all' | 'upcoming') {
		changeDraft({ monthFrom: null, monthTo: null });
		draftPeriod = next;
	}

	function reset() {
		draft = { name: '', region: [], sport: [], distanceCategory: [], status: [], monthFrom: null, monthTo: null };
		draftPeriod = 'upcoming';
		expanded = null;
	}

	const [year, month] = kstTodayStr().split('-').map(Number);
	function monthAt(offset: number): string {
		const date = new Date(year, month - 1 + offset, 1);
		return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}`;
	}
	const currentMonth = monthAt(0);
	const defaultMonths = Array.from({ length: 24 }, (_, i) => monthAt(i + 1 - month));
	// Year links can select a month outside the default two years.
	const months = $derived.by(() => {
		const values = new Set(defaultMonths);
		if (draft.monthFrom) values.add(draft.monthFrom);
		if (draft.monthTo) values.add(draft.monthTo);
		return [...values].sort().map(value => ({ value, label: value.replace('-', '.') }));
	});
	const presets = $derived([
		{ label: '이번 달', from: currentMonth, to: currentMonth },
		{ label: '3개월', from: currentMonth, to: monthAt(2) },
		{ label: '6개월', from: currentMonth, to: monthAt(5) },
		{ label: '올해', from: `${year}-01`, to: `${year}-12` },
		{ label: '내년', from: `${year + 1}-01`, to: `${year + 1}-12` },
		{ label: '올해 1월부터', from: `${year}-01`, to: '' }
	]);
</script>

<RaceFilterSheet {onclose}>
	<RaceFilterFields options={filters} selected={draft} bind:expanded onchange={changeDraft}
		period={rangeLabel || (draftPeriod === 'upcoming' ? '오늘 이후' : '전체 기간')} periodActive={draftPeriod !== 'all'}>
		<div class="periods" role="group" aria-label="검색 기간">
			<button type="button" aria-pressed={draftPeriod === 'all'} onclick={() => choosePeriod('all')}>전체 기간</button>
			{#if !draft.status.includes('finished')}
				<button type="button" aria-pressed={draftPeriod === 'upcoming'} onclick={() => choosePeriod('upcoming')}>오늘 이후</button>
			{/if}
		</div>
		<div class="presets">
			{#each presets as preset (preset.label)}
				<FilterChip selected={preset.from === (draft.monthFrom ?? '') && preset.to === (draft.monthTo ?? '')} onclick={() => changeDraft({ monthFrom: preset.from, monthTo: preset.to })}>{preset.label}</FilterChip>
			{/each}
		</div>
		<div class="months">
			<Select label="시작월" options={[{ value: '', label: '시작월 선택' }, ...months]} value={draft.monthFrom ?? ''} onchange={(event) => changeDraft({ monthFrom: (event.target as HTMLSelectElement).value })} />
			<Select label="종료월" options={[{ value: '', label: '제한 없음' }, ...months]} value={draft.monthTo ?? ''} onchange={(event) => changeDraft({ monthTo: (event.target as HTMLSelectElement).value })} />
		</div>
	</RaceFilterFields>
	{#if total === 0}
		<div class="no-matches">
			<p role="status">선택한 조건에 맞는 대회가 없습니다.</p>
			{#if expand}
				<button type="button" onclick={showResults} disabled={loading}>결과 보기</button>
			{/if}
		</div>
	{:else if total === null}
		<p role="status" class="notice">결과 수를 미리 확인할 수 없습니다.</p>
	{/if}
	{#snippet footer()}
		<Button variant="ghost" onclick={reset}>초기화</Button>
		{#if expand}
			<Button variant="signal" href={allDates} data-sveltekit-preload-data="off" onclick={onclose}>
				전체 기간에서 찾기
			</Button>
		{:else}
			<Button variant="signal" disabled={loading} onclick={showResults}>
				<span aria-live="polite">{loading ? '결과 확인 중' : total ? `결과 ${total.toLocaleString()}개 보기` : '결과 보기'}</span>
			</Button>
		{/if}
	{/snippet}
</RaceFilterSheet>

<style>
	.no-matches, .notice { border-top: var(--border-hair); padding-top: var(--sp-3); color: var(--text-body); font-size: 14px; }
	.no-matches button { min-height: 40px; margin-bottom: -8px; color: var(--text-accent); font-weight: 600; text-decoration: underline; text-underline-offset: 3px; }
	.presets { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: var(--sp-2); }
	.presets :global(.eh-chip) { min-height: 44px; justify-content: center; padding-inline: 4px; font-size: 14px; }
	@media (max-width: 359px) {
		.presets :global(.eh-chip) { font-size: 13px; }
	}
	.periods { padding-bottom: var(--sp-2); display: flex; align-items: center; gap: var(--sp-2); }
	.periods button {
		display: inline-flex; align-items: center; justify-content: center; flex: 1; min-height: 44px; padding-inline: 12px;
		font-weight: 600; font-size: 14px; border-radius: var(--r-2);
		color: var(--text-muted); border: var(--border-hair);
	}
	.periods button:hover { text-decoration: underline; }
	.periods [aria-pressed=true] { color: var(--text-accent); background: var(--accent-tint); border-color: var(--accent-border); }
	.months { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: var(--sp-3); margin-top: var(--sp-3); }
</style>
