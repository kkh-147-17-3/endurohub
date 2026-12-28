<script lang="ts">
	import { onMount } from 'svelte';
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { prefersReducedMotion } from 'svelte/motion';
	import { fade } from 'svelte/transition';
	import {
		applyCalendarFilters, calendarFilterParams, calendarKeyDay, calendarListDay,
		filteredCalendarDays, hasCalendarFilters,
		isCalendarNavigation, matchesCalendarFilters, readCalendarFilters, type CalendarFilters, type CalendarView
	} from '$lib/calendar-filters';
	import { guestFavorites } from '$lib/guest-favorites-store';
	import { kstTodayStr } from '$lib/date';
	import { menuButton } from '$lib/components/eh/menuButton';
	import { calendarPath } from '$lib/seo/calendar-url';
	import type { Race, SportOption, RecommendationsResponse } from '$lib/types';
	import type { FilterOptions } from '$lib/race-filter-options';
	import CalendarConditions from './CalendarConditions.svelte';
	import Tabs from '$lib/components/eh/Tabs.svelte';
	import IconButton from '$lib/components/eh/IconButton.svelte';
	import CalendarRaceList from './CalendarRaceList.svelte';
	import type { RegistrationFeed } from '$lib/registration-feed';
	import RegistrationSchedule from './RegistrationSchedule.svelte';
	import SavedRaceUpdate from './SavedRaceUpdate.svelte';
	import CalendarDiscovery from './CalendarDiscovery.svelte';
	import RaceFilterButton from '$lib/components/races/RaceFilterButton.svelte';
	import RaceRecommendations from '$lib/components/races/RaceRecommendations.svelte';

	let {
		year, month, racesGrouped, previousMonth, nextMonth, sports, publicMonths, filterOptions,
		registrations, recommendations, regions = [], basePath = '/', initialView = 'cal'
	}: {
		year: number;
		month: number;
		racesGrouped: Record<string, Race[]>;
		publicMonths?: string[];
		previousMonth: { year: number; month: number } | null;
		nextMonth: { year: number; month: number } | null;
		sports: SportOption[];
		filterOptions?: FilterOptions;
		registrations?: RegistrationFeed | null;
		regions?: string[];
		recommendations?: RecommendationsResponse | null;
		basePath?: '/' | '/calendar';
		initialView?: Exclude<CalendarView, 'map'>;
	} = $props();

	let pending = $state(true);
	onMount(() => { pending = false; });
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
	const options = $derived(filterOptions ?? { sports, regions, distanceCategories: {} });
	const filters = $derived(readCalendarFilters(page.url.searchParams, options, initialView));
	const hasFilters = $derived(hasCalendarFilters(filters));
	const showSport = $derived(filters.sports.length !== 1);
	const racesByDay = $derived(filteredCalendarDays(racesGrouped, filters));
	// Keep uncertain entries searchable in the undated group, outside day counts and keyboard jumps.
	const listRaces = $derived(Object.values(racesGrouped).flat().filter((race) => matchesCalendarFilters(race, filters)));
	const noMatches = $derived(hasFilters && !listRaces.length);
	const matchingDay = $derived(calendarListDay(racesByDay.keys(), todayDay ?? 1));
	let conditions = $state<'filters' | 'month' | null>(null);
	let filterButton = $state<HTMLButtonElement>();
	let monthMenu = $state(false);
	let monthButton: HTMLButtonElement;
	const recommended = $derived(
		Array.isArray(recommendations?.races)
			? recommendations.races.filter(race =>
				race?.title && race.slug && !race.scheduleUnderReview && !race.registrationReview && (race.status === 'registration_open' || race.status === 'upcoming')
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
	let calendarGrid = $state<HTMLElement>();
	let dayHeading = $state<HTMLElement>();
	let monthList = $state<HTMLElement>();
	let focusedDay = $state<number | null>(null);

	function calendarUrl(params: URLSearchParams): string {
		return basePath + (params.size ? '?' + params : '');
	}

	async function applyFilters(changes: Partial<CalendarFilters>) {
		const params = applyCalendarFilters(page.url.searchParams, filters, changes, racesGrouped, initialView);
		const top = calendarGrid?.getBoundingClientRect().top;
		await goto(calendarUrl(params), { noScroll: true, keepFocus: true });
		// Adding or removing filter chips above the grid moves it even with noScroll.
		if (!changes.view && !noMatches && calendarGrid && top !== undefined) {
			window.scrollBy({ top: calendarGrid.getBoundingClientRect().top - top, behavior: 'instant' });
		}
	}

	async function changeView(view: 'cal' | 'list') {
		await applyFilters({ view });
		if (view !== 'list' || !monthList) return;
		const target = monthList.querySelector<HTMLElement>('#calendar-list-day');
		if (!target || !target.previousElementSibling) return;

		// Keep the view tabs in place and leave earlier dates reachable by scrolling up.
		const top = monthList.getBoundingClientRect().top;
		const offset = target.getBoundingClientRect().top - top;
		const bottomBar = document.querySelector<HTMLElement>('.v-tabbar-wrap')?.offsetHeight ?? 0;
		const available = Math.max(160, window.innerHeight - top - bottomBar - 12);
		monthList.style.maxHeight = `${Math.min(available, monthList.scrollHeight - offset)}px`;
		monthList.scrollTop = offset;
		if (document.activeElement?.matches(':focus-visible')) target.focus({ preventScroll: true });
	}

	function moveFocus(event: KeyboardEvent & { currentTarget: HTMLButtonElement }, day: number) {
		if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
		const next = calendarKeyDay(event.key, day, daysInMonth);
		if (next === undefined) return;
		event.preventDefault();
		event.currentTarget.parentElement?.querySelector<HTMLButtonElement>(`[data-day="${next}"]`)?.focus();
	}

	function buildMonthUrl(target: { year: number; month: number }, values = filters): string {
		const params = calendarFilterParams(page.url.searchParams, values, initialView);
		for (const key of ['year', 'month', 'day']) params.delete(key);
		const path = calendarPath(target.year, target.month, today);
		if (!params.size) return path;
		return path + (path.includes('?') ? '&' : '?') + params;
	}

	async function applyConditions(target: { year: number; month: number }, values: CalendarFilters) {
		const { sports, regions, openOnly, statuses, distances, name } = values;
		if (target.year !== year || target.month !== month) {
			await goto(buildMonthUrl(target, values), { noScroll: true });
		} else {
			await applyFilters({ sports, regions, openOnly, statuses, distances, name });
		}
	}

	async function selectDay(day: number) {
		const params = new URLSearchParams(page.url.searchParams);
		params.set('day', String(day));
		await goto(calendarUrl(params), { noScroll: true, keepFocus: true });
		if (!dayHeading || !window.matchMedia('(max-width: 899px)').matches) return;
		// A fixed tab bar can cover a heading the browser already considers visible.
		const clearance = parseFloat(getComputedStyle(dayHeading).scrollMarginBottom);
		if (dayHeading.getBoundingClientRect().bottom + clearance > window.innerHeight) {
			dayHeading.scrollIntoView({ block: 'end' });
		}
	}

	function openRace(event: MouseEvent & { currentTarget: HTMLAnchorElement }, fromMonthList = false) {
		if (!isCalendarNavigation(event)) return;
		event.preventDefault();
		void goto(event.currentTarget.href, { state: { calendarReturn: basePath + page.url.search, fromMonthList } });
	}
</script>

{#snippet monthArrow(target: { year: number; month: number } | null, previous: boolean)}
	<IconButton label={previous ? '이전 달' : '다음 달'} variant="plain" href={target ? buildMonthUrl(target) : undefined} disabled={!target}>
		<svg width="16" height="16" aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d={previous ? 'm15 6-6 6 6 6' : 'm9 6 6 6-6 6'} /></svg>
	</IconButton>
{/snippet}

{#snippet updates()}
	{#if basePath === '/' && !hasFilters}
		<div class="updates">
			<SavedRaceUpdate />
			<RegistrationSchedule feed={registrations ?? null} />
		</div>
	{/if}
{/snippet}

<div class="v-container eh-page calendar-page" data-screen-label="월간 캘린더" data-ssr-home={pending && basePath === '/' ? '' : undefined}>
	<header class="eh-page-head">
		<h1 class="eh-h1">전국 지구력 대회 일정</h1>
		<span class="month-count eh-data" aria-live="polite">{listRaces.length.toLocaleString()}개<span class="sr-only">{' 대회'}</span></span>
		<RaceFilterButton bind:element={filterButton} onclick={() => conditions = 'filters'} />
	</header>
	<div class="toolbar" class:show-list={filters.view === 'list'}>
		<div class="month-nav" data-sveltekit-noscroll>
			{@render monthArrow(previousMonth, true)}
			<div class="month-select" use:menuButton={(open) => monthMenu = open}>
				<button type="button" class="eh-data" title="개최월 선택 및 연간 일정"
					aria-haspopup="menu" aria-expanded={monthMenu} aria-controls={viewId + '-months'}
					bind:this={monthButton} onclick={() => monthMenu = !monthMenu}>
					{year}년 {month}월
				</button>
				<div id={viewId + '-months'} role="menu" class="eh-panel month-menu" aria-label="일정 이동" hidden={!monthMenu}>
					<button type="button" role="menuitem" tabindex="-1" onclick={() => {
						monthMenu = false;
						monthButton.focus({ preventScroll: true });
						conditions = 'month';
					}}>개최월 선택</button>
					{#if todayDay === null}
						<a role="menuitem" tabindex="-1" href={buildMonthUrl({ year: todayYear, month: todayMonth })}
							onclick={() => monthMenu = false}>이번 달로 이동</a>
					{/if}
					{#if publicMonths?.some(month => month.startsWith(year + '-')) ?? Object.keys(racesGrouped).length > 0}
						<a role="menuitem" tabindex="-1" href={'/races/year/' + year} onclick={() => monthMenu = false}>연간 일정</a>
					{/if}
				</div>
			</div>
			{@render monthArrow(nextMonth, false)}
		</div>
		{#if !noMatches}
			<Tabs label="대회 보기 방식" items={viewTabs} activeId={filters.view === 'list' ? 'list' : 'cal'} onchange={changeView} />
		{/if}
	</div>
	<CalendarDiscovery {month} {filters} {options} {noMatches} {filterButton} onchange={applyFilters} />
	{#if conditions}
		<CalendarConditions current={{ year, month, previousMonth, nextMonth, racesGrouped }}
			{options} {filters} startOnMonth={conditions === 'month'}
			monthUrl={buildMonthUrl} onapply={applyConditions} onclose={() => conditions = null} />
	{/if}

	{#if !noMatches}
		<div id={viewTabs[0].panelId} role="tabpanel" aria-labelledby={viewTabs[0].panelId + '-tab'} hidden={filters.view !== 'cal'}>
			{#if filters.view === 'cal'}
				<div class="calendar-layout" in:fade={{ duration: prefersReducedMotion.current ? 0 : 120 }}>
					<span class="sr-only" id={viewId + '-keys'}>방향키로 날짜를 이동하고 Enter로 선택하세요.</span>
					<div class="eh-panel calendar" bind:this={calendarGrid} aria-label={year + '년 ' + month + '월 달력'} role="group"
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
									onclick={() => selectDay(day)}>
									<span class="day-top">
										<span class="day-number eh-data"><span class="sr-only">{month}월 </span>{day}<span class="sr-only">일</span></span>
										<span class:sr-only={!races.length} class="day-count eh-data"><span class="sr-only">대회 </span>{races.length}개</span>
										{#if day === todayDay}<span class="day-count" class:sr-only={races.length > 0}>오늘</span>{/if}
									</span>
									{#if races.length}<span class="day-preview" title={races[0].title}>{races[0].title}</span>{/if}
								</button>
							{:else}
								<div class="out" aria-hidden="true"></div>
							{/if}
						{/each}
					</div>

					<section class="day-agenda" id="calendar-day" aria-labelledby="calendar-day-title">
						<div class="day-heading" bind:this={dayHeading} aria-live="polite">
							<h2 id="calendar-day-title">{month}월 {selected}일 <span>{weekdays[(leading + selected - 1) % 7]}요일</span></h2>
							<span>{dayRaces.length}개 대회</span>
							{#if todayDay && selected !== todayDay}
								<button type="button" class="today-link" onclick={() => selectDay(todayDate)}>오늘로 이동</button>
							{/if}
						</div>
						<div class="eh-panel agenda-body">
							{#if dayRaces.length}
								<CalendarRaceList rows={dayRaces} noHead compareStarts {showSport} onraceclick={openRace} />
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
						</div>
					</section>
				</div>

				{@render updates()}
				{#if listRaces.length}
					{#key `${year}-${month}`}
						<details class="month-list" id="calendar-list" open>
							<summary class="eh-row eh-row--wide">{month}월 전체 대회 목록 <span>{listRaces.length}개</span></summary>
							<CalendarRaceList rows={listRaces} {showSport} compareStarts separateDays onraceclick={(event) => openRace(event, true)} />
						</details>
					{/key}
				{/if}

			{/if}
		</div>
		<div id={viewTabs[1].panelId} role="tabpanel" aria-labelledby={viewTabs[1].panelId + '-tab'} tabindex="0" hidden={filters.view !== 'list'}>
			{#if filters.view === 'list'}
				<section id="calendar-list" bind:this={monthList} in:fade={{ duration: prefersReducedMotion.current ? 0 : 120 }} aria-label={month + '월 대회 목록'} tabindex="-1">
					{#if listRaces.length}
						<CalendarRaceList rows={listRaces} {jumpDay} {showSport} compareStarts showYear separateDays onraceclick={(event) => openRace(event, true)} />
					{:else if !hasFilters}
						<p class="eh-panel empty">이번 달에 등록된 대회가 없습니다.</p>
					{/if}
				</section>
				{@render updates()}
			{/if}
		</div>
	{/if}
	<!-- Other dates may still match. Keep recommendations after the month list or its empty state. -->
	{#if filters.view === 'cal' && recommendations && recommended.length}
		<RaceRecommendations races={recommended} strategy={recommendations.type} reason={recommendations.reason} />
	{/if}
</div>

<style>
	.updates { display: grid; grid-template-columns: minmax(0, 1fr); gap: var(--sp-2); }
	.updates:has(> :global(*)) { margin-top: var(--sp-4); }
	.calendar-page { padding-block: 28px var(--sp-8); }
	.calendar-page h1 { font-weight: var(--w-display); letter-spacing: var(--track-display); }
	.calendar-page .eh-page-head, .month-nav, .month-select > button { display: flex; align-items: center; }
	.calendar-page .eh-page-head { gap: var(--sp-2); margin-bottom: var(--sp-3); }
	.month-count, .day-heading > span { color: var(--text-muted); font-size: 12px; font-weight: 600; white-space: nowrap; }
	.month-count { margin-right: auto; font-size: 14px; }
	.toolbar {
		--tab-inline-padding: var(--sp-3); margin-bottom: var(--sp-3); display: flex;
		align-items: center; justify-content: space-between; gap: var(--sp-2);
	}
	/* Align the track with the 44px month button without reducing the tab hit area. */
	.toolbar :global(.eh-tabs) { --tab-edge: 6px; padding-block: 0; gap: var(--sp-1); }
	.toolbar :global(.eh-tab) { --tab-inset: 6px; }
	/* The two view tabs share a moving selection. Keep the standard focus ring on each button. */
	@media (prefers-reduced-motion: no-preference) and (forced-colors: none) {
		.toolbar :global(.eh-tabs) {
			display: grid; grid-template-columns: repeat(2, 1fr); position: relative; isolation: isolate;
		}
		.toolbar :global(.eh-tabs)::before {
			content: ''; position: absolute; z-index: -1; pointer-events: none;
			inset-block: 6px; left: var(--tab-edge);
			width: calc((100% - 2 * var(--tab-edge) - var(--sp-1)) / 2);
			border-radius: var(--r-pill); background: var(--accent);
			transition: transform var(--dur-base) var(--ease-out);
		}
		.toolbar.show-list :global(.eh-tabs)::before { transform: translateX(calc(100% + var(--sp-1))); }
		.toolbar :global(.eh-tab) { transition: color var(--dur-fast) var(--ease-out); }
		.toolbar :global(.eh-tab--on)::before { background: transparent; }
	}
	.month-nav { flex: none; margin-left: -10px; }
	.month-select { position: relative; }
	.month-select > button, .day-number, .day-heading h2 {
		font-family: var(--font-figures); font-weight: 700; line-height: 1.1;
	}
	.month-select > button { justify-content: center; width: 118px; min-height: 44px; font-size: 20px; letter-spacing: -0.025em; color: var(--text-strong); }
	.month-select > button:is(:hover, :focus-visible, [aria-expanded=true]) { color: var(--text-accent); }
	.month-menu {
		position: absolute; top: calc(100% + var(--sp-1)); left: 0; z-index: 5;
		min-width: 158px; padding: var(--sp-1); box-shadow: var(--shadow-pop);
	}
	.month-menu [role=menuitem] {
		display: flex; align-items: center; width: 100%; min-height: 44px; border-radius: var(--r-2);
		padding-inline: var(--sp-3); text-decoration: none; font-size: 14px; color: var(--text-strong); font-weight: 600;
	}
	.month-menu [role=menuitem]:is(:hover,:focus-visible) { background: var(--bg-section); color: var(--text-accent); }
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
	.day-number { display: grid; place-items: center; min-width: 24px; height: 24px; font-size: 17px; }
	.day[aria-pressed=true] .day-number { background: var(--accent); color: #fff; border-radius: var(--r-pill); }
	.day.today:not([aria-pressed=true]) .day-number { outline: 1px solid var(--accent-border); border-radius: var(--r-pill); }
	.day-count { color: var(--text-muted); font-size: 11px; font-weight: 500; }
	.day[aria-pressed=true] .day-count, .day.today .day-count { color: var(--text-accent); font-weight: 600; }
	.day-preview { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: var(--text-muted); font-size: 12px; }
	.day-agenda { min-width: 0; }
	.agenda-body { padding-inline: var(--sp-4); }
	.day-heading {
		display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: var(--caption-gap);
		padding-bottom: var(--sp-2);
		scroll-margin-top: calc(var(--header-height) + 8px);
		scroll-margin-bottom: calc(var(--tabbar-height) + env(safe-area-inset-bottom, 0px) + 96px);
	}
	.today-link { padding-block: 10px; margin-block: -10px; color: var(--text-accent); font-size: 13px; font-weight: 700; }
	.today-link:hover { text-decoration: underline; }
	.day-heading h2 { font-size: 18px; color: var(--text-strong); }
	.day-heading h2 span { font-family: var(--font-sans); font-size: var(--text-caption); font-weight: 600; color: var(--text-body); }
	#calendar-day, #calendar-list { scroll-margin-top: calc(var(--header-height) + 12px); }
	section#calendar-list { overflow-y: auto; }
	.empty { padding: var(--sp-5) var(--sp-2); text-align: center; color: var(--text-muted); font-size: 14px; }
	.matching-day { min-height: 44px; color: var(--text-accent); font-weight: 700; text-decoration: underline; text-underline-offset: 3px; }
	.month-list { margin-top: var(--sp-5); }
	.month-list summary { padding-block: var(--sp-2) var(--sp-4); font-size: 14px; font-weight: 700; color: var(--text-body); cursor: pointer; }
	.month-list summary span { margin-left: var(--caption-gap); color: var(--text-muted); font-size: 12px; font-weight: 600; }

	@media (max-width: 899px) {
		.calendar-layout { grid-template-columns: minmax(0, 1fr); gap: var(--sp-5); }
		.day, .out { min-height: 48px; }
		.day { padding: 4px 2px; }
		.day-top { flex-direction: column; gap: 0; }
		.day-number { height: 22px; min-width: 22px; font-size: 16px; }
		.month-select > button { font-size: 18px; }
		.day-preview { display: none; }
	}
	@media (max-width: 800px) {
		.calendar-page { padding-top: var(--sp-3); }
		.calendar-page .eh-page-head { margin-bottom: var(--sp-1); }
		.month-count { font-size: 13px; }
	}
	@media (max-width: 600px) {
		.toolbar { --tab-inline-padding: 10px; }
	}
	@media (max-width: 480px) {
		.agenda-body { padding-inline: 14px; }
	}
	@media (max-width: 389px) {
		.calendar-page h1 { font-size: clamp(17px, 5.4vw, 21px); }
		.month-select > button { width: 112px; font-size: 17px; }
		.month-nav :global(.eh-iconbtn) { width: 36px; }
	}
	@media (max-width: 359px) {
		.toolbar { --tab-inline-padding: 8px; gap: 4px; }
		.month-select > button { width: 100px; }
		.month-nav :global(.eh-iconbtn) { width: 32px; }
		.month-count { font-size: 12px; }
	}
</style>
