<script lang="ts">
	import { invalidate } from '$app/navigation';
	import { track } from '$lib/analytics';
	import { kstTodayStr, formatDateShort } from '$lib/date';
	import { raceCanonicalPath } from '$lib/seo/race-url';
	import { registrationRows, type RegistrationFeed } from '$lib/registration-feed';

	let { feed }: { feed: RegistrationFeed | null } = $props();
	let today = $state(kstTodayStr());
	const rows = $derived(registrationRows(feed, today));
	const listId = $props.id();
	let expanded = $state(false);

	$effect(() => {
		const tomorrow = Date.parse(today + 'T00:00:00+09:00') + 86_400_000;
		const timer = setTimeout(() => {
			today = kstTodayStr();
			void invalidate('home:registrations');
		}, Math.max(0, tomorrow - Date.now()) + 50);
		return () => clearTimeout(timer);
	});
</script>

{#if rows.length}
	<section aria-label="이번 주 접수 일정" class="schedule">
		<div class="heading">
			<h2>접수 일정</h2>
			{#if rows.length > 2}
				<button type="button" aria-controls={listId} aria-expanded={expanded} onclick={() => expanded = !expanded}>
					{expanded ? '접기' : '7일 일정 더 보기'}
					<svg class:expanded width="14" height="14" viewBox="0 0 16 16" aria-hidden="true"><path d="M3 6l5 5 5-5" fill="none" stroke="currentColor" stroke-width="1.5" /></svg>
				</button>
			{/if}
		</div>
		<ul id={listId}>
			{#each rows.slice(0, expanded ? rows.length : 2) as { race, day, action } (day + '-' + race.id)}
				<li>
					<a class="eh-row eh-row--wide" href={raceCanonicalPath(race.slug)}
						onclick={() => track('registration_schedule_click', { action, today: day === today })}>
						<time datetime={day} class:today={day === today} class="eh-data">
							{day === today ? '오늘' : formatDateShort(day)} {action}
						</time>
						<strong title={race.title}>{race.title}</strong>
						{#if race.region}<span>{race.region}</span>{/if}
					</a>
				</li>
			{/each}
		</ul>
	</section>
{/if}

<style>
	.schedule { padding: 0 var(--sp-4) var(--sp-2); background: var(--bg-section); border-radius: var(--r-panel); }
	.heading, a, button { display: flex; align-items: center; }
	.heading { justify-content: space-between; min-height: 40px; border-bottom: var(--border-hair); }
	h2 { font-size: 15px; font-weight: 750; color: var(--text-strong); }
	button { gap: 4px; min-height: 40px; font-size: 13px; color: var(--text-accent); cursor: pointer; font-weight: 650; }
	.expanded { transform: rotate(180deg); }
	ul { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); column-gap: var(--sp-6); }
	li { min-width: 0; }
	a { min-height: 44px; gap: var(--sp-3); text-decoration: none; font-size: 13px; color: var(--text-muted); }
	time, span { white-space: nowrap; }
	time { font-weight: 650; }
	.today { color: var(--text-accent); }
	strong { flex: 1; min-width: 0; color: var(--text-strong); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: 14px; }
	@media (hover: hover) and (pointer: fine) {
		a:hover strong, button:hover { text-decoration: underline; text-underline-offset: 3px; }
	}
	@media (max-width: 720px) {
		.schedule { padding-inline: var(--sp-3); }
		.schedule:has(li:only-child) {
			display: grid; grid-template-columns: auto minmax(0, 1fr); gap: var(--sp-3); padding-bottom: 0;
		}
		.schedule:has(li:only-child) .heading { border: none; }
		ul { grid-template-columns: minmax(0, 1fr); }
		a { gap: var(--sp-2); }
	}
</style>
