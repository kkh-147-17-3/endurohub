<script lang="ts">
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { tick } from 'svelte';
	import {
		applyCalendarFilters, calendarFilterParams, calendarKeyDay, calendarListDay, canRegister,
		filteredCalendarDays, hasCalendarFilters,
		isCalendarNavigation, matchesCalendarFilters, readCalendarFilters, type CalendarFilters, type CalendarView
	} from '$lib/calendar-filters';
	import { guestFavorites } from '$lib/guest-favorites-store';
	import { kstTodayStr } from '$lib/date';
	import { sportLabels } from '$lib/race';
	import { calendarPath } from '$lib/seo/calendar-url';
	import type { Race, SportOption, RecommendationsResponse } from '$lib/types';
	import FilterChip from '$lib/components/eh/FilterChip.svelte';
	import Tabs from '$lib/components/eh/Tabs.svelte';
	import IconButton from '$lib/components/eh/IconButton.svelte';
	import CalendarRaceList from './CalendarRaceList.svelte';
	import type { RegistrationFeed } from '$lib/registration-feed';
	import RegistrationSchedule from './RegistrationSchedule.svelte';
	import SavedRaceUpdate from './SavedRaceUpdate.svelte';
	import CalendarDiscovery from './CalendarDiscovery.svelte';
	import RaceRecommendations from '$lib/components/races/RaceRecommendations.svelte';

	let {
		year, month, racesGrouped, previousMonth, nextMonth, sports,
		registrations, recommendations, regions = [], basePath = '/', initialView = 'cal'
	}: {
		year: number;
		month: number;
		racesGrouped: Record<string, Race[]>;
		previousMonth: { year: number; month: number } | null;
		nextMonth: { year: number; month: number } | null;
		sports: SportOption[];
		registrations?: RegistrationFeed | null;
		regions?: string[];
		recommendations?: RecommendationsResponse | null;
		basePath?: '/' | '/calendar';
		initialView?: Exclude<CalendarView, 'map'>;
	} = $props();

	const viewId = $props.id();
	const viewTabs = [
		{ id: 'cal', label: '캘린더', panelId: viewId + '-cal' },
		{ id: 'list', label: '리스트', panelId: viewId + '-list' }
	] as const;

	const weekdays = ['일', '월', '화', '수', '목', '금', '토'];
	const today = kstTodayStr();
	const [todayYear, todayMonth, todayDate] = today.split('-').map(Number);
	const todayDay = $derived(year === todayYear && month === todayMonth ? todayDate : null);
	const leading = $derived(new Date(year, month - 1, 1).getDay());
	const daysInMonth = $derived(new Date(year, month, 0).getDate());
	const cells = $derived(Array.from({ length: Math.ceil((leading + daysInMonth) / 7) * 7 }, (_, index) => index - leading + 1));
	const filters = $derived(readCalendarFilters(page.url.searchParams, sports.map((sport) => sport.value), initialView));
	const hasFilters = $derived(hasCalendarFilters(filters));
	const showSport = $derived(filters.sports.length !== 1);
	const racesByDay = $derived(filteredCalendarDays(racesGrouped, filters));
	// Keep uncertain entries searchable in the undated group, outside day counts and keyboard jumps.
	const listRaces = $derived(Object.values(racesGrouped).flat().filter((race) => matchesCalendarFilters(race, filters)));
	const matchingDay = $derived(calendarListDay(racesByDay.keys(), todayDay ?? 1));
	const openCount = $derived(listRaces.filter(canRegister).length);
	const recommended = $derived(
		Array.isArray(recommendations?.races)
			? recommendations.races.filter(race =>
				race?.title && race.slug && !race.scheduleUnderReview && (race.status === 'registration_open' || race.status === 'upcoming')
				&& (page.data.user || !$guestFavorites.ids.includes(race.id))
				&& matchesCalendarFilters(race, filters))
			: []
	);
	const selected = $derived.by(() => {
		const day = Number(page.url.searchParams.get('day'));
		if (Number.isInteger(day) && day >= 1 && day <= daysInMonth) return day;
		return matchingDay ?? todayDay ?? 1;
	});
	const jumpDay = $derived(calendarListDay(racesByDay.keys(), selected));
	const dayRaces = $derived(racesByDay.get(selected) ?? []);
	const resetFilters = { name: '', regions: [], sports: [], openOnly: false };
	let dayHeading = $state<HTMLElement>();
	let focusedDay = $state<number | null>(null);

	function calendarUrl(params: URLSearchParams): string {
		return basePath + (params.size ? '?' + params : '');
	}

	function applyFilters(changes: Partial<CalendarFilters>) {
		const params = applyCalendarFilters(page.url.searchParams, filters, changes, racesGrouped, initialView);
		return goto(calendarUrl(params), { noScroll: true, keepFocus: true });
	}

	async function switchView(view: 'cal' | 'list') {
		await applyFilters({ view });
		if (view !== 'list') return;
		await tick();
		const target = document.getElementById('calendar-list-day');
		target?.focus({ preventScroll: true });
		target?.scrollIntoView({ block: 'start' });
	}

	function moveFocus(event: KeyboardEvent & { currentTarget: HTMLButtonElement }, day: number) {
		if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
		const next = calendarKeyDay(event.key, day, daysInMonth);
		if (next === undefined) return;
		event.preventDefault();
		event.currentTarget.parentElement?.querySelector<HTMLButtonElement>(`[data-day="${next}"]`)?.focus();
	}

	function toggleSport(value: string) {
		const selected = filters.sports;
		const next = selected.includes(value) ? selected.filter((sport) => sport !== value) : [...selected, value];
		return applyFilters({ sports: next.length === sports.length ? [] : next });
	}

	function buildMonthUrl(target: { year: number; month: number }): string {
		const params = calendarFilterParams(page.url.searchParams, filters, initialView);
		for (const key of ['year', 'month', 'day']) params.delete(key);
		const path = calendarPath(target.year, target.month, today);
		if (!params.size) return path;
		return path + (path.includes('?') ? '&' : '?') + params;
	}

	async function selectDay(day: number) {
		const params = new URLSearchParams(page.url.searchParams);
		params.set('day', String(day));
		await goto(calendarUrl(params), { noScroll: true, keepFocus: true });
		if (window.matchMedia('(max-width: 899px)').matches) {
			dayHeading?.scrollIntoView({ block: 'nearest' });
		}
	}

	function openRace(event: MouseEvent & { currentTarget: HTMLAnchorElement }) {
		if (!isCalendarNavigation(event)) return;
		event.preventDefault();
		void goto(event.currentTarget.href, { state: { calendarReturn: basePath + page.url.search } });
	}
</script>

{#snippet monthArrow(target: { year: number; month: number } | null, previous: boolean)}
	<IconButton label={previous ? '이전 달' : '다음 달'} size="sm" variant="outline" href={target ? buildMonthUrl(target) : undefined} disabled={!target}>
		<svg width="16" height="16" aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d={previous ? 'm15 6-6 6 6 6' : 'm9 6 6 6-6 6'} /></svg>
	</IconButton>
{/snippet}

<div class="v-container eh-page calendar-page" data-screen-label="월간 캘린더">
	<header class="eh-page-head">
		<h1 class="eh-h1">전국 지구력 대회 일정</h1>
	</header>
	{#if basePath === '/' && !hasFilters}
		<div class="updates">
			<SavedRaceUpdate />
			<RegistrationSchedule feed={registrations ?? null} />
		</div>
	{/if}
	<CalendarDiscovery {month} {filters} {regions} noMatches={hasFilters && !listRaces.length} onapply={applyFilters} />

	<div class="month-header">
		<div class="month-label">
			<h2 class="eh-h2 eh-data">{year}년 {month}월</h2>
			<span class="month-count" aria-live="polite">{listRaces.length.toLocaleString()}개 대회</span>
		</div>
		<div class="month-nav">
			<div class="month-arrows" data-sveltekit-noscroll>
				{@render monthArrow(previousMonth, true)}
				{@render monthArrow(nextMonth, false)}
			</div>
			<a href={'/races/year/' + year}>연간 일정</a>
		</div>
	</div>

	<div class="toolbar">
		<div class="view-tools">
			<Tabs label="대회 보기 방식" items={viewTabs} activeId={filters.view === 'list' ? 'list' : 'cal'} onchange={switchView} />
			<label class="open-filter">
				<input type="checkbox" checked={filters.openOnly} onchange={(event) => applyFilters({ openOnly: event.currentTarget.checked })} />
				접수 가능 {openCount.toLocaleString()}개<span class="sr-only">만 보기</span>
			</label>
		</div>
		<div class="sport-filters" role="group" aria-label="종목">
			<FilterChip selected={filters.sports.length === 0} onclick={() => applyFilters({ sports: [] })}>전체 종목</FilterChip>
			{#each sports as sport (sport.value)}
				<FilterChip selected={filters.sports.includes(sport.value)} onclick={() => toggleSport(sport.value)}>{sportLabels[sport.value] ?? sport.label}</FilterChip>
			{/each}
		</div>
	</div>
	{#if hasFilters}
		<div class="applied">
			{#if filters.name}<span>{filters.name}</span>{/if}
			{#if filters.regions.length > 1}<span>{filters.regions.join(', ')}</span>{/if}
			<button type="button" onclick={() => applyFilters(resetFilters)}>조건 초기화</button>
		</div>
	{/if}

	<div id={viewTabs[0].panelId} role="tabpanel" aria-labelledby={viewTabs[0].panelId + '-tab'} hidden={filters.view !== 'cal'}>
		{#if filters.view === 'cal'}
			<div class="calendar-layout">
				<span class="sr-only" id={viewId + '-keys'}>방향키로 날짜를 이동하고 Enter로 선택하세요.</span>
				<div class="eh-panel calendar" aria-label={year + '년 ' + month + '월 달력'} role="group"
					aria-describedby={viewId + '-keys'}
					onfocusout={(event) => { if (!event.currentTarget.contains(event.relatedTarget as Node | null)) focusedDay = null; }}>
					{#each weekdays as day (day)}
						<div class="weekday">{day}</div>
					{/each}
					{#each cells as day, index (index)}
						{#if day >= 1 && day <= daysInMonth}
							{@const races = racesByDay.get(day) ?? []}
							<button type="button" class="day" class:sunday={index % 7 === 0} class:today={day === todayDay}
								data-day={day} tabindex={(focusedDay ?? selected) === day ? 0 : -1}
								onfocus={() => focusedDay = day} onkeydown={(event) => moveFocus(event, day)}
								aria-pressed={day === selected} aria-controls="calendar-day"
								aria-label={month + '월 ' + day + '일 대회 ' + races.length + '개' + (day === todayDay ? ', 오늘' : '')}
								onclick={() => selectDay(day)}>
								<span class="day-top">
									<span class="day-number eh-data">{day}</span>
									{#if races.length}<span class="day-count eh-data">{races.length}개</span>{/if}
									{#if day === todayDay && !races.length}<span class="day-count">오늘</span>{/if}
								</span>
								{#if races.length}<span class="day-preview" title={races[0].title}>{races[0].title}</span>{/if}
							</button>
						{:else}
							<div class="out" aria-hidden="true"></div>
						{/if}
					{/each}
				</div>

				<section class="eh-panel day-agenda" id="calendar-day" aria-labelledby="calendar-day-title">
					<div class="day-heading" bind:this={dayHeading} aria-live="polite">
						<h2 id="calendar-day-title">{month}월 {selected}일 대회</h2>
						<span>{dayRaces.length}개 대회</span>
						{#if todayDay && selected !== todayDay}
							<button type="button" class="today-link" onclick={() => selectDay(todayDate)}>오늘로 이동</button>
						{/if}
					</div>
					{#if dayRaces.length}
						<CalendarRaceList rows={dayRaces} noHead {showSport} showRegistrationStatus={!filters.openOnly} onraceclick={openRace} />
					{:else if hasFilters && matchingDay}
						<div class="empty">
							<p>이날은 조건에 맞는 대회가 없습니다.</p>
							<button type="button" class="matching-day" onclick={() => selectDay(matchingDay)}>{month}월 {matchingDay}일 대회 보기</button>
						</div>
					{:else if hasFilters && listRaces.length}
						<p class="empty">일정 확인이 필요한 대회는 아래 목록에서 볼 수 있습니다.</p>
					{:else if !hasFilters}
						<p class="empty">이 날짜에 등록된 대회가 없습니다.</p>
					{/if}
				</section>
			</div>

			{#if listRaces.length}
				{#key `${year}-${month}`}
					<details class="month-list" id="calendar-list" open>
						<summary>{month}월 전체 대회 목록 <span>{listRaces.length}개</span></summary>
						<CalendarRaceList rows={listRaces} {showSport} showRegistrationStatus={!filters.openOnly} onraceclick={openRace} />
					</details>
				{/key}
			{/if}

			<!-- Guest favorites can change recommendations after hydration. Keep the month list above them. -->
			{#if recommendations && recommended.length}
				<RaceRecommendations
					races={recommended}
					strategy={recommendations.type} reason={recommendations.reason}
				/>
			{/if}
		{/if}
	</div>
	<div id={viewTabs[1].panelId} role="tabpanel" aria-labelledby={viewTabs[1].panelId + '-tab'} tabindex="0" hidden={filters.view !== 'list'}>
		{#if filters.view === 'list'}
			<section id="calendar-list" aria-label={month + '월 대회 목록'} tabindex="-1">
				{#if listRaces.length}
					<CalendarRaceList rows={listRaces} {jumpDay} {showSport} showRegistrationStatus={!filters.openOnly} onraceclick={openRace} />
				{:else if !hasFilters}
					<p class="eh-panel empty">이 달에 등록된 대회가 없습니다.</p>
				{/if}
			</section>
		{/if}
	</div>
</div>

<style>
	.updates { display: grid; grid-template-columns: minmax(0, 1fr); gap: var(--sp-2); }
	.updates:has(> :global(*)) { margin-bottom: var(--sp-4); }
	.calendar-page { padding-block: 28px var(--sp-8); }
	.calendar-page .eh-page-head { margin-bottom: 18px; }
	.month-header, .month-label, .month-nav, .month-arrows, .toolbar, .sport-filters, .view-tools {
		display: flex; align-items: center;
	}
	.month-header { flex-wrap: wrap; justify-content: space-between; gap: 8px 16px; margin-block: var(--sp-6) var(--sp-4); }
	.month-label { align-items: center; flex-wrap: wrap; gap: 4px var(--caption-gap); }
	.month-count, .day-heading span { color: var(--text-muted); font-size: 12px; font-weight: 600; white-space: nowrap; }
	.month-nav, .month-arrows { gap: 6px; }
	.month-nav > a {
		display: inline-flex; align-items: center; min-height: 36px; margin-left: 4px;
		color: var(--text-accent); font-size: 13px; font-weight: 700; text-decoration: none;
	}
	.month-nav a:hover { text-decoration: underline; }
	.toolbar { justify-content: space-between; flex-wrap: wrap; gap: var(--sp-4); margin-block-end: var(--tab-section-gap); }
	.view-tools { gap: var(--sp-4); flex-wrap: wrap; }
	.open-filter { display: flex; align-items: center; gap: 7px; min-height: 44px; cursor: pointer; color: var(--text-body); font-size: 14px; font-weight: 600; }
	.open-filter:has(:checked) { color: var(--text-accent); }
	.open-filter input { width: 18px; height: 18px; accent-color: var(--accent); }
	.sport-filters { gap: 5px; flex-wrap: wrap; }
	.sport-filters :global(.eh-chip) { padding-inline: 10px; height: 30px; font-size: 12px; }
	.applied { display: flex; flex-wrap: wrap; align-items: center; gap: 6px 12px; margin: -8px 0 6px; font-size: 13px; overflow-wrap: anywhere; color: var(--text-muted); }
	.applied button { min-height: 40px; margin-left: auto; color: var(--text-accent); text-decoration: underline; text-underline-offset: 3px; }
	.calendar-layout { display: grid; grid-template-columns: minmax(0, 2.18fr) minmax(0, 1fr); align-items: start; gap: var(--sp-4); }
	.calendar { display: grid; grid-template-columns: repeat(7, minmax(0, 1fr)); overflow: hidden; }
	.weekday, .out { background: var(--bg-section); }
	.weekday { padding-block: 7px; color: var(--text-muted); text-align: center; font-size: 13px; font-weight: 600; }
	.weekday:first-child, .day.sunday .day-number { color: var(--danger); }
	.day, .out { min-width: 0; min-height: 77px; border-top: var(--border-hair); }
	.day {
		display: flex; flex-direction: column; align-items: stretch; padding: 8px 7px; gap: 4px;
		text-align: left; color: var(--text-strong);
		scroll-margin-block: calc(var(--header-height) + 8px) calc(var(--tabbar-height) + 8px);
	}
	@media (hover: hover) and (pointer: fine) {
		.day:hover { background: var(--paper-100); }
	}
	.day:focus-visible { outline: 2px solid var(--text-accent); outline-offset: -2px; box-shadow: none; }
	.day[aria-pressed=true] { background: var(--accent-tint); }
	.day-top { display: flex; align-items: center; gap: 4px; }
	.day-number { display: grid; place-items: center; min-width: 24px; height: 24px; font-size: 15px; font-weight: 700; }
	.day[aria-pressed=true] .day-number { background: var(--accent); color: #fff; border-radius: var(--r-pill); }
	.day.today:not([aria-pressed=true]) .day-number { outline: 1px solid var(--accent-border); border-radius: var(--r-pill); }
	.day-count { color: var(--text-accent); font-size: 11px; font-weight: 700; }
	.day-preview { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: var(--text-muted); font-size: 12px; }
	.day-agenda { min-width: 0; padding: 14px 16px 4px; }
	.day-heading {
		display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: var(--caption-gap);
		border-bottom: var(--border-hair); padding-bottom: var(--sp-3);
		scroll-margin-top: calc(var(--header-height) + 8px);
		scroll-margin-bottom: calc(var(--tabbar-height) + env(safe-area-inset-bottom, 0px) + 24px);
	}
	.today-link { padding-block: 10px; margin-block: -10px; color: var(--text-accent); font-size: 13px; font-weight: 700; }
	.today-link:hover { text-decoration: underline; }
	.day-heading h2 { font-size: 18px; line-height: 1.3; font-weight: 700; color: var(--text-strong); }
	#calendar-day, #calendar-list { scroll-margin-top: calc(var(--header-height) + 12px); }
	.empty { padding: var(--sp-5) var(--sp-2); text-align: center; color: var(--text-muted); font-size: 14px; }
	.matching-day { min-height: 44px; color: var(--text-accent); font-weight: 700; text-decoration: underline; text-underline-offset: 3px; }
	.month-list { margin-top: var(--sp-5); }
	.month-list summary { padding: var(--sp-2) 4px; font-size: 14px; font-weight: 700; color: var(--text-body); cursor: pointer; }
	.month-list summary span { margin-left: var(--caption-gap); color: var(--text-muted); font-size: 12px; font-weight: 600; }

	@media (max-width: 899px) {
		.calendar-layout { grid-template-columns: minmax(0, 1fr); gap: var(--sp-3); }
		.day, .out { min-height: 48px; }
		.day { padding: 4px 2px; }
		.day-top { flex-direction: column; gap: 0; }
		.day-number { height: 22px; min-width: 22px; font-size: 14px; }
		.day-preview { display: none; }
	}
	@media (max-width: 800px) {
		.calendar-page { padding-top: 18px; }
		.calendar-page .eh-page-head { margin-bottom: var(--sp-3); }
		.month-header { margin-block: var(--sp-5) var(--sp-3); }
		.month-nav > a { min-height: 40px; font-size: 12px; }
		.month-nav :global(.eh-iconbtn) { width: 40px; height: 40px; }
		.toolbar { align-items: flex-start; flex-direction: column; gap: 10px; margin-block-end: var(--sp-4); }
		.view-tools { width: 100%; justify-content: space-between; gap: 6px; }
		.open-filter { font-size: 13px; }
		.sport-filters :global(.eh-chip) { justify-content: center; min-height: 40px; min-width: 40px; padding-inline: 8px; }
		.day-agenda { padding-inline: 14px; }
	}
	@media (max-width: 389px) {
		.month-header { gap: 4px 8px; }
		.month-label h2 { font-size: 18px; }
		.month-count { font-size: 11px; }
		.month-nav, .month-arrows { gap: 4px; }
		.sport-filters { gap: 4px; }
		.sport-filters :global(.eh-chip) { padding-inline: 5px; }
	}
	@media (max-width: 359px) {
		.sport-filters { width: 100%; display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); }
	}
</style>
