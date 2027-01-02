<script lang="ts">
    import Select from '$lib/components/eh/Select.svelte';
    import { browser } from '$app/environment';
    import { enhance } from '$app/forms';
    import { page } from '$app/state';
    import RaceTagSelector from '$lib/components/RaceTagSelector.svelte';
    import PostTitleInput from '$lib/components/PostTitleInput.svelte';
    import RichEditor from '$lib/components/RichEditor.svelte';
    import { track } from '$lib/analytics';
    import { updateUnlessError } from '$lib/form-result';
    import { tick } from 'svelte';

    let { data, form } = $props();

    let isLoggedIn = $derived(!!page.data.user);

    let nickname    = $state('');
    let title       = $state('');
    let content     = $state('');
    let textLength  = $state(0);
    let password    = $state('');
    let category    = $state('');
    let selectedRaceIds = $state<number[]>([]);

    let isSubmitting = $state(false);
    let isUploading = $state(false);

    let requestError = $state('');

    let errors = $derived(flattenErrors(form?.errors));
    // An expired login hides the guest fields, so their errors need a place too.
    const formErrors = $derived([requestError, ...Object.entries(errors)
        .filter(([key]) => !['title', 'content', 'raceIds', 'race_ids', ...(isLoggedIn ? [] : ['password'])].includes(key))
        .map(([, message]) => message)].filter(Boolean));

    function flattenErrors(errs: Record<string, string[]> | undefined): Record<string, string> {
        if (!errs) return {};
        const flat: Record<string, string> = {};
        for (const [key, msgs] of Object.entries(errs)) {
            flat[key] = Array.isArray(msgs) ? msgs[0] : msgs;
        }
        return flat;
    }

    $effect(() => {
        try {
            const savedNickname = localStorage.getItem('nickname');
            if (savedNickname) nickname = savedNickname;
        } catch { /* Storage is optional. */ }
    });

    function handleEnhance({ formElement }: { formElement: HTMLFormElement }) {
        isSubmitting = true;
        requestError = '';
        try {
            if (nickname) localStorage.setItem('nickname', nickname);
        } catch { /* Storage is optional. */ }

        return async ({ result, update }: { result: { type: string; location?: string }; update: () => Promise<void> }) => {
            isSubmitting = false;
            if (result.type === 'redirect') {
                const postId = result.location?.match(/\/posts\/(\d+)/)?.[1] ?? '';
                track('post_create', {
                    item_type: 'post',
                    item_id: postId,
                    category: category || '',
                    race_count: selectedRaceIds.length,
                });
            }
            requestError = await updateUnlessError(result, update);
            await tick();
            formElement.querySelector('[role="alert"]')?.scrollIntoView({ block: 'nearest' });
        };
    }
</script>

<svelte:head>
    <title>글쓰기 - 엔듀로허브</title>
    <meta name="description" content="커뮤니티에 글을 작성합니다." />
    <meta name="robots" content="noindex" />
</svelte:head>

<div class="v-container form-page">
    <header class="page-head">
        <a href="/community" class="back-link eh-micro">← 커뮤니티</a>
        <h1 class="eh-h2 page-title">새 글 작성</h1>
    </header>

    <form
        id="post-form"
        method="POST"
        enctype="multipart/form-data"
        use:enhance={handleEnhance}
        class="form-grid"
    >
        {#if formErrors.length}
            <div class="error-box" role="alert">
                {#each formErrors as message}<p>{message}</p>{/each}
            </div>
        {/if}

        <!-- Nickname + Password (anonymous users) -->
        {#if !isLoggedIn}
            <div class="row row--two">
                <div class="eh-field" class:eh-field--error={errors.nickname}>
                    <label class="eh-field__label" for="nickname">
                        닉네임 <span class="label-hint">선택</span>
                    </label>
                    <input
                        type="text"
                        id="nickname"
                        name="nickname"
                        class="eh-input"
                        placeholder="익명"
                        maxlength="50"
                        bind:value={nickname}
                    />
                </div>

                <div class="eh-field" class:eh-field--error={!!errors.password}>
                    <label class="eh-field__label" for="password">
                        비밀번호 <em class="required">*</em> <span class="label-hint">수정/삭제 시 필요</span>
                    </label>
                    <input
                        type="password"
                        id="password"
                        name="password"
                        class="eh-input"
                        placeholder="4자 이상"
                        minlength="4"
                        maxlength="50"
                        required
                        bind:value={password}
                    />
                    {#if errors.password}<p class="eh-field__hint">{errors.password}</p>{/if}
                </div>
            </div>
        {/if}

        <!-- Category + Title -->
        <div class="row row--two">
            <div class="eh-field">
                <label class="eh-field__label" for="category">
                    카테고리 <span class="label-hint">선택</span>
                </label>
                <Select id="category" name="category" bind:value={category} options={[
                    { value: '', label: '선택 안 함' }, { value: 'race_review', label: '후기' },
                    { value: 'question', label: 'Q&A' }, { value: 'free', label: '자유' },
                    { value: 'injury', label: '부상/재활' }, { value: 'gear', label: '장비' },
                    { value: 'training', label: '훈련' }
                ]} />
            </div>

            <div class="eh-field" class:eh-field--error={!!errors.title}>
                <label class="eh-field__label" for="title">
                    제목 <em class="required">*</em>
                    <span class="label-hint">{title.length} / 100</span>
                </label>
                <PostTitleInput bind:value={title} />
                {#if errors.title}<p class="eh-field__hint">{errors.title}</p>{/if}
            </div>
        </div>

        <!-- Content -->
        <div class="eh-field" class:eh-field--error={!!errors.content}>
            <div class="eh-field__label">
                내용 <em class="required">*</em>
                <span class="label-hint">최대 10,000자</span>
            </div>
            {#if browser}
                <RichEditor
                    bind:content
                    bind:textLength
                    bind:isUploading
                    maxLength={10000}
                    placeholder="내용을 입력하세요"
                    error={!!errors.content}
                />
            {:else}
                <div class="editor-skeleton"></div>
            {/if}
            <input type="hidden" name="content" value={content} />
            {#if errors.content}<p class="eh-field__hint" role="alert">{errors.content}</p>{/if}
        </div>

        <!-- Race tag selector -->
        <div class="eh-field">
            <RaceTagSelector races={data.races} bind:selectedIds={selectedRaceIds} />
            {#if errors.raceIds || errors.race_ids}<p class="eh-field__hint">{errors.raceIds || errors.race_ids}</p>{/if}
        </div>

        {#each selectedRaceIds as raceId}
            <input type="hidden" name="race_ids" value={raceId} />
        {/each}

        <div class="submit-row">
            <a href="/community" class="eh-btn eh-btn--md eh-btn--ghost">취소</a>
            <button type="submit" class="eh-btn eh-btn--md eh-btn--primary" disabled={isSubmitting || isUploading}>
                {isSubmitting ? '등록 중...' : '등록하기'}
            </button>
        </div>
    </form>
</div>

<style>
    .form-page {
        max-width: var(--container-reading);
        padding-top: 0;
        padding-bottom: var(--sp-20);
    }

    .page-head {
        padding: var(--sp-8) 0 var(--sp-6);
        border-bottom: var(--border-rule);
        margin-bottom: var(--sp-8);
        display: flex;
        flex-direction: column;
        gap: var(--sp-2);
    }
    .back-link {
        color: var(--text-muted);
        text-decoration: none;
        transition: color var(--dur-fast) var(--ease-out);
    }
    .back-link:hover { color: var(--text-strong); }
    .page-title { margin: 0; }

    .form-grid {
        display: flex;
        flex-direction: column;
        gap: var(--sp-6);
    }

    .row { display: flex; flex-direction: column; gap: var(--sp-4); }
    .row--two {
        display: grid;
        grid-template-columns: 1fr 1fr;
        gap: var(--sp-4);
    }
    @media (max-width: 600px) {
        .row--two { grid-template-columns: 1fr; }
    }

    /* Label extras */
    .label-hint {
        font-weight: 400;
        color: var(--text-faint);
        margin-left: 6px;
        text-transform: none;
        letter-spacing: 0;
    }
    .required {
        font-style: normal;
        color: var(--danger);
        margin-left: 2px;
    }

    /* Select wrapper (chevron overlay) */


    /* Editor */
    .editor-skeleton {
        min-height: 240px;
        background: var(--paper-50);
        border: 1px solid var(--line);
        border-radius: var(--r-2);
    }

    .error-box {
        border: 1px solid var(--danger);
        background: var(--danger-bg);
        color: var(--danger);
        padding: 10px 14px;
        font-size: 13px;
        font-weight: 600;
        border-radius: var(--r-1);
    }

    .submit-row {
        display: flex;
        justify-content: flex-end;
        gap: var(--sp-2);
        margin-top: var(--sp-2);
        padding-top: var(--sp-5);
        border-top: var(--border-hair);
    }
</style>
