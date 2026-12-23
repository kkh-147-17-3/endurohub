<script lang="ts">
	import type { Snippet } from 'svelte';
	import type { Race } from '$lib/types';
	import { formatDate, formatDateDay, formatDateShort, kstTodayStr } from '$lib/date';
	import { canRegister, isRegion } from '$lib/calendar-filters';
	import { sportLabels } from '$lib/race';
	import { arenaFeeRange, arenaFeeShort } from '$lib/arena';
	import { dsBadgeStatus, type DsBadgeStatus } from '$lib/components/eh/meta';
	import { raceCanonicalPath } from '$lib/seo/race-url';
	import Badge from '$lib/components/eh/Badge.svelte';

	let {
		rows,
		noHead = false,
		groupByDate = true,
		latestFirst = false,
		separateDays = false,
		showYear = false,
		hideSingleCount = false,
		panel = true,
		showSport = true,
		showRegistrationStatus = true,
		jumpDay,
		action,
		onraceclick
	}: {
		rows: Race[];
		noHead?: boolean;
		groupByDate?: boolean;
		latestFirst?: boolean;
		separateDays?: boolean;
		showYear?: boolean;
		hideSingleCount?: boolean;
		panel?: boolean;
		showSport?: boolean;
		showRegistrationStatus?: boolean;
		jumpDay?: number;
		action?: Snippet<[Race]>;
		onraceclick?: (event: MouseEvent & { currentTarget: HTMLAnchorElement }) => void;
	} = $props();

	const today = kstTodayStr();
	const listId = $props.id();
	const grouped = $derived(groupByDate && !noHead);
	const dateGroups = $derived.by(() => {
		const groups = new Map<string, Race[]>();
		for (const race of rows) {
			const date = race.scheduleUnderReview ? '' : race.raceDate ?? '';
			const group = groups.get(date);
			if (group) group.push(race);
			else groups.set(date, [race]);
		}
		return [...groups].sort(([left], [right]) => {
			if (!left) return right ? 1 : 0;
			if (!right) return -1;
			return latestFirst ? right.localeCompare(left) : left.localeCompare(right);
		});
	});

	function distanceLabel(race: Race): string {
		const labels = (race.distances ?? []).map((distance) => {
			if (distance.name?.trim()) return distance.name.trim();
			if (distance.distanceMeter != null && distance.distanceMeter > 0) {
				return Number((distance.distanceMeter / 1000).toFixed(4)) + 'km';
			}
			return '';
		}).filter(Boolean);
		return [...new Set(labels)].join(' · ');
	}

	function feeLabel(race: Race): string {
		const { min, max } = arenaFeeRange(race);
		if (race.distances?.some((distance) => distance.fee === 0)) {
			return max != null ? '무료~' + arenaFeeShort(max) : '무료';
		}
		if (min == null) return '';
		return arenaFeeShort(min) + (max != null && max > min ? '~' : '');
	}

	function badge(race: Race): { status: DsBadgeStatus; label: string } {
		if (race.status === 'cancelled') return { status: 'cancelled', label: '대회 취소' };
		if (race.scheduleUnderReview) return { status: 'closing', label: '정보 확인 필요' };
		if (race.status === 'finished') return { status: 'closed', label: '종료' };
		if (race.raceDate && race.raceDate < today && race.raceEndDate && race.raceEndDate >= today) {
			return { status: 'live', label: '대회 진행 중' };
		}
		if (race.raceDate === today && (race.status === 'registration_open' || race.status === 'upcoming')) {
			return { status: 'live', label: '오늘 개최' };
		}
		const status = dsBadgeStatus(race.status, race.daysUntilRegistrationEnd);
		const labels: Partial<Record<DsBadgeStatus, string>> = {
			open: '접수 중',
			closing: '마감 임박',
			upcoming: '접수 예정',
			closed: '접수 마감'
		};
		return { status, label: labels[status] ?? race.statusLabel };
	}
</script>

{#snippet raceRows(items: Race[], showDate: boolean)}
	<ul class="rows" class:eh-panel={grouped && separateDays}>
		{#each items as race (race.id)}
			{@const registration = badge(race)}
			{@const details = [
				!race.scheduleUnderReview && isRegion(race.region) ? race.region : '',
				showSport ? sportLabels[race.sport] ?? race.sportLabel : '',
				race.scheduleUnderReview ? '' : distanceLabel(race)
			].filter(Boolean)}
			{@const fee = race.scheduleUnderReview || race.status === 'cancelled' ? '' : feeLabel(race)}
			{@const deadline = canRegister(race) ? race.daysUntilRegistrationEnd : null}
			<li class:selectable={!!action}>
				{@render action?.(race)}
				<a class="race-row" href={raceCanonicalPath(race.slug)} onclick={onraceclick}>
					<span class="row-copy" class:row-copy--dated={showDate}>
						{#if showDate}
							{#if race.raceDate && !race.scheduleUnderReview}
								<time class="row-date eh-data" datetime={race.raceDate}>{formatDateShort(race.raceDate)}</time>
							{:else}
								<span class="row-date row-date--unknown">미정</span>
							{/if}
						{/if}
						<span class="row-name">{race.title}</span>
						{#if showDate && race.raceDate && !race.scheduleUnderReview}
							<span class="row-weekday">{formatDateDay(race.raceDate)}</span>
						{/if}
						{#if !race.scheduleUnderReview && race.raceDate && race.raceEndDate && race.raceEndDate > race.raceDate}
							<span class="row-details"><time datetime={race.raceEndDate}>{formatDate(race.raceEndDate)}</time>까지</span>
						{/if}
						{#if details.length}
							<span class="row-details">{details.join(' · ')}</span>
						{/if}
						{#if fee}
							<span class="row-details row-fee">참가비 {fee}{#if race.minimumCondition} ({race.minimumCondition}){/if}</span>
						{/if}
					</span>
					{#if showRegistrationStatus || registration.status !== 'open' || (deadline != null && deadline >= 0)}
						<span class="row-status">
							{#if showRegistrationStatus || registration.status !== 'open'}
								<Badge status={registration.status}>{registration.label}</Badge>
							{/if}
							{#if deadline != null && deadline >= 0}
								<span class="row-deadline eh-data">{deadline === 0 ? '오늘 마감' : '마감 D-' + deadline}</span>
							{/if}
						</span>
					{/if}
				</a>
			</li>
		{/each}
	</ul>
{/snippet}

{#if grouped}
	<div class="race-list" class:eh-panel={!separateDays} class:separate-days={separateDays}>
		{#each dateGroups as [date, races], index (date)}
			{@const target = jumpDay !== undefined && Number(date.slice(-2)) === jumpDay}
			<section class="day-group" aria-labelledby={listId + '-' + (date || 'undated')}
				id={target ? 'calendar-list-day' : undefined} tabindex="-1">
				<div class="day-heading">
					<h3 id={listId + '-' + (date || 'undated')}>
						{#if date}
							<time class="eh-data" datetime={date}>{showYear ? formatDate(date) : formatDateShort(date)} <span>{formatDateDay(date)}요일</span></time>
						{:else}일정 확인 필요{/if}
					</h3>
					{#if !hideSingleCount || races.length > 1}<span class="day-count eh-data">{races.length}개 대회</span>{/if}
					{#if target && index > 0}<a class="list-start" href="#calendar-list">월 처음으로</a>{/if}
				</div>
				{@render raceRows(races, false)}
			</section>
		{/each}
	</div>
{:else if noHead}
	{@render raceRows(rows, false)}
{:else if panel}
	<div class="eh-panel race-list">
		{@render raceRows(rows, true)}
	</div>
{:else}
	{@render raceRows(rows, true)}
{/if}

<style>
	.race-list.eh-panel, .rows.eh-panel { padding-inline: var(--sp-4); }
	.day-group { scroll-margin-top: calc(var(--header-height) + 12px); }
	.list-start { color: var(--text-accent); font-size: 13px; font-weight: 700; margin-left: auto; padding-block: 11px; margin-block: -11px; }
	.rows { margin: 0; padding: 0; list-style: none; }
	.rows li + li,
	.race-list.eh-panel .day-group + .day-group { border-top: var(--border-hair); }
	.day-heading {
		display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: var(--caption-gap);
		padding-block: 11px 8px; border-bottom: var(--border-hair);
	}
	.day-heading h3 { font-size: 17px; color: var(--text-strong); font-weight: 700; }
	.day-heading h3 span, .day-count { color: var(--text-muted); font-size: 12px; font-weight: 600; }
	.separate-days { display: grid; grid-template-columns: minmax(0, 1fr); gap: var(--sp-5); }
	.separate-days .day-heading { padding-block: 0 var(--sp-2); border-bottom: 0; }
	.separate-days .day-heading h3 { line-height: 1.4; }
	.separate-days .day-heading h3 span { font-size: var(--text-caption); color: var(--text-body); }
	.selectable { display: grid; grid-template-columns: auto minmax(0, 1fr); align-items: center; }
	.race-row {
		display: flex; align-items: center; gap: var(--sp-2); min-height: 52px;
		margin-inline: calc(-1 * var(--sp-2)); padding: 10px var(--sp-2);
		border-radius: var(--r-2); color: var(--text-muted); text-decoration: none;
	}
	.selectable .race-row { margin-inline-start: 0; }
	@media (hover: hover) and (pointer: fine) {
		.race-row:hover { background: var(--paper-100); }
		.race-row:hover .row-name { color: var(--text-accent); }
	}
	.row-copy {
		flex: 1; min-width: 0; display: grid; grid-template-columns: minmax(0, 1fr);
		align-items: baseline; column-gap: var(--sp-2); row-gap: var(--sp-1); overflow-wrap: anywhere;
	}
	.row-copy--dated { grid-template-columns: minmax(40px, max-content) minmax(0, 1fr); }
	.row-copy--dated > :is(.row-name, .row-details) { grid-column: 2; }
	.row-date, .row-name { grid-row: 1; color: var(--text-strong); font-size: 15px; font-weight: 700; line-height: 1.35; }
	.row-date, .row-weekday { grid-column: 1; white-space: nowrap; }
	.row-date--unknown, .row-weekday, .row-details { color: var(--text-muted); font-size: 12px; line-height: 1.4; }
	.row-weekday { grid-row: 2; }
	.row-fee { font-variant-numeric: tabular-nums; }
	.row-status { flex: none; display: grid; justify-items: end; gap: 4px; }
	.row-status :global(.eh-badge) { height: auto; min-height: 22px; padding-inline: 6px; font-size: 11px; }
	.row-deadline { color: var(--text-accent); font-size: 11px; }
	@media (max-width: 480px) {
		.race-list.eh-panel, .rows.eh-panel { padding-inline: 14px; }
		.row-copy { column-gap: 6px; }
		.row-copy--dated { grid-template-columns: minmax(36px, max-content) minmax(0, 1fr); }
		.race-row { gap: 6px; }
	}
</style>
