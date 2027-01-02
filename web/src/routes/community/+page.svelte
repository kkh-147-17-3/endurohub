<script lang="ts">
    import ShareMeta from '$lib/components/ShareMeta.svelte';
    import { goto } from '$app/navigation';
    import { Button, Select } from '$lib/components/eh';
    import Pagination from '$lib/components/Pagination.svelte';
    import { formatDistanceToNow } from '$lib/date';
    import { DEFAULT_PAGE_SIZE } from '$lib/pagination';
    import type { Post } from '$lib/types';
    import { raceCanonicalPath } from '$lib/seo/race-url';
    import { postExcerpt } from '$lib/utils';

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
        goto(`/community${qs ? `?${qs}` : ''}`, { keepFocus: true, noScroll: true });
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
    const sidebarRaces = $derived((sidebar?.upcomingRaces ?? []).filter((race) => !!race.slug));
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
        return postExcerpt(post.contentText || post.content || '');
    }
</script>

<svelte:head>
    <title>커뮤니티 - 엔듀로허브</title>
    <meta name="description" content="대회 후기, Q&A, 자유로운 이야기를 나눠보세요." />
</svelte:head>

<ShareMeta
    title="커뮤니티"
    description="대회에 다녀온 후기를 읽고 훈련과 장비, 첫 출전에 대한 질문을 나눠보세요."
    image="/images/og-community.png"
    imageAlt="엔듀로허브 커뮤니티"
/>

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
                    <button type="button" onclick={clearSearch}>검색 지우기</button>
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
                        <p>검색어를 바꿔 보거나 더 짧은 단어로 검색해 보세요.</p>
                    {:else}
                        <Button href="/posts/create" variant="secondary">첫 글 작성하기</Button>
                    {/if}
                </div>
            {:else}
                {#each posts as post (post.id)}
                    <a href={`/posts/${post.id}`} class="post-row eh-row eh-row--wide">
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

            <aside class="rail" aria-label="커뮤니티와 대회 소식">
                {#if sidebarRaces.length}
                    <section class="eh-panel rail-box">
                        <div class="rail-head"><h2 class="eh-h2">접수 중인 가까운 대회</h2><a href="/races">전체 일정</a></div>
                        {#each sidebarRaces.slice(0, 4) as race (race.id)}
                            <a href={raceCanonicalPath(race.slug)} class="rail-row eh-row eh-row--wide">
                                {#if race.raceDate}<span class="rail-date eh-data">{race.raceDate.slice(5).replace('-', '.')}</span>{/if}
                                <span class="rail-title">{race.title}</span>
                            </a>
                        {/each}
                    </section>
                {/if}
                {#if sidebar?.popularPosts?.length}
                    <section class="eh-panel rail-box">
                        <h2 class="eh-h2">지금 뜨는 글</h2>
                        {#each sidebar.popularPosts.slice(0, 5) as post (post.id)}
                            <a href={`/posts/${post.id}`} class="rail-row eh-row eh-row--wide"><span>{post.title}</span></a>
                        {/each}
                    </section>
                {/if}
                <section class="eh-panel rail-box">
                    <div class="rail-head"><h2 class="eh-h2">함께 쓰는 도구</h2><a href="/tools">도구 전체</a></div>
                    <a class="rail-row rail-tool eh-row" href="/tools/pace-calculator"><span>페이스 계산기</span><small>목표 시간 역산</small></a>
                    <a class="rail-row rail-tool eh-row" href="/tools/race-plan"><span>구간표 만들기</span><small>거리별 배분</small></a>
                    <a class="rail-row rail-tool eh-row" href="/races?compare=1"><span>대회 비교</span><small>일정·참가비</small></a>
                    <a class="rail-row rail-tool eh-row" href="/running-terms"><span>러닝 용어 사전</span><small>부상·훈련</small></a>
                </section>
                <section class="eh-panel rail-box"><h2 class="eh-h2">분류 안내</h2><p class="rail-note">대회 후기부터 훈련과 장비, 부상·질문까지 주제에 맞게 선택해 이야기를 나눠 보세요.</p></section>
            </aside>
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
    .search-banner span { min-width: 0; overflow-wrap: anywhere; }
    .search-banner button { min-height: 36px; color: var(--text-accent); }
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
        padding-block: 14px;
        color: inherit; text-decoration: none; overflow-wrap: anywhere;
    }
    .post-row + .post-row::before {
        content: ''; position: absolute; inset: 0 var(--sp-2) auto;
        border-top: var(--border-hair); pointer-events: none;
    }
    .pag-wrap { border-top: var(--border-hair); }
    .post-top {
        --post-title-size: 16px;
        --post-title-line: calc(var(--post-title-size) * var(--leading-tight));
        display: grid; grid-template-columns: auto minmax(0, 1fr); align-items: start; gap: var(--caption-gap);
    }
    .cat-chip {
        display: inline-flex; align-items: center; min-height: var(--post-title-line);
        padding: 0 6px; border-radius: var(--r-1); background: var(--bg-section);
        color: var(--text-muted); font-size: 12px; line-height: var(--leading-tight); white-space: nowrap;
    }
    .post-title {
        min-width: 0; font-size: var(--post-title-size); line-height: var(--post-title-line); font-weight: 700; color: var(--text-strong);
        transition: color var(--dur-fast) var(--ease-out);
    }
    @media (hover: hover) and (pointer: fine) {
        .post-row:hover .cat-chip { background: var(--surface-card); }
        .post-row:hover .post-title { color: var(--text-accent); }
    }
    .post-snip {
        overflow: hidden; white-space: nowrap; text-overflow: ellipsis;
        color: var(--text-muted); font-size: 14px;
    }
    .tagged-race, .unanswered { color: var(--text-accent); font-size: 13px; font-weight: 600; }
    .post-meta { display: flex; align-items: baseline; flex-wrap: wrap; gap: 4px 10px; color: var(--text-muted); font-size: 12px; }
    .pag-wrap { padding-block: var(--sp-4); }
    .empty { display: grid; justify-items: center; gap: var(--sp-3); padding: var(--sp-8) 0; font-size: 14px; color: var(--text-muted); text-align: center; word-break: keep-all; }
    .rail { display: grid; grid-template-columns: minmax(0, 1fr); gap: var(--sp-4); }
    .rail-box { padding: var(--sp-4) var(--sp-5); }
    .rail-head { display: flex; align-items: baseline; justify-content: space-between; gap: var(--sp-2); margin-bottom: var(--sp-2); }
    .rail-head a { font-size: var(--text-xs); font-weight: 600; color: var(--text-accent); text-decoration: none; white-space: nowrap; }
    .rail-head a:hover { text-decoration: underline; }
    .rail-box > h2 { margin-bottom: var(--sp-2); }
    .rail-note { margin: 0; font-size: var(--text-caption); color: var(--text-muted); line-height: 1.55; }
    .rail-row { display: flex; gap: var(--caption-gap); align-items: baseline; padding-block: 10px; font-size: 14px; text-decoration: none; overflow-wrap: anywhere; }
    .rail-tool { justify-content: space-between; }
    .rail-tool small { font-size: var(--text-xs); color: var(--text-faint); white-space: nowrap; }
    .rail-title { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
    .rail-row + .rail-row { border-top: var(--border-hair); }
    @media (hover: hover) and (pointer: fine) {
        .rail-row:hover { color: var(--text-accent); }
    }
    .rail-date { flex: none; color: var(--text-accent); font-weight: 700; font-size: 13px; }

    @media (max-width: 768px) {
        .hd { margin-bottom: var(--sp-4); }
        .layout { grid-template-columns: minmax(0, 1fr); }
        .feed { padding: 14px 14px 0; }
        .search-form { grid-template-columns: minmax(0, 1fr) auto; }
        .search-form :global(.eh-select-wrap) { grid-column: 1 / -1; }
        .feed-head { padding-top: var(--sp-3); }
        .post-meta { gap: 4px 8px; }
    }
</style>
