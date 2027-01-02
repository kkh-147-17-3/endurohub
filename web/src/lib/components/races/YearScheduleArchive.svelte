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
	// archive. Cancelled and disputed races are not upcoming options, so list
	// them apart from the confirmed ones and never under a particular month.
	const sections = $derived.by(() => {
		const shown = new Set(visible.map((race) => race.id));
		const others = new Map<number, Race[]>();
		const cancelled: Race[] = [];
		const underReview: Race[] = [];
		for (const [key, races] of Object.entries(racesByMonth)) {
			for (const race of races) {
				if (shown.has(race.id)) continue;
				if (!race.raceDate || race.scheduleUnderReview) underReview.push(race);
				else if (race.status === 'cancelled') cancelled.push(race);
				else {
					const month = Number(key);
					const group = others.get(month);
					if (group) group.push(race);
					else others.set(month, [race]);
				}
			}
		}
		return [
			{ id: 'year-exceptions-title', title: '취소·일정 확인 필요', groups: [
				{ label: '대회 취소', races: cancelled, dated: true },
				{ label: '일정 확인 필요', races: underReview, dated: false }
			].filter(({ races }) => races.length) },
			{ id: 'year-others-title', title: '다른 대회 보기', groups: [...others].sort(([a], [b]) => a - b)
				.map(([month, races]) => ({ label: `${month}월`, races, dated: true })) }
		].filter(({ groups }) => groups.length);
	});
</script>

{#each sections as { id, title, groups } (id)}
	<section class="archive" aria-labelledby={id}>
		<h2 class="eh-h2" {id}>{title}</h2>
		<div class="eh-panel">
			{#each groups as { label, races, dated } (label)}
				<details>
					<summary class="eh-row eh-row--wide">{label} <span>{races.length}개 대회</span></summary>
					<ul>
						{#each races as race (race.id)}
							<li>
								<a class="eh-row eh-row--wide" href={raceCanonicalPath(race.slug)}>
									{#if dated && race.raceDate}<time datetime={race.raceDate}>{formatDateShort(race.raceDate)}</time>{/if}
									{race.title}{!dated && race.status === 'cancelled' && !race.title.includes('취소') ? ' (취소)' : ''}
								</a>
							</li>
						{/each}
					</ul>
				</details>
			{/each}
		</div>
	</section>
{/each}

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
