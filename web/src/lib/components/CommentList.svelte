<script lang="ts">
    import type { CommentBase } from '$lib/types';
    import CommentForm from './CommentForm.svelte';
    import CommentItem from './CommentItem.svelte';

    let { comments, commentEndpoint, commentCount = 0 }: {
        comments: CommentBase[];
        commentEndpoint: string;
        commentCount?: number;
    } = $props();

    function countVisible(items: CommentBase[]): number {
        return items.reduce((total, comment) => total + 1 + countVisible(comment.replies ?? []), 0);
    }
    const visible = $derived(countVisible(comments ?? []));
</script>

<section class="comment-section">
    <header class="comment-head">
        <h2 class="title">댓글</h2>
        <span class="count eh-data">{commentCount > visible ? commentCount + '개 중 ' + visible + '개 표시' : commentCount + '개'}</span>
    </header>

    <div class="form-wrap">
        {#key commentEndpoint}
            <CommentForm {commentEndpoint} placeholder="댓글을 작성하세요" />
        {/key}
    </div>

    {#if comments && comments.length > 0}
        <div class="comment-list">
            {#each comments as comment (comment.id)}
                <CommentItem {comment} {commentEndpoint} />
            {/each}
        </div>
    {:else}
        <div class="empty">
            <p>아직 댓글이 없습니다.</p>
        </div>
    {/if}
</section>

<style>
    .comment-section {
        display: flex;
        flex-direction: column;
        gap: 0;
    }
    .comment-head {
        display: flex; flex-wrap: wrap; align-items: baseline; gap: var(--caption-gap);
        margin-bottom: 16px;
    }
    .count {
        font-size: var(--text-body-sm);
        font-weight: var(--w-strong);
        color: var(--arena-ink-soft);
    }
    .title {
        font-family: var(--arena-f-display);
        font-size: var(--text-h2);
        font-weight: 700;
        letter-spacing: -0.4px;
        color: var(--arena-ink);
        margin: 0;
    }
    .form-wrap {
        border-radius: var(--r-2);
        background: var(--arena-paper-alt);
        padding: 14px;
        margin-bottom: 24px;
    }
    .comment-list {
        display: flex;
        flex-direction: column;
        border-top: 1px solid var(--arena-line-soft);
    }
    .empty {
        padding: 32px 16px;
        text-align: center;
        font-family: var(--arena-f-body);
        color: var(--arena-ink-soft);
        border-radius: var(--r-2);
        background: var(--bg-section);
    }
    .empty p {
        margin: 0;
        font-size: 13px;
    }
</style>
