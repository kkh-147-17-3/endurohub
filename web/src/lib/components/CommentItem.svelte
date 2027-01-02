<script lang="ts">
    import { invalidateAll } from '$app/navigation';
    import { clientApiFetch, isApiError } from '$lib/api.client';
    import { notify } from '$lib/notify';
    import type { ApiErrors, CommentBase, CommentDeleteResponse, CommentUpdateResponse } from '$lib/types';
    import Button from '$lib/components/eh/Button.svelte';
    import ConfirmDialog from '$lib/components/eh/ConfirmDialog.svelte';
    import Field from '$lib/components/eh/Field.svelte';
    import CommentForm from './CommentForm.svelte';
    import CommentItem from './CommentItem.svelte';

    interface Props {
        comment: CommentBase;
        commentEndpoint: string;
        isReply?: boolean;
    }

    let { comment, commentEndpoint, isReply = false }: Props = $props();

    let isOwner = $derived(!!comment.isOwner);

    let showReplyForm = $state(false);
    let showEditForm = $state(false);
    const uid = $props.id();
    const errorId = `${uid}-delete-error`;
    let showDeleteModal = $state(false);
    let deletePassword = $state('');
    let deleteError = $state('');
    let passwordInvalid = $state(false);
    let editContent = $state('');
    $effect(() => {
        editContent = comment.content;
    });
    let password = $state('');
    let isSubmitting = $state(false);
    let errors = $state<Record<string, string>>({});

    $effect(() => {
        try { password = localStorage.getItem('commentPassword') ?? ''; }
        catch { /* Storage is optional. */ }
    });

    async function handleEdit() {
        if (isSubmitting) return;
        isSubmitting = true;
        errors = {};

        try {
            const result = await clientApiFetch<CommentUpdateResponse | ApiErrors>(
                `${commentEndpoint}${comment.id}/`,
                {
                    method: 'PUT',
                    body: { content: editContent, password: isOwner ? '' : password },
                }
            );

            if (isApiError(result)) {
                if (result.errors.content?.length) errors.content = result.errors.content[0];
                if (!isOwner && result.errors.password?.length) errors.password = result.errors.password[0];
                if (!errors.content && !errors.password) {
                    errors.content = Object.values(result.errors).flat()[0] || '수정 중 오류가 발생했습니다.';
                }
            } else if (!result.success) {
                errors.content = '수정 중 오류가 발생했습니다.';
            } else {
                showEditForm = false;
                await invalidateAll();
            }
        } catch {
            errors = { content: '수정 중 오류가 발생했습니다.' };
        } finally {
            isSubmitting = false;
        }
    }

    function openDelete(event: MouseEvent) {
        (event.currentTarget as HTMLButtonElement).focus({ preventScroll: true });
        deletePassword = isOwner ? '' : password;
        showDeleteModal = true;
    }

    function resetDelete() {
        deletePassword = '';
        deleteError = '';
        passwordInvalid = false;
    }

    async function handleDelete() {
        if (isSubmitting) return;
        isSubmitting = true;
        deleteError = '';
        passwordInvalid = false;
        const fallback = isReply ? '답글을 삭제하지 못했습니다.' : '댓글을 삭제하지 못했습니다.';

        try {
            const result = await clientApiFetch<CommentDeleteResponse | ApiErrors>(
                `${commentEndpoint}${comment.id}/`,
                { method: 'DELETE', body: { password: isOwner ? '' : deletePassword } }
            );
            if (isApiError(result)) {
                passwordInvalid = !isOwner && !!result.errors.password?.length;
                deleteError = result.errors.password?.[0] || Object.values(result.errors).flat()[0] || fallback;
            } else if (!result.success) {
                deleteError = fallback;
            } else {
                showDeleteModal = false;
                resetDelete();
                await invalidateAll();
            }
        } catch {
            if (showDeleteModal) deleteError = fallback;
            else notify('삭제했습니다. 목록을 보려면 새로고침해 주세요.', 'error');
        } finally {
            isSubmitting = false;
        }
    }

    function cancelReply() {
        showReplyForm = false;
    }

    function cancelEdit() {
        showEditForm = false;
        editContent = comment.content;
        errors = {};
    }
</script>

<article class="comment" class:reply={isReply}>
    <header class="head">
        <div class="ident">
            <span class="nickname">{comment.nickname}</span>
            <span class="date">{comment.createdAtFormatted}</span>
        </div>
        <div class="actions">
            <button type="button" class="action-btn" disabled={isSubmitting} onclick={() => { showEditForm = true; }}>수정</button>
            <button
                type="button"
                class="action-btn danger"
                aria-haspopup="dialog"
                disabled={isSubmitting && !showDeleteModal}
                onclick={openDelete}
            >삭제</button>
        </div>
    </header>

    {#if showEditForm}
        <form class="edit-wrap" onsubmit={(event) => { event.preventDefault(); void handleEdit(); }}>
            <Field
                multiline
                rows={3}
                aria-label={isReply ? '답글 수정' : '댓글 수정'}
                bind:value={editContent}
                maxlength={1000}
                placeholder="수정할 내용을 입력하세요"
                readonly={isSubmitting}
                error={!!errors.content}
                aria-invalid={!!errors.content}
                aria-describedby={errors.content ? `${uid}-content-error` : undefined}
                oninput={() => { delete errors.content; }}
            />
            {#if errors.content}<p class="err-msg" id={`${uid}-content-error`} role="alert">{errors.content}</p>{/if}
            {#if !isOwner}
                <Field
                    type="password"
                    label="비밀번호"
                    autocomplete="current-password"
                    placeholder="작성 시 입력한 비밀번호"
                    bind:value={password}
                    readonly={isSubmitting}
                    error={!!errors.password}
                    aria-invalid={!!errors.password}
                    aria-describedby={errors.password ? `${uid}-password-error` : undefined}
                    oninput={() => { delete errors.password; }}
                />
                {#if errors.password}<p class="err-msg" id={`${uid}-password-error`} role="alert">{errors.password}</p>{/if}
            {/if}
            <div class="edit-actions">
                <Button variant="secondary" size="sm" onclick={cancelEdit} disabled={isSubmitting}>취소</Button>
                <Button variant="signal" size="sm" type="submit" disabled={isSubmitting}>
                    {isSubmitting && !showDeleteModal ? '수정 중…' : '수정 완료'}
                </Button>
            </div>
        </form>
    {:else}
        <p class="content">{comment.content}</p>

        {#if !isReply}
            <div class="footer">
                <button type="button" class="action-btn" aria-expanded={showReplyForm} onclick={() => { showReplyForm = !showReplyForm; }}>
                    답글 달기
                </button>
            </div>
        {/if}
    {/if}

    {#if showReplyForm}
        <div class="reply-wrap">
            <CommentForm
                {commentEndpoint}
                parentId={comment.id}
                onCancel={cancelReply}
                placeholder="{comment.nickname}님에게 답글 남기기..."
            />
        </div>
    {/if}

    {#if comment.replies && comment.replies.length > 0}
        <div class="replies">
            {#each comment.replies as reply (reply.id)}
                <CommentItem comment={reply} {commentEndpoint} isReply={true} />
            {/each}
        </div>
    {/if}
</article>

<ConfirmDialog
    bind:open={showDeleteModal}
    title={isReply ? '답글을 삭제할까요?' : '댓글을 삭제할까요?'}
    description={comment.replies?.length
        ? '댓글과 답글이 함께 삭제되며 복구할 수 없습니다.'
        : (isReply ? '삭제된 답글은 복구할 수 없습니다.' : '삭제된 댓글은 복구할 수 없습니다.')}
    confirmLabel="삭제"
    busy={isSubmitting}
    error={deleteError}
    {errorId}
    onconfirm={handleDelete}
    onclose={resetDelete}
>
    {#if !isOwner}
        <Field
            label="비밀번호"
            type="password"
            autocomplete="current-password"
            placeholder="작성 시 입력한 비밀번호"
            bind:value={deletePassword}
            required
            readonly={isSubmitting}
            error={passwordInvalid}
            aria-invalid={passwordInvalid}
            aria-describedby={deleteError ? errorId : undefined}
            oninput={() => { passwordInvalid = false; deleteError = ''; }}
        />
    {/if}
</ConfirmDialog>

<style>
    .comment {
        padding: 14px var(--sp-1);
        border-bottom: var(--border-hair);
        overflow-wrap: anywhere;
    }
    .comment:last-child { border-bottom: none; }
    .comment.reply {
        margin-top: var(--sp-1);
        padding-inline: var(--sp-3);
        border-radius: var(--r-2);
        background: var(--bg-section);
    }
    .head {
        display: flex;
        justify-content: space-between;
        align-items: center;
        gap: var(--sp-3);
        margin-bottom: 6px;
    }
    .ident {
        display: flex;
        align-items: center;
        flex-wrap: wrap;
        gap: var(--sp-1) var(--sp-2);
        min-width: 0;
        font-size: 12px;
        color: var(--text-muted);
    }
    .nickname {
        color: var(--text-strong);
        font-weight: 700;
        font-size: 14px;
    }
    .date { font-variant-numeric: tabular-nums; }
    .actions { display: flex; flex: none; gap: var(--sp-1); }
    .action-btn {
        background: transparent;
        border: none;
        border-radius: var(--r-2);
        font-size: 13px;
        font-weight: 600;
        color: var(--text-muted);
        cursor: pointer;
        min-width: 44px;
        min-height: 34px;
        padding: var(--sp-1) var(--sp-2);
    }
    @media (hover: hover) and (pointer: fine) {
        .action-btn:hover:not(:disabled) { color: var(--text-strong); background: var(--paper-100); }
        .action-btn.danger:hover:not(:disabled) { color: var(--danger); background: var(--danger-bg); }
    }
    @media (pointer: coarse) {
        .action-btn { min-height: 44px; }
    }
    .content {
        font-size: 14px;
        line-height: 1.6;
        color: var(--ink-700);
        margin: 0;
        white-space: pre-wrap;
    }
    .footer { margin: var(--sp-2) 0 0 calc(-1 * var(--sp-2)); }
    .reply-wrap {
        margin-top: var(--sp-3);
        padding: var(--sp-3);
        border: var(--border-hair);
        border-radius: var(--r-2);
        background: var(--surface-card);
    }
    .replies { margin-top: var(--sp-2); }
    .edit-wrap {
        display: flex;
        flex-direction: column;
        gap: var(--sp-2);
        margin-top: var(--sp-1);
    }
    .edit-actions {
        display: flex;
        justify-content: flex-end;
        flex-wrap: wrap;
        gap: var(--sp-2);
        margin-top: var(--sp-1);
    }
    .err-msg { margin: 0; font-size: 13px; color: var(--danger); }
</style>
