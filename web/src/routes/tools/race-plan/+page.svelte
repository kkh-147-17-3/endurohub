<script lang="ts">
	import type { Snapshot } from '@sveltejs/kit';
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { fmtTime } from '$lib/tools';
	import type { PageProps } from './$types';
	import { formatDate, formatDateDay } from '$lib/date';
	import { raceCanonicalPath } from '$lib/seo/race-url';
	import Button from '$lib/components/eh/Button.svelte';
	import Select from '$lib/components/eh/Select.svelte';
	import ToolsShell from '$lib/components/arena/ToolsShell.svelte';
	import { filterPlanRaces, planPage } from '$lib/tools/race-plan-picker';

	let { data }: PageProps = $props();
	const goal = $derived(page.state.planGoal);

	function chooseRace(event: MouseEvent & { currentTarget: HTMLAnchorElement }) {
		if (!goal || event.button !== 0 || event.ctrlKey || event.metaKey || event.altKey || event.shiftKey) return;
		event.preventDefault();
		// Keep the goal with this navigation, out of shared URLs and request logs.
		void goto(event.currentTarget.href, { state: { planGoal: goal } });
	}
	let query = $state('');
	let region = $state('');
	let course = $state('');
	let month = $state('');
	let currentPage = $state(1);
	const regions = $derived([...new Set(data.races.map(race => race.region).filter(Boolean))].sort());
	const courses = $derived([...new Set(data.races.flatMap(race => race.courses))].sort());
	const months = $derived([...new Set(data.races.map(race => race.date.slice(5, 7)))].sort());
	const matches = $derived(filterPlanRaces(data.races, { query, region, course, month }));
	const result = $derived(planPage(matches, currentPage, 12));
	const pageNumbers = $derived.by(() => {
		const total = result.pages;
		const cur = result.page;
		if (total <= 7) return Array.from({ length: total }, (_, i) => i + 1);
		const out: Array<number | 'ellipsis'> = [1];
		if (cur > 3) out.push('ellipsis');
		for (let p = Math.max(2, cur - 1); p <= Math.min(total - 1, cur + 1); p++) out.push(p);
		if (cur < total - 2) out.push('ellipsis');
		out.push(total);
		return out;
	});

	export const snapshot: Snapshot<{query: string; region: string; course: string; month: string; currentPage: number}> = {
		capture: () => ({ query, region, course, month, currentPage }),
		restore: (saved) => { ({ query, region, course, month, currentPage } = saved); }
	};
</script>

<svelte:head>
	<title>구간표 만들기 - 엔듀로허브</title>
	<meta name="description" content="참가할 러닝 대회를 선택하고 목표 완주 시간에 맞춰 구간별 예상 통과 시각을 계산하고 공유하세요." />
</svelte:head>

<ToolsShell currentPath="/tools/race-plan">
<div class="v-container picker">
	<div class="eh-page-head">
		{#if goal}
			<p><strong>{goal.km}km {fmtTime(goal.seconds)}</strong> 목표를 같은 거리의 코스에만 적용합니다. 참가할 대회를 선택하세요.</p>
		{:else}
			<p>참가할 대회를 선택하세요. 목표 완주 시간을 입력하면 구간별 예상 통과 시각을 확인하고 공유할 수 있습니다.</p>
		{/if}
	</div>
	{#if data.races.length}
		<div class="eh-panel filter-bar">
			<label class="search-field">
				<span class="sr-only">대회명 또는 지역</span>
				<svg class="search-icon" width="16" height="16" aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="11" cy="11" r="7" /><path d="m20 20-3.5-3.5" /></svg>
				<input type="search" class="eh-input" placeholder="대회명 또는 지역 검색 (예: 한강, 서울)" bind:value={query} oninput={() => currentPage = 1} />
			</label>
			<div class="filters">
				<Select ariaLabel="지역" options={[{value:'',label:'전체 지역'}, ...regions.map(value => ({value,label:value}))]} bind:value={region} onchange={() => currentPage = 1} />
				<Select ariaLabel="코스" options={[{value:'',label:'전체 코스'}, ...courses.map(value => ({value,label:value}))]} bind:value={course} onchange={() => currentPage = 1} />
				<Select ariaLabel="월" options={[{value:'',label:'전체 월'}, ...months.map(value => ({value,label:`${Number(value)}월`}))]} bind:value={month} onchange={() => currentPage = 1} />
			</div>
		</div>
		<div class="list-head">
			<p class="count" role="status">{query || region || course || month ? '검색 결과' : '예정된 마라톤 대회'} <span class="eh-data">{matches.length}개</span></p>
			{#if matches.length}<span class="page-summary eh-data">{result.page}페이지 · {(result.page - 1) * 12 + 1}–{Math.min(result.page * 12, matches.length)} / {matches.length}</span>{/if}
		</div>
		{#if matches.length}
			<ul class="race-grid" data-sveltekit-preload-data="off">
				{#each result.items as race (race.slug)}
					<li>
						<a class="eh-row" href={`${raceCanonicalPath(race.slug)}#pace-plan`} onclick={chooseRace}>
							<div class="where">
								<time class="eh-data" datetime={race.date}>{formatDate(race.date)}</time>
								<span>{formatDateDay(race.date)}{race.region ? ` · ${race.region}` : ''}</span>
							</div>
							<div class="race-info">
								<strong>{race.title}</strong>
								<p>{race.courses.join(' · ')}</p>
							</div>
							<svg width="16" height="16" aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="m9 6 6 6-6 6" /></svg>
						</a>
					</li>
				{/each}
			</ul>
			<div class="eh-panel pager-bar">
				<p class="pager-hint">대회를 선택하면 상세 페이지의 구간표 계산기로 바로 이동합니다.</p>
				{#if result.pages > 1}
					<nav class="pagination" aria-label="대회 목록 페이지">
						<Button size="sm" variant="secondary" disabled={result.page === 1} onclick={() => currentPage = result.page - 1}>이전</Button>
						<div class="page-nums">
							{#each pageNumbers as entry, idx (typeof entry === 'number' ? entry : `e-${idx}`)}
								{#if entry === 'ellipsis'}
									<span class="ellipsis" aria-hidden="true">…</span>
								{:else}
									<button type="button" class="page-num eh-data" class:active={entry === result.page} aria-current={entry === result.page ? 'page' : undefined} onclick={() => currentPage = entry}>{entry}</button>
								{/if}
							{/each}
						</div>
						<Button size="sm" variant="secondary" disabled={result.page === result.pages} onclick={() => currentPage = result.page + 1}>다음</Button>
					</nav>
				{/if}
			</div>
		{:else}
			<div class="empty">
				<p>일치하는 대회가 없습니다. 대회명이나 지역을 다시 확인해 주세요.</p>
				<Button size="sm" variant="secondary" onclick={() => { query = ''; region = ''; course = ''; month = ''; currentPage = 1; }}>전체 대회 보기</Button>
			</div>
		{/if}
	{:else}
		<div class="empty">
			<p>현재 코스 거리가 공개된 러닝 대회가 없습니다.</p>
			<Button href="/tools/pace-calculator" variant="secondary">페이스 계산기 열기</Button>
		</div>
	{/if}
</div>
</ToolsShell>

<style>
	.picker { padding-block: var(--sp-6) var(--sp-12); }
	.filter-bar { display: grid; grid-template-columns: minmax(0, 1.8fr) minmax(0, 1.5fr); gap: var(--sp-3); align-items: center; padding: var(--sp-4); }
	.search-field { position: relative; display: block; min-width: 0; }
	.search-icon { position: absolute; left: 13px; top: 50%; transform: translateY(-50%); color: var(--text-faint); pointer-events: none; }
	.eh-input { width: 100%; min-height: 44px; padding-left: 38px; font-size: var(--text-md); }
	.filters { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: var(--sp-2); }
	.list-head { display: flex; align-items: baseline; justify-content: space-between; gap: var(--sp-3); margin-block: var(--sp-5) var(--sp-3); }
	.count { margin: 0; font-size: var(--text-body-sm); font-weight: 700; color: var(--text-strong); }
	.count span { color: var(--text-accent); }
	.page-summary { font-size: var(--text-caption); color: var(--text-muted); }
	.race-grid { list-style: none; margin: 0; padding: 0; display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: var(--sp-3); }
	li { background: var(--surface-card); border: var(--border-hair); border-radius: var(--r-panel); transition: border-color var(--dur-fast) var(--ease-out); }
	li:hover { border-color: var(--accent-border); }
	.pager-bar {
		display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: var(--sp-3);
		margin-top: var(--sp-4); padding: var(--sp-3) var(--sp-5);
	}
	.pager-hint { margin: 0; font-size: var(--text-caption); color: var(--text-muted); }
	.pagination { display: flex; flex-wrap: wrap; align-items: center; gap: var(--sp-2); }
	.page-nums { display: inline-flex; align-items: center; gap: 4px; }
	.page-num {
		min-width: 34px; height: 34px; padding: 0 8px; border-radius: var(--r-2);
		border: 1px solid transparent; background: transparent; color: var(--text-muted);
		font-size: var(--text-caption); font-weight: 600; cursor: pointer;
	}
	.page-num:hover { background: var(--paper-100); color: var(--text-strong); }
	.page-num.active { background: var(--accent); color: #fff; font-weight: 700; }
	.ellipsis { padding: 0 4px; color: var(--text-muted); font-size: var(--text-caption); }

	li a {
		display: grid; grid-template-columns: 96px minmax(0, 1fr) auto; align-items: center;
		gap: var(--sp-4); padding: var(--sp-4) var(--sp-5); text-decoration: none; overflow-wrap: anywhere;
	}
	.where { display: grid; gap: 2px; }
	time { font-family: var(--font-figures); font-size: 18px; line-height: 1.15; color: var(--text-accent); font-weight: 700; font-variant-numeric: tabular-nums; }
	.where span { font-size: var(--text-xs); color: var(--text-muted); }
	.race-info { min-width: 0; }
	strong { color: var(--text-strong); font-size: 15px; font-weight: var(--w-heading); }
	li p { margin-top: 3px; font-size: var(--text-caption); }
	li p, svg, .empty { color: var(--text-muted); }
	li a:focus-visible strong { color: var(--text-accent); text-decoration: underline; }
	@media (hover: hover) and (pointer: fine) {
		li a:hover strong { color: var(--text-accent); text-decoration: underline; }
	}
	.empty { display: grid; justify-items: center; gap: var(--sp-4); padding: var(--sp-6); text-align: center; }
	@media (max-width: 900px) {
		.filter-bar { grid-template-columns: 1fr; }
	}
	@media (max-width: 768px) {
		.race-grid { grid-template-columns: 1fr; }
		.filters { grid-template-columns: 1fr; }
		.picker { padding-top: var(--sp-5); }
		li a { grid-template-columns: minmax(0, 1fr) auto; gap: var(--sp-1) var(--sp-3); padding: var(--sp-4); }
		.where { display: flex; gap: var(--caption-gap); flex-wrap: wrap; font-size: 13px; }
		svg { grid-column: 2; grid-row: 1 / 3; }
	}
</style>
