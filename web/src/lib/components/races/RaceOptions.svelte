<script lang="ts">
	import { formatDate, formatDateDay, formatDateShort, kstTodayStr } from '$lib/date';
	import { raceCanonicalPath } from '$lib/seo/race-url';
	import type { Race } from '$lib/types';
	import { observeRecommendation } from './observe-recommendation';

	let { edition, nearby, sportLabel }: {
		edition: Race | null;
		nearby: Race[];
		sportLabel: string;
	} = $props();

	function courseLine(race: Race) {
		const names = Array.isArray(race.distances)
			? race.distances.map(d => typeof d === 'string' ? d : d?.name).filter(Boolean)
			: [];
		return [race.region, ...new Set(names)].filter(Boolean).join(' · ');
	}

	function deadline(race: Race) {
		if (race.daysUntilRegistrationEnd === 0) return '오늘 마감';
		if (race.daysUntilRegistrationEnd === 1) return '내일 마감';
		return race.registrationEnd ? formatDateShort(race.registrationEnd) + ' 마감' : '접수 중';
	}

	function registration(race: Race) {
		if (race.status === 'registration_closed') return '접수 마감';
		if (race.status === 'registration_open') {
			return race.registrationEnd ? '접수 중 · ' + deadline(race) : '접수 중';
		}
		return race.registrationStart && race.registrationStart > kstTodayStr()
			? formatDateShort(race.registrationStart) + ' 접수 시작' : '접수 일정 미정';
	}
</script>

{#snippet dateOf(race: Race)}
	{#if race.raceDate}
		<time datetime={race.raceDate} class="eh-data">{formatDate(race.raceDate)} ({formatDateDay(race.raceDate)})</time>
	{/if}
{/snippet}

<section id="race-options" aria-label="다음 회차와 인근 대회">
	{#if edition}
		<a class="edition" href={raceCanonicalPath(edition.slug)}
			use:observeRecommendation={{ id: edition.id, position: 1, strategy: 'next_edition' }}>
			<h2>다음 회차</h2>
			<span class="registration" class:closed={edition.status === 'registration_closed'}>{registration(edition)}</span>
			<strong>{edition.title}</strong>
			{@render dateOf(edition)}
			<svg aria-hidden="true" width="20" height="20" viewBox="0 0 20 20" fill="none">
				<path d="M3 10h14m-6-6 6 6-6 6" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>
			</svg>
		</a>
	{/if}
	{#if nearby.length}
		<h2 class="alternatives">인근에서 접수 중인 {sportLabel} 대회</h2>
		<ul>
			{#each nearby as race, index (race.id)}
				<li>
					<a class="alternative" href={raceCanonicalPath(race.slug)}
						use:observeRecommendation={{ id: race.id, position: index + 1, strategy: 'nearby' }}>
						{@render dateOf(race)}
						<strong>{race.title}</strong>
						<span class="courses">{courseLine(race)}</span>
						<span class="deadline eh-data" class:urgent={(race.daysUntilRegistrationEnd ?? 99) <= 7}>
							{deadline(race)}
						</span>
					</a>
				</li>
			{/each}
		</ul>
	{/if}
</section>

<style>
	section { margin-top: 18px; container-type: inline-size; color: var(--text-strong); }
	a { display: grid; align-items: baseline; column-gap: 12px; min-height: 44px; font-size: 13px; }
	a:focus-visible { outline: 2px solid var(--text-accent); outline-offset: -2px; }
	a:hover strong { color: var(--text-accent); text-decoration: underline; text-underline-offset: 3px; }
	strong { font-size: 15px; line-height: 1.4; font-weight: 700; word-break: keep-all; overflow-wrap: anywhere; }
	time, .courses { color: var(--text-muted); }
	.edition {
		background: color-mix(in srgb, var(--text-accent) 7%, var(--surface-card));
		border-radius: var(--r-2); padding: 14px 18px; row-gap: 4px;
		grid-template-columns: minmax(0,1fr) auto auto;
		grid-template-areas: 'label state arrow' 'name date arrow';
	}
	.edition h2 { grid-area: label; font-size: 13px; font-weight: 700; color: var(--text-accent); }
	.edition strong { grid-area: name; font-size: 18px; }
	.edition time { grid-area: date; justify-self: end; }
	svg { grid-area: arrow; align-self: center; color: var(--text-accent); }
	.registration { grid-area: state; justify-self: end; font-weight: 700; color: var(--positive); }
	.closed { color: var(--text-muted); }
	.alternatives { font-size: 15px; font-weight: 700; margin: 0 0 8px; }
	.edition + .alternatives { margin-top: 18px; }
	ul { list-style: none; padding: 0; margin: 0; }
	li { border-top: var(--border-hair); }
	.alternative {
		padding-block: 12px; grid-template-columns: 124px minmax(0, 1.4fr) minmax(0, 1fr) 90px;
		row-gap: 3px;
	}
	.courses { overflow-wrap: anywhere; }
	.deadline { color: var(--positive); font-weight: 700; justify-self: end; }
	.urgent { color: var(--caution); }
	@container (max-width: 720px) {
		.edition { grid-template-columns: minmax(0, 1fr) auto; padding: 12px 14px;
			grid-template-areas: 'label state' 'name name' 'date arrow'; }
		.edition strong { font-size: 17px; }
		.edition time { justify-self: start; }
		svg { justify-self: end; }
		a { font-size: 12px; }
		.alternative { grid-template-columns: minmax(0,1fr) auto; padding-block: 10px; }
		.alternative strong, .courses { grid-column: 1/-1; }
		.deadline { grid-area: 1 / 2; }
	}
</style>
