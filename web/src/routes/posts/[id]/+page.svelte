<script lang="ts" module>
    declare const Kakao: any;
</script>

<script lang="ts">
    import { listReturnHref } from '$lib/list-return.svelte';
    import ShareMeta from '$lib/components/ShareMeta.svelte';
    import { shareImageUrl } from '$lib/og/urls';
    import { page } from '$app/state';
    import { onDestroy } from 'svelte';
    import { SvelteSet } from 'svelte/reactivity';
    import { goto } from '$app/navigation';
    import CommentList from '$lib/components/CommentList.svelte';
    import ConfirmDialog from '$lib/components/eh/ConfirmDialog.svelte';
    import Field from '$lib/components/eh/Field.svelte';
    import ImageViewer from '$lib/components/eh/ImageViewer.svelte';
    import ShareDialog from '$lib/components/eh/ShareDialog.svelte';
    import SportTag from '$lib/components/eh/SportTag.svelte';
    import { menuButton } from '$lib/components/eh/menuButton';
    import { copyWithNotice, notify } from '$lib/notify';
    import { ClientApiError, clientApiFetch, isApiError } from '$lib/api.client';
    import { formatPostContent } from '$lib/utils';
    import { dsSport } from '$lib/components/eh/meta';
    import { serializeJsonLd } from '$lib/seo/race-event';
    import { raceCanonicalPath } from '$lib/seo/race-url';
    import type { Post, LikeToggleResponse, VerifyPasswordResponse, PostDeleteResponse, ApiErrors } from '$lib/types';

    let { data } = $props();
    const listHref = listReturnHref('/community');

    let post = $derived(data.post as Post);
    let prevPost = $derived(data.prevPost?.id !== post.id ? data.prevPost : null);
    let nextPost = $derived(data.nextPost?.id !== post.id ? data.nextPost : null);
    const sidebarRaces = $derived((data.sidebar?.upcomingRaces ?? []).filter((race) => !!race.slug));
    const otherPosts = $derived((data.sidebar?.recentPosts ?? []).filter((item) => item.id !== post.id));

    let appUrl = $derived(data.appUrl || 'https://www.endurohub.kr');
    const pageUrl = $derived(`${appUrl}${page.url.pathname}`);
    let isOwner = $derived(!!post.isOwner);

    const categoryLabels: Record<string, string> = {
        race_review: '후기',
        injury:      '부상/재활',
        gear:        '장비',
        training:    '훈련',
        question:    'Q&A',
        free:        '자유',
    };
    const categoryLabel = $derived(post.category ? categoryLabels[post.category] : null);

    // First char of nickname → avatar initial
    const authorInit = $derived((post.nickname?.trim()?.[0]) || '·');
    const mixedSports = $derived(new Set(post.taggedRaces?.map(race => race.sport)).size > 1);

    // ── Modal / UI state ────────────────────────────────────────────
    const uid = $props.id();
    const menuId = `${uid}-post-menu`;
    const errorId = `${uid}-action-error`;
    let menuTrigger: HTMLButtonElement;
    let actionOpen = $state(false);
    let deleting = $state(false);
    let showShareModal = $state(false);
    let showImageModal = $state(false);
    let currentImageIndex = $state(0);
    let password = $state('');
    let actionError = $state('');
    let passwordInvalid = $state(false);
    let isSubmitting = $state(false);
    let menuOpen = $state(false);

    // ── Like state ──────────────────────────────────────────────────
    let hasLiked  = $state(false);
    let likeCount = $state(0);
    $effect(() => {
        hasLiked  = data.hasLiked;
        likeCount = data.post.likeCount;
    });
    const pendingLikes = new SvelteSet<number>();
    const isLiking = $derived(pendingLikes.has(post.id));
    let destroyed = false;
    onDestroy(() => { destroyed = true; });

    const contentText = $derived(post.contentText || '');
    const shareSummary = $derived(contentText.replace(/\s+/g, ' ').trim().slice(0, 160) || '엔듀로허브 커뮤니티 게시글');
    const communityImage = '/images/og-community.png';
    const photo = $derived.by(() => {
        for (const src of post.imageSrcs ?? []) {
            if (typeof src !== 'string' || !src.trim()) continue;
            try {
                const url = new URL(src, appUrl);
                if ((url.protocol === 'https:' || url.protocol === 'http:') && !url.username && !url.password && url.pathname !== '/') {
                    return url.href;
                }
            } catch {
                // A malformed upload URL should not prevent sharing the post.
            }
        }
    });

    // ── Structured data ─────────────────────────────────────────────
    let articleSchema = $derived({
        '@context': 'https://schema.org',
        '@type': 'Article',
        headline: post.title,
        description: contentText.substring(0, 160),
        author: { '@type': 'Person', name: post.nickname },
        datePublished: post.createdAt,
        dateModified: post.updatedAt,
        articleBody: contentText.substring(0, 500),
        image: post.imageSrcs?.[0],
        publisher: { '@type': 'Organization', name: 'endurohub', url: appUrl },
        mainEntityOfPage: pageUrl,
    });

    let breadcrumbSchema = $derived({
        '@context': 'https://schema.org',
        '@type': 'BreadcrumbList',
        itemListElement: [
            { '@type': 'ListItem', position: 1, name: '홈',       item: appUrl },
            { '@type': 'ListItem', position: 2, name: '커뮤니티', item: `${appUrl}/community` },
            { '@type': 'ListItem', position: 3, name: post.title, item: pageUrl },
        ],
    });

    // ── Image lightbox ───────────────────────────────────────────────
    function openImageModal(index: number) { currentImageIndex = index; showImageModal = true; }

    // Return focus to the persistent trigger before the selected menu item disappears.
    function selectAction(action: 'edit' | 'delete') {
        menuOpen = false;
        menuTrigger.focus({ preventScroll: true });
        deleting = action === 'delete';
        resetAction();
        if (isOwner && !deleting) {
            void submitAction();
            return;
        }
        if (!isOwner) {
            try { password = localStorage.getItem('postPassword') ?? ''; }
            catch { /* Storage is optional. */ }
        }
        actionOpen = true;
    }

    function resetAction() {
        password = '';
        actionError = '';
        passwordInvalid = false;
    }

    async function submitAction() {
        if (isSubmitting) return;
        isSubmitting = true;
        actionError = '';
        passwordInvalid = false;
        const fallback = deleting ? '게시글을 삭제하지 못했습니다.' : '수정 화면을 열지 못했습니다.';
        const id = post.id;
        try {
            const result = await clientApiFetch<PostDeleteResponse | VerifyPasswordResponse | ApiErrors>(
                deleting ? `/posts/${id}/` : `/posts/${id}/verify-password/`,
                { method: deleting ? 'DELETE' : 'POST', body: { password: isOwner ? '' : password } }
            );
            if (isApiError(result)) {
                passwordInvalid = !isOwner && !!result.errors.password?.length;
                actionError = result.errors.password?.[0] || Object.values(result.errors).flat()[0] || fallback;
            } else if (!result.success) {
                actionError = fallback;
            } else if (deleting) {
                actionOpen = false;
                await goto('/community');
            } else if ('editToken' in result && result.editToken) {
                actionOpen = false;
                await goto(`/posts/${id}/edit?token=${encodeURIComponent(result.editToken)}`);
            } else {
                actionError = fallback;
            }
        } catch {
            actionError = fallback;
        } finally {
            isSubmitting = false;
            if (!actionOpen && actionError) notify(actionError, 'error');
        }
    }

    function copyLink() {
        return copyWithNotice(window.location.href);
    }

    async function shareKakao() {
        try {
            if (typeof Kakao === 'undefined' || !Kakao.isInitialized()) {
                notify('카카오톡 공유를 사용할 수 없습니다. 링크를 복사해 주세요.', 'error');
                return;
            }
            await Kakao.Share.sendDefault({
                objectType: 'feed',
                content: {
                    title: post.title,
                    description: shareSummary.slice(0, 100),
                    imageUrl: photo || shareImageUrl(appUrl, communityImage),
                    link: { webUrl: window.location.href, mobileWebUrl: window.location.href },
                },
            });
        } catch {
            notify('카카오톡 공유에 실패했습니다. 다시 시도해 주세요.', 'error');
        }
    }

    // ── Like ─────────────────────────────────────────────────────────
    async function handleLike() {
        if (isLiking) return;
        const id = post.id;
        pendingLikes.add(id);
        const fallback = '추천 상태를 확인하지 못했습니다. 새로고침해 확인해 주세요.';
        try {
            const result = await clientApiFetch<LikeToggleResponse>(`/posts/${id}/like/`, { method: 'POST' });
            if (destroyed || post.id !== id) return;
            if (result.success) {
                hasLiked = result.liked;
                likeCount = result.likeCount;
            } else {
                notify(fallback, 'error');
            }
        } catch (err) {
            if (!destroyed && post.id === id) notify(err instanceof ClientApiError ? err.message : fallback, 'error');
        } finally {
            pendingLikes.delete(id);
        }
    }
</script>

<svelte:head>
    <title>{post.title} - 엔듀로허브</title>
    <meta name="description" content={contentText.substring(0, 160)} />
    <meta property="article:published_time" content={post.createdAt} />
    <meta property="article:modified_time" content={post.updatedAt} />
    {@html `<script type="application/ld+json">${serializeJsonLd(articleSchema)}</script>`}
    {@html `<script type="application/ld+json">${serializeJsonLd(breadcrumbSchema)}</script>`}
</svelte:head>

<ShareMeta
    type="article"
    title={post.title}
    description={shareSummary}
    image={photo || communityImage}
    imageAlt={photo ? `${post.title} 첨부 사진` : '엔듀로허브 커뮤니티'}
    customImage={!!photo}
/>

<div class="v-container post-detail">
    <div class="detail-columns">
    <!-- ── Breadcrumb ──────────────────────────────────────── -->
    <div class="layout">
        <nav class="crumb" aria-label="이동 경로">
            <a href={listHref()}>‹ 커뮤니티</a>
        </nav>
        <article class="eh-panel reading">
            <!-- ── Article header ──────────────────────────── -->
            <header class="post-hd">
                {#if categoryLabel}
                    <div class="post-cat"><a class="eh-badge eh-badge--closed post-cat-link" href={`/community?category=${post.category}`}>{categoryLabel}</a></div>
                {/if}
                <div class="title-row">
                    <h1>{post.title}</h1>
                    <div class="hd-right">
                        <div class="menu-wrap" use:menuButton={(next: boolean) => (menuOpen = next)}>
                            <button
                                bind:this={menuTrigger}
                                type="button"
                                class="eh-iconbtn eh-iconbtn--outline"
                                aria-label="게시글 관리"
                                aria-haspopup="menu"
                                aria-expanded={menuOpen}
                                aria-controls={menuOpen ? menuId : undefined}
                                disabled={isSubmitting && !actionOpen}
                                onclick={() => (menuOpen = !menuOpen)}
                            >
                                <svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="currentColor"><circle cx="5" cy="12" r="2"/><circle cx="12" cy="12" r="2"/><circle cx="19" cy="12" r="2"/></svg>
                            </button>
                            {#if menuOpen}
                                <ul class="menu-list eh-popover eh-menu" role="menu" aria-label="게시글 관리" id={menuId}>
                                    <li role="none">
                                        <button type="button" role="menuitem" onclick={() => selectAction('edit')}>수정</button>
                                    </li>
                                    <li role="none">
                                        <button type="button" role="menuitem" class="eh-menu__danger" onclick={() => selectAction('delete')}>삭제</button>
                                    </li>
                                </ul>
                            {/if}
                        </div>
                    </div>
                </div>

                <div class="byline">
                    <span class="who"><span class="av" aria-hidden="true">{authorInit}</span>{post.nickname}</span>
                    <span class="sep" aria-hidden="true">·</span>
                    <span class="eh-data">{post.createdAtFormatted}</span>
                    <span class="sep" aria-hidden="true">·</span>
                    <span class="eh-data">조회 {post.viewCount.toLocaleString()}</span>
                    <span class="sep" aria-hidden="true">·</span>
                    <span class="eh-data">댓글 {post.commentCount}</span>
                </div>
            </header>

            <!-- ── Body ────────────────────────────────────── -->
            <div class="body prose">{@html formatPostContent(post.content)}</div>

            <!-- ── Images ──────────────────────────────────── -->
            {#if post.imageSrcs && post.imageSrcs.length > 0}
                <section class="sec image-section" aria-label="첨부 이미지">
                    <div class="eh-micro sec-label">첨부 이미지 <span class="eh-data">{post.imageSrcs.length}개</span></div>
                    <div class="image-grid">
                        {#each post.imageSrcs as src, index}
                            <button
                                type="button"
                                class="image-tile"
                                onclick={() => openImageModal(index)}
                                aria-label="이미지 {index + 1} 확대 보기" aria-haspopup="dialog"
                            >
                                <img {src} alt="첨부 이미지 {index + 1}" loading="lazy" />
                            </button>
                        {/each}
                    </div>
                </section>
            {/if}

            {#if post.taggedRaces?.length}
                <section class="record" aria-labelledby="related-races">
                    <h2 id="related-races">관련 대회</h2>
                    <ul>
                        {#each post.taggedRaces as race (race.id)}
                            <li>
                                <a href="/races/{race.slug}">{race.title}</a>
                                {#if mixedSports}<SportTag sport={dsSport(race.sport)} muted />{/if}
                            </li>
                        {/each}
                    </ul>
                </section>
            {/if}

            <!-- ── Actions ─────────────────────────────────── -->
            <div class="act-row">
                <button
                    type="button"
                    class="action-btn"
                    class:action-btn--active={hasLiked}
                    onclick={handleLike}
                    disabled={isLiking}
                    aria-pressed={hasLiked}
                    aria-label="추천 {likeCount}"
                >
                    <svg aria-hidden="true" width="14" height="14" viewBox="0 0 24 24" fill={hasLiked ? 'currentColor' : 'none'} stroke="currentColor" stroke-width="2"><path d="M12 21.35l-1.45-1.32C5.4 15.36 2 12.28 2 8.5 2 5.42 4.42 3 7.5 3c1.74 0 3.41.81 4.5 2.09C13.09 3.81 14.76 3 16.5 3 19.58 3 22 5.42 22 8.5c0 3.78-3.4 6.86-8.55 11.54L12 21.35z"/></svg>
                    <span>추천</span>
                    <strong class="eh-data">{likeCount}</strong>
                </button>
                <button type="button" class="action-btn" onclick={() => (showShareModal = true)} aria-haspopup="dialog">
                    <svg aria-hidden="true" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="18" cy="5" r="3"/><circle cx="6" cy="12" r="3"/><circle cx="18" cy="19" r="3"/><line x1="8.59" y1="13.51" x2="15.42" y2="17.49"/><line x1="15.41" y1="6.51" x2="8.59" y2="10.49"/></svg>
                    <span>공유</span>
                </button>
                <a class="list-link" href={listHref()}>목록으로</a>
            </div>

        </article>

            <!-- ── Prev / Next ─────────────────────────────── -->
            <nav class="pn" aria-label="이전·다음 글">
                {#if prevPost}
                    <a class="eh-panel pn-card" href="/posts/{prevPost.id}">
                        <span class="dir">이전 글</span>
                        <span class="t">{prevPost.title}</span>
                    </a>
                {:else}
                    <div class="eh-panel pn-card pn-card--empty">
                        <span class="dir">이전 글</span>
                        <span class="t">가장 최신 글입니다</span>
                    </div>
                {/if}
                {#if nextPost}
                    <a class="eh-panel pn-card" href="/posts/{nextPost.id}">
                        <span class="dir">다음 글</span>
                        <span class="t">{nextPost.title}</span>
                    </a>
                {:else}
                    <div class="eh-panel pn-card pn-card--empty">
                        <span class="dir">다음 글</span>
                        <span class="t">마지막 글입니다</span>
                    </div>
                {/if}
            </nav>

            <!-- ── Comments ────────────────────────────────── -->
            <section class="eh-panel comments" aria-label="댓글">
                <CommentList
                    comments={post.comments || []}
                    commentEndpoint={`/posts/${post.id}/comments/`}
                    commentCount={post.commentCount}
                />
            </section>
    </div>
    <aside class="detail-rail" aria-label="커뮤니티와 대회 소식">
        {#if sidebarRaces.length}
            <section class="eh-panel rail-box">
                <div class="rail-head">
                    <h2>접수 중인 가까운 대회</h2>
                    <a class="rail-more" href="/races">전체 일정</a>
                </div>
                <div class="rail-list">
                    {#each sidebarRaces as race (race.id)}
                        <a class="rail-race eh-row" href={raceCanonicalPath(race.slug)}>
                            <span class="rail-date eh-data">{race.raceDate ? race.raceDate.slice(5).replace('-', '.') : ''}</span>
                            <span class="rail-title">{race.title}</span>
                            <span class="rail-sport">{race.sportLabel}</span>
                        </a>
                    {/each}
                </div>
            </section>
        {/if}
        {#if otherPosts.length}
            <section class="eh-panel rail-box">
                <div class="rail-head">
                    <h2>다른 최근 글</h2>
                    <a class="rail-more" href="/community">커뮤니티</a>
                </div>
                <div class="rail-list">
                    {#each otherPosts as item (item.id)}
                        <a class="rail-post eh-row" href={`/posts/${item.id}`}>
                            <span class="rail-title">{item.title}</span>
                            <span class="rail-meta">{item.nickname} · 댓글 {item.commentCount}</span>
                        </a>
                    {/each}
                </div>
            </section>
        {/if}
    </aside>
    </div>
</div>

<ConfirmDialog
    bind:open={actionOpen}
    title={deleting ? '게시글을 삭제할까요?' : '게시글 수정'}
    description={deleting
        ? (post.commentCount ? '게시글과 댓글이 함께 삭제되며 복구할 수 없습니다.' : '삭제된 게시글은 복구할 수 없습니다.')
        : '글을 수정하려면 비밀번호를 확인해 주세요.'}
    confirmLabel={deleting ? '삭제' : '수정하기'}
    danger={deleting}
    busy={isSubmitting}
    error={actionError}
    {errorId}
    onconfirm={submitAction}
    onclose={resetAction}
>
    {#if !isOwner}
        <Field
            label="비밀번호"
            type="password"
            autocomplete="current-password"
            placeholder="작성 시 입력한 비밀번호"
            bind:value={password}
            required
            readonly={isSubmitting}
            data-initial-focus={deleting ? undefined : ''}
            error={passwordInvalid}
            aria-invalid={passwordInvalid}
            aria-describedby={actionError ? errorId : undefined}
            oninput={() => { passwordInvalid = false; actionError = ''; }}
        />
    {/if}
</ConfirmDialog>

{#if post.imageSrcs?.length}
    <ImageViewer
        bind:open={showImageModal}
        images={post.imageSrcs}
        bind:index={currentImageIndex}
        label="첨부 이미지"
    />
{/if}

<ShareDialog bind:open={showShareModal} title={post.title} onkakao={shareKakao} oncopy={copyLink} />

<style>
    /* ── Page layout ───────────────────────────── */
    .post-detail {
        padding-top: 0;
        padding-bottom: var(--sp-20);
    }

    .detail-columns { display: grid; grid-template-columns: minmax(0, 1fr) minmax(260px, 320px); gap: var(--sp-5); align-items: start; }
    .layout {
        min-width: 0;
    }
    .detail-rail { display: grid; gap: var(--sp-4); padding-top: var(--sp-12); }
    .rail-box { display: grid; gap: var(--sp-3); padding: var(--sp-5); }
    .rail-head { display: flex; justify-content: space-between; align-items: baseline; gap: var(--sp-2); padding-bottom: var(--sp-2); border-bottom: var(--border-hair); }
    .rail-box h2 { margin: 0; font-size: var(--text-md); font-weight: var(--w-heading); color: var(--text-strong); }
    .rail-more { font-size: var(--text-xs); font-weight: var(--w-strong); color: var(--text-accent); text-decoration: none; white-space: nowrap; }
    .rail-more:hover { text-decoration: underline; text-underline-offset: 3px; }
    .rail-list { display: grid; }
    .rail-race {
        display: grid; grid-template-columns: 44px minmax(0, 1fr) auto; align-items: baseline; gap: var(--sp-2);
        padding: var(--sp-2) 6px; border-bottom: var(--border-hair); text-decoration: none; color: inherit;
    }
    .rail-post {
        display: grid; gap: 2px;
        padding: var(--sp-2) 6px; border-bottom: var(--border-hair); text-decoration: none; color: inherit;
    }
    .rail-race:last-child, .rail-post:last-child { border-bottom: 0; }
    .rail-date { font-family: var(--font-figures); font-size: 14px; font-weight: 700; color: var(--text-accent); }
    .rail-title { font-size: 13.5px; font-weight: var(--w-strong); color: var(--text-strong); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
    .rail-sport, .rail-meta { font-size: var(--text-xs); color: var(--text-muted); white-space: nowrap; }

    /* ── Breadcrumb ────────────────────────────── */
    .crumb {
        display: flex;
        align-items: center;
        gap: 10px;
        padding: 14px 0;
        font-size: 12.5px;
        color: var(--text-faint);
        flex-wrap: wrap;
    }
    .crumb a {
        color: var(--text-muted);
        text-decoration: none;
        transition: color var(--dur-fast) var(--ease-out);
    }
    .crumb a:hover { color: var(--text-strong); text-decoration: underline; text-underline-offset: 3px; }

    .reading { padding: var(--sp-6); }

    /* ── Article header ────────────────────────── */
    .post-hd {
        padding: 0 0 var(--sp-4);
        margin-bottom: var(--sp-5);
        border-bottom: var(--border-hair);
    }
    .post-cat {
        margin-bottom: var(--sp-2);
    }
    .post-cat-link {
        text-decoration: none;
        transition: border-color var(--dur-fast) var(--ease-out), color var(--dur-fast) var(--ease-out);
    }
    .post-cat-link:hover {
        color: var(--text-accent);
        border-color: var(--accent-border);
        text-decoration: none;
    }
    .title-row { display: flex; align-items: flex-start; justify-content: space-between; gap: var(--sp-3); }
    .post-hd h1 {
        min-width: 0;
        overflow-wrap: anywhere;
        max-width: var(--container-reading);
        font-size: clamp(24px, 3vw, 34px);
        font-weight: var(--w-display);
        letter-spacing: var(--track-display);
        line-height: 1.22;
        color: var(--text-strong);
        text-wrap: pretty;
    }
    .byline {
        display: flex;
        align-items: center;
        gap: 8px;
        margin-top: var(--sp-3);
        font-size: 13px;
        color: var(--text-faint);
        flex-wrap: wrap;
    }
    .byline .sep { color: var(--line-control); }
    .byline .who {
        display: flex;
        align-items: center;
        gap: 9px;
        color: var(--text-strong);
        font-weight: 600;
    }
    .byline .av {
        width: 26px;
        height: 26px;
        border: 1px solid var(--ink-900);
        border-radius: var(--r-1);
        display: grid;
        place-items: center;
        font-size: var(--text-xs);
        font-weight: 800;
        background: var(--paper-0);
    }

    /* Overflow menu */
    .menu-wrap { position: relative; }
    .menu-list {
        position: absolute; top: calc(100% + var(--sp-2)); right: 0; z-index: var(--z-sticky);
        list-style: none; margin: 0;
        width: min(152px, calc(100vw - 64px));
    }

    /* ── Race record ───────────────────────────── */
    .record { margin-top: var(--sp-6); }
    .record h2 { color: var(--text-muted); font-size: 14px; font-weight: 600; }
    .record li { display: flex; align-items: baseline; gap: var(--sp-2); margin-top: var(--sp-2); }
    .record a { font-size: 15px; color: var(--text-accent); text-decoration: underline; text-underline-offset: 3px; overflow-wrap: anywhere; }

    /* ── Body prose (matches design `.md`) ─────── */
    .body {
        max-width: 720px;
        padding-top: var(--sp-1);
        font-size: 15.5px;
        line-height: 1.78;
        color: var(--text-strong);
        word-break: break-word;
    }
    .body :global(p)          { margin: 0 0 16px; }
    .body :global(p:last-child){ margin-bottom: 0; }
    .body :global(a) {
        color: var(--text-strong);
        text-decoration: underline;
        text-underline-offset: 3px;
        text-decoration-thickness: 1px;
    }
    .body :global(a:hover)    { color: var(--text-accent); }
    .body :global(b),
    .body :global(strong)     { font-weight: 700; }
    .body :global(img)        { max-width: 100%; height: auto; border: var(--border-hair); }
    .body :global(blockquote) {
        margin: 16px 0;
        border-left: 2px solid var(--ink-900);
        background: var(--paper-50);
        padding: 13px 18px;
        color: var(--text-muted);
        font-size: 0.95em;
    }
    .body :global(ul),
    .body :global(ol)         { padding-left: 22px; margin: 0 0 16px; }
    .body :global(li + li)    { margin-top: 7px; }
    .body :global(li::marker) { color: var(--text-faint); font-weight: 700; }
    .body :global(code)       { font-family: var(--font-mono); font-size: 0.9em; background: var(--paper-100); padding: 1px 4px; border-radius: var(--r-1); }
    .body :global(h2) {
        margin: 40px 0 16px;
        padding-top: 12px;
        border-top: var(--border-rule);
        font-size: 19px;
        font-weight: var(--w-strong);
        letter-spacing: var(--track-heading);
        line-height: 1.3;
        color: var(--text-strong);
    }
    .body :global(h3) {
        margin: 30px 0 16px;
        font-size: 16.5px;
        font-weight: 700;
        letter-spacing: var(--track-heading);
        color: var(--text-strong);
    }
    .body :global(hr) { border: 0; border-top: var(--border-hair); margin: 32px 0 0; }
    .body :global(table) {
        width: 100%;
        border-collapse: collapse;
        font-size: 0.92em;
        margin: 16px 0;
    }
    .body :global(th) {
        border-top: var(--border-rule);
        border-bottom: var(--border-hair);
        text-align: left;
        padding: 9px 10px;
        font-size: var(--text-micro);
        font-weight: var(--w-strong);
        letter-spacing: var(--track-micro);
        text-transform: uppercase;
        color: var(--text-muted);
    }
    .body :global(td) {
        border-bottom: var(--border-hair);
        padding: 9px 10px;
        font-variant-numeric: tabular-nums;
    }

    /* ── Sections ──────────────────────────────── */
    .sec { margin-top: 36px; }
    .sec-label {
        border-top: var(--border-rule);
        padding-top: 10px;
        margin-bottom: 12px;
        display: block;
    }

    /* ── Images ────────────────────────────────── */
    .image-grid {
        display: grid;
        grid-template-columns: repeat(2, 1fr);
        gap: 8px;
    }
    @media (min-width: 600px) {
        .image-grid { grid-template-columns: repeat(3, 1fr); }
    }
    .image-tile {
        aspect-ratio: 1;
        border: var(--border-hair);
        background: var(--paper-50);
        cursor: pointer; padding: 0; overflow: hidden;
        transition: border-color var(--dur-fast) var(--ease-out);
    }
    .image-tile img { width: 100%; height: 100%; object-fit: cover; display: block; }

    /* ── Actions ───────────────────────────────── */
    .act-row {
        display: flex;
        align-items: center;
        gap: 10px;
        justify-content: flex-start;
        margin-top: var(--sp-6);
        padding: var(--sp-4) 0 0;
        border-top: var(--border-hair);
    }
    .list-link {
        margin-left: auto;
        font-size: var(--text-body-sm);
        font-weight: var(--w-strong);
        color: var(--text-accent);
        text-decoration: none;
    }
    .list-link:hover { text-decoration: underline; text-underline-offset: 3px; }
    .action-btn {
        display: inline-flex;
        align-items: center;
        gap: 8px;
        background: var(--paper-0);
        border: 1px solid var(--line);
        color: var(--ink-700);
        padding: 0 18px;
        height: 40px;
        font-family: var(--font-sans);
        font-size: 13px;
        font-weight: 600;
        cursor: pointer;
        border-radius: var(--r-2);
        transition: border-color var(--dur-fast) var(--ease-out), background var(--dur-fast) var(--ease-out), color var(--dur-fast) var(--ease-out);
    }
    @media (hover: hover) and (pointer: fine) {
        .image-tile:hover { border-color: var(--ink-900); }
        .action-btn:hover:not(:disabled) { border-color: var(--text-accent); color: var(--text-accent); }
    }
    .action-btn--active {
        background: var(--accent-tint);
        color: var(--text-accent);
        border-color: var(--accent-border);
    }
    .action-btn:disabled { opacity: 0.5; cursor: not-allowed; }

    /* ── Comments ──────────────────────────────── */
    .comments {
        padding: var(--sp-5);
        margin-top: var(--sp-4);
    }

    /* ── Prev / Next ───────────────────────────── */
    .pn {
        display: grid;
        grid-template-columns: repeat(2, minmax(0, 1fr));
        gap: var(--sp-3);
        margin-top: var(--sp-4);
    }
    .pn-card {
        display: grid;
        gap: 4px;
        padding: var(--sp-4) var(--sp-5);
        text-decoration: none;
        color: inherit;
        transition: border-color var(--dur-fast) var(--ease-out), background var(--dur-fast) var(--ease-out);
    }
    a.pn-card:hover { border-color: var(--accent-border); background: var(--paper-100); text-decoration: none; }
    a.pn-card:hover .t { color: var(--text-accent); }
    .pn-card--empty { opacity: 0.65; }
    .pn-card--empty .t { color: var(--text-muted); font-weight: var(--w-body); }
    .pn .dir {
        font-size: var(--text-xs);
        font-weight: var(--w-strong);
        color: var(--text-faint);
    }
    .pn .t {
        font-size: var(--text-body-sm);
        font-weight: 600;
        color: var(--text-strong);
        white-space: nowrap;
        overflow: hidden;
        text-overflow: ellipsis;
    }

    @media (max-width: 768px) {
        .detail-columns { grid-template-columns: minmax(0, 1fr); }
        .detail-rail { padding-top: 0; }
        .pn { grid-template-columns: 1fr; }
        .reading, .comments { padding: var(--sp-4); }
        .post-hd h1 { font-size: clamp(22px, 6vw, 28px); }
    }
</style>
