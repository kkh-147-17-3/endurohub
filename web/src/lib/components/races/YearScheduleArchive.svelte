<script lang="ts">
	import { formatDateShort } from '$lib/date';
	import { calendarPath } from '$lib/seo/calendar-url';
	import { raceCanonicalPath } from '$lib/seo/race-url';
	import type { Race } from '$lib/types';

	let { year, referenceDate, racesByMonth, visible }: {
		year: number;
		referenceDate: string;
		racesByMonth: Record<string, Race[]>;
		visible: Race[];
	} = $props();

	// A race already linked from the main results doesn't need a second link.
	// Keep the calendar shortcut even if the entire month is in those results.
	const months = $derived.by(() => {
		const shown = new Set(visible.map((race) => race.id));
		return Object.entries(racesByMonth)
			.filter(([, races]) => races.length)
			.map(([month, races]) => ({
				month: Number(month),
				others: races.filter((race) => !shown.has(race.id))
			}));
	});
</script>

<section class="archive" aria-labelledby="year-archive-title">
	<h2 class="eh-h2" id="year-archive-title">{year}년 월별 달력</h2>
	<nav aria-labelledby="year-archive-title">
		{#each months as { month } (month)}
			<a href={calendarPath(year, month, referenceDate)}>{month}월</a>
		{/each}
	</nav>
	{#if months.some(({ others }) => others.length)}
		<details class="eh-panel">
			<summary>목록에 없는 다른 대회 보기</summary>
			{#each months as { month, others } (month)}
				{#if others.length}
					<details>
						<summary>{month}월 <span>{others.length}개 대회</span></summary>
						<ul>
							{#each others as race (race.id)}
								<li>
									<a href={raceCanonicalPath(race.slug)}>
										{#if race.scheduleUnderReview}일정 확인 필요
										{:else if race.raceDate}<time datetime={race.raceDate}>{formatDateShort(race.raceDate)}</time>{/if}
										{race.title}
									</a>
								</li>
							{/each}
						</ul>
					</details>
				{/if}
			{/each}
		</details>
	{/if}
</section>

<style>
	.archive { margin-top: var(--sp-6); }
	nav { display: flex; flex-wrap: wrap; gap: var(--sp-1); margin-block: var(--sp-2); }
	a, summary { padding-block: 10px; font-size: 14px; font-weight: 600; color: var(--text-body); }
	nav a { min-width: 44px; text-align: center; color: var(--text-accent); border-radius: var(--r-1); }
	a:hover, summary:hover { color: var(--text-accent); background: var(--bg-section); }
	details { padding-inline: var(--sp-3); }
	details details { border-top: var(--border-hair); }
	summary { cursor: pointer; }
	summary span, time { color: var(--text-muted); font-size: 13px; font-weight: 500; }
	summary span { margin-left: var(--caption-gap); }
	ul { list-style: none; padding: 0; margin: 0; }
	li a { display: flex; gap: var(--sp-3); overflow-wrap: anywhere; }
	time { flex: none; font-variant-numeric: tabular-nums; }
</style>
