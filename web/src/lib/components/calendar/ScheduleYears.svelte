<script lang="ts">
	interface Props {
		months: string[];
		years?: number[];
		currentYear?: number;
	}

	let { months, years = [], currentYear }: Props = $props();

	// Keep links to other years sorted descending (tested by year-schedule.integration.mjs).
	const allYears = $derived(
		[...new Set([...years, ...months.map(month => Number(month.slice(0, 4))), ...(currentYear ? [currentYear] : [])])]
			.filter(y => Number.isInteger(y) && y > 0)
			.sort((a, b) => b - a)
	);
	const hasOtherYears = $derived(allYears.some(y => y !== currentYear));
</script>

{#if hasOtherYears}
	<nav class="year-pills" aria-label="연도별 대회 일정">
		{#each allYears as year (year)}
			{#if year === currentYear}
				<span class="year-pill current eh-data" aria-current="page">{year}</span>
			{:else}
				<a class="year-pill eh-data" href={`/races/year/${year}`}>{year}<span class="sr-only">년 전체 일정</span></a>
			{/if}
		{/each}
	</nav>
{/if}

<style>
	.year-pills {
		display: inline-flex; flex-wrap: wrap; align-items: center; gap: 4px;
		padding: 3px; background: var(--surface-card); border: var(--border-hair); border-radius: var(--r-pill);
	}
	.year-pill {
		display: inline-flex; align-items: center; justify-content: center;
		min-width: 40px; min-height: 40px; padding: 0 11px; border-radius: var(--r-pill);
		font-size: var(--text-caption); font-weight: 700; color: var(--text-muted); text-decoration: none;
	}
	a.year-pill:hover, a.year-pill:focus-visible { color: var(--text-strong); background: var(--paper-100); }
	.year-pill.current { background: var(--accent); color: #fff; }
</style>
