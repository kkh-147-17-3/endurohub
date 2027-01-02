<script lang="ts">
    import ShareMeta from '$lib/components/ShareMeta.svelte';
    import { afterNavigate, replaceState } from '$app/navigation';
    import { page } from '$app/state';
    import RaceComparison from '$lib/components/races/RaceComparison.svelte';
    import ComparisonActions from '$lib/components/races/ComparisonActions.svelte';
    import { getComparison } from '$lib/components/races/comparison-context';
    import { MAX_COMPARISONS } from '$lib/race-compare';
    import { guestFavorites } from '$lib/guest-favorites-store';
    import RaceFilterBar from '$lib/components/races/RaceFilterBar.svelte';
    import CalendarRaceList from '$lib/components/calendar/CalendarRaceList.svelte';
    import { periodHref, searchPeriod } from '$lib/race-search';
    import { monthlySearchHref, readCalendarReturn } from '$lib/calendar-filters';
    import { sportLabels } from '$lib/race';
    import { track } from '$lib/analytics';
    import { currentPageFromUrl, getPaginationInfo } from '$lib/pagination';

    let { data } = $props();
    const comparing = $derived(page.url.searchParams.get('compare') === '1');
    const selection = getComparison();
    const selected = $derived(selection.items.length);
    let comparison = $state<RaceComparison>();
    // Keep saves visible when exiting and re-entering comparison on the same search.
    let results = $derived(data.results);
    let calendarSource = $state<string | null>(null);
    let nameDraft = $derived(data.applied.name ?? '');
    const monthHref = $derived(monthlySearchHref(calendarSource, { ...data.applied, name: nameDraft }));
    const sourceMonth = $derived(new URLSearchParams(calendarSource?.split('?')[1]).get('month'));

    // Wait until the URL and applied filters belong to the same navigation.
    // Entering or leaving comparison does not constitute a new search.
    let lastSearchKey = '';
    afterNavigate(({ from, to, type }) => {
        if (!to) return;
        // Keep the originating month out of shared search URLs and API filters.
        if (type === 'popstate' || type === 'enter') {
            calendarSource = readCalendarReturn(page.state.calendarReturn ?? null);
        } else if (from) {
            if (from.url.pathname !== '/races') {
                calendarSource = readCalendarReturn(from.url.pathname + from.url.search);
            }
            if (calendarSource) replaceState('', { ...page.state, calendarReturn: calendarSource });
        }
        const a = (data.applied ?? {}) as Record<string, unknown>;
        const norm = (v: unknown) => (Array.isArray(v) ? v.join(',') : (v ?? '')) as string;
        const term = String(norm(a.name));
        const sport = String(norm(a.sport));
        const region = String(norm(a.region));
        const statusF = String(norm(a.status));
        const distance = String(norm(a.distanceCategory));
        const hasFilters = !!(term || sport || region || statusF || distance);
        const params = new URLSearchParams(to.url.search);
        params.delete('compare');
        const key = params.toString();
        if (key === lastSearchKey) return;
        lastSearchKey = key;
        if (hasFilters) {
            track('search', {
                search_term: term,
                sport,
                region,
                status: statusF,
                distance_category: distance,
            });
        }
    });

    const nameOnlyLink = $derived.by(() => {
        const params = new URLSearchParams();
        params.set('name', nameDraft.trim());
        params.set('period', 'all');
        if (comparing) params.set('compare', '1');
        return `/races${params.size ? `?${params}` : ''}`;
    });
    const closingSoon = $derived(data.applied.status.length === 1 && data.applied.status[0] === 'closing_soon');
    const resetMonths = $derived.by(() => {
        const params = new URLSearchParams(page.url.search);
        for (const key of ['month_from', 'month_to', 'page']) params.delete(key);
        return `/races${params.size ? `?${params}` : ''}`;
    });

    const period = $derived(searchPeriod(data.applied, page.url.searchParams));

    let sportTitle = $derived.by(() => {
        const sportArray = Array.isArray(data.applied.sport) ? data.applied.sport : data.applied.sport ? [data.applied.sport] : [];
        if (sportArray.length === 0) return '';
        if (sportArray.length === 1) return sportLabels[sportArray[0] as keyof typeof sportLabels] || '';
        return '';
    });

    let title = $derived(closingSoon ? '마감 임박 대회' : sportTitle ? `${sportTitle} 대회 목록` : '전체 대회');
    let metaDescription = $derived(`국내 ${sportTitle || '엔듀어런스'} 대회 일정을 확인하세요.`);

    let ogImagePath = $derived.by(() => {
        if (comparing) return '/images/og-compare.png';
        const sportArray = Array.isArray(data.applied.sport)
            ? data.applied.sport
            : data.applied.sport ? [data.applied.sport] : [];
        if (sportArray.length === 1) {
            const slug = String(sportArray[0]).replace('_', '-');
            if (['running', 'swimming', 'cycling', 'triathlon', 'trail-running'].includes(slug)) {
                return `/images/og-${slug}.png`;
            }
        }
        return '/images/og-search.png';
    });

    // ── Pagination (DS) ───────────────────────────────────────────────────────
    // The loader drops both an invalid range and its page number.
    let info = $derived(getPaginationInfo(data, data.invalidMonth ? 1 : currentPageFromUrl(page.url)));
    function pageHref(n: number): string {
        const sp = new URLSearchParams(page.url.search);
        if (data.invalidMonth) {
            sp.delete('month_from');
            sp.delete('month_to');
        }
        if (n <= 1) sp.delete('page');
        else sp.set('page', String(n));
        const qs = sp.toString();
        return qs ? `?${qs}` : '/races';
    }
    let pageItems = $derived.by((): (number | 'gap')[] => {
        const cur = info.currentPage;
        const last = info.lastPage;
        const out: (number | 'gap')[] = [];
        const push = (n: number) => out.push(n);
        push(1);
        const start = Math.max(2, cur - 2);
        const end = Math.min(last - 1, cur + 2);
        if (start > 2) out.push('gap');
        for (let i = start; i <= end; i++) push(i);
        if (end < last - 1) out.push('gap');
        if (last > 1) push(last);
        return out;
    });
</script>

<svelte:head>
    <title>{title} - 엔듀로허브</title>
    <meta name="description" content={metaDescription} />
</svelte:head>

<ShareMeta
    title={comparing ? '대회 비교' : title}
    description={comparing
        ? '대회별 일정과 코스, 참가비, 접수 마감일을 나란히 비교하세요.'
        : '기간과 지역, 종목, 코스 거리를 선택해 참가할 대회를 찾아보세요.'}
    image={ogImagePath}
    imageAlt={comparing ? '대회별 참가 조건 비교' : sportTitle ? `${sportTitle} 대회 일정` : '엔듀로허브 대회 검색'}
/>

<div class="v-container eh-page races-page">
    <header class="eh-page-head" class:comparing>
        <div class="head-title">
            <h1 class="eh-h1">대회 검색</h1>
            <!-- The selection takes the place of the count. A row of its own would push the list down. -->
            {#if !comparing}
                <span class="head-sub eh-data">
                    {closingSoon ? '마감 임박 대회' : period === 'upcoming' && data.applied.status.length < 2 ? '다가오는 대회' : '검색 결과'} {data.count.toLocaleString()}개
                </span>
            {/if}
            <!-- Always present, so that screen readers announce it when comparison starts. -->
            <span class="head-sub eh-data" role="status">
                {#if comparing}{selected ? `${selected}개 선택` : `2~${MAX_COMPARISONS}개 선택`}{/if}
            </span>
            {#if comparing && (page.data.user || $guestFavorites.ids.length)}
                <a class="add-favorites" aria-label="관심 대회에서 추가" href="/mypage/favorites?compare=1">관심 대회<span>에서 추가</span></a>
            {/if}
        </div>
        <div class="head-actions">
            {#if comparing || results.length}
                <ComparisonActions {comparing} onopen={() => comparison?.openTable()} />
            {/if}
            <a class="eh-btn eh-btn--secondary eh-btn--sm back-link" href={monthHref}>{sourceMonth ? `${sourceMonth}월` : '월간'} 캘린더</a>
        </div>
    </header>

    {#if data.invalidMonth}
        <p class="month-warning" role="status">개최월의 형식이나 순서가 맞지 않아 해당 조건을 제외했습니다.
            <a href={resetMonths}>잘못된 개최월 지우기</a></p>
    {/if}
    <RaceFilterBar filters={data.filters} applied={data.applied} count={data.count} bind:nameDraft />

    <div class="results-head sr-only" id="race-results" tabindex="-1">
        <h2 class="eh-h2">{closingSoon ? '마감 임박 대회' : period === 'upcoming' && data.applied.status.length < 2 ? '다가오는 대회' : '검색 결과'}</h2>
        <span role="status">{data.count.toLocaleString()}개 대회</span>
    </div>
    {#if comparing}
        <RaceComparison bind:this={comparison} bind:rows={results} showSport={!sportTitle} byDeadline={closingSoon} latestFirst={data.latestFirst} />
    {/if}
    {#if results.length === 0}
        <div class="eh-panel empty">
            <p>{period === 'upcoming' ? '오늘 이후' : period === 'range' ? '선택한 기간에' : '전체 기간에'} 검색 조건에 맞는 대회가 없습니다.</p>
            {#if period !== 'all'}
                <a class="eh-btn eh-btn--md eh-btn--signal" href={periodHref(page.url, 'all', nameDraft)} data-sveltekit-noscroll>전체 기간에서 다시 찾기</a>
            {/if}
            {#if nameDraft.trim() && (data.applied.sport.length || data.applied.region.length || data.applied.status.length)}
                <a class="eh-btn eh-btn--secondary" href={nameOnlyLink} data-sveltekit-noscroll>대회명만으로 다시 찾기</a>
            {:else if period === 'all'}
                <a class="eh-btn eh-btn--secondary" href={comparing ? '/races?compare=1&period=upcoming' : '/races?period=upcoming'} data-sveltekit-noscroll>다가오는 대회 모두 보기</a>
            {/if}
        </div>
    {:else}
        {#if !comparing}<CalendarRaceList tabular showYear compactYear inlineSingleDates latestFirst={data.latestFirst} byDeadline={closingSoon} separateDays rows={results} showSport={!sportTitle} />{/if}

        {#if info.lastPage > 1}
            <nav class="pager" aria-label="페이지 이동">
                {#if info.hasPrevious}
                    <a class="pager__edge" href={pageHref(info.currentPage - 1)} rel="prev">이전</a>
                {:else}
                    <span class="pager__edge disabled" aria-disabled="true">이전</span>
                {/if}
                <span class="pager__position eh-data" aria-current="page">{info.currentPage} / {info.lastPage}</span>
                <div class="pager__nums">
                    {#each pageItems as item, i (item === 'gap' ? `gap-${i}` : item)}
                        {#if item === 'gap'}
                            <span class="pager__gap">…</span>
                        {:else}
                            <a class="pager__num eh-data" class:on={item === info.currentPage} href={pageHref(item)} aria-current={item === info.currentPage ? 'page' : undefined}>{item}</a>
                        {/if}
                    {/each}
                </div>
                {#if info.hasNext}
                    <a class="pager__edge" href={pageHref(info.currentPage + 1)} rel="next">다음</a>
                {:else}
                    <span class="pager__edge disabled" aria-disabled="true">다음</span>
                {/if}
            </nav>
            <p class="pager__info eh-micro eh-data">{info.from}–{info.to} / {info.total.toLocaleString()}</p>
        {/if}
    {/if}
</div>

<style>
    .month-warning { margin-bottom: var(--sp-3); color: var(--text-body); }
    .month-warning a { color: var(--text-accent); text-decoration: underline; }
    .races-page { max-width: 1200px; }
    .races-page .eh-page-head { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: var(--sp-2) var(--sp-4); margin-bottom: var(--sp-3); }
    .head-title { display: flex; align-items: baseline; flex-wrap: wrap; gap: var(--sp-2) var(--sp-3); }
    .head-sub { font-size: var(--text-caption); font-weight: 600; color: var(--text-muted); }
    .head-actions { display: flex; align-items: center; gap: var(--sp-2); }
    .back-link { white-space: nowrap; }
    .results-head { scroll-margin-top: calc(var(--header-height) + var(--sp-3)); }
    .empty a { margin-top: var(--sp-4); }
    /* The margins take back the padding, so the page keeps its position when comparison starts. */
    .races-page .comparing {
        position: sticky; top: var(--header-height); z-index: var(--z-sticky); background: var(--bg-section);
        padding-block: var(--sp-2);
        margin-block: calc(-1 * var(--sp-2)) calc(var(--sp-3) - var(--sp-2));
    }
    .add-favorites { color: var(--text-accent); font-size: 13px; font-weight: 600; padding-block: 6px; margin-block: -6px; }
    .add-favorites:hover { text-decoration: underline; }
    @media (max-width: 700px) {
        .add-favorites span { display: none; }
    }
    @media (max-width: 600px) {
        /* Two lines in both modes. Right-aligned actions leave the toggle in place when the table button joins them. */
        .head-title { flex: 1 0 100%; }
        .head-actions { margin-left: auto; }
    }

    /* ── Empty ────────────────────────────────────────────────────────────── */
    .empty {
        border: var(--border-hair);
        background: var(--surface-card);
        padding: 40px 24px;
        gap: var(--sp-4);
        text-align: center;
        display: flex;
        flex-direction: column;
        align-items: center;
    }
    .empty p {
        margin: 0;
        font-size: 14px;
        color: var(--text-muted);
    }

    /* ── Pager ────────────────────────────────────────────────────────────── */
    .pager {
        display: flex;
        align-items: center;
        justify-content: center;
        gap: 6px;
        margin-top: var(--sp-6);
        flex-wrap: wrap;
    }
    .pager__nums {
        display: flex;
        align-items: center;
        gap: 4px;
    }
    .pager__position { display: none; }
    .pager__edge,
    .pager__num {
        display: inline-flex;
        align-items: center;
        justify-content: center;
        min-width: 34px;
        height: 34px;
        padding: 0 10px;
        border: 1px solid var(--line);
        border-radius: var(--r-2);
        background: var(--paper-0);
        color: var(--text-body);
        font-family: var(--font-sans);
        font-size: 13px;
        font-weight: 600;
        text-decoration: none;
        transition: border-color var(--dur-fast) var(--ease-out), background var(--dur-fast) var(--ease-out);
    }
    .pager__num {
        padding: 0;
    }
    .pager__edge:hover,
    .pager__num:hover {
        border-color: var(--ink-900);
    }
    .pager__num.on {
        background: var(--ink-900);
        border-color: var(--ink-900);
        color: var(--paper-0);
    }
    .pager__edge.disabled {
        opacity: 0.35;
        pointer-events: none;
    }
    .pager__gap {
        padding: 0 4px;
        color: var(--text-faint);
    }
    .pager__info {
        text-align: center;
        color: var(--text-faint);
        margin: 10px 0 0;
    }
    @media (max-width: 640px) {
        .pager { gap: var(--sp-4); flex-wrap: nowrap; }
        .pager__nums { display: none; }
        .pager__position { display: block; font-size: 15px; font-weight: 700; white-space: nowrap; }
        .pager__edge { min-width: 64px; height: 44px; font-size: 14px; }
    }
</style>
