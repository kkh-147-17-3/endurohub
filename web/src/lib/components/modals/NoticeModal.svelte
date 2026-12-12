<script lang="ts">
    import type { Snippet } from 'svelte';
    import Modal from '../eh/Modal.svelte';
    import ModalDetails from './ModalDetails.svelte';

    export interface NoticeMeta {
        k: string;
        v: string;
        /** Value colour: default ink, 'mute' (faded), or 'warn'. */
        tone?: 'ink' | 'mute' | 'warn';
        /** Strike through the value (e.g. an old, replaced date). */
        strike?: boolean;
        /** Previous value shown struck through before the new value. */
        old?: string;
    }

    interface Props {
        /** Title; newlines render as line breaks. */
        title: string;
        description: Snippet;
        /** Optional category or state absent from the title. */
        eyebrow?: string;
        meta?: NoticeMeta[];
        /** Primary button; hidden when not provided. */
        ctaLabel?: string;
        onCta?: () => void;
        onClose: () => void;
    }

    let {
        title,
        description,
        eyebrow = '긴급 공지',
        meta = [],
        ctaLabel = '변경된 일정 확인하기',
        onCta,
        onClose,
    }: Props = $props();
</script>

<Modal open {title} {eyebrow} maxWidth="520px" onclose={onClose}>
    <ModalDetails {description} {meta} />

    {#snippet footer()}
        <button type="button" class="eh-btn eh-btn--md eh-btn--ghost" onclick={onClose}>닫기</button>
        {#if ctaLabel}
            <button type="button" class="eh-btn eh-btn--md eh-btn--signal" onclick={onCta}>{ctaLabel}</button>
        {/if}
    {/snippet}
</Modal>
