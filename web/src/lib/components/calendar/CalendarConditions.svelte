<script lang="ts">
	import { preloadData } from '$app/navigation';
	import { untrack } from 'svelte';
	import { isRegion, matchesCalendarFilters, raceSearchHref, type CalendarFilters } from '$lib/calendar-filters';
	import { Button, FilterChip, Modal } from '$lib/components/eh';
	import { sportLabels } from '$lib/race';
	import type { CalendarResponse } from '$lib/types';
	import CalendarCaret from './CalendarCaret.svelte';

	type Month = Pick<CalendarResponse, 'year' | 'month'>;
	type MonthData = Pick<CalendarResponse, 'year' | 'month' | 'previousMonth' | 'nextMonth' | 'racesGrouped'>;
	type Field = 'sport' | 'region' | 'month';

	let { current, sports, regions, filters, startOnMonth, monthUrl, onapply, onclose }: {
		current: MonthData;
		sports: CalendarResponse['sports'];
		regions: string[];
		filters: CalendarFilters;
		startOnMonth: boolean;
		monthUrl: (target: Month, values: CalendarFilters) => string;
		onapply: (target: Month, values: CalendarFilters) => Promise<void>;
		onclose: () => void;
	} = $props();

	// Mount a fresh draft on every open. Closing without applying leaves the URL untouched.
	const id = $props.id();
	let draft = $state(untrack(() => ({ ...filters })));
	let expanded = $state<Field | null>(untrack(() => startOnMonth ? 'month' : null));
	let preview = $state.raw<MonthData | null>(null);
	let loading = $state(false);
	let sheet: HTMLDivElement;
	let error = $state('');
	const selected = $derived(preview ?? current);
	const count = $derived(Object.values(selected.racesGrouped).flat().filter(race => matchesCalendarFilters(race, draft)).length);
	const locations = $derived([...new Set([...regions, ...filters.regions].filter(isRegion))]);
	const firstSport = $derived(sports.find(s => s.value === draft.sports[0]));
	const sportName = $derived(firstSport ? sportLabels[firstSport.value] ?? firstSport.label : '전체 종목');
	const sportText = $derived(!draft.sports.length ? '전체 종목' : draft.sports.length === 1 ? sportName : sportName + ' 외 ' + (draft.sports.length - 1) + '개');
	const regionText = $derived(draft.regions.length > 1 ? draft.regions[0] + ' 외 ' + (draft.regions.length - 1) + '곳' : draft.regions[0] || '전국');

	function toggle(values: string[], value: string) {
		return values.includes(value) ? values.filter(item => item !== value) : [...values, value];
	}

	function reset() {
		draft = { ...filters, name: '', sports: [], regions: [], openOnly: false };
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
		const dialog = sheet.querySelector('dialog');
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

{#snippet disclosure(field: Field, label: string, value: string, active: boolean)}
	<button class="field" type="button" aria-expanded={expanded === field} aria-controls={id + field}
		onclick={() => expanded = expanded === field ? null : field}>
		{label}<span class:active>{value}</span><CalendarCaret />
	</button>
{/snippet}

<div class="conditions-sheet" bind:this={sheet}>
	<Modal title="상세 조건" maxWidth="480px"
		bind:open={() => true, (open) => { if (!open) void closeSheet(); }}>
		<label class="open-only">
			<input type="checkbox" bind:checked={draft.openOnly} />
			접수 가능한 대회만 보기
		</label>
		{@render disclosure('sport', '종목', sportText, !!draft.sports.length)}
		<div id={id + 'sport'} class="choices sports" role="group" aria-label="종목 복수 선택" hidden={expanded !== 'sport'}>
			<FilterChip selected={!draft.sports.length} onclick={() => draft.sports = []}>전체 종목</FilterChip>
			{#each sports as sport (sport.value)}
				<FilterChip selected={draft.sports.includes(sport.value)} onclick={() => {
					const next = toggle(draft.sports, sport.value);
					draft.sports = next.length === sports.length ? [] : next;
				}}>{sportLabels[sport.value] ?? sport.label}</FilterChip>
			{/each}
		</div>
		{@render disclosure('region', '지역', regionText, !!draft.regions.length)}
		<div id={id + 'region'} class="choices" role="group" aria-label="지역 복수 선택" hidden={expanded !== 'region'}>
			<FilterChip selected={!draft.regions.length} onclick={() => draft.regions = []}>전국</FilterChip>
			{#each locations as region (region)}
				<FilterChip selected={draft.regions.includes(region)} onclick={() => draft.regions = toggle(draft.regions, region)}>{region}</FilterChip>
			{/each}
		</div>
		{@render disclosure('month', '개최월', selected.year + '년 ' + selected.month + '월', !!preview)}
		<div id={id + 'month'} class="months" hidden={expanded !== 'month'}>
			{#each [selected.previousMonth, selected.nextMonth] as target, index}
				<Button variant="secondary" disabled={loading || !target} aria-label={index ? '다음 달' : '이전 달'}
					onclick={() => changeMonth(target)}>
					{target ? target.year + '년 ' + target.month + '월' : index ? '다음 달' : '이전 달'}
				</Button>
			{/each}
			<a href={raceSearchHref(draft, 'all')}>전체 기간에서 찾기</a>
		</div>
		{#if error}<p role="alert">{error}</p>{/if}
		{#snippet footer()}
			<Button variant="ghost" onclick={reset} disabled={loading}>초기화</Button>
			<Button variant="signal" onclick={() => closeSheet(true)} disabled={loading}>
				<span aria-live="polite">{loading ? '불러오는 중' : '결과 ' + count.toLocaleString() + '개 보기'}</span>
			</Button>
		{/snippet}
	</Modal>
</div>

<style>
	.conditions-sheet :global(.eh-dialog__header) { padding-bottom: var(--sp-3); border-bottom: var(--border-hair); }
	.conditions-sheet :global(.eh-dialog__body) { padding-block: 0 var(--sp-4); }
	.conditions-sheet :global(.eh-dialog__footer) { flex-wrap: nowrap; padding-block: var(--sp-4); border-top: var(--border-hair); }
	.conditions-sheet :global(.eh-btn--signal) { flex: 1; }
	.open-only, .field {
		display: flex; align-items: center; width: 100%; min-height: 56px; gap: var(--sp-3);
		font-size: 15px; color: var(--text-strong); cursor: pointer;
	}
	.open-only input { width: 20px; height: 20px; accent-color: var(--accent); }
	.field { font-weight: 700; border-top: var(--border-hair); }
	.field span { margin-left: auto; font-size: 14px; font-weight: 500; color: var(--text-muted); }
	.field span.active { color: var(--text-accent); }
	.field[aria-expanded=true] :global(svg) { transform: rotate(180deg); }
	.field:focus-visible { outline-offset: -3px; }
	.choices:not([hidden]), .months:not([hidden]) {
		display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: var(--sp-2); padding-block: var(--sp-1) var(--sp-4);
	}
	.choices.sports:not([hidden]) { grid-template-columns: repeat(3, minmax(0, 1fr)); }
	.choices :global(.eh-chip) { height: 44px; min-width: 0; justify-content: center; padding-inline: 4px; font-size: 14px; }
	.months:not([hidden]) { grid-template-columns: 1fr 1fr; }
	.months :global(button) { padding-inline: 4px; }
	.months a { grid-column: 1 / -1; justify-self: center; padding: 10px; font-size: 14px; color: var(--text-accent); }
	[role=alert] { font-size: 14px; color: var(--danger); }
	@media (max-width: 600px) {
		.conditions-sheet :global(.eh-dialog) {
			--pad: var(--sp-4);
			width: 100%; margin: auto 0 0; max-height: calc(100dvh - env(safe-area-inset-top) - 16px);
			border: none; border-radius: var(--sp-5) var(--sp-5) 0 0;
		}
		.conditions-sheet :global(.eh-dialog)::before {
			content: ''; width: 44px; height: 5px; margin: 11px auto 6px; flex: none;
			border-radius: var(--r-pill); background: var(--line);
		}
		.conditions-sheet :global(.eh-dialog__footer) { padding-bottom: calc(var(--sp-5) + env(safe-area-inset-bottom, 0px)); }
	}
	@media (prefers-reduced-motion: no-preference) {
		.conditions-sheet :global(.eh-dialog[open])::backdrop {
			animation: dim var(--dur-base, 200ms) var(--ease-out, ease-out);
		}
		@keyframes dim { from { opacity: 0; } }
	}
	@media (max-width: 600px) and (prefers-reduced-motion: no-preference) {
		.conditions-sheet :global(.eh-dialog[open]) { animation: rise var(--dur-base) var(--ease-out) both; }
		.conditions-sheet :global(.eh-dialog[open])::backdrop { animation-fill-mode: both; }
		@keyframes rise { from { transform: translateY(100%); } to { transform: translateY(0); } }
	}
	@media (max-width: 359px) {
		.choices :global(.eh-chip) { font-size: 13px; }
	}
</style>
