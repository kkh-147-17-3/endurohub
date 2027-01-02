<script lang="ts">
	import { preloadData } from '$app/navigation';
	import { untrack } from 'svelte';
	import { matchesCalendarFilters, raceSearchHref, type CalendarFilters } from '$lib/calendar-filters';
	import { Button } from '$lib/components/eh';
	import { calendarChanges, calendarSelection, type FilterOptions } from '$lib/race-filter-options';
	import type { CalendarResponse } from '$lib/types';
	import RaceFilterFields from '$lib/components/races/RaceFilterFields.svelte';
	import RaceFilterSheet from '$lib/components/races/RaceFilterSheet.svelte';

	type Month = Pick<CalendarResponse, 'year' | 'month'>;
	type MonthData = Pick<CalendarResponse, 'year' | 'month' | 'previousMonth' | 'nextMonth' | 'racesGrouped'>;

	interface Props {
		current: MonthData;
		options: FilterOptions;
		filters: CalendarFilters;
		startOnMonth: boolean;
		monthUrl: (target: Month, values: CalendarFilters) => string;
		onapply: (target: Month, values: CalendarFilters) => Promise<void>;
		onclose: () => void;
	}

	let { current, options, filters, startOnMonth, monthUrl, onapply, onclose }: Props = $props();

	// Mount a fresh draft on every open. Closing without applying leaves the URL untouched.
	let draft = $state(untrack(() => ({ ...filters })));
	let expanded = $state<string | null>(untrack(() => startOnMonth ? 'period' : null));
	let preview = $state.raw<MonthData | null>(null);
	let loading = $state(false);
	let sheet = $state<HTMLDivElement>();
	let error = $state('');
	const selected = $derived(preview ?? current);
	const count = $derived(Object.values(selected.racesGrouped).flat().filter(race => matchesCalendarFilters(race, draft)).length);
	const noMatches = $derived(!loading && count === 0);
	const selection = $derived(calendarSelection(draft));

	function reset() {
		draft = { ...filters, name: '', sports: [], regions: [], distances: [], statuses: [], openOnly: false };
		preview = null;
		expanded = null;
		error = '';
	}

	async function changeMonth(target: Month | null) {
		if (!target || loading) return;
		error = '';
		if (target.year === current.year && target.month === current.month) {
			preview = null;
			return;
		}
		// Load the entire adjacent month once. Changing sport/region only recomputes the local count.
		loading = true;
		try {
			const result = await preloadData(monthUrl(target, draft));
			if (result.type !== 'loaded' || result.status !== 200 || !result.data.racesGrouped ||
				result.data.year !== target.year || result.data.month !== target.month) {
				throw new Error('Calendar unavailable');
			}
			preview = result.data as MonthData;
		} catch {
			error = '해당 월의 일정을 불러오지 못했습니다. 다시 시도해 주세요.';
		} finally {
			loading = false;
		}
	}

	// Keep the native dialog modal until both the sheet and its backdrop have left.
	// Reversing the entrance also handles a close while the sheet is still opening.
	async function closeSheet(commit = false) {
		const dialog = sheet?.querySelector('dialog');
		if (!dialog || dialog.inert || (commit && loading)) return;
		dialog.inert = true;
		// Reversing at time zero would jump to the fully open frame.
		const motion = dialog.getAnimations({ subtree: true }).filter(animation =>
			animation instanceof CSSAnimation && animation.effect?.getTiming().fill === 'both' &&
			Number(animation.currentTime) > 0
		);
		for (const animation of motion) animation.reverse();
		const finished = Promise.allSettled(motion.map(animation => animation.finished));
		try {
			if (commit) await onapply(selected, draft);
			await finished;
		} catch {
			for (const animation of motion) animation.reverse();
			dialog.inert = false;
			error = '조건을 적용하지 못했습니다. 다시 시도해 주세요.';
			return;
		}
		onclose();
	}
</script>

<RaceFilterSheet bind:element={sheet} onclose={() => closeSheet()}>
	<RaceFilterFields {options} selected={selection} period={`${selected.year}년 ${selected.month}월`}
		periodActive={!!preview} bind:expanded onchange={changes => draft = { ...draft, ...calendarChanges(changes) }}>
		<div class="months">
			{#each [selected.previousMonth, selected.nextMonth] as target, index}
				<Button variant="secondary" disabled={loading || !target} aria-label={index ? '다음 달' : '이전 달'}
					onclick={() => changeMonth(target)}>
					{target ? `${target.year}년 ${target.month}월` : index ? '다음 달' : '이전 달'}
				</Button>
			{/each}
		</div>
	</RaceFilterFields>
	{#if error}<p role="alert">{error}</p>{/if}
	{#if noMatches}
		<div class="no-matches">
			<p role="status">{selected.month}월에는 조건에 맞는 대회가 없습니다.</p>
			<button type="button" onclick={() => closeSheet(true)}>{selected.month}월에만 적용</button>
		</div>
	{/if}
	{#snippet footer()}
		<Button variant="ghost" onclick={reset} disabled={loading}>초기화</Button>
		{#if noMatches}
			<Button variant="signal" href={raceSearchHref(draft, 'all')}>전체 기간에서 찾기</Button>
		{:else}
			<Button variant="signal" onclick={() => closeSheet(true)} disabled={loading}>
				<span aria-live="polite">{loading ? '불러오는 중' : `결과 ${count.toLocaleString()}개 보기`}</span>
			</Button>
		{/if}
	{/snippet}
</RaceFilterSheet>

<style>
	.months { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: var(--sp-2); }
	.months :global(button) { padding-inline: 4px; }
	.no-matches { border-top: var(--border-hair); padding-top: var(--sp-3); color: var(--text-body); font-size: 14px; }
	.no-matches button { min-height: 40px; margin-bottom: -8px; color: var(--text-accent); font-weight: 600; text-decoration: underline; text-underline-offset: 3px; }
	[role=alert] { font-size: 14px; color: var(--danger); }
</style>
