<script lang="ts">
	let { months, currentYear }: { months: string[]; currentYear?: number } = $props();

	// The calendar links its own year too. The annual page only needs links to other years.
	const years = $derived([...new Set(months.map(month => Number(month.slice(0, 4))))]
		.filter(year => year !== currentYear));
</script>

{#if years.length}
	<nav aria-label="연도별 대회 일정">
		{#each years as year (year)}
			<a href={'/races/year/' + year}>{year}년 전체 일정</a>
		{/each}
	</nav>
{/if}

<style>
	nav { display: flex; flex-wrap: wrap; gap: 0 var(--sp-4); }
	a { display: inline-flex; align-items: center; min-height: 44px; font-size: 14px; font-weight: 600; color: var(--text-accent); text-decoration: none; }
	a:hover, a:focus-visible { text-decoration: underline; }
</style>
