<script lang="ts">
    import { clientApiFetch } from '$lib/api.client';
    import { SPORT_META, dsSport } from '$lib/components/eh/meta';
    import { formatDate } from '$lib/date';
    import { raceCanonicalPath } from '$lib/seo/race-url';
    import type { HomeRaceRecord, HomeReview, LikeToggleResponse } from '$lib/types';

    let {
        reviews = [],
        records = [],
    }: {
        reviews?: HomeReview[];
        records?: HomeRaceRecord[];
    } = $props();

    const activityId = $props.id();
    const reviewPreviewSize = 2;
    const recordPreviewSize = 3;
    const difficultyLabel: Record<string, string> = {
        easy: '쉬움',
        normal: '보통',
        hard: '어려움',
    };

    let likeOverrides = $state<Record<number, { liked: boolean; count: number }>>({});
    let likingId = $state<number | null>(null);

    function reviewLike(review: HomeReview): { liked: boolean; count: number } {
        return likeOverrides[review.id] ?? { liked: review.hasLiked, count: review.likeCount };
    }

    async function toggleReviewLike(review: HomeReview) {
        if (likingId !== null) return;
        const previous = likeOverrides[review.id];
        const current = reviewLike(review);
        const restore = () => {
            const next = { ...likeOverrides };
            if (previous === undefined) delete next[review.id];
            else next[review.id] = previous;
            likeOverrides = next;
        };

        likeOverrides = {
            ...likeOverrides,
            [review.id]: {
                liked: !current.liked,
                count: Math.max(0, current.count + (current.liked ? -1 : 1)),
            },
        };
        likingId = review.id;

        try {
            const response = await clientApiFetch<LikeToggleResponse>(
                `${raceCanonicalPath(review.race.slug)}/reviews/${review.id}/like/`,
                { method: 'POST' },
            );
            if (!response.success) {
                restore();
                return;
            }
            likeOverrides = {
                ...likeOverrides,
                [review.id]: { liked: response.liked, count: response.likeCount },
            };
        } catch {
            restore();
        } finally {
            likingId = null;
        }
    }
</script>

{#snippet arrow()}
    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
        <path d="M4 12h15m-6-6 6 6-6 6" />
    </svg>
{/snippet}

{#snippet sectionHeading(id: string, title: string, href: string, action: string)}
    <header class="activity-heading">
        <h2 {id} class="eh-h2">{title}</h2>
        <a class="activity-action" {href}>{action} {@render arrow()}</a>
    </header>
{/snippet}

{#snippet reviewCard(review: HomeReview)}
    {@const like = reviewLike(review)}
    {@const difficulty = review.courseDifficulty && difficultyLabel[review.courseDifficulty]}
    <li class="eh-panel review-card">
        <div class="review-card__heading">
            <h3 class="activity-race"><a href={raceCanonicalPath(review.race.slug) + '#reviews'}>{review.race.title}</a></h3>
            <span class="review-rating eh-data" role="img" aria-label={`5점 만점에 ${review.rating}점`}>
                <span aria-hidden="true">★</span> {review.rating.toFixed(1)}
            </span>
        </div>
        <p class="review-card__body">{review.comment}</p>
        {#if review.completionTime || difficulty || review.operationSatisfaction || review.recommendationTags?.length}
            <dl class="review-facts">
                {#if review.completionTime}
                    <div><dt>완주</dt><dd class="eh-data">{review.completionTime}</dd></div>
                {/if}
                {#if difficulty}
                    <div><dt>난이도</dt><dd>{difficulty}</dd></div>
                {/if}
                {#if review.operationSatisfaction}
                    <div><dt>운영</dt><dd class="eh-data">{review.operationSatisfaction}/5</dd></div>
                {/if}
                {#if review.recommendationTags?.length}
                    <div><dt>추천</dt><dd>{review.recommendationTags.join(', ')}</dd></div>
                {/if}
            </dl>
        {/if}
        <div class="review-card__foot">
            <div class="activity-meta">
                <span class="activity-author">{review.nickname}</span>
                <time class="eh-data" datetime={review.createdAt}>{review.createdAtFormatted || formatDate(review.createdAt.split('T')[0])}</time>
            </div>
            <button
                type="button"
                class="review-like"
                onclick={() => toggleReviewLike(review)}
                aria-disabled={likingId !== null}
                aria-pressed={like.liked}
                aria-label={`${review.nickname}님의 리뷰에 공감`}
                aria-describedby={activityId + '-like-' + review.id}
            >
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linejoin="round" aria-hidden="true">
                    <path d="M20.84 4.61a5.5 5.5 0 0 0-7.78 0L12 5.67l-1.06-1.06a5.5 5.5 0 0 0-7.78 7.78L12 21.23l8.84-8.84a5.5 5.5 0 0 0 0-7.78Z" />
                </svg>
                <span class="eh-data" aria-hidden="true">{like.count}</span>
                <span id={activityId + '-like-' + review.id} class="sr-only" aria-live="polite">공감 {like.count}명</span>
            </button>
        </div>
    </li>
{/snippet}

{#snippet recordRow(record: HomeRaceRecord)}
    <li>
        <a class="record-row" class:record-row--mine={record.me} href={raceCanonicalPath(record.race.slug) + '#records'}>
            <div class="record-row__race">
                <h3 class="activity-race">{record.race.title}</h3>
                <div class="activity-meta">
                    <span class="activity-author">{record.nickname}</span>
                    {#if record.me}<span class="record-owner">내 기록</span>{/if}
                </div>
                <div class="activity-meta record-course">
                    <span>{SPORT_META[dsSport(record.sport)].ko}</span>
                    {#if record.courseLabel}<span>{record.courseLabel}</span>{/if}
                    {#if record.race.raceDate}
                        <time class="eh-data" datetime={record.race.raceDate}>{formatDate(record.race.raceDate)}</time>
                    {/if}
                </div>
            </div>
            <dl class="record-metrics">
                <div class="record-finish">
                    <dt class="sr-only">완주 시간</dt>
                    <dd class="eh-data">{record.time}</dd>
                </div>
                {#if record.metricValue && record.metricValue !== '—'}
                    <div class="record-pace">
                        <dt>{record.metricLabel}</dt><dd class="eh-data">{record.metricValue}</dd>
                    </div>
                {/if}
            </dl>
        </a>
    </li>
{/snippet}

{#snippet disclosureLabel(moreLabel: string, closeLabel: string)}
    <span class="show-more__open">{moreLabel}</span>
    <span class="show-more__close">{closeLabel}</span>
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
        <path d="m6 9 6 6 6-6" />
    </svg>
{/snippet}

<div class="home-activity v-container">
    <section id="recent-reviews" class="activity-section" aria-labelledby="home-reviews-title">
        {@render sectionHeading('home-reviews-title', '최근 참가자 리뷰', '/races', '리뷰 남길 대회 찾기')}
        {#if reviews.length}
            <ul class="review-list" role="list">
                {#each reviews.slice(0, reviewPreviewSize) as review (review.id)}{@render reviewCard(review)}{/each}
            </ul>
            {#if reviews.length > reviewPreviewSize}
                <details class="show-more">
                    <summary>{@render disclosureLabel(`리뷰 ${reviews.length - reviewPreviewSize}건 더 보기`, '리뷰 접기')}</summary>
                    <ul class="review-list" role="list">
                        {#each reviews.slice(reviewPreviewSize) as review (review.id)}{@render reviewCard(review)}{/each}
                    </ul>
                </details>
            {/if}
        {:else}
            <p class="eh-panel activity-empty">아직 등록된 참가자 리뷰가 없습니다.</p>
        {/if}
    </section>

    <section id="recent-records" class="activity-section" aria-labelledby="home-records-title">
        {@render sectionHeading('home-records-title', '최근 회원 완주 기록', '/timeline', '내 기록 입력')}
        {#if records.length}
            <div class="eh-panel record-panel">
                <ul class="record-list" role="list">
                    {#each records.slice(0, recordPreviewSize) as record (record.id)}{@render recordRow(record)}{/each}
                </ul>
                {#if records.length > recordPreviewSize}
                    <details class="show-more">
                        <summary>{@render disclosureLabel(`기록 ${records.length - recordPreviewSize}건 더 보기`, '기록 접기')}</summary>
                        <ul class="record-list" role="list">
                            {#each records.slice(recordPreviewSize) as record (record.id)}{@render recordRow(record)}{/each}
                        </ul>
                    </details>
                {/if}
            </div>
            <p class="record-note">회원이 직접 등록한 공개 기록입니다. 공식 기록과 다를 수 있습니다.</p>
        {:else}
            <p class="eh-panel activity-empty">아직 공개된 회원 완주 기록이 없습니다.</p>
        {/if}
    </section>
</div>

<style>
    .home-activity {
        display: grid;
        grid-template-columns: minmax(0, 1.1fr) minmax(0, 1fr);
        align-items: start;
        gap: var(--sp-8);
        padding-block: var(--sp-2) var(--sp-12);
    }
    .activity-section {
        display: grid; min-width: 0; gap: var(--sp-3);
        scroll-margin-top: calc(var(--header-height) + var(--sp-3));
    }
    .activity-heading {
        display: flex; align-items: center; justify-content: space-between;
        min-height: 44px; gap: 0 var(--sp-3); flex-wrap: wrap;
    }
    .activity-action {
        display: inline-flex; align-items: center; gap: var(--value-gap); min-height: 44px;
        border-radius: var(--r-1); color: var(--text-accent);
        font-size: var(--text-caption); font-weight: var(--w-strong); text-decoration: none;
    }
    .activity-action svg { flex: none; }
    .activity-race {
        min-width: 0; font-size: var(--text-body-sm); font-weight: var(--w-heading);
        line-height: var(--leading-tight); color: var(--text-strong); overflow-wrap: anywhere;
        letter-spacing: var(--track-body);
    }
    .activity-race a {
        display: block; position: relative; width: fit-content; max-width: 100%;
        color: inherit; border-radius: var(--r-1);
    }
    .activity-race a::after { content: ""; position: absolute; inset: calc(-1 * var(--sp-4)) 0 calc(-1 * var(--sp-2)); }
    .activity-meta {
        display: flex; flex-wrap: wrap; align-items: baseline; gap: 2px var(--sp-2); min-width: 0;
        color: var(--text-muted); font-size: var(--text-caption); overflow-wrap: anywhere;
    }
    .activity-author { color: var(--text-body); font-weight: var(--w-strong); }
    .review-list, .record-list { display: grid; list-style: none; padding: 0; margin: 0; }
    .review-list { gap: var(--sp-3); }
    .review-card {
        display: grid; gap: var(--sp-2); min-width: 0;
        padding: var(--sp-4) var(--sp-5) var(--sp-2);
    }
    .review-card__heading { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: var(--sp-3); align-items: start; }
    .review-card__heading .activity-race { font-size: 1rem; }
    .review-card__heading .activity-race, .review-rating { line-height: 1.3rem; }
    .review-rating {
        display: inline-flex; align-items: baseline; gap: var(--sp-1); white-space: nowrap;
        color: var(--text-strong); font-size: var(--text-caption); font-weight: var(--w-heading);
    }
    .review-rating span { color: var(--caution); }
    .review-card__body {
        color: var(--text-body); font-size: 15px; line-height: var(--leading-body);
        white-space: pre-wrap; overflow-wrap: anywhere;
    }
    .review-facts {
        display: flex; flex-wrap: wrap; gap: var(--sp-1) var(--sp-3);
        color: var(--text-muted); font-size: var(--text-caption);
    }
    .review-facts > div {
        display: flex; flex-wrap: wrap; align-items: baseline; gap: 0 var(--sp-1); min-width: 0;
    }
    .review-facts dd { color: var(--text-strong); font-weight: var(--w-strong); overflow-wrap: anywhere; }
    .review-card__foot { display: flex; justify-content: space-between; align-items: center; gap: var(--sp-3); }
    .review-like {
        display: inline-flex; align-items: center; justify-content: center; gap: var(--sp-1);
        flex: none; min-width: 44px; min-height: 44px; padding-inline: var(--sp-2);
        border: 0; border-radius: var(--r-pill); background: transparent; color: var(--text-muted);
        font-size: var(--text-caption); font-weight: var(--w-strong); cursor: pointer;
    }
    .review-like[aria-pressed="true"] { color: var(--text-accent); }
    .review-like[aria-pressed="true"] svg { fill: currentColor; }
    .review-like[aria-disabled="true"] { cursor: wait; }
    .record-panel { padding: var(--sp-2); }
    .record-row {
        display: grid; grid-template-columns: minmax(0, 1fr) auto; align-items: start;
        gap: var(--sp-3); padding: var(--sp-3); border-radius: var(--r-2); text-decoration: none;
    }
    .record-row--mine { background: var(--accent-tint); }
    .record-row__race { display: grid; gap: var(--sp-1); min-width: 0; }
    .record-owner { color: var(--text-accent); font-weight: var(--w-strong); }
    .record-course { font-size: var(--text-micro); }
    .record-metrics { display: grid; gap: var(--sp-1); text-align: end; }
    .record-finish {
        color: var(--text-strong); font-size: var(--text-h3);
        line-height: var(--leading-tight); font-weight: var(--w-heading);
    }
    .record-pace { display: grid; gap: 1px; color: var(--text-muted); font-size: var(--text-micro); }
    .record-pace dd { font-size: var(--text-caption); line-height: var(--leading-tight); }
    .record-finish dd, .record-pace dd { white-space: nowrap; }
    .record-note { color: var(--text-muted); font-size: var(--text-caption); line-height: var(--leading-body); }
    .activity-empty {
        display: grid; place-items: center; min-height: 104px; padding: var(--sp-5);
        color: var(--text-muted); font-size: var(--text-body-sm); text-align: center;
    }
    .show-more { min-width: 0; }
    .show-more summary {
        display: flex; justify-content: center; align-items: center; gap: var(--sp-2);
        min-height: 44px; border-radius: var(--r-2); list-style: none;
        color: var(--text-accent); font-size: var(--text-caption); font-weight: var(--w-heading); cursor: pointer;
    }
    .show-more summary::-webkit-details-marker { display: none; }
    @media (hover: hover) and (pointer: fine) {
        .activity-action:hover, .activity-race a:hover { text-decoration: underline; text-underline-offset: 3px; }
        .review-like:hover { background: var(--paper-100); }
        .record-row:hover { background: var(--paper-100); }
        .record-row--mine:hover { background: color-mix(in srgb, var(--text-accent) 8%, var(--accent-tint)); }
        .record-row:hover .activity-race { color: var(--text-accent); }
        .show-more summary:hover { background: var(--paper-100); }
    }
    .show-more[open] .show-more__open, .show-more:not([open]) .show-more__close { display: none; }
    .show-more[open] summary svg { transform: rotate(180deg); }
    .show-more .review-list { margin-top: var(--sp-2); }
    .record-panel .show-more { margin-top: var(--sp-1); }

    @media (max-width: 880px) {
        .home-activity { grid-template-columns: minmax(0, 1fr); gap: var(--sp-8); padding-block-end: var(--sp-8); }
    }
    @media (max-width: 480px) {
        .review-card { padding-inline: var(--sp-3); }
        .activity-heading .eh-h2 { font-size: var(--text-h2); }
        .activity-action { font-size: 12px; }
        .record-row { gap: var(--sp-2); }
    }
</style>
