<script lang="ts">
	import { page } from '$app/state';
	import { trackRaceAction } from '$lib/analytics';
	import { guestFavorites } from '$lib/guest-favorites-store';
	import { untrack } from 'svelte';
	import CalendarRaceList from '$lib/components/calendar/CalendarRaceList.svelte';
	import Button from '$lib/components/eh/Button.svelte';
	import { comparisonHref, MAX_COMPARISONS, refreshCourse, toggleRace } from '$lib/race-compare';
	import type { Race } from '$lib/types';
	import { getComparison } from './comparison-context';
	import RaceComparisonTable from './RaceComparisonTable.svelte';

	let { rows = $bindable(), favorites = false, showSport = true }: {
		rows: Race[];
		favorites?: boolean;
		showSport?: boolean;
	} = $props();
	const selection = getComparison();
	const count = $derived(selection.items.length);
	// Favorites already show the selection on each row. Keep other pages' picks removable.
	const picks = $derived(favorites
		? selection.items.filter(item => !rows.some(row => row.id === item.race.id))
		: selection.items);
	let dialog: HTMLDialogElement;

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

{#snippet pickedRaces()}
	<div class="picks">
		{#each picks as {race} (race.id)}
			<button type="button" aria-label={race.title + ' 비교에서 제외'} title={race.title}
				onclick={() => selection.items = toggleRace(selection.items, race)}>
				<span>{race.title}</span><span aria-hidden="true">×</span>
			</button>
		{/each}
	</div>
{/snippet}

{#if favorites}
	{#if picks.length}{@render pickedRaces()}{/if}
{:else}
	<section class="selection" aria-label="대회 비교">
		<div class="controls">
			<strong aria-live="polite">{count}개 선택</strong>
			<a class="cancel" href={comparisonHref(page.url, false)} data-sveltekit-noscroll
				onclick={() => selection.items = []}>비교 종료</a>
			<Button size="sm" variant="signal" disabled={count < 2} onclick={openTable}>비교표 보기</Button>
		</div>
		{#if count}{@render pickedRaces()}{/if}
		<div class="guide">
			<span>{count === MAX_COMPARISONS ? '대회를 바꾸려면 선택을 해제하세요.' : '대회를 2~3개 선택하면 비교표를 공유할 수 있어요.'}</span>
			{#if page.data.user || $guestFavorites.ids.length}
				<a href="/mypage/favorites?compare=1">관심 대회에서 추가</a>
			{/if}
		</div>
	</section>
{/if}

{#if rows.length}
	{#snippet checkbox(race: Race)}
		{@const checked = selection.items.some(item => item.race.id === race.id)}
		<label class:trailing={favorites}>
			<input type="checkbox" {checked} aria-label={race.title + ' 비교 선택'}
				disabled={!checked && count >= MAX_COMPARISONS}
				onchange={() => selection.items = toggleRace(selection.items, race)} />
		</label>
	{/snippet}
	<CalendarRaceList showYear {rows} {showSport} panel={!favorites} groupByDate={!favorites} latestFirst={!favorites}
		separateDays={!favorites} action={favorites ? undefined : checkbox} trailingAction={favorites ? checkbox : undefined} />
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
	.selection {
		position: sticky; top: calc(var(--header-height) + 1px); z-index: 10;
		padding: 12px var(--sp-4); border: 1px solid var(--accent-border);
		border-radius: var(--r-panel); background: var(--surface-card); margin-bottom: var(--sp-3);
	}
	.controls, .guide, header { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; }
	.controls strong { font-size: 16px; color: var(--text-strong); }
	a { color: var(--text-accent); font-size: 13px; font-weight: 600; }
	a:hover { text-decoration: underline; }
	.cancel { margin-left: auto; color: var(--text-muted); padding: 6px 0; }
	.guide { margin-top: 6px; font-size: 13px; color: var(--text-muted); justify-content: space-between; gap: 4px; }
	.picks { display: flex; gap: 6px; margin-top: 8px; }
	.picks button {
		display: inline-flex; align-items: center; gap: 6px; min-width: 0; height: 34px;
		padding: 0 10px; color: var(--text-accent); background: var(--accent-tint);
		border-radius: var(--r-2); font-weight: 600; font-size: 13px; cursor: pointer;
	}
	.picks button span:first-child { text-overflow: ellipsis; white-space: nowrap; overflow: hidden; }
	.picks button span:last-child { font-size: 17px; }
	label { display: flex; align-items: center; justify-content: center; width: 44px; min-height: 48px; cursor: pointer; margin-left: -9px; }
	.trailing { flex: none; min-height: 44px; margin: 0; }
	@media (max-width: 700px) {
		.trailing { margin: 3px -8px 0 0; }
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
		position: sticky; top: 0; z-index: 3; background: var(--surface-card);
		justify-content: space-between; padding: 16px 20px; border-bottom: var(--border-hair);
	}
	@media (max-width: 600px) {
		.selection { padding: 10px 12px; }
		.picks button { padding-inline: 7px; gap: 3px; }
		dialog { width: 100vw; max-height: 94dvh; margin-bottom: 0; border-radius: var(--r-panel) var(--r-panel) 0 0; }
		header { padding: 12px 14px; }
	}
</style>
