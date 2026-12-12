<script lang="ts">
    import { afterNavigate } from '$app/navigation';
    import { page } from '$app/stores';
    import RaceComparison from '$lib/components/races/RaceComparison.svelte';
    import { comparisonHref } from '$lib/race-compare';
    import RaceFilterBar from '$lib/components/races/RaceFilterBar.svelte';
    import CalendarRaceList from '$lib/components/calendar/CalendarRaceList.svelte';
    import { sportLabels } from '$lib/race';
    import { track } from '$lib/analytics';
    import { currentPageFromUrl, getPaginationInfo } from '$lib/pagination';

    let { data } = $props();
    const comparing = $derived($page.url.searchParams.get('compare') === '1');
    // Keep saves visible when exiting and re-entering comparison on the same search.
    let results = $derived(data.results);

    // Wait until the URL and applied filters belong to the same navigation.
    // Entering or leaving comparison does not constitute a new search.
    let lastSearchKey = '';
    afterNavigate(({ to }) => {
        if (!to) return;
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

    const upcomingOnly = $derived(!data.applied.monthFrom && !data.applied.monthTo && !data.applied.status.includes('finished'));
    const nameOnlyLink = $derived.by(() => {
        const params = new URLSearchParams();
        if (data.applied.name) params.set('name', data.applied.name);
        if (comparing) params.set('compare', '1');
        return '/races' + (params.size ? '?' + params : '');
    });
    let closingSoon = $derived(Array.isArray(data.applied.status) && data.applied.status.includes('closing_soon'));

    let sportTitle = $derived(() => {
        const sportArray = Array.isArray(data.applied.sport) ? data.applied.sport : data.applied.sport ? [data.applied.sport] : [];
        if (sportArray.length === 0) return '';
        if (sportArray.length === 1) return sportLabels[sportArray[0] as keyof typeof sportLabels] || '';
        return '';
    });

    let title = $derived(closingSoon ? '마감 임박 대회' : sportTitle() ? `${sportTitle()} 대회 목록` : '전체 대회');
    let metaDescription = $derived(`국내 ${sportTitle() || '엔듀어런스'} 대회 일정을 확인하세요.`);

    let ogImagePath = $derived.by(() => {
        const sportArray = Array.isArray(data.applied.sport)
            ? data.applied.sport
            : data.applied.sport ? [data.applied.sport] : [];
        if (sportArray.length === 1) {
            const slug = String(sportArray[0]).replace('_', '-');
            if (['running', 'swimming', 'cycling', 'triathlon', 'trail-running'].includes(slug)) {
                return `/images/og-${slug}.png`;
            }
        }
        return '/images/og-image.png';
    });
    let ogImage = $derived(`${data.appUrl}${ogImagePath}`);

    // ── Pagination (DS) ───────────────────────────────────────────────────────
    let info = $derived(getPaginationInfo(data, currentPageFromUrl($page.url)));
    function pageHref(n: number): string {
        const sp = new URLSearchParams($page.url.search);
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
    <meta property="og:type" content="website" />
    <meta property="og:title" content="{title} - 엔듀로허브" />
    <meta property="og:description" content={metaDescription} />
    <meta property="og:image" content={ogImage} />
    <meta property="og:image:width" content="1200" />
    <meta property="og:image:height" content="630" />
    <meta name="twitter:image" content={ogImage} />
</svelte:head>

<div class="v-container eh-page races-page">
    <header class="eh-page-head">
        <a class="back-link" href="/">‹ 월간 캘린더</a>
        <h1 class="eh-h1">대회 검색</h1>
    </header>

    <RaceFilterBar filters={data.filters} applied={data.applied} />

    <div class="results-head">
        <h2 class="eh-h2">{closingSoon ? '마감 임박 대회' : data.applied.monthFrom || data.applied.monthTo || data.applied.status.includes('finished') ? '검색 결과' : '다가오는 대회'}</h2>
        <span>{data.count.toLocaleString()}개 대회</span>
        {#if !comparing && results.length}
            <a class="eh-btn eh-btn--sm eh-btn--secondary compare-link" href={comparisonHref($page.url, true)} data-sveltekit-noscroll>대회 비교</a>
        {/if}
    </div>
    {#if comparing}
        <RaceComparison bind:rows={results} showSport={!sportTitle()} />
    {/if}
    {#if results.length === 0}
        <div class="eh-panel empty">
            <p>{upcomingOnly ? '오늘 이후 열리는 대회 중 조건에 맞는 대회가 없습니다.' : '선택한 기간과 조건에 맞는 대회가 없습니다.'}</p>
            {#if data.applied.name && (data.applied.sport.length || data.applied.region.length || data.applied.status.length || !upcomingOnly)}
                <a class="eh-btn eh-btn--secondary" href={nameOnlyLink} data-sveltekit-noscroll>대회명만으로 다시 찾기</a>
            {:else}
                <a class="eh-btn eh-btn--secondary" href={comparing ? '/races?compare=1' : '/races'} data-sveltekit-noscroll>다가오는 대회 모두 보기</a>
            {/if}
        </div>
    {:else}
        {#if !comparing}<CalendarRaceList rows={results} showSport={!sportTitle()} />{/if}

        {#if info.lastPage > 1}
            <nav class="pager" aria-label="페이지 이동">
                <a class="pager__edge" class:disabled={!info.hasPrevious} href={pageHref(info.currentPage - 1)} aria-disabled={!info.hasPrevious} tabindex={!info.hasPrevious ? -1 : undefined}>← 이전</a>
                <div class="pager__nums">
                    {#each pageItems as item, i (item === 'gap' ? `gap-${i}` : item)}
                        {#if item === 'gap'}
                            <span class="pager__gap">…</span>
                        {:else}
                            <a class="pager__num eh-data" class:on={item === info.currentPage} href={pageHref(item)} aria-current={item === info.currentPage ? 'page' : undefined}>{item}</a>
                        {/if}
                    {/each}
                </div>
                <a class="pager__edge" class:disabled={!info.hasNext} href={pageHref(info.currentPage + 1)} aria-disabled={!info.hasNext} tabindex={!info.hasNext ? -1 : undefined}>다음 →</a>
            </nav>
            <p class="pager__info eh-micro eh-data">{info.from}–{info.to} / {info.total.toLocaleString()}</p>
        {/if}
    {/if}
</div>

<style>
    .back-link { width: fit-content; color: var(--text-muted); font-size: 13px; font-weight: 600; }
    .back-link:hover { color: var(--text-accent); text-decoration: underline; }
    .compare-link { margin-left: auto; }
    .results-head { display: flex; align-items: center; gap: var(--caption-gap); flex-wrap: wrap; margin-block: var(--sp-5) var(--sp-3); }
    .results-head span { font-size: 13px; color: var(--text-muted); font-weight: 600; }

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
</style>
