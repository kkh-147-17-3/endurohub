<script lang="ts">
	import type { Snippet } from 'svelte';
	import type { Race } from '$lib/types';
	import { formatDate, formatDateDay, formatDateShort, kstTodayStr } from '$lib/date';
	import { canRegister, isRegion } from '$lib/calendar-filters';
	import { showTrailDateGuide, sportLabels } from '$lib/race';
	import { raceListFee } from '$lib/arena';
	import { dsBadgeStatus, type DsBadgeStatus } from '$lib/components/eh/meta';
	import { raceCanonicalPath } from '$lib/seo/race-url';
	import Badge from '$lib/components/eh/Badge.svelte';

	interface Props {
		rows: Race[];
		noHead?: boolean;
		groupByDate?: boolean;
		latestFirst?: boolean;
		byDeadline?: boolean;
		compareStarts?: boolean;
		separateDays?: boolean;
		showYear?: boolean;
		compactYear?: boolean;
		hideSingleCount?: boolean;
		inlineSingleDates?: boolean;
		panel?: boolean;
		showSport?: boolean;
		showRegistrationStatus?: boolean;
		tabular?: boolean;
		narrowFallback?: boolean;
		jumpDay?: number;
		action?: Snippet<[Race]>;
		trailingAction?: Snippet<[Race]>;
		onraceclick?: (event: MouseEvent & { currentTarget: HTMLAnchorElement }) => void;
	}

	let {
		rows,
		noHead = false,
		groupByDate = true,
		latestFirst = false,
		byDeadline = false,
		compareStarts = false,
		separateDays = false,
		showYear = false,
		compactYear = false,
		hideSingleCount = false,
		inlineSingleDates = false,
		panel = true,
		showSport = true,
		showRegistrationStatus = true,
		tabular = false,
		narrowFallback = false,
		jumpDay,
		action,
		trailingAction,
		onraceclick
	}: Props = $props();

	const today = kstTodayStr();
	const listId = $props.id();
	const grouped = $derived(groupByDate && !noHead);
	const dateGroups = $derived.by(() => {
		const groups = new Map<string, Race[]>();
		for (const race of rows) {
			const key = byDeadline ? race.registrationEnd : race.raceDate;
			const date = race.scheduleUnderReview || (byDeadline && !canRegister(race)) ? '' : key ?? '';
			const group = groups.get(date);
			if (group) group.push(race);
			else groups.set(date, [race]);
		}
		const ordered = [...groups].sort(([left], [right]) => {
			if (!left) return right ? 1 : 0;
			if (!right) return -1;
			return latestFirst ? right.localeCompare(left) : left.localeCompare(right);
		});

		// Single dates share a chronological list until a date needs its own heading.
		const sections: { date: string; races: Race[]; inline: boolean }[] = [];
		for (const [date, races] of ordered) {
			const inline = inlineSingleDates && !!date && races.length === 1;
			const previous = sections.at(-1);
			if (inline && previous?.inline) previous.races.push(races[0]);
			else sections.push({ date, races, inline });
		}
		return sections;
	});

	function scheduled(race: Race): boolean {
		return !!race.raceDate && !race.scheduleUnderReview && race.status !== 'cancelled';
	}

	function startLabel(value?: string | null) {
		return value?.trim().match(/^((?:[01]\d|2[0-3]):[0-5]\d)(?::00)?$/)?.[1];
	}

	// Never promote a meeting time, a wave or a multi-day event's first start to a common start.
	function sharedStart(race: Race): string | null {
		if (!scheduled(race) || race.startTimeReview || race.periodRace ||
			(race.raceEndDate && race.raceEndDate !== race.raceDate)) return null;
		const time = startLabel(race.startTime);
		if (!time) return null;
		const courses = race.publishedCourses ?? race.distances ?? [];
		if (courses.some(course => course.selectableDays?.length || course.waves?.length ||
			(course.startTime && startLabel(course.startTime) !== time))) return null;
		return time;
	}

	function distanceLabel(race: Race): string {
		const labels = (race.distances ?? []).map((distance) => {
			const name = distance.name?.trim();
			if (name) {
				return race.sport === 'swimming' || race.sport === 'cycling'
					? name.replace(/^(\d+(?:\.\d+)?)\s*km?$/i, '$1km')
					: name;
			}
			if (distance.distanceMeter != null && distance.distanceMeter > 0) {
				return `${Number((distance.distanceMeter / 1000).toFixed(4))}km`;
			}
			return '';
		}).filter(Boolean);
		return [...new Set(labels)].join(' · ');
	}

	function badge(race: Race): { status: DsBadgeStatus; label: string } {
		if (race.status === 'cancelled') return { status: 'cancelled', label: '대회 취소' };
		if (race.scheduleUnderReview) return { status: 'closing', label: '정보 확인 필요' };
		if (race.status === 'finished') return { status: 'finished', label: '대회 종료' };
		if (race.registrationReview) return { status: 'closing', label: '접수 확인 필요' };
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
	{@const fullDate = (showDate || tabular) && showYear}
	{@const shortDate = showDate && !showYear}
	{@const showStarts = compareStarts && items.filter(scheduled).length > 1}
	<ul class="rows" class:table-mode={tabular} class:narrow-fallback={narrowFallback} class:agenda={fullDate && !grouped} class:eh-panel={grouped && separateDays}>
		{#each items as race (race.id)}
			{@const registration = badge(race)}
			{@const start = showStarts || tabular ? sharedStart(race) : null}
			{@const details = [
				!race.scheduleUnderReview && isRegion(race.region) ? race.region : '',
				showSport ? sportLabels[race.sport] ?? race.sportLabel : '',
				race.scheduleUnderReview ? '' : distanceLabel(race)
			].filter(Boolean)}
			{@const fee = race.scheduleUnderReview || race.status === 'cancelled' ? '' : raceListFee(race, fullDate || tabular ? 'full' : 'short')}
			{@const deadline = canRegister(race) ? race.daysUntilRegistrationEnd : null}
			<li class:selectable={!!action} class:with-trailing={!!trailingAction}>
				{@render action?.(race)}
				<a class="race-row eh-row" class:full-date={fullDate} href={raceCanonicalPath(race.slug)} onclick={onraceclick}>
					{#if fullDate}
						{@const date = byDeadline ? race.registrationEnd : race.raceDate}
						{#if date && !race.scheduleUnderReview}
							{@const [year, month, day] = date.split('-').map(Number)}
							{@const weekday = formatDateDay(date)}
							<time class="date-column eh-data" datetime={date}>
								<span class="compact-date">{formatDate(date)} ({weekday})</span>
								<span class="table-date" aria-hidden="true">
									{#if compactYear}<span class="table-date__yr">{String(year).slice(-2)}</span>{/if}
									<span class="table-date__md">{String(month).padStart(2, '0')}.{String(day).padStart(2, '0')}</span>
									<span class="table-date__wk">{weekday}</span>
								</span>
								<span class="month">{year}년 {month}월</span>
								<strong>{day}</strong>
								<span>{weekday}요일</span>
								{#if byDeadline}<span class="deadline-label">접수 마감</span>{/if}
							</time>
						{:else}
							<span class="date-column">{race.scheduleUnderReview ? '일정 확인 필요' : '미정'}</span>
						{/if}
					{/if}
					<span class="row-copy" class:row-copy--dated={shortDate}>
						{#if shortDate}
							{#if race.raceDate && !race.scheduleUnderReview}
								<time class="row-date eh-data" datetime={race.raceDate}>{formatDateShort(race.raceDate)}</time>
							{:else}
								<span class="row-date row-date--unknown">미정</span>
							{/if}
						{/if}
						<span class="row-title-line">
							<span class="row-name">{race.title}</span>
							{#if tabular && start}<time class="table-start eh-data" datetime={start}>{start} 출발</time>{/if}
						</span>
						{#if tabular && !race.scheduleUnderReview && distanceLabel(race)}<span class="table-course">{distanceLabel(race)}</span>{/if}
						{#if !tabular && start}<time class="row-start eh-data" datetime={start}>{start} 출발</time>{/if}
						{#if shortDate && race.raceDate && !race.scheduleUnderReview}
							<span class="row-weekday">{formatDateDay(race.raceDate)}</span>
						{/if}
						{#if byDeadline && race.raceDate && !race.scheduleUnderReview}
							<span class="row-details race-day">
								<time datetime={race.raceDate}>{formatDate(race.raceDate)} ({formatDateDay(race.raceDate)})</time>{#if race.raceEndDate && race.raceEndDate > race.raceDate} ~ <time datetime={race.raceEndDate}>{formatDate(race.raceEndDate)} ({formatDateDay(race.raceEndDate)})</time>{/if} 개최
							</span>
						{:else if !race.scheduleUnderReview && race.raceDate && race.raceEndDate && race.raceEndDate > race.raceDate}
							<span class="row-details">
								<time datetime={race.raceEndDate}>{formatDate(race.raceEndDate)}</time>까지
								{#if showTrailDateGuide(race)}<span class="course-dates">코스별 출발일 확인</span>{/if}
							</span>
						{/if}
						{#if fullDate && details.length}
							<span class="row-details detail-groups">
								{#each details as detail}<span>{detail}</span>{/each}
							</span>
						{:else if details.length}
							<span class="row-details">{details.join(' · ')}</span>
						{/if}
						{#if fee}
							<span class="row-details row-fee">참가비 {fee}{#if race.minimumCondition} ({race.minimumCondition}){/if}</span>
						{/if}
					</span>
					{#if tabular}
						<span class="table-meta">{#if showSport}{sportLabels[race.sport] ?? race.sportLabel}{/if}{#if showSport && !race.scheduleUnderReview && isRegion(race.region)} · {/if}{#if !race.scheduleUnderReview && isRegion(race.region)}<span>{race.region}</span>{/if}</span>
						<span class="table-fee">{fee || '—'}</span>
					{/if}
					{#if showRegistrationStatus || registration.status !== 'open' || (deadline != null && deadline >= 0)}
						<span class="row-status">
							{#if byDeadline && deadline != null && deadline >= 0}
								<Badge status="closing">{deadline === 0 ? '오늘' : `D-${deadline}`}</Badge>
							{:else if tabular && !showSport && race.status === 'registration_open' && !race.registrationReview && !race.scheduleUnderReview}
								<Badge status="open">접수 중</Badge>
								{#if deadline != null && deadline >= 0}<span class="row-deadline eh-data">{deadline === 0 ? '오늘 마감' : `마감 D-${deadline}`}</span>{/if}
							{:else if registration.status === 'closing' && deadline != null && deadline >= 0}
								<Badge status="closing">마감 임박</Badge>
								<span class="row-deadline eh-data">{deadline === 0 ? '오늘 마감' : `마감 D-${deadline}`}</span>
							{:else}
								{#if showRegistrationStatus || registration.status !== 'open'}
									<Badge status={registration.status}>{registration.label}</Badge>
								{/if}
								{#if deadline != null && deadline >= 0}
									<span class="row-deadline eh-data">{deadline === 0 ? '오늘 마감' : `마감 D-${deadline}`}</span>
								{/if}
							{/if}
						</span>
					{/if}
				</a>
				{@render trailingAction?.(race)}
			</li>
		{/each}
	</ul>
{/snippet}

{#snippet tableHeader()}
	{#if tabular}
		<div class="table-head" class:no-sport={!showSport} aria-hidden="true">
			<span>날짜</span>
			<span>대회명 · 코스</span>
			<span>{showSport ? '종목 · 지역' : '지역'}</span>
			<span class="table-head__fee">참가비</span>
			<span class="table-head__status">접수 상태</span>
		</div>
	{/if}
{/snippet}

{#if grouped}
	<div class="race-list" class:table-mode={tabular} class:no-sport={!showSport} class:eh-panel={!separateDays} class:separate-days={separateDays} class:compact={inlineSingleDates}>
		{@render tableHeader()}
		{#each dateGroups as { date, races, inline }, index (date)}
			{@const target = jumpDay !== undefined && Number(date.slice(-2)) === jumpDay}
			{#if inline}
				{@render raceRows(races, true)}
			{:else}
				<section class="day-group" aria-labelledby={`${listId}-${date || 'undated'}`}
					id={target ? 'calendar-list-day' : undefined} tabindex="-1">
					<div class="day-heading">
						<h3 id={`${listId}-${date || 'undated'}`}>
							{#if date}
								<time class="eh-data" datetime={date}>{showYear ? formatDate(date) : formatDateShort(date)} <span>{formatDateDay(date)}요일</span></time>{byDeadline ? ' 접수 마감' : ''}
							{:else if byDeadline}마감일 확인 필요{:else}일정 확인 필요{/if}
						</h3>
						{#if (!hideSingleCount && !inlineSingleDates) || races.length > 1}<span class="day-count eh-data">{races.length}개 대회</span>{/if}
						{#if target && index > 0}
							<a class="list-start" href="#calendar-list" onclick={(event) => {
								const list = event.currentTarget.closest<HTMLElement>('#calendar-list');
								if (!list) return;
								event.preventDefault();
								// The selected-day jump can temporarily constrain the list to its last day.
								list.style.removeProperty('max-height');
								list.scrollTop = 0;
								list.focus({ preventScroll: true });
								// Once expanded, the page itself can scroll past the first date.
								if (list.getBoundingClientRect().top < parseFloat(getComputedStyle(list).scrollMarginTop)) {
									list.scrollIntoView({ block: 'start' });
								}
							}}>월 처음으로</a>
						{/if}
					</div>
					{@render raceRows(races, false)}
				</section>
			{/if}
		{/each}
	</div>
{:else if noHead}
	{@render raceRows(rows, false)}
{:else if panel}
	<div class="eh-panel race-list" class:table-mode={tabular} class:no-sport={!showSport}>
		{@render tableHeader()}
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
	.day-heading time, time.row-date, .date-column strong, .compact-date {
		font-family: var(--font-figures); font-weight: 700; line-height: 1.1;
	}
	.day-heading time { font-size: 18px; }
	.day-heading h3 span, .day-count { font-family: var(--font-sans); color: var(--text-muted); font-size: 12px; font-weight: 600; }
	.separate-days { display: grid; grid-template-columns: minmax(0, 1fr); gap: var(--sp-5); }
	.separate-days .day-heading { padding-block: 0 var(--sp-2); border-bottom: 0; }
	.separate-days .day-heading h3 { line-height: 1.4; }
	.separate-days .day-heading h3 span { font-size: var(--text-caption); color: var(--text-body); }
	.selectable { display: grid; grid-template-columns: auto minmax(0, 1fr); align-items: center; }
	.race-row {
		display: flex; align-items: center; gap: var(--sp-2); min-height: 52px;
		margin-inline: calc(-1 * var(--sp-2)); padding: 10px var(--sp-2);
		color: var(--text-muted); text-decoration: none;
	}
	.selectable .race-row { margin-inline-start: 0; }
	.with-trailing { display: flex; align-items: center; gap: var(--sp-2); }
	.with-trailing .race-row { flex: 1; min-width: 0; margin-inline-end: 0; }
	@media (hover: hover) and (pointer: fine) {
		.race-row:hover .row-name { color: var(--text-accent); }
	}
	.row-copy {
		flex: 1; min-width: 0; display: grid; grid-template-columns: minmax(0, 1fr);
		align-items: baseline; column-gap: var(--sp-2); row-gap: var(--sp-1); overflow-wrap: anywhere;
	}
	.row-copy--dated { grid-template-columns: minmax(40px, max-content) minmax(0, 1fr); }
	.row-copy--dated > :is(.row-title-line, .row-name, .row-details) { grid-column: 2; }
	.row-date, .row-title-line, .row-name { grid-row: 1; color: var(--text-strong); }
	.row-title-line { display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px var(--sp-2); min-width: 0; }
	.table-start { display: none; }
	.table-date { display: none; }
	.row-name { font-size: 16px; font-weight: 730; line-height: 1.35; letter-spacing: var(--track-heading); }
	time.row-date { font-size: 19px; }
	.row-date, .row-weekday { grid-column: 1; white-space: nowrap; }
	.row-date--unknown, .row-weekday, .row-details { color: var(--text-muted); font-size: 12px; line-height: 1.4; }
	.row-weekday { grid-row: 2; }
	.row-fee { font-variant-numeric: tabular-nums; }
	.row-start { color: var(--text-accent); font-size: 13px; font-weight: 700; white-space: nowrap; }
	.course-dates { display: inline-block; margin-inline-start: var(--sp-2); color: var(--text-accent); font-weight: 700; }
	.race-day { color: var(--text-body); font-size: 13px; font-weight: 600; }
	.race-day time { white-space: nowrap; }
	.row-status { flex: none; display: grid; justify-items: end; gap: 4px; }
	.row-status :global(.eh-badge) { height: auto; min-height: 22px; padding-inline: 6px; font-size: 11px; }
	.row-deadline { color: var(--text-muted); font-size: 12px; font-weight: 500; }
	.table-head, .table-meta, .table-fee, .table-course { display: none; }
	.agenda { border-block: var(--border-hair); }
	.full-date {
		margin-inline: 0; padding: var(--sp-4) var(--sp-2); gap: var(--sp-6);
	}
	.date-column {
		flex: none; display: grid; grid-template-columns: max-content max-content; align-items: center;
		gap: var(--sp-1) var(--sp-2); width: 112px; border-right: var(--border-hair);
		font-size: var(--text-body-sm); font-weight: 600; line-height: 1.25; white-space: nowrap;
	}
	.month { grid-column: 1 / -1; color: var(--text-accent); font-weight: 700; }
	.deadline-label { grid-column: 1 / -1; font-size: 12px; }
	.compact-date { display: none; font-size: 16px; }
	.date-column strong { color: var(--text-strong); font-size: var(--text-h2); }
	.full-date .row-name {
		font-size: 20px; font-weight: 750; letter-spacing: var(--track-heading);
		color: var(--text-accent); text-decoration: underline; text-underline-offset: 0.14em;
		text-decoration-thickness: 0.07em; word-break: keep-all;
	}
	.full-date .row-details { font-size: var(--text-body-sm); font-weight: 500; word-break: keep-all; }
	.detail-groups { display: flex; flex-wrap: wrap; gap: var(--sp-1) var(--sp-3); }
	.full-date .row-status :global(.eh-badge) {
		padding: 5px 9px; border-radius: 0.5em; font-size: var(--text-body-sm); font-weight: 700; line-height: 1.35;
	}
	.full-date .row-deadline { font-size: var(--text-caption); }

	@media (min-width: 901px) {
		.race-list.table-mode {
			background: var(--surface-card); border: var(--border-hair); border-radius: var(--r-panel);
			padding-inline: 0; overflow: hidden;
		}
		.table-mode.separate-days { gap: 0; }
		.table-mode .rows.eh-panel { background: transparent; border: 0; border-radius: 0; padding-inline: 0; }
		.table-mode .agenda { border-block: 0; }
		.table-mode .day-group + .day-group,
		.table-mode .rows + .day-group,
		.table-mode .day-group + .rows,
		.table-mode .rows + .rows { border-top: var(--border-hair); }
		.table-mode .day-heading { display: none; }
		.table-head {
			display: grid; grid-template-columns: 92px minmax(0, 1fr) 124px 104px 102px; align-items: center;
			gap: var(--sp-3); padding: 10px var(--sp-4);
			background: var(--bg-section); border-bottom: var(--border-hair);
			font-size: var(--text-xs); font-weight: 600; color: var(--text-faint);
		}
		.table-head.no-sport { grid-template-columns: 80px minmax(0, 1fr) 64px 96px 96px; }
		.table-head__fee, .table-head__status { text-align: right; }
		.table-mode .race-row {
			display: grid; grid-template-columns: 92px minmax(0, 1fr) 124px 104px 102px; align-items: center;
			gap: var(--sp-3); margin-inline: 0; padding: 13px var(--sp-4); border-radius: 0;
		}
		.no-sport .table-mode .race-row,
		.table-mode.no-sport .race-row { grid-template-columns: 80px minmax(0, 1fr) 64px 96px 96px; }
		.table-mode .date-column { display: block; width: auto; border: 0; }
		.table-mode .date-column > :not(.table-date) { display: none; }
		.table-mode .table-date { display: inline-flex; align-items: baseline; gap: 5px; white-space: nowrap; }
		.table-mode .table-date__yr { font-family: var(--font-figures); font-size: 13px; font-weight: 600; color: var(--text-faint); }
		.table-mode .table-date__md { font-family: var(--font-figures); font-size: 18px; font-weight: 700; color: var(--text-strong); letter-spacing: 0.01em; }
		.table-mode .table-date__wk { font-family: var(--font-sans); font-size: var(--text-xs); font-weight: 600; color: var(--text-muted); }
		.table-mode .table-start { display: inline; color: var(--text-accent); font-size: var(--text-xs); font-weight: 700; white-space: nowrap; }
		.table-mode .row-copy { display: grid; gap: 3px; }
		.table-mode .row-copy .row-fee { display: none; }
		.table-mode .detail-groups { display: none; }
		.table-mode .table-course { display: block; color: var(--text-muted); font-size: var(--text-xs); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
		.table-mode .full-date .row-name,
		.table-mode .row-name { font-size: 15.5px; font-weight: var(--w-heading); color: var(--text-strong); text-decoration: none; }
		.table-mode .race-row:hover .row-name { color: var(--text-accent); }
		.table-mode .table-meta { display: flex; align-items: baseline; gap: 3px; color: var(--text-muted); font-size: 13px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
		.table-mode .table-fee { display: block; text-align: right; color: var(--text-strong); font-size: 13.5px; font-weight: 600; font-variant-numeric: tabular-nums; white-space: nowrap; }
		.table-mode .full-date .row-status :global(.eh-badge) { padding: 3px 8px; border-radius: var(--r-1); font-size: var(--text-xs); }
	}
	@media (min-width: 901px) and (max-width: 1199px) {
		.narrow-fallback .race-row { display: flex; padding: var(--sp-4) var(--sp-3); }
		.race-list:has(.narrow-fallback) .table-head { display: none; }
		.narrow-fallback .date-column { display: grid; width: 112px; }
		.narrow-fallback .date-column > :not(.compact-date):not(.table-date) { display: revert; }
		.narrow-fallback .compact-date, .narrow-fallback .table-date, .narrow-fallback .table-start, .narrow-fallback .table-course, .narrow-fallback .table-meta, .narrow-fallback .table-fee { display: none; }
		.narrow-fallback .detail-groups { display: flex; }
		.narrow-fallback .row-copy .row-fee { display: block; }
	}
	@media (max-width: 700px) {
		.race-row.full-date {
			display: grid; grid-template-columns: max-content minmax(0, 1fr);
			gap: 6px var(--sp-2); padding: 14px var(--sp-2); margin-inline-start: calc(-1 * var(--sp-2));
		}
		.date-column { display: block; width: auto; border: 0; }
		.date-column > :not(.compact-date, .deadline-label) { display: none; }
		.deadline-label { margin-left: 4px; }
		.compact-date { display: inline; }
		.full-date .row-status { grid-area: 1 / 2; display: flex; align-items: center; flex-wrap: wrap; }
		.full-date .row-status :global(.eh-badge) { padding: 3px 7px; font-size: 12px; }
		.full-date .row-deadline { font-size: 12px; }
		.full-date .row-copy { grid-column: 1 / -1; }
		.full-date .row-name { font-size: 18px; width: fit-content; max-width: calc(100% - 48px); }
		.with-trailing { align-items: flex-start; }
		/* Share the status column with the comparison checkbox on narrow search results. */
		.separate-days .with-trailing { display: grid; grid-template-columns: minmax(0, 1fr); }
		.separate-days .with-trailing .race-row {
			grid-area: 1 / 1; align-items: flex-start; margin-inline-end: calc(-1 * var(--sp-2));
		}
		.separate-days .with-trailing .row-status { margin-top: 38px; }
		.compact .with-trailing .full-date .row-status { margin: 0 46px 0 0; }
	}
	@media (max-width: 480px) {
		.race-list.eh-panel, .rows.eh-panel { padding-inline: 14px; }
		.row-copy { column-gap: 6px; }
		.row-copy--dated { grid-template-columns: minmax(36px, max-content) minmax(0, 1fr); }
		.race-row { gap: 6px; }
	}
</style>
