<script lang="ts">
    import type { Snippet } from 'svelte';
    import Modal from '../eh/Modal.svelte';
    import ModalDetails from './ModalDetails.svelte';

    export interface ActionReq {
        name: string;
        note?: string;
        /** Short state label, e.g. "등록됨" / "필요". */
        state: string;
        /** Whether this requirement is complete; state provides the visible label. */
        ok: boolean;
    }

    interface Props {
        /** Title; newlines render as line breaks. */
        title: string;
        /** Rich body copy. */
        description: Snippet;
        reqs: ActionReq[];
        /** Optional category or state absent from the title. */
        eyebrow?: string;
        primaryLabel?: string;
        /** Pass an empty string to hide the secondary button. */
        secondaryLabel?: string;
        onPrimary?: () => void;
        onClose: () => void;
    }

    let {
        title,
        description,
        reqs,
        eyebrow = '',
        primaryLabel = '정보 등록하고 시작하기',
        secondaryLabel = '나중에 할게요',
        onPrimary,
        onClose,
    }: Props = $props();
</script>

<Modal open {title} {eyebrow} maxWidth="520px" onclose={onClose}>
    <ModalDetails {description}>
        {#if reqs.length}
            <ul>
                {#each reqs as item}
                    <li>
                        <div>
                            <strong>{item.name}</strong>
                            {#if item.note}<p>{item.note}</p>{/if}
                        </div>
                        <span class:ok={item.ok}>{item.state}</span>
                    </li>
                {/each}
            </ul>
        {/if}
    </ModalDetails>

    {#snippet footer()}
        {#if secondaryLabel}
            <button type="button" class="eh-btn eh-btn--md eh-btn--ghost" onclick={onClose}>{secondaryLabel}</button>
        {/if}
        <button type="button" class="eh-btn eh-btn--md eh-btn--signal" onclick={onPrimary}>{primaryLabel}</button>
    {/snippet}
</Modal>

<style>
    ul { list-style: none; margin: 0; padding: 0; font-size: var(--text-body-sm); }
    li { display: flex; align-items: center; justify-content: space-between; gap: var(--sp-3); padding-block: var(--sp-3); }
    li + li { border-top: var(--border-hair); }
    p { margin: var(--sp-1) 0 0; color: var(--text-muted); font-size: var(--text-caption); }
    span { font-weight: 600; color: var(--danger); }
    .ok { color: var(--positive); }
</style>
