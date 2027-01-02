<script lang="ts">
	import { trackRaceAction } from '$lib/analytics';
	import { onMount, untrack } from 'svelte';
	import CalendarRaceList from '$lib/components/calendar/CalendarRaceList.svelte';
	import Button from '$lib/components/eh/Button.svelte';
	import { MAX_COMPARISONS, refreshCourse, toggleRace } from '$lib/race-compare';
	import type { Race } from '$lib/types';
	import { getComparison } from './comparison-context';
	import RaceComparisonTable from './RaceComparisonTable.svelte';

	interface Props {
		rows: Race[];
		favorites?: boolean;
		showSport?: boolean;
		byDeadline?: boolean;
		latestFirst?: boolean;
	}

	let { rows = $bindable(), favorites = false, showSport = true, byDeadline = false, latestFirst = false }: Props = $props();
	const selection = getComparison();
	const count = $derived(selection.items.length);
	// Visible races have checkboxes. Keep picks from other pages removable.
	const picks = $derived(selection.items.filter(item => !rows.some(row => row.id === item.race.id)));
	let dialog: HTMLDialogElement;
	let ready = $state(false);

	// A server-rendered checkbox cannot update the selection until its handler is attached.
	onMount(() => { ready = true; });

	export function openTable() {
		dialog.showModal();
		trackRaceAction('compare_open');
	}

	function markSaved(id: number) {
		const item = selection.items.find(item => item.race.id === id);
		if (item) item.race = { ...item.race, isFavorited: true };
		rows = rows.map(row => row.id === id ? { ...row, isFavorited: true } : row);
	}

	// Refresh data for selected races when a search or favorites page returns a newer list.
	$effect(() => {
		const results = rows;
		untrack(() => {
			for (const item of selection.items) {
				const current = results.find(row => row.id === item.race.id);
				if (!current) continue;
				item.course = refreshCourse(item, current);
				item.race = current;
			}
		});
	});
</script>

{#if picks.length}
	<div class="picks">
		{#each picks as {race} (race.id)}
			<button type="button" aria-label={`${race.title} 비교에서 제외`} title={race.title}
				onclick={() => selection.items = toggleRace(selection.items, race)}>
				<span>{race.title}</span><span aria-hidden="true">×</span>
			</button>
		{/each}
	</div>
{/if}

{#if rows.length}
	{#snippet checkbox(race: Race)}
		{@const checked = selection.items.some(item => item.race.id === race.id)}
		<label class="eh-row" class:favorites>
			<input type="checkbox" {checked} aria-label={`${race.title} 비교 선택`}
				disabled={!ready || (!checked && count >= MAX_COMPARISONS)}
				onchange={() => selection.items = toggleRace(selection.items, race)} />
		</label>
	{/snippet}
	<CalendarRaceList showYear compactYear tabular={!favorites} {rows} {showSport} {byDeadline} panel={!favorites} groupByDate={!favorites} {latestFirst}
		separateDays={!favorites} inlineSingleDates={!favorites} trailingAction={checkbox} />
{/if}

<dialog bind:this={dialog} aria-label="대회 비교표">
	<header>
		<h2 class="eh-h2">대회 비교표</h2>
		<Button size="sm" variant="secondary" onclick={() => dialog.close()}>닫기</Button>
	</header>
	{#if count >= 2}
		<RaceComparisonTable items={selection.items} onsaved={markSaved}
			oncourse={(id, course) => {
				const item = selection.items.find(item => item.race.id === id);
				if (item) item.course = course;
			}} />
	{/if}
</dialog>

<style>
	.picks { display: flex; gap: 6px; margin-block: 8px; }
	.picks button {
		display: inline-flex; align-items: center; gap: 6px; min-width: 0; height: 34px;
		padding: 0 10px; color: var(--text-accent); background: var(--accent-tint);
		border-radius: var(--r-2); font-weight: 600; font-size: 13px; cursor: pointer;
	}
	.picks button span:first-child { text-overflow: ellipsis; white-space: nowrap; overflow: hidden; }
	.picks button span:last-child { font-size: 17px; }
	label { display: flex; align-items: center; justify-content: center; flex: none; width: 44px; min-height: 44px; cursor: pointer; }
	@media (max-width: 700px) {
		label:not(.favorites) {
			/* Stay within the width that CalendarRaceList keeps clear beside the registration status. */
			grid-area: 1 / 1; justify-self: end;
			position: relative; z-index: 2; background-color: var(--surface-card);
		}
		.favorites { margin: 3px -8px 0 0; }
	}
	@media (hover: hover) and (pointer: fine) {
		label.eh-row:not(.favorites):hover { background-color: var(--paper-100); }
	}
	input { width: 20px; height: 20px; cursor: pointer; accent-color: var(--accent); }
	input:disabled { cursor: default; opacity: .45; }
	dialog {
		position: fixed; inset: 0; margin: auto; border: none; padding: 0;
		width: min(960px, calc(100vw - 32px)); max-width: none;
		max-height: 90dvh; background: var(--surface-card); color: var(--text-body);
		border-radius: var(--r-panel); overscroll-behavior: contain;
	}
	dialog[open] { display: flex; flex-direction: column; }
	dialog::backdrop { background: rgb(0 12 8 / .55); }
	header {
		display: flex; gap: 10px; align-items: center; flex-wrap: wrap;
		position: sticky; top: 0; z-index: 3; background: var(--surface-card);
		justify-content: space-between; padding: 16px 20px; border-bottom: var(--border-hair);
	}
	@media (max-width: 600px) {
		.picks button { padding-inline: 7px; gap: 3px; }
		dialog { width: 100vw; max-height: 94dvh; margin-bottom: 0; border-radius: var(--r-panel) var(--r-panel) 0 0; }
		header { padding: 12px 14px; }
	}
</style>
