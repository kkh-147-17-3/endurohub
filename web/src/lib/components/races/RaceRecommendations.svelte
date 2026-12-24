<script lang="ts">
	import { browser } from '$app/environment';
	import { goto, replaceState } from '$app/navigation';
	import { page } from '$app/state';
	import { FilterChip, Select } from '$lib/components/eh';
	import { track } from '$lib/analytics';
	import { rankFirstCard } from '$lib/first-card';
	import { observeRecommendation } from './observe-recommendation';
	import { raceListFee } from '$lib/arena';
	import { displayCourseName } from '$lib/race-compare';
	import { isCalendarNavigation } from '$lib/calendar-filters';
	import { formatDate, formatDateDay, formatDateShort, kstTodayStr } from '$lib/date';
	import { notify } from '$lib/notify';
	import { raceCanonicalPath, raceCanonicalUrl } from '$lib/seo/race-url';
	import type { Race, RecommendationsResponse } from '$lib/types';

	let { races, strategy, reason = null, nearby = [], region, sportLabel, variant = null, sourceId }: {
		sourceId?: number;
		variant?: 'A' | 'B' | null;
		nearby?: Race[];
		region?: string | null;
		sportLabel?: string;
		races: Race[];
		strategy: RecommendationsResponse['type'] | 'related';
		reason?: RecommendationsResponse['reason'];
	} = $props();

	const related = $derived(strategy === 'related');
	const listId = $props.id();
	const expanded = $derived(page.state.recommendationsExpanded ?? false);

	function toggleList() {
		replaceState('', { ...page.state, recommendationsExpanded: !expanded });
	}
	const local = $derived(nearby.length > 0 && !page.state.allRaceRegions);
	const order = $derived(page.state.raceRecommendationOrder ?? '추천순');
	const base = $derived(local ? nearby : [...nearby, ...races]);
	const ranked = $derived(related && !nearby.length && order === '추천순'
		? rankFirstCard(races, region, kstTodayStr(), variant)
		: { races: base, eligible: false });
	// Expanding keeps the list and its existing exposures. Changing sort or scope starts a new list.
	const experiment = $derived.by(() => {
		if (!browser || !related || !variant || !sourceId || !globalThis.crypto?.randomUUID) return;
		return {
			experiment: 'detail_first_v1', variant, eligible: ranked.eligible,
			scope: local ? 'nearby' : 'all',
			sort: order === '추천순' ? 'recommended' : order === '대회일순' ? 'date' : 'deadline',
			list_id: crypto.randomUUID(), source_id: String(sourceId)
		} as const;
	});
	const candidates = $derived.by(() => {
		if (!related) return races;
		if (order === '추천순') return ranked.races;
		const byDate = (r: Race) => order === '대회일순' ? r.raceDate : r.status === 'registration_open' ? r.registrationEnd : null;
		return [...base].sort((a, b) => (byDate(a) ?? '9999').localeCompare(byDate(b) ?? '9999'));
	});
	const visible = $derived(expanded ? candidates : candidates.slice(0, 3));
	const onlyOpen = $derived(candidates.every(r => r.status === 'registration_open'));
	function changeScope(allRaceRegions: boolean) {
		replaceState('', { ...page.state, allRaceRegions, recommendationsExpanded: false });
	}
	const explanation = $derived.by(() => {
		const sports = visible.some(r => reason?.topSports?.includes(r.sport));
		const regions = visible.some(r => r.region && reason?.topRegions?.includes(r.region));
		if (sports && regions) return '관심 종목과 지역을 반영했어요.';
		if (sports) return '관심 종목을 반영했어요.';
		if (regions) return '관심 지역을 반영했어요.';
		return '';
	});

	function registration(race: Race): string {
		if (race.status === 'registration_open') {
			if (race.daysUntilRegistrationEnd === 0) return '오늘 마감';
			if (race.daysUntilRegistrationEnd === 1) return '내일 마감';
			return race.registrationEnd ? formatDateShort(race.registrationEnd) + ' 마감' : '접수 중';
		}
		return race.registrationStart && race.registrationStart > kstTodayStr()
			? formatDateShort(race.registrationStart) + ' 접수 시작' : '접수 일정 확인 필요';
	}

	function openRace(event: MouseEvent & { currentTarget: HTMLAnchorElement }) {
		if (related || !isCalendarNavigation(event)) return;
		event.preventDefault();
		void goto(event.currentTarget.href, {
			state: { calendarReturn: page.url.pathname + page.url.search, fromRecommendations: true }
		});
	}

	async function share() {
		// Only public details go into the shared text. Never share an account or filter URL.
		const text = visible.map(race => [
			race.title,
			[race.raceDate && formatDate(race.raceDate), race.region].filter(Boolean).join(' '),
			raceCanonicalUrl(page.data.appUrl, race.slug)
		].join('\n')).join('\n\n');
		try {
			const native = typeof navigator.share === 'function';
			if (native) await navigator.share({ title: '함께 참가할 대회', text });
			else {
				await navigator.clipboard.writeText(text);
				notify('대회 목록과 링크를 복사했어요.');
			}
			track('share', {
				method: native ? 'web_share' : 'copy_list', content_type: 'race_recommendations',
				surface: related ? 'detail' : 'home', count: visible.length
			});
		} catch (error) {
			if (!(error instanceof DOMException && error.name === 'AbortError')) {
				notify('목록을 공유하지 못했어요. 잠시 후 다시 시도해 주세요.', 'error');
			}
		}
	}
</script>

{#if candidates.length}
	<section class="eh-panel picks" class:related id={related ? 'related' : 'recommendations'} aria-labelledby={listId + '-heading'}>
		<header>
			<div>
				<h2 id={listId + '-heading'}>{related ? (onlyOpen ? '접수 중인 ' : '') + '다른 ' + sportLabel + ' 대회' : '추천 대회'}</h2>
				{#if explanation}<p>{explanation}</p>{/if}
			</div>
			<button type="button" onclick={share} aria-label={'목록 공유, 대회 ' + visible.length + '개'}>
				<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
					<path d="M12 3v12m-5-7 5-5 5 5M5 12H3v9h18v-9h-2" />
				</svg>
				목록 공유
			</button>
		</header>
		{#if related && nearby.length + races.length > 1}
			<div class="controls">
				{#if nearby.length && races.length}
					<div class="regions" role="group" aria-label="추천 지역">
						<FilterChip selected={local} onclick={() => changeScope(false)}>{region ? region + ' 인근' : '인근'}</FilterChip>
						<FilterChip selected={!local} onclick={() => changeScope(true)}>전국</FilterChip>
					</div>
				{/if}
				<Select ariaLabel="추천 대회 정렬" options={['추천순', '마감 임박순', '대회일순']} value={order}
					onchange={(e) => replaceState('', { ...page.state, raceRecommendationOrder: (e.target as HTMLSelectElement).value })} />
			</div>
		{/if}
		<ul id={listId}>
			{#each visible as race, index (race.id + '-' + index + '-' + (experiment?.list_id ?? ''))}
				{@const open = race.status === 'registration_open'}
				{@const urgent = open && race.daysUntilRegistrationEnd != null && race.daysUntilRegistrationEnd <= 7}
				{@const distances = Array.isArray(race.distances) ? race.distances.map(d => typeof d === 'string' ? d : d?.name).filter(Boolean) : []}
				{@const fee = related ? raceListFee(race) : ''}
				<li>
					<a href={raceCanonicalPath(race.slug)} onclick={openRace}
						use:observeRecommendation={{
							id: race.id, position: index + 1, strategy: nearby.includes(race) ? 'nearby' : strategy,
							context: experiment && {
								...experiment, original_position: base.indexOf(race) + 1,
								days_left: race.daysUntilRegistrationEnd != null && race.daysUntilRegistrationEnd >= 0
									? race.daysUntilRegistrationEnd : undefined
							}
						}}>
						{#if race.raceDate}
							<time class="eh-data" datetime={race.raceDate}>{formatDate(race.raceDate)} ({formatDateDay(race.raceDate)})</time>
						{/if}
						<strong>{race.title}</strong>
						{#if related}
							<span class="meta">
								{#if race.region}<span>{race.region}</span>{/if}
								<span>{distances.map(name => displayCourseName(race.sport, name)).join(' · ')}</span>
							</span>
						{:else}
							<span class="meta">{[race.region, race.sportLabel, ...distances].filter(Boolean).join(' · ')}</span>
						{/if}
						{#if fee}<span class="fee eh-data">참가비 {fee}</span>{/if}
						<span class="signup-date eh-data" class:open class:urgent>{registration(race)}</span>
					</a>
				</li>
			{/each}
		</ul>
		{#if candidates.length > 3}
			<button type="button" class="more" aria-expanded={expanded} aria-controls={listId} onclick={toggleList}>
				{expanded ? '접기' : '대회 ' + (candidates.length - 3) + '개 더 보기'}
			</button>
		{/if}
	</section>
{/if}

<style>
	.picks {
		margin-top: var(--sp-6);
		padding-inline: var(--sp-5);
		scroll-margin-top: calc(var(--header-height) + 80px);
		container-type: inline-size;
	}
	.related { margin-top: 0; }
	.related .meta { display: flex; flex-wrap: wrap; column-gap: var(--sp-3); }
	.related h2 { word-break: keep-all; overflow-wrap: anywhere; }
	.related a { font-size: var(--text-body-sm); }
	.related a time { white-space: nowrap; }
	.related .signup-date { font-size: 13px; }
	.controls, .regions { display: flex; align-items: center; gap: var(--sp-2); flex-wrap: wrap; }
	.controls { margin-bottom: var(--sp-3); }
	.controls :global(.eh-select-wrap) { margin-left: auto; }
	header, button { display: flex; align-items: center; }
	header { justify-content: space-between; gap: 8px; padding-block: 10px; }
	h2 { font-size: var(--text-h3); font-weight: 700; color: var(--text-strong); }
	p { margin-top: 3px; color: var(--text-muted); font-size: 13px; word-break: keep-all; }
	button { gap: 6px; color: var(--text-accent); font-weight: 600; font-size: 13px; min-height: 44px; white-space: nowrap; }
	button:hover { text-decoration: underline; text-underline-offset: 3px; }
	.more { width: 100%; justify-content: center; border-top: var(--border-hair); }
	ul { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); list-style: none; }
	li { border-top: var(--border-hair); min-width: 0; }
	a {
		display: grid; grid-template-columns: 1fr auto; align-content: start; align-items: baseline;
		height: 100%; row-gap: 5px; padding: 16px; font-size: 13px; color: var(--text-muted);
	}
	a:hover { background: var(--bg-section); }
	a:hover strong { color: var(--text-accent); }
	a:focus-visible, button:focus-visible { outline: 2px solid var(--text-accent); outline-offset: -2px; }
	time { font-weight: 600; }
	strong, .meta, .fee { grid-column: 1 / -1; overflow-wrap: anywhere; word-break: keep-all; }
	strong { font-size: 16px; font-weight: 700; line-height: 1.4; color: var(--text-strong); }
	.signup-date { grid-area: 1 / 2; font-weight: 700; white-space: nowrap; }
	.open { color: var(--positive); }
	.urgent { color: var(--caution); }
	@container (min-width: 830px) {
		li:not(:nth-child(3n + 1)) { border-left: var(--border-hair); }
		li:nth-child(3n + 1) a { padding-left: 0; }
		li:nth-child(3n) a { padding-right: 0; }
	}
	@container (max-width: 829.99px) {
		ul { grid-template-columns: minmax(0, 1fr); }
		a { padding: 12px 0; font-size: 12px; row-gap: 4px; }
		strong { font-size: 15px; }
	}
	@media (max-width: 600px) {
		.picks { padding-inline: 14px; }
		p { font-size: 12px; }
	}
</style>
