<script lang="ts">
    import { invalidateAll } from '$app/navigation';
    import { page } from '$app/stores';
    import { clientApiFetch, ClientApiError } from '$lib/api.client';
    import type { CommentCreateResponse } from '$lib/types';

    let {
        commentEndpoint,
        parentId = null,
        onCancel = null,
        placeholder = '댓글을 입력하세요...'
    }: {
        commentEndpoint: string;
        parentId?: number | null;
        onCancel?: (() => void) | null;
        placeholder?: string;
    } = $props();

    let isLoggedIn = $derived(!!$page.data.user);

    let nickname = $state('');
    let content = $state('');
    const hintId = $props.id();
    let password = $state('');
    let isSubmitting = $state(false);
    let errors = $state<Record<string, string>>({});

    const draftKey = $derived(`comment:${$page.data.user?.id ?? 'guest'}:${commentEndpoint}:${parentId ?? 'root'}`);

    $effect(() => {
        const key = draftKey;
        try {
            nickname = localStorage.getItem('nickname') ?? '';
            password = localStorage.getItem('commentPassword') ?? '';
            content = sessionStorage.getItem(key) ?? '';
        } catch { /* Storage is optional. */ }
    });

    function saveDraft(key: string, text: string) {
        try {
            if (text) sessionStorage.setItem(key, text);
            else sessionStorage.removeItem(key);
        } catch { /* Storage is optional. */ }
    }

    async function handleSubmit(e: Event) {
        e.preventDefault();
        if (isSubmitting) return;

        isSubmitting = true;
        errors = {};

        const key = draftKey;
        const submitted = content;
        try {
            if (nickname) localStorage.setItem('nickname', nickname);
            if (password) localStorage.setItem('commentPassword', password);
        } catch { /* Storage is optional. */ }

        try {
            const result = await clientApiFetch<CommentCreateResponse | { errors: Record<string, string[]> }>(
                commentEndpoint,
                {
                    method: 'POST',
                    body: {
                        parent_id: parentId,
                        nickname: nickname || null,
                        content,
                        password,
                    },
                }
            );

            if ('errors' in result) {
                for (const [key, msgs] of Object.entries(result.errors)) {
                    errors[key] = Array.isArray(msgs) ? msgs[0] : msgs;
                }
                if (!Object.keys(errors).length) errors.comment = '댓글을 등록하지 못했습니다.';
            } else if (!result.success || !result.comment) {
                errors.comment = '댓글을 등록하지 못했습니다.';
            } else {
                if (draftKey === key && content === submitted) {
                    content = '';
                    saveDraft(key, '');
                    onCancel?.();
                }
                await invalidateAll().catch(() => {
                    errors.comment = '등록된 댓글을 보려면 새로고침해 주세요.';
                });
            }
        } catch (err) {
            errors = { comment: err instanceof ClientApiError ? err.message : '댓글 등록 중 오류가 발생했습니다.' };
        } finally {
            isSubmitting = false;
        }
    }
</script>

<form onsubmit={handleSubmit} class="comment-form">
    {#if !isLoggedIn}
        <div class="meta-row">
            <input
                type="text"
                class="text-input"
                placeholder="닉네임 (익명)" aria-label="닉네임"
                maxlength="50"
                bind:value={nickname}
            />
            <div class="password-field">
                <input
                    type="password"
                    class="text-input"
                    class:error={errors.password}
                    placeholder="비밀번호" aria-label="수정 또는 삭제용 비밀번호"
                    aria-describedby={hintId}
                    minlength="4"
                    maxlength="50"
                    required
                    bind:value={password}
                />
                <p id={hintId}>댓글을 수정하거나 삭제할 때 사용합니다.</p>
            </div>
        </div>
    {/if}

    <textarea
        class="textarea"
        class:error={errors.content}
        {placeholder}
        aria-label={parentId ? '답글' : '댓글 내용'}
        maxlength="1000"
        required
        disabled={isSubmitting}
        oninput={(event) => saveDraft(draftKey, event.currentTarget.value)}
        bind:value={content}
    ></textarea>

    <div class="action-row">
        <span class="counter">{content.length} / 1000</span>
        <div class="action-buttons">
            {#if onCancel}
                <button type="button" class="btn ghost" onclick={() => { saveDraft(draftKey, ''); onCancel?.(); }}>취소</button>
            {/if}
            <button type="submit" class="btn primary" disabled={isSubmitting || !content.trim()}>
                {isSubmitting ? '등록 중…' : parentId ? '답글 등록' : '댓글 등록'}
            </button>
        </div>
    </div>

    {#if Object.keys(errors).length}
        <div class="error-box" role="alert">
            {#each Object.values(errors) as message}
                <p>{message}</p>
            {/each}
        </div>
    {/if}
</form>

<style>
    .comment-form {
        display: flex;
        flex-direction: column;
        gap: 10px;
    }
    .meta-row {
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(min(220px, 100%), 1fr));
        align-items: start;
        gap: 8px;
    }
    .password-field p {
        margin-top: 4px;
        font-size: 13px;
        color: var(--text-muted);
        word-break: keep-all;
    }
    .text-input {
        width: 100%;
        min-width: 0;
        min-height: 42px;
        border: 1px solid var(--line-control);
        border-radius: var(--r-2);
        background: var(--arena-paper);
        padding: 8px 12px;
        font-family: var(--arena-f-body);
        font-size: 13px;
        color: var(--arena-ink);
        appearance: none;
        -webkit-appearance: none;
    }
    .text-input:focus {
        outline: none;
        border-color: var(--text-accent);
    }
    .text-input::placeholder {
        color: var(--arena-ink-mute);
    }
    .text-input.error,
    .textarea.error {
        border-color: var(--arena-urgent);
    }

    .textarea {
        width: 100%;
        min-height: 96px;
        resize: vertical;
        border: 1px solid var(--line-control);
        border-radius: var(--r-2);
        background: var(--arena-paper);
        padding: 10px 12px;
        font-family: var(--arena-f-body);
        font-size: 14px;
        line-height: 1.55;
        color: var(--arena-ink);
        appearance: none;
        -webkit-appearance: none;
    }
    .textarea:focus {
        outline: none;
        border-color: var(--text-accent);
    }
    .textarea::placeholder {
        color: var(--arena-ink-mute);
    }

    .action-row {
        flex-wrap: wrap;
        display: flex;
        justify-content: space-between;
        align-items: center;
        gap: 12px;
    }
    .counter {
        font-family: var(--arena-f-mono);
        font-size: 10px;
        color: var(--arena-ink-mute);
        letter-spacing: 1px;
    }
    .action-buttons {
        flex-wrap: wrap;
        display: flex;
        gap: 8px;
    }
    .btn {
        border: 1px solid var(--arena-ink);
        padding: 7px 14px;
        font-family: var(--arena-f-mono);
        font-size: 11px;
        letter-spacing: 1px;
        text-transform: uppercase;
        cursor: pointer;
        line-height: 1.4;
    }
    .btn.primary {
        background: var(--arena-ink);
        color: var(--arena-paper);
    }
    .btn.primary:hover:not(:disabled) {
        background: var(--arena-ink-soft);
    }
    .btn.primary:disabled {
        opacity: 0.4;
        cursor: not-allowed;
    }
    .btn.ghost {
        background: var(--arena-paper);
        color: var(--arena-ink);
        border-color: var(--arena-line);
    }
    .btn.ghost:hover {
        border-color: var(--text-accent);
    }

    .error-box {
        border: 1px solid var(--arena-urgent);
        background: color-mix(in oklch, var(--arena-urgent), transparent 90%);
        padding: 8px 12px;
    }
    .error-box p {
        margin: 0;
        font-family: var(--arena-f-mono);
        font-size: 11px;
        color: var(--arena-urgent);
    }
</style>
