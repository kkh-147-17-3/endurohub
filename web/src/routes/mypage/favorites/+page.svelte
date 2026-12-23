<script lang="ts">
    import { page } from '$app/state';
    import { invalidateAll } from '$app/navigation';
    import { comparisonHref } from '$lib/race-compare';
    import { guestFavorites, updateGuestFavorites } from '$lib/guest-favorites-store';
    import { clientApiFetch } from '$lib/api.client';
    import { track } from '$lib/analytics';
    import SignInForm from '$lib/components/SignInForm.svelte';
    import CalendarRaceList from '$lib/components/calendar/CalendarRaceList.svelte';
    import RaceComparison from '$lib/components/races/RaceComparison.svelte';
    import Pagination from '$lib/components/Pagination.svelte';
    import { DEFAULT_PAGE_SIZE } from '$lib/pagination';
    import type { Race } from '$lib/types';

    let { data } = $props();
    type Preview = { results: Race[]; missing: number[]; aliases: Record<string, number> };
    let preview = $state<Preview | null>(null);
    let loadFailed = $state(false);
    let refresh = $state(0);
    let importing = $state(false);
    let message = $state('');
    let problem = $state('');
    const ids = $derived($guestFavorites.ids);
    const comparing = $derived(page.url.searchParams.get('compare') === '1');
    const user = $derived(data.user);
    const localRows = $derived(preview?.results ?? []);
    const rows = $derived(user ? data.results : localRows);
    const futureYears = $derived([...new Set<number>((rows as Race[])
        .filter(race => !race.scheduleUnderReview && race.status !== 'cancelled')
        .map(race => Number(race.raceDate?.slice(0, 4)))
        .filter(year => year > data.currentYear))].sort((a, b) => a - b));
    const count = $derived(user ? data.count : localRows.length);
    const loading = $derived(!$guestFavorites.ready || (ids.length > 0 && !preview && !loadFailed));

    // Refresh status and dates from the public catalog. A failed preview never
    // removes bookmarks. Discard stale responses after a tab or account change.
    $effect(() => {
        const requested = ids;
        refresh;
        user;
        preview = null;
        loadFailed = false;
        if (!requested.length) return;
        let current = true;
        clientApiFetch<Preview>('/races/favorites/preview/', {
            method: 'POST', body: { ids: requested }
        }).then(result => {
            if (!current) return;
            if (!Array.isArray(result.results) || !Array.isArray(result.missing) || !result.aliases) {
                loadFailed = true;
                return;
            }
            preview = result;
        }).catch(() => { if (current) loadFailed = true; });
        return () => { current = false; };
    });

    function remove(remove: number[]) {
        message = '';
        problem = updateGuestFavorites({ remove });
    }

    async function importToAccount() {
        if (!user || !preview || importing || !localRows.length) return;
        const requested = ids.filter(id => !preview?.missing.includes(id));
        const account = user.id;
        importing = true;
        message = problem = '';
        try {
            const result = await clientApiFetch<{ saved: number[]; missing: number[] }>(
                '/races/favorites/import/', { method: 'POST', body: { ids: requested, account_id: account } }
            );
            if (!Array.isArray(result.saved) || !result.saved.length) {
                problem = '계정과 대회 정보를 확인할 수 없습니다. 새로고침 후 다시 시도해 주세요.';
                return;
            }
            const saved = requested.filter(id => result.saved.includes(id));
            if (!saved.length) throw new Error('No saves acknowledged');
            track('guest_favorite_import');
            const error = updateGuestFavorites({ remove: saved });
            message = '계정의 관심 대회에 저장했습니다.';
            if (error) problem = '이 브라우저의 저장 목록은 정리하지 못했습니다.';
            else if (saved.length < requested.length) problem = '옮기지 못한 대회는 이 브라우저에 남아 있습니다.';
            await invalidateAll();
        } catch {
            problem = message ? '계정 목록을 새로고침해 주세요.' : '가져오지 못했습니다. 이 브라우저에 저장한 대회는 그대로 있습니다.';
        } finally {
            importing = false;
        }
    }
</script>

<svelte:head>
    <title>관심 대회 - 엔듀로허브</title>
    <meta name="robots" content="noindex" />
</svelte:head>

{#snippet localList()}
    {#if localRows.length}
        <CalendarRaceList showYear rows={localRows} groupByDate={false}>
            {#snippet action(race)}
                <button class="remove" disabled={importing} aria-label={race.title + ' 브라우저에서 삭제'}
                    onclick={() => remove(ids.filter(id => (preview?.aliases[id] ?? id) === race.id))}>
                    <span aria-hidden="true">×</span>
                </button>
            {/snippet}
        </CalendarRaceList>
    {/if}
{/snippet}

<div class="v-container eh-page favorites">
    <header class="eh-page-head">
        <a class="back" href={user ? '/mypage' : '/races'}>‹ {user ? '마이페이지' : '대회 검색'}</a>
        <div class="heading">
            <h1 class="eh-h1">관심 대회</h1>
            {#if user || count}<span class="total eh-data">{count}개</span>{/if}
            {#if !comparing && count}
                <a class="eh-btn eh-btn--sm eh-btn--secondary" href={comparisonHref(page.url, true)} data-sveltekit-noscroll>대회 비교</a>
            {/if}
        </div>
        {#if !user}
            <p>이 브라우저에만 저장됩니다. <span>사이트 데이터를 지우면 목록도 사라집니다.</span></p>
        {/if}
    </header>

    {#if message}<p class="message" role="status">{message}</p>{/if}
    {#if problem}<p class="issue" role="alert">{problem}</p>{/if}
    {#if $guestFavorites.unavailable}
        <p class="issue" role="alert">브라우저 저장소를 열 수 없습니다. 사이트 데이터 설정을 확인해 주세요.</p>
    {:else if loadFailed}
        <div class="notice" role="alert">
            <p>저장한 대회의 최신 정보를 불러오지 못했습니다.</p>
            <button class="eh-btn eh-btn--secondary eh-btn--sm" onclick={() => refresh++}>다시 시도</button>
        </div>
    {:else if loading && (!user || ids.length)}
        <p role="status">저장한 대회를 불러오는 중입니다.</p>
    {:else if preview}
        {#if user && localRows.length}
            <section class="transfer" aria-label="브라우저에서 가져오기">
                <h2 class="eh-h2">이 브라우저에 저장한 대회</h2>
                <p>아래 대회를 {user.nickname || '현재 로그인한 회원'}님의 계정으로 옮깁니다. 이미 저장한 대회는 한 번만 남습니다.</p>
                {@render localList()}
                <button class="eh-btn eh-btn--signal eh-btn--md" disabled={importing} onclick={importToAccount}>
                    {importing ? '옮기는 중' : localRows.length + '개 대회 계정으로 옮기기'}
                </button>
            </section>
        {:else if !user && localRows.length}
            <div class="notice">
                <p>다른 기기에서도 확인하려면 로그인 후 계정으로 옮겨 주세요.</p>
                <SignInForm returnTo="/mypage/favorites">
                    <button type="submit" class="eh-btn eh-btn--sm eh-btn--secondary">로그인</button>
                </SignInForm>
            </div>
        {/if}
        {#if preview.missing.length}
            <div class="notice">
                <p>더 이상 조회할 수 없는 대회가 {preview.missing.length}개 있습니다.</p>
                <button class="eh-btn eh-btn--secondary eh-btn--sm" disabled={importing}
                    onclick={() => remove(preview?.missing ?? [])}>조회 불가 항목 지우기</button>
            </div>
        {/if}
    {/if}

    {#if user && localRows.length}<h2 class="eh-h2">계정에 저장한 대회</h2>{/if}
    {#if comparing}
        <RaceComparison {rows} favorites />
    {:else if user && rows.length}
        {#if futureYears.length}
            <nav class="seasons" aria-label="저장한 대회의 다음 시즌">
                {#each futureYears as year (year)}
                    <a class="eh-btn eh-btn--sm eh-btn--secondary" href={'/timeline?year=' + year}>{year}년 시즌 보기</a>
                {/each}
            </nav>
        {/if}
        <CalendarRaceList showYear {rows} groupByDate={false} />
    {:else if !user && rows.length}
        {@render localList()}
    {:else if user || (!loading && !ids.length && !$guestFavorites.unavailable)}
        <section class="eh-panel empty">
            <h2 class="eh-h2">아직 저장한 대회가 없습니다</h2>
            <p>대회 상세에서 ‘관심 대회 저장’을 누르면 여기서 접수 일정을 확인할 수 있어요.</p>
            <a href="/races" class="eh-btn eh-btn--signal eh-btn--md">대회 둘러보기</a>
        </section>
    {/if}
    {#if user && data.count > DEFAULT_PAGE_SIZE && rows.length}
        <Pagination paginated={data} showInfo scrollToTop />
    {/if}
</div>

<style>
    .back {
        width: fit-content;
        scroll-margin-top: calc(var(--header-height) + var(--sp-3));
        color: var(--text-muted);
        font-size: var(--text-caption);
        font-weight: var(--w-strong);
    }
    .back:hover { color: var(--text-accent); text-decoration: underline; }
    .seasons { display: flex; flex-wrap: wrap; gap: var(--sp-2); margin-bottom: var(--sp-3); }
    .heading, .notice { display: flex; align-items: center; flex-wrap: wrap; gap: var(--sp-3); }
    .heading a { margin-left: auto; }
    .eh-page-head p span { display: inline-block; }
    .total, p { color: var(--text-muted); font-size: 14px; line-height: 1.55; word-break: keep-all; overflow-wrap: anywhere; }
    .notice, .transfer { background: var(--bg-section); border-radius: var(--r-panel); padding: var(--sp-4); margin-bottom: var(--sp-4); }
    .notice { justify-content: space-between; }
    .notice p { flex: 1 1 180px; }
    .transfer { display: grid; gap: var(--sp-3); }
    .transfer > button { justify-self: start; }
    .remove { font-size: 22px; color: var(--text-muted); width: 44px; min-height: 44px; margin-left: -10px; cursor: pointer; }
    .remove:hover { color: var(--danger); }
    .empty {
        display: grid;
        justify-items: center;
        gap: var(--heading-gap);
        padding: var(--sp-12) var(--sp-6);
        text-align: center;
        word-break: keep-all;
        text-wrap: balance;
    }
    .empty a { margin-top: var(--heading-gap); }
    @media (max-width: 800px) {
        .empty { padding: var(--sp-8) var(--sp-4); }
    }
    .message, .issue, .favorites > h2 { margin-bottom: var(--sp-3); }
    .message { color: var(--text-accent); }
    .issue { color: var(--danger); }
</style>
