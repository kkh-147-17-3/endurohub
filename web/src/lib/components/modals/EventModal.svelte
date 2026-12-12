<script lang="ts">
    import type { Snippet } from 'svelte';
    import Modal from '../eh/Modal.svelte';
    import ModalDetails from './ModalDetails.svelte';

    export interface EventMeta {
        k: string;
        v: string;
    }

    interface Props {
        /** Title; newlines render as line breaks. */
        title: string;
        description: Snippet;
        /** Optional category or edition absent from the title. */
        tag?: string;
        /** Tag colour variant. */
        variant?: 'event' | 'warn' | 'ink';
        meta?: EventMeta[];
        /** Goal text (e.g. "100K / 30 DAYS"). */
        heroGoal?: string;
        /** Sub-caption below the hero goal. */
        heroCaption?: string;
        /** In-body call-to-action; hidden when not provided. */
        ctaLabel?: string;
        onCta?: () => void;
        onClose: () => void;
        /** Show the "don't show for a week" toggle. */
        showHideWeek?: boolean;
        hideWeekLabel?: string;
        closeLabel?: string;
        /** Fired on close when "don't show for a week" is checked. */
        onHideWeek?: () => void;
    }

    let {
        title,
        description,
        tag = '이벤트',
        variant = 'event',
        meta = [],
        heroGoal,
        heroCaption,
        ctaLabel,
        onCta,
        onClose,
        showHideWeek = true,
        hideWeekLabel = '일주일 동안 보지 않기',
        closeLabel = '닫기',
        onHideWeek,
    }: Props = $props();

    let dontShow = $state(false);

    function close() {
        if (dontShow) onHideWeek?.();
        onClose();
    }
</script>

<Modal open {title} eyebrow={variant === 'event' ? tag : undefined} maxWidth="520px" onclose={close}>
    {#if tag && variant !== 'event'}
        <p class="category" class:warn={variant === 'warn'}>{tag}</p>
    {/if}
    <ModalDetails {description} {meta}>
        {#if heroGoal}
            <section>
                <h3 class="eh-h3">{heroGoal}</h3>
                {#if heroCaption}<p>{heroCaption}</p>{/if}
            </section>
        {/if}
    </ModalDetails>
    {#if ctaLabel}
        <button type="button" class="eh-btn eh-btn--md eh-btn--signal eh-btn--full" onclick={onCta}>{ctaLabel}</button>
    {/if}

    {#snippet footer()}
        {#if showHideWeek}
            <label>
                <input type="checkbox" bind:checked={dontShow} />
                {hideWeekLabel}
            </label>
        {/if}
        <button type="button" class="eh-btn eh-btn--md eh-btn--secondary" onclick={close}>{closeLabel}</button>
    {/snippet}
</Modal>

<style>
    .category { margin: 0 0 var(--sp-2); font-size: var(--text-caption); font-weight: 600; }
    .warn { color: var(--danger); }
    section h3 { margin: 0; }
    section p { margin: var(--sp-1) 0 0; color: var(--text-muted); font-size: var(--text-body-sm); }
    .eh-btn--full { margin-top: var(--sp-4); height: auto; min-height: 44px; white-space: normal; padding-block: var(--sp-2); }
    label {
        display: flex; align-items: center; gap: var(--sp-2); margin-right: auto; min-height: 44px;
        color: var(--text-body); font-size: var(--text-body-sm); cursor: pointer;
    }
    input { flex: none; width: 18px; height: 18px; accent-color: var(--accent); cursor: pointer; }
</style>
