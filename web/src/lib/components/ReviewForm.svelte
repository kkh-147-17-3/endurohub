<script lang="ts">
    import { enhance } from '$app/forms';
    import { tick, untrack } from 'svelte';
    import { Button, FilterChip, Modal } from '$lib/components/eh';
    import RaceRecordFields, { finishTimeError } from '$lib/components/RaceRecordFields.svelte';
    import { raceCourseOptions } from '$lib/race-result';
    import type { Distance, Sport } from '$lib/types';

    interface Props {
        raceSlug: string;
        raceTitle: string;
        raceMeta?: string;
        hasReviewed: boolean;
        raceDate: string | null;
        raceEndDate?: string | null;
        distances?: Distance[] | null;
        sport: Sport;
        sportLabel: string;
        reviewerNickname: string;
        open: boolean;
        onclose: () => void;
        onsubmitted?: (detail: { rating: number; message: string }) => void;
        errors?: Record<string, string[]>;
    }

    let {
        raceSlug,
        raceTitle,
        raceMeta = '',
        hasReviewed,
        raceDate,
        raceEndDate,
        distances = [],
        sport,
        sportLabel,
        reviewerNickname,
        open = $bindable(false),
        onclose,
        onsubmitted,
        errors = {},
    }: Props = $props();

    const isFinished = $derived.by(() => {
        const endDate = raceEndDate || raceDate;
        if (!endDate) return false;
        const today = new Date();
        today.setHours(0, 0, 0, 0);
        return new Date(endDate + 'T00:00:00') <= today;
    });

    const STAR_PATH =
        'M12 2.2l2.95 6.32 6.85.74-5.1 4.63 1.42 6.75L12 17.6l-6.12 3.84 1.42-6.75-5.1-4.63 6.85-.74z';
    const RV_MAX = 200;

    const RECOMMENDATION_TAGS = [
        '초보자 추천', '경치 좋은', '잘 운영된', '기념품 좋은',
        '코스 좋은', '접근성 좋은', '다시 참가하고 싶은',
    ];

    const DIFFICULTY_OPTIONS: Array<[string, string]> = [
        ['easy', '쉬움'],
        ['normal', '보통'],
        ['hard', '어려움'],
    ];

    let rating = $state(0);
    let hover = $state<{ label: string; value: number } | null>(null);
    let comment = $state('');
    let courseCode = $state('');
    let recordHours = $state<number | undefined>(0);
    let recordMinutes = $state<number | undefined>(0);
    let recordSeconds = $state<number | undefined>(0);
    let courseDifficulty = $state('');
    let operationSatisfaction = $state(0);
    let selectedTags = $state<string[]>([]);
    let publishRecord = $state(false);
    let isSubmitting = $state(false);
    let showOptional = $state(false);

    const courseOptions = $derived(raceCourseOptions(distances, sport, sportLabel));
    const formId = $props.id();
    const writable = $derived(isFinished && !hasReviewed);
    const over = $derived(comment.length > RV_MAX);
    const recordTimeValid = $derived(!finishTimeError(recordHours, recordMinutes, recordSeconds));
    let serverErrors = $derived(errors);
    const generalError = $derived(Object.entries(serverErrors).find(([key]) =>
        !['rating', 'comment', 'course_code', 'time', 'hours', 'minutes', 'seconds', 'race_record', 'is_public'].includes(key)
    )?.[1]?.[0]);
    const canSubmit = $derived(
        rating > 0
        && comment.trim().length >= 5
        && !over
        && !!courseCode
        && recordTimeValid
        && publishRecord,
    );
    const moreCount = $derived(
        (courseDifficulty ? 1 : 0)
        + (operationSatisfaction ? 1 : 0)
        + selectedTags.length,
    );

    $effect(() => {
        raceSlug;
        untrack(resetForm);
    });

    $effect(() => {
        const options = courseOptions;
        if (!options.some((course) => course.code === courseCode)) {
            courseCode = options.length === 1 ? options[0].code : '';
        }
    });

    function clearErrors() {
        serverErrors = {};
    }

    function toggleTag(tag: string) {
        clearErrors();
        selectedTags = selectedTags.includes(tag)
            ? selectedTags.filter(t => t !== tag)
            : [...selectedTags, tag];
    }

    function close() {
        open = false;
        onclose?.();
    }

    function getSuccessMessage(data: unknown): string {
        if (data && typeof data === 'object' && 'message' in data) {
            const message = (data as { message?: unknown }).message;
            if (typeof message === 'string' && message) return message;
        }
        return '리뷰와 참가 기록이 등록되었습니다.';
    }

    function resetForm() {
        rating = 0;
        hover = null;
        comment = '';
        courseCode = courseOptions.length === 1 ? courseOptions[0].code : '';
        recordHours = 0;
        recordMinutes = 0;
        recordSeconds = 0;
        courseDifficulty = '';
        operationSatisfaction = 0;
        selectedTags = [];
        publishRecord = false;
        showOptional = false;
    }
</script>

{#snippet stars(label: string, score: number, change: (value: number) => void, error?: string)}
    {@const shown = hover?.label === label ? hover.value : score}
    <div role="group" aria-label={label + ' 선택'} class="stars" aria-describedby={error ? formId + '-rating-error' : undefined}>
        {#each [1, 2, 3, 4, 5] as n (n)}
            <button
                class="rv-star" class:on={n <= shown}
                type="button"
                aria-label="{n}점"
                aria-pressed={score === n}
                onpointerenter={(event) => { if (event.pointerType === 'mouse') hover = { label, value: n }; }}
                onpointerleave={() => (hover = null)}
                onclick={() => {
                    clearErrors();
                    hover = null;
                    change(score === n ? 0 : n);
                }}
            >
                <svg aria-hidden="true" viewBox="0 0 24 24" width="30" height="30"
                    fill={n <= shown ? 'currentColor' : 'none'} stroke="currentColor" stroke-width="1.5" stroke-linejoin="round">
                    <path d={STAR_PATH}></path>
                </svg>
            </button>
        {/each}
        <span class="eh-data" aria-live="polite">{score ? score + ' / 5' : '미선택'}</span>
    </div>
    {#if error}<p id="{formId}-rating-error" class="error" role="alert" tabindex="-1">{error}</p>{/if}
{/snippet}

<Modal
    bind:open
    eyebrow="리뷰 작성"
    title={raceTitle}
    description={raceMeta}
    variant={writable ? 'form' : 'dialog'}
    maxWidth={writable ? '560px' : '420px'}
    busy={isSubmitting}
    onclose={close}
>
    {#if !isFinished}
        <p class="state-message">대회가 끝난 뒤에 리뷰를 작성할 수 있어요.</p>
    {:else if hasReviewed}
        <p class="state-message">이미 이 대회의 리뷰를 작성하셨어요. 소중한 후기 감사합니다.</p>
    {:else}
        <form
            id={formId}
            method="POST"
            action="?/review"
            oninput={clearErrors}
            use:enhance={({ cancel, formElement }) => {
                if (!canSubmit || isSubmitting) {
                    cancel();
                    return;
                }
                isSubmitting = true;
                return async ({ result, update }) => {
                    try {
                        if (result.type === 'success') {
                            onsubmitted?.({ rating, message: getSuccessMessage(result.data) });
                            resetForm();
                            close();
                        } else if (result.type === 'error') {
                            serverErrors = { review: ['리뷰 등록에 실패했습니다. 잠시 후 다시 시도해주세요.'] };
                            return;
                        }
                        await update();
                    } finally {
                        isSubmitting = false;
                        if (result.type === 'failure' || result.type === 'error') {
                            await tick();
                            const firstError = formElement.querySelector<HTMLElement>('[aria-invalid="true"], [role="alert"]');
                            firstError?.scrollIntoView({ block: 'nearest' });
                            firstError?.focus({ preventScroll: true });
                        }
                    }
                };
            }}
        >
            <fieldset class="review-fields" disabled={isSubmitting}>
                <div class="field">
                    <div class="field-row">
                        <span class="field-label">별점</span>
                        <span class="author">작성자 <strong>@{reviewerNickname}</strong></span>
                    </div>
                    {@render stars('별점', rating, (value) => (rating = value), serverErrors.rating?.[0])}
                    <input type="hidden" name="rating" value={rating} />
                </div>

                <div class="field">
                    <div class="field-row">
                        <label class="field-label" for="{formId}-comment">한줄평</label>
                        <span class="eh-data" class:error={over}>{comment.length} / {RV_MAX}</span>
                    </div>
                    <textarea
                        class="eh-textarea"
                        id="{formId}-comment"
                        name="comment"
                        rows="3"
                        required
                        minlength="5"
                        bind:value={comment}
                        aria-invalid={over || serverErrors.comment ? 'true' : undefined}
                        aria-describedby="{formId}-comment-hint"
                        placeholder="코스나 운영에서 좋았던 점과 아쉬웠던 점을 들려주세요."
                    ></textarea>
                    <p id="{formId}-comment-hint" class:error={over || !!serverErrors.comment} aria-live="polite">
                        {serverErrors.comment?.[0] || (over ? '200자 이내로 줄여주세요.' : '5자 이상 200자 이내로 작성해주세요.')}
                    </p>
                </div>

                <RaceRecordFields
                    review
                    courses={courseOptions}
                    bind:course={courseCode}
                    bind:hours={recordHours}
                    bind:minutes={recordMinutes}
                    bind:seconds={recordSeconds}
                    bind:publish={publishRecord}
                    errors={serverErrors}
                />

                <div class="optional">
                    <button type="button" class="review-extra" aria-expanded={showOptional}
                        onclick={async (event) => {
                            const trigger = event.currentTarget;
                            showOptional = !showOptional;
                            await tick();
                            if (showOptional) trigger.scrollIntoView({ block: 'start' });
                        }}>
                        <span>추가 정보 입력 <span class="muted">(선택)</span></span>
                        {#if moreCount}<span class="count">{moreCount}개 입력됨</span>{/if}
                        <svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none"
                            stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
                            <path d="m6 9 6 6 6-6" />
                        </svg>
                    </button>
                    {#if showOptional}
                        <div class="field">
                            <span class="field-label">코스 난이도</span>
                            <div class="eh-tabs" role="group" aria-label="코스 난이도">
                                {#each DIFFICULTY_OPTIONS as [val, label] (val)}
                                    <button type="button" class="eh-tab" class:eh-tab--on={courseDifficulty === val}
                                        aria-pressed={courseDifficulty === val}
                                        onclick={() => {
                                            clearErrors();
                                            courseDifficulty = courseDifficulty === val ? '' : val;
                                        }}>{label}</button>
                                {/each}
                            </div>
                        </div>
                        <div class="field">
                            <span class="field-label">운영 만족도</span>
                            {@render stars('운영 만족도', operationSatisfaction, (value) => (operationSatisfaction = value))}
                        </div>
                        <div class="field">
                            <span class="field-label">추천 태그</span>
                            <div class="tags" role="group" aria-label="추천 태그">
                                {#each RECOMMENDATION_TAGS as tag (tag)}
                                    <FilterChip selected={selectedTags.includes(tag)} onclick={() => toggleTag(tag)}>{tag}</FilterChip>
                                {/each}
                            </div>
                        </div>
                    {/if}
                    <input type="hidden" name="course_difficulty" value={courseDifficulty} />
                    <input type="hidden" name="operation_satisfaction" value={operationSatisfaction || ''} />
                    {#each selectedTags as tag (tag)}
                        <input type="hidden" name="recommendation_tags" value={tag} />
                    {/each}
                </div>

                {#if generalError}<p class="error" role="alert" tabindex="-1">{generalError}</p>{/if}
            </fieldset>
        </form>
    {/if}

    {#snippet footer()}
        {#if writable}
            <Button variant="secondary" disabled={isSubmitting} onclick={close}>취소</Button>
            <Button variant="signal" type="submit" form={formId} disabled={!canSubmit || isSubmitting}>
                {isSubmitting ? '등록 중…' : '등록하기'}
            </Button>
        {:else}
            <Button variant="signal" onclick={close}>확인</Button>
        {/if}
    {/snippet}
</Modal>

<style>
    .review-fields, .optional, .field {
        display: grid;
        grid-template-columns: minmax(0, 1fr);
        min-width: 0;
        gap: var(--sp-5);
        font-size: var(--text-caption);
        color: var(--text-muted);
    }
    .review-fields { border: 0; margin: 0; padding: 0; }
    .field { gap: var(--field-gap); }
    .field-row {
        display: flex;
        align-items: center;
        justify-content: space-between;
        flex-wrap: wrap;
        gap: var(--sp-1) var(--sp-3);
    }
    .field-label, .review-extra { font-size: var(--text-body-sm); font-weight: var(--w-strong); color: var(--text-strong); }
    .author { overflow-wrap: anywhere; }
    .author strong { color: var(--ink-700); font-weight: var(--w-strong); }
    .stars {
        display: flex;
        align-items: center;
        justify-content: flex-start;
        gap: 2px;
        color: var(--text-muted);
    }
    .rv-star {
        display: grid;
        place-items: center;
        width: 44px;
        min-width: 0;
        height: 44px;
        border-radius: var(--r-2);
        border: 0;
        padding: 0;
        color: var(--line-control);
        background: transparent;
    }
    .rv-star.on { color: var(--text-accent); }
    .stars span { margin-left: var(--sp-2); font-weight: var(--w-strong); white-space: nowrap; }
    .eh-textarea { min-width: 0; width: 100%; }
    .eh-textarea[aria-invalid="true"] { border-color: var(--danger); }
    .review-fields .error { color: var(--danger); }
    .state-message { font-size: var(--text-body-sm); color: var(--ink-700); line-height: var(--leading-body); }
    .optional { border-top: var(--border-hair); padding-top: var(--sp-3); }
    .review-extra {
        width: 100%;
        padding: var(--sp-2);
        border: 0;
        display: flex;
        align-items: center;
        gap: var(--sp-2);
        text-align: left;
        min-height: 44px;
        border-radius: var(--r-2);
        background: transparent;
    }
    .review-extra > span:first-child { flex: 1; }
    .review-extra .muted, .count { color: var(--text-muted); font-weight: var(--w-body); font-size: var(--text-caption); }
    .review-extra[aria-expanded="true"] svg { transform: rotate(180deg); }
    .eh-tabs { width: 100%; }
    .eh-tab { flex: 1; --tab-inline-padding: 8px; }
    .tags { display: flex; flex-wrap: wrap; gap: var(--sp-2); }
    .tags :global(.eh-chip) { height: 40px; }
    @media (hover: hover) and (pointer: fine) {
        .review-extra:hover:not(:disabled) { background: var(--paper-50); }
    }
    @media (max-width: 600px) {
        .eh-textarea { font-size: 16px; }
    }
</style>
