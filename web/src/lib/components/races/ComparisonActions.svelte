<script lang="ts">
    import { page } from '$app/state';
    import { comparisonHref } from '$lib/race-compare';
    import { getComparison } from './comparison-context';

    interface Props {
        comparing: boolean;
        onopen: () => void;
    }

    let { comparing, onopen }: Props = $props();
    const selection = getComparison();
</script>

<div class="actions" class:comparing>
    {#if comparing}
        <button class="eh-btn eh-btn--sm eh-btn--signal" disabled={selection.items.length < 2}
            onclick={onopen}>비교표 보기</button>
    {/if}
    <a class="eh-btn eh-btn--sm eh-btn--secondary" href={comparisonHref(page.url, !comparing)}
        data-sveltekit-noscroll data-sveltekit-keepfocus
        onclick={() => { if (comparing) selection.items = []; }}>
        {comparing ? '비교 종료' : '대회 비교'}
    </a>
</div>

<style>
    .actions { display: flex; align-items: center; gap: var(--sp-2); margin-left: auto; }
    a { min-width: 88px; }
    .actions.comparing a { color: var(--text-accent); border-color: var(--accent-border); background: var(--accent-tint); }
    @media (min-width: 701px) {
        .actions .eh-btn { height: 38px; font-size: var(--text-body-sm); }
        .actions a { border-color: var(--line-control); }
    }
    @media (max-width: 440px) {
        .actions { gap: var(--sp-1); }
        button { padding-inline: var(--sp-2); }
    }
    @media (max-width: 359px) {
        .actions .eh-btn { padding-inline: 6px; font-size: 12px; }
        a { min-width: 76px; }
    }
</style>
