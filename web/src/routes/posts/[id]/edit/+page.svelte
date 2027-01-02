<script lang="ts">
    import Select from '$lib/components/eh/Select.svelte';
    import { browser } from '$app/environment';
    import { enhance } from '$app/forms';
    import { untrack } from 'svelte';
    import { updateUnlessError } from '$lib/form-result';
    import RaceTagSelector from '$lib/components/RaceTagSelector.svelte';
    import PostTitleInput from '$lib/components/PostTitleInput.svelte';
    import RichEditor from '$lib/components/RichEditor.svelte';

    let { data, form } = $props();

    // Reloaded data keeps the edits. Only another post replaces them.
    const postId = $derived(data.post.id);
    const saved  = $derived.by(() => {
        void postId;
        return untrack(() => data.post);
    });
    let nickname    = $derived(saved.nickname === '익명' ? '' : saved.nickname);
    let title       = $derived(saved.title);
    let content     = $derived(saved.content);
    let textLength  = $state(0);
    let category    = $derived<string>(saved.category || '');
    let selectedRaceIds = $derived<number[]>(saved.taggedRaces?.map((r: { id: number }) => r.id) || []);

    let isSubmitting = $state(false);
    let isUploading = $state(false);

    let requestError = $state('');

    let errors = $derived(flattenErrors(form?.errors));
    const formErrors = $derived([requestError, ...Object.entries(errors)
        .filter(([key]) => !['title', 'content', 'raceIds', 'race_ids', 'images', 'removeImages'].includes(key))
        .map(([, message]) => message)].filter(Boolean));

    function flattenErrors(errs: Record<string, string[]> | undefined): Record<string, string> {
        if (!errs) return {};
        const flat: Record<string, string> = {};
        for (const [key, msgs] of Object.entries(errs)) {
            flat[key] = Array.isArray(msgs) ? msgs[0] : msgs;
        }
        return flat;
    }

    function handleEnhance() {
        isSubmitting = true;
        requestError = '';
        try {
            if (nickname) localStorage.setItem('nickname', nickname);
        } catch { /* Storage is optional. */ }

        return async ({ result, update }: { result: { type: string }; update: () => Promise<void> }) => {
            isSubmitting = false;
            requestError = await updateUnlessError(result, update);
        };
    }
</script>

<svelte:head>
    <title>글 수정 - 엔듀로허브</title>
    <meta name="description" content="커뮤니티 글을 수정합니다." />
    <meta name="robots" content="noindex" />
</svelte:head>

<div class="v-container form-page">
    <header class="page-head">
        <a href="/posts/{data.post.id}" class="back-link eh-micro">← 글로 돌아가기</a>
        <h1 class="eh-h2 page-title">글 수정</h1>
    </header>

    <form
        id="edit-form"
        method="POST"
        enctype="multipart/form-data"
        use:enhance={handleEnhance}
        class="form-grid"
    >
        <input type="hidden" name="edit_token" value={data.editToken} />

        <!-- Nickname + Category -->
        <div class="row row--two">
            <div class="eh-field">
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
        </div>

        <!-- Title -->
        <div class="eh-field" class:eh-field--error={!!errors.title}>
            <label class="eh-field__label" for="title">
                제목 <em class="required">*</em>
                <span class="label-hint">{title.length} / 100</span>
            </label>
            <PostTitleInput bind:value={title} />
            {#if errors.title}<p class="eh-field__hint">{errors.title}</p>{/if}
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

        {#if data.post.images?.length}
            <fieldset class="attachments">
                <legend class="eh-field__label">첨부 이미지</legend>
                {#each data.post.images as path, i (path)}
                    <label>
                        <img src={data.post.imageSrcs[i]} alt="첨부 이미지 {i + 1}" width="72" height="72" />
                        <input type="checkbox" name="remove_images" value={path} />
                        저장할 때 삭제
                    </label>
                {/each}
            </fieldset>
        {/if}
        {#if errors.images || errors.removeImages}
            <div class="error-box" role="alert">{errors.images || errors.removeImages}</div>
        {/if}

        <!-- Race tags -->
        <div class="eh-field">
            <RaceTagSelector races={data.races} bind:selectedIds={selectedRaceIds} />
            {#if errors.raceIds || errors.race_ids}<p class="eh-field__hint">{errors.raceIds || errors.race_ids}</p>{/if}
        </div>

        {#each selectedRaceIds as raceId}
            <input type="hidden" name="race_ids" value={raceId} />
        {/each}

        {#if formErrors.length}
            <div class="error-box" role="alert">
                {#each formErrors as message}<p>{message}</p>{/each}
            </div>
        {/if}

        <div class="submit-row">
            <a href="/posts/{data.post.id}" class="eh-btn eh-btn--md eh-btn--ghost">취소</a>
            <button type="submit" class="eh-btn eh-btn--md eh-btn--primary" disabled={isSubmitting || isUploading}>
                {isSubmitting ? '저장 중...' : '수정 저장'}
            </button>
        </div>
    </form>
</div>

<style>
    .attachments { display: flex; flex-wrap: wrap; gap: var(--sp-4); border: 0; padding: 0; }
    .attachments label { display: flex; align-items: center; gap: var(--sp-2); font-size: var(--text-body-sm); }
    .attachments img { object-fit: contain; }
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
