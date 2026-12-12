<script lang="ts">
    import { goto } from '$app/navigation';
    import { Button, Select } from '$lib/components/eh';
    import Pagination from '$lib/components/Pagination.svelte';
    import { formatDistanceToNow } from '$lib/date';
    import { DEFAULT_PAGE_SIZE } from '$lib/pagination';
    import type { Post } from '$lib/types';

    let { data } = $props();

    // ── Category definitions ────────────────────────────────────────
    type CatKey = 'all' | 'race_review' | 'question' | 'free' | 'injury' | 'gear' | 'training';
    const CATS: Record<CatKey, { label: string }> = {
        all:         { label: '전체' },
        race_review: { label: '대회 후기' },
        question:    { label: 'Q&A' },
        free:        { label: '자유' },
        injury:      { label: '부상/재활' },
        gear:        { label: '장비' },
        training:    { label: '훈련' },
    };

    const selectedCat = $derived((data.category as CatKey) || 'all');
    const selectedSort = $derived(data.sort || 'latest');
    const searchInput = $derived(data.search?.trim() || '');
    let searchDraft = $derived(searchInput);
    const categories = Object.entries(CATS).map(([value, category]) => ({
        value, label: value === 'all' ? '전체 분류' : category.label
    }));
    const sortOptions = [{ value: 'latest', label: '최신순' }, { value: 'popular', label: '인기순' }];

    // ── Navigation helpers ───────────────────────────────────────────
    function navigate(overrides: Record<string, string | null> = {}) {
        const params = new URLSearchParams();
        const cat = overrides.category !== undefined ? overrides.category : selectedCat;
        const sort = overrides.sort !== undefined ? overrides.sort : selectedSort;
        const search = overrides.search !== undefined ? overrides.search : searchInput;
        if (cat && cat !== 'all') params.set('category', cat);
        if (sort && sort !== 'latest') params.set('sort', sort);
        if (search && search.trim()) params.set('search', search.trim());
        const qs = params.toString();
        goto('/community' + (qs ? '?' + qs : ''), { keepFocus: true, noScroll: true });
    }

    function selectCat(k: CatKey) {
        navigate({ category: k === 'all' ? null : k, page: null });
    }

    function selectSort(s: string) {
        navigate({ sort: s !== 'latest' ? s : null, page: null });
    }

    function handleSearch(e: Event) {
        e.preventDefault();
        navigate({ search: searchDraft.trim() || null, page: null });
    }

    function clearSearch() {
        searchDraft = '';
        navigate({ search: null, page: null });
    }

    // ── Derived ──────────────────────────────────────────────────────
    const posts = $derived(data.results as Post[]);
    const sidebar = $derived(data.sidebar);
    const totalCount = $derived(data.count ?? 0);

    // ── Helpers ──────────────────────────────────────────────────────
    const CAT_LABELS: Record<string, string> = {
        race_review: '대회 후기',
        question:    'Q&A',
        free:        '자유',
        injury:      '부상/재활',
        gear:        '장비',
        training:    '훈련',
    };

    function catLabel(cat: string | null | undefined): string {
        if (!cat) return '자유';
        return CAT_LABELS[cat] ?? cat;
    }

    // Result card data — post has a tagged race with sport + result data in title
    // We rely on taggedRaces for the race label; no dedicated result fields on Post
    function hasResultCard(post: Post): boolean {
        return (
            (post.category === 'race_review') &&
            post.taggedRaces != null &&
            post.taggedRaces.length > 0
        );
    }

    // Excerpt from contentText
    function excerpt(post: Post): string {
        const text = (post.contentText || post.content?.replace(/<[^>]*>/g, '') || '').trim();
        return text.length > 160 ? text.slice(0, 160) + '…' : text;
    }
</script>

<svelte:head>
    <title>커뮤니티 - 엔듀로허브</title>
    <meta name="description" content="대회 후기, Q&A, 자유로운 이야기를 나눠보세요." />
    <meta property="og:type" content="website" />
    <meta property="og:title" content="커뮤니티 - 엔듀로허브" />
    <meta property="og:description" content="대회 후기, Q&A, 자유로운 이야기를 나눠보세요." />
    <meta property="og:image" content="{data.appUrl}/images/og-image.png" />
    <meta property="og:image:width" content="1200" />
    <meta property="og:image:height" content="630" />
    <meta name="twitter:image" content="{data.appUrl}/images/og-image.png" />
</svelte:head>

<div class="v-container eh-page">
    <header class="hd">
        <h1 class="eh-h1">커뮤니티</h1>
        <Button href="/posts/create" variant="secondary">글쓰기</Button>
    </header>

    <div class="layout">
        <section class="eh-panel feed" aria-labelledby="feed-heading">
            <form class="search-form" role="search" onsubmit={handleSearch}>
                <Select ariaLabel="게시글 분류" options={categories} value={selectedCat} onchange={(event) => selectCat((event.target as HTMLSelectElement).value as CatKey)} />
                <input class="eh-input search-input" type="search" placeholder="제목·내용·작성자 검색" bind:value={searchDraft} aria-label="게시글 검색" />
                <Button type="submit" variant="signal">검색</Button>
            </form>
            {#if searchInput}
                <div class="search-banner">
                    <span>“{searchInput}”</span>
                    <button type="button" onclick={clearSearch}>검색 지우기 ×</button>
                </div>
            {/if}

            <div class="feed-head">
                <div class="feed-title">
                    <h2 id="feed-heading">{searchInput ? '검색 결과' : (selectedSort === 'popular' ? '인기 게시글' : '최근 게시글')}</h2>
                    <span>{totalCount.toLocaleString()}개</span>
                </div>
                <Select ariaLabel="게시글 정렬" options={sortOptions} value={selectedSort} onchange={(event) => selectSort((event.target as HTMLSelectElement).value)} />
            </div>

            {#if posts.length === 0}
                <div class="empty">
                    <p>{searchInput ? '검색 결과가 없습니다.' : '아직 작성된 글이 없습니다.'}</p>
                    {#if searchInput}
                        <Button variant="secondary" onclick={clearSearch}>검색 지우기</Button>
                    {:else}
                        <Button href="/posts/create" variant="secondary">첫 글 작성하기</Button>
                    {/if}
                </div>
            {:else}
                {#each posts as post (post.id)}
                    <a href={'/posts/' + post.id} class="post-row">
                        <div class="post-top">
                            <span class="cat-chip">{catLabel(post.category)}</span>
                            <h3 class="post-title">{post.title}</h3>
                        </div>
                        <div class="post-meta eh-data">
                            <time datetime={post.createdAt}>{post.createdAtFormatted || formatDistanceToNow(post.createdAt)}</time>
                            {#if post.category === 'question' && post.commentCount === 0}
                                <span class="unanswered">답변 대기</span>
                            {:else}
                                <span>댓글 {post.commentCount}</span>
                            {/if}
                            <span>{post.nickname}</span>
                            {#if post.likeCount}<span>추천 {post.likeCount}</span>{/if}
                        </div>
                        {#if hasResultCard(post)}
                            <p class="tagged-race">{post.taggedRaces?.[0]?.title}</p>
                        {/if}
                        {#if post.contentText || post.content}<p class="post-snip">{excerpt(post)}</p>{/if}
                    </a>
                {/each}
                {#if data.count > DEFAULT_PAGE_SIZE}
                    <div class="pag-wrap"><Pagination paginated={data} showInfo scrollToTop /></div>
                {/if}
            {/if}
        </section>

        {#if sidebar?.upcomingRaces?.length || sidebar?.popularPosts?.length}
            <aside class="rail" aria-label="커뮤니티와 대회 소식">
                {#if sidebar.upcomingRaces?.length}
                    <section class="eh-panel rail-box">
                        <h2 class="eh-h2">다가오는 대회</h2>
                        {#each sidebar.upcomingRaces.slice(0, 4) as race (race.id)}
                            <a href={'/races/' + race.id} class="rail-row">
                                {#if race.raceDate}<span class="rail-date eh-data">{race.raceDate.slice(5).replace('-', '.')}</span>{/if}
                                <span>{race.title}</span>
                            </a>
                        {/each}
                    </section>
                {/if}
                {#if sidebar.popularPosts?.length}
                    <section class="eh-panel rail-box">
                        <h2 class="eh-h2">지금 뜨는 글</h2>
                        {#each sidebar.popularPosts.slice(0, 5) as post (post.id)}
                            <a href={'/posts/' + post.id} class="rail-row"><span>{post.title}</span></a>
                        {/each}
                    </section>
                {/if}
            </aside>
        {/if}
    </div>
</div>

<style>
    .hd { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: var(--sp-3); margin-bottom: var(--sp-6); }
    .hd :global(.eh-btn) { color: var(--text-accent); }
    .layout { display: grid; grid-template-columns: minmax(0, 2.5fr) minmax(0, 1fr); align-items: start; gap: var(--sp-5); }
    .feed { min-width: 0; padding: var(--sp-5) var(--sp-6) 0; }
    .search-form { display: grid; grid-template-columns: auto minmax(0, 1fr) auto; align-items: center; gap: var(--sp-2); }
    .search-input { width: 100%; min-width: 0; }
    .search-form :global(.eh-btn) { padding-inline: 14px; }
    .search-banner { display: flex; align-items: center; flex-wrap: wrap; justify-content: space-between; gap: var(--sp-2); margin-top: var(--sp-3); font-size: 13px; color: var(--text-muted); }
    .search-banner button { color: var(--text-accent); }
    .feed-head {
        display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap;
        gap: var(--caption-gap); padding: var(--sp-4) 0 var(--sp-2); border-bottom: var(--border-hair);
    }
    .feed-title { display: flex; align-items: center; flex-wrap: wrap; gap: var(--sp-1) var(--caption-gap); }
    .feed-title h2 { color: var(--text-strong); font-size: var(--text-h3); font-weight: 700; line-height: var(--leading-tight); }
    .feed-title span { color: var(--text-muted); font-size: 13px; font-weight: 600; }
    .feed-head :global(.eh-select) { min-height: 36px; background: transparent; border-color: transparent; font-size: 13px; color: var(--text-muted); }
    .feed-head :global(.eh-select:hover) { border-color: var(--line-control); }
    .post-row {
        display: grid; grid-template-columns: minmax(0, 1fr); position: relative; gap: 6px;
        margin-inline: calc(-1 * var(--sp-2)); padding: 14px var(--sp-2);
        color: inherit; border-radius: var(--r-2); text-decoration: none; overflow-wrap: anywhere;
        transition: background-color var(--dur-fast) var(--ease-out);
    }
    .post-row + .post-row::before {
        content: ''; position: absolute; inset: 0 var(--sp-2) auto;
        border-top: var(--border-hair); pointer-events: none;
    }
    .pag-wrap { border-top: var(--border-hair); }
    .post-row:focus-visible { z-index: 1; }
    .post-top {
        --post-title-size: 16px;
        --post-title-line: calc(var(--post-title-size) * var(--leading-tight));
        display: grid; grid-template-columns: auto minmax(0, 1fr); align-items: start; gap: var(--caption-gap);
    }
    .cat-chip {
        display: inline-flex; align-items: center; min-height: var(--post-title-line);
        padding: 0 6px; border-radius: var(--r-1); background: var(--bg-section);
        color: var(--text-muted); font-size: 12px; line-height: var(--leading-tight); white-space: nowrap;
        transition: background-color var(--dur-fast) var(--ease-out);
    }
    .post-title {
        min-width: 0; font-size: var(--post-title-size); line-height: var(--post-title-line); font-weight: 700; color: var(--text-strong);
        transition: color var(--dur-fast) var(--ease-out);
    }
    @media (hover: hover) {
        .post-row:hover { background: var(--bg-section); }
        .post-row:hover .cat-chip { background: var(--paper-100); }
        .post-row:hover .post-title { color: var(--text-accent); }
    }
    .post-snip {
        overflow: hidden; white-space: nowrap; text-overflow: ellipsis;
        color: var(--text-muted); font-size: 14px;
    }
    .tagged-race, .unanswered { color: var(--text-accent); font-size: 13px; font-weight: 600; }
    .post-meta { display: flex; align-items: baseline; flex-wrap: wrap; gap: 4px 10px; color: var(--text-muted); font-size: 12px; }
    .pag-wrap { padding-block: var(--sp-4); }
    .empty { display: grid; justify-items: center; gap: var(--sp-3); padding: var(--sp-8) 0; font-size: 14px; color: var(--text-muted); }
    .rail { display: grid; gap: var(--sp-4); }
    .rail-box { padding: var(--sp-4); }
    .rail-box h2 { margin-bottom: var(--sp-2); }
    .rail-row { display: flex; gap: var(--caption-gap); align-items: baseline; padding: 11px 0; font-size: 14px; text-decoration: none; overflow-wrap: anywhere; }
    .rail-row + .rail-row { border-top: var(--border-hair); }
    .rail-row:hover { color: var(--text-accent); }
    .rail-date { flex: none; color: var(--text-accent); font-weight: 700; font-size: 13px; }

    @media (max-width: 800px) {
        .hd { margin-bottom: var(--sp-4); }
        .layout { grid-template-columns: minmax(0, 1fr); }
        .feed { padding: 14px 14px 0; }
        .search-form { grid-template-columns: minmax(0, 1fr) auto; }
        .search-form :global(.eh-select-wrap) { grid-column: 1 / -1; }
        .feed-head { padding-top: var(--sp-3); }
        .post-meta { gap: 4px 8px; }
    }
</style>
