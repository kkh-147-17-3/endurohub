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

	function registrationStatus(race: Race) {
		const today = kstTodayStr();
		if (race.status === 'registration_closed' || (race.registrationEnd && race.registrationEnd < today)) {
			return { label: '접수 마감', showEntry: false };
		}
		if (race.registrationStart && race.registrationStart > today) {
			return { label: '접수 예정', showEntry: true };
		}
		if (race.status !== 'registration_open') return { label: '접수 일정 확인 필요', showEntry: false };
		const soon = race.daysUntilRegistrationEnd === 0 || race.daysUntilRegistrationEnd === 1;
		return { label: soon ? deadline(race) : '접수 중', showEntry: true };
	}
</script>

{#snippet dateOf(race: Race)}
	{#if race.raceDate}
		<time datetime={race.raceDate} class="eh-data">{formatDate(race.raceDate)} ({formatDateDay(race.raceDate)})</time>
	{/if}
{/snippet}

<section id="race-options" aria-label="다음 회차와 인근 대회">
	{#if edition}
		{@const status = registrationStatus(edition)}
		{@const start = edition.registrationStart}
		{@const end = edition.registrationEnd}
		<a class="edition" href={raceCanonicalPath(edition.slug)}
			use:observeRecommendation={{ id: edition.id, position: 1, strategy: 'next_edition' }}>
			<h2>다음 회차</h2>
			<span class="registration" class:muted={!status.showEntry}>{status.label}</span>
			<strong>{edition.title}</strong>
			<div class="schedule">
				<span>대회일 {@render dateOf(edition)}</span>
				{#if start || end}
					<span>접수{start && end ? ' 기간' : start ? ' 시작일' : ' 마감일'}
						{#if start}<time class="eh-data" datetime={start}>{formatDate(start)}</time>{/if}
						{#if start && end} ~ {/if}
						{#if end}<time class="eh-data" datetime={end}>{start?.slice(0, 4) === end.slice(0, 4) ? formatDateShort(end) : formatDate(end)}</time>{/if}
					</span>
				{/if}
			</div>
			<span class="edition-action">
				{status.showEntry ? '접수 안내 보기' : '대회 정보 보기'}
				<svg aria-hidden="true" width="17" height="17" viewBox="0 0 20 20" fill="none">
					<path d="M3 10h14m-6-6 6 6-6 6" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>
				</svg>
			</span>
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
		background: var(--accent-tint); padding: var(--sp-4) var(--sp-5);
		border-radius: var(--r-2); border: 1px solid var(--accent-border); row-gap: var(--sp-1);
		grid-template-columns: auto minmax(0, 1fr) auto;
		grid-template-areas: 'label state action' 'name name action' 'dates dates action';
	}
	.edition h2 { grid-area: label; font-size: 13px; font-weight: 700; color: var(--text-accent); }
	.edition strong { grid-area: name; font-size: 18px; }
	.schedule { grid-area: dates; display: flex; flex-wrap: wrap; gap: 2px var(--sp-4); color: var(--text-muted); }
	.schedule time { color: var(--text-strong); font-weight: 600; }
	.schedule span { overflow-wrap: anywhere; }
	.edition-action {
		grid-area: action; display: inline-flex; gap: var(--sp-1); align-items: center;
		font-weight: 700; align-self: center; color: var(--text-accent); font-size: 14px;
	}
	.registration { grid-area: state; font-weight: 700; color: var(--text-strong); }
	.muted { color: var(--text-muted); }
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
		.edition { grid-template-columns: minmax(0, 1fr) auto; padding: var(--sp-3) var(--sp-4);
			grid-template-areas: 'label state' 'name name' 'dates dates' 'action action'; }
		.edition strong { font-size: 17px; }
		.schedule { flex-direction: column; font-size: 13px; }
		.edition-action { justify-self: end; margin-top: var(--sp-1); }
		a { font-size: 12px; }
		.alternative { grid-template-columns: minmax(0,1fr) auto; padding-block: 10px; }
		.alternative strong, .courses { grid-column: 1/-1; }
		.deadline { grid-area: 1 / 2; }
	}
</style>
