<script lang="ts">
	import { formatDateShort } from '$lib/date';
	import { raceCanonicalPath } from '$lib/seo/race-url';
	import type { Race } from '$lib/types';

	interface Props {
		racesByMonth: Record<string, Race[]>;
		visible: Race[];
	}

	let { racesByMonth, visible }: Props = $props();

	// Preserve each detail link exactly once across the active tab and the
	// archive. Do not assign a disputed schedule to a particular month.
	const groups = $derived.by(() => {
		const shown = new Set(visible.map((race) => race.id));
		const others = new Map<number, Race[]>();
		for (const [key, races] of Object.entries(racesByMonth)) {
			for (const race of races) {
				if (shown.has(race.id)) continue;
				const month = race.scheduleUnderReview || !race.raceDate ? 0 : Number(key);
				const group = others.get(month);
				if (group) group.push(race);
				else others.set(month, [race]);
			}
		}
		return [...others].sort(([a], [b]) => (a || 13) - (b || 13));
	});
</script>

{#if groups.length}
	<section class="archive" aria-labelledby="year-others-title">
		<h2 class="eh-h2" id="year-others-title">다른 대회 보기</h2>
		<div class="eh-panel">
			{#each groups as [month, others] (month)}
				<details>
					<summary class="eh-row eh-row--wide">{month ? `${month}월` : '일정 확인 필요'} <span>{others.length}개 대회</span></summary>
					<ul>
						{#each others as race (race.id)}
							<li>
								<a class="eh-row eh-row--wide" href={raceCanonicalPath(race.slug)}>
									{#if month && race.raceDate}<time datetime={race.raceDate}>{formatDateShort(race.raceDate)}</time>{/if}
									{race.title}{race.status === 'cancelled' && !race.title.includes('취소') ? ' (취소)' : ''}
								</a>
							</li>
						{/each}
					</ul>
				</details>
			{/each}
		</div>
	</section>
{/if}

<style>
	.archive { margin-top: var(--sp-6); }
	.eh-panel { margin-top: var(--sp-2); padding-inline: var(--sp-3); }
	a, summary { padding-block: 12px; font-size: 14px; font-weight: 600; color: var(--text-body); }
	@media (hover: hover) and (pointer: fine) {
		a:hover, summary:hover { color: var(--text-accent); }
	}
	details + details { border-top: var(--border-hair); }
	summary { cursor: pointer; }
	summary span, time { color: var(--text-muted); font-size: 13px; font-weight: 500; }
	summary span { margin-left: var(--caption-gap); }
	ul { list-style: none; padding: 0; margin: 0; }
	li a { display: flex; gap: var(--sp-3); overflow-wrap: anywhere; }
	time { flex: none; font-variant-numeric: tabular-nums; }
</style>
