<script lang="ts">
	import type { Snapshot } from '@sveltejs/kit';
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { fmtTime } from '$lib/tools';
	import type { PageProps } from './$types';
	import { formatDate, formatDateDay } from '$lib/date';
	import { raceCanonicalPath } from '$lib/seo/race-url';
	import Button from '$lib/components/eh/Button.svelte';

	let { data }: PageProps = $props();
	const goal = $derived(page.state.planGoal);

	function chooseRace(event: MouseEvent & { currentTarget: HTMLAnchorElement }) {
		if (!goal || event.button !== 0 || event.ctrlKey || event.metaKey || event.altKey || event.shiftKey) return;
		event.preventDefault();
		// Keep the goal with this navigation, out of shared URLs and request logs.
		void goto(event.currentTarget.href, { state: { planGoal: goal } });
	}
	let query = $state('');
	const normalize = (value: string) => value.toLowerCase().replace(/\s+/g, '');
	const keyword = $derived(normalize(query));
	const matches = $derived(data.races.filter(race =>
		normalize(race.title).includes(keyword) || normalize(race.region).includes(keyword)
	));

	export const snapshot: Snapshot<string> = {
		capture: () => query,
		restore: (saved) => { query = saved; }
	};
</script>

<svelte:head>
	<title>구간표 만들기 — endurohub</title>
	<meta name="description" content="참가할 러닝 대회를 선택하고 목표 완주 시간에 맞춰 구간별 예상 통과 시각을 계산하고 공유하세요." />
</svelte:head>

<div class="v-container picker">
	<div class="eh-page-head">
		<a href="/tools" class="back">‹ 러닝 도구</a>
		<h1 class="eh-h1">구간표 만들기</h1>
		{#if goal}
			<p><strong>{goal.km}km {fmtTime(goal.seconds)}</strong> 목표를 같은 거리의 코스에만 적용합니다. 참가할 대회를 선택하세요.</p>
		{:else}
			<p>참가할 대회를 선택하세요. 목표 완주 시간을 입력하면 구간별 예상 통과 시각을 확인하고 공유할 수 있어요.</p>
		{/if}
	</div>
	{#if data.races.length}
		<label class="eh-field">
			<span class="eh-field__label">대회명 또는 지역</span>
			<input type="search" class="eh-input" placeholder="예) 한강, 서울" bind:value={query} />
		</label>
		<p class="count" role="status">{keyword ? '검색 결과' : '예정된 러닝 대회'} {matches.length}개</p>
		{#if matches.length}
			<ul class="eh-panel" data-sveltekit-preload-data="off">
				{#each matches as race (race.slug)}
					<li>
						<a class="eh-row" href={raceCanonicalPath(race.slug) + '#pace-plan'} onclick={chooseRace}>
							<div class="where">
								<time datetime={race.date}>{formatDate(race.date)} ({formatDateDay(race.date)})</time>
								{#if race.region}<span>{race.region}</span>{/if}
							</div>
							<div>
								<strong>{race.title}</strong>
								<p>{race.courses.join(' · ')}</p>
							</div>
							<svg width="18" height="18" aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="m9 6 6 6-6 6" /></svg>
						</a>
					</li>
				{/each}
			</ul>
		{:else}
			<div class="empty">
				<p>일치하는 대회가 없어요. 대회명이나 지역을 다시 확인해 주세요.</p>
				<Button size="sm" variant="secondary" onclick={() => { query = ''; }}>전체 대회 보기</Button>
			</div>
		{/if}
	{:else}
		<div class="empty">
			<p>현재 코스 거리가 공개된 러닝 대회가 없어요.</p>
			<Button href="/tools/pace-calculator" variant="secondary">페이스 계산기 열기</Button>
		</div>
	{/if}
</div>

<style>
	.picker { max-width: 820px; padding-block: var(--sp-8) var(--sp-12); }
	.back { width: fit-content; color: var(--text-accent); font-size: 13px; font-weight: 700; }
	.eh-field { display: grid; gap: var(--field-gap); }
	.eh-input { width: 100%; min-height: 46px; font-size: 16px; }
	.count { margin-block: var(--sp-5) var(--sp-2); font-size: 14px; font-weight: 700; }
	ul { list-style: none; padding: 0; }
	li + li { border-top: var(--border-hair); }
	li a {
		display: grid; grid-template-columns: 150px minmax(0, 1fr) auto; align-items: center;
		gap: var(--sp-4); padding: var(--sp-4) var(--sp-5); text-decoration: none; overflow-wrap: anywhere;
	}
	.where { display: grid; gap: var(--value-gap); font-size: 14px; }
	time { color: var(--text-accent); font-weight: 700; }
	strong { color: var(--text-strong); font-size: 16px; }
	li p { margin-top: var(--value-gap); font-size: 14px; }
	li p, .where span, svg, .empty { color: var(--text-muted); }
	li a:focus-visible strong { color: var(--text-accent); text-decoration: underline; }
	@media (hover: hover) and (pointer: fine) {
		li a:hover strong { color: var(--text-accent); text-decoration: underline; }
	}
	.empty { display: grid; justify-items: center; gap: var(--sp-4); padding: var(--sp-6); text-align: center; }
	@media (max-width: 600px) {
		.picker { padding-top: var(--sp-5); }
		li a { grid-template-columns: minmax(0, 1fr) auto; gap: var(--sp-1) var(--sp-3); padding: var(--sp-4); }
		.where { display: flex; gap: var(--caption-gap); flex-wrap: wrap; font-size: 13px; }
		svg { grid-column: 2; grid-row: 1 / 3; }
	}
</style>
