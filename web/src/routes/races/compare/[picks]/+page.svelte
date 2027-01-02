<script lang="ts">
	import { afterNavigate, invalidateAll } from '$app/navigation';
	import { trackRaceAction } from '$lib/analytics';
	import { getComparison } from '$lib/components/races/comparison-context';
	import RaceComparisonTable from '$lib/components/races/RaceComparisonTable.svelte';
	import ShareMeta from '$lib/components/ShareMeta.svelte';
	import Button from '$lib/components/eh/Button.svelte';
	import { raceCanonicalPath } from '$lib/seo/race-url';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();
	const selection = getComparison();
	let items = $derived(data.items);
	const complete = $derived(items.length >= 2);
	const summary = $derived(complete
		? items.map(item => item.race.title).join(' / ')
		: '참가하고 싶은 대회의 일정과 코스, 참가비를 나란히 확인하세요.');

	afterNavigate(() => {
		if (!complete) return;
		trackRaceAction('compare_open');
		if (!data.missing && items.every(item => item.course >= 0)) trackRaceAction('compare_received');
	});

	function changeRaces() {
		selection.items = items.map(item => ({ ...item }));
	}

	function changeCourse(id: number, course: number) {
		items = items.map(item => item.race.id === id ? { ...item, course } : item);
	}

	function markSaved(id: number) {
		items = items.map(item => item.race.id === id
			? { ...item, race: { ...item.race, isFavorited: true } }
			: item);
	}
</script>

<svelte:head>
	<title>대회 비교표 - 엔듀로허브</title>
	<meta name="description" content={summary} />
</svelte:head>
<ShareMeta title="대회 비교표" description={summary} image="/images/og-compare.png" imageAlt="대회별 참가 조건 비교" />

<div class="v-container eh-page comparison">
	<header class="eh-page-head">
		<h1 class="eh-h1">대회 비교표</h1>
		{#if complete}
			<Button variant="secondary" size="sm" href="/races?compare=1" onclick={changeRaces}>대회 변경</Button>
		{/if}
	</header>
	{#if complete}
		{#if data.missing}
			<p role="status">삭제되거나 통합된 대회가 있어 남은 두 대회만 표시합니다.</p>
		{/if}
		<div class="panel">
			<RaceComparisonTable {items} oncourse={changeCourse} onsaved={markSaved} />
		</div>
	{:else}
		<div class="panel empty">
			{#if data.problem === 'unavailable'}
				<h2 class="eh-h2">대회 정보를 불러오지 못했습니다.</h2>
				<Button onclick={() => invalidateAll()}>다시 시도</Button>
			{:else}
				<h2 class="eh-h2">{data.problem === 'invalid' ? '비교표 링크를 확인해 주세요.' : '일부 대회가 삭제되거나 통합됐습니다.'}</h2>
				{#if items.length}
					<p>남은 대회에 비교할 대회를 추가해 주세요.</p>
					<a class="remaining" href={raceCanonicalPath(items[0].race.slug)}>{items[0].race.title}</a>
				{:else}
					<p>대회를 2~3개 선택해 새 비교표를 만들 수 있습니다.</p>
				{/if}
				<Button href="/races?compare=1" onclick={changeRaces}>{items.length ? '대회 추가' : '비교할 대회 선택'}</Button>
			{/if}
		</div>
	{/if}
</div>

<style>
	.comparison { max-width: 1000px; }
	header { display: flex; flex-direction: row; align-items: center; justify-content: space-between; gap: 12px; }
	.panel { background: var(--surface-card); border: var(--border-hair); border-radius: var(--r-panel); overflow: hidden; }
	.panel :global(.share) { border-top: none; }
	.empty { padding: 40px 18px; display: grid; justify-items: center; gap: 16px; text-align: center; }
	.remaining { color: var(--text-accent); font-weight: 600; }
	p { color: var(--text-muted); font-size: 14px; }
	[role="status"] { margin-bottom: 12px; }
	@media (max-width: 600px) {
		.panel:not(.empty) { margin-inline: calc(-1 * var(--sp-3)); }
	}
</style>
