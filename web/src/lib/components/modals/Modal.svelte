<script lang="ts">
    import type { Snippet } from 'svelte';
    import Dialog from '../eh/Modal.svelte';

    // Compatibility for callers that supply their own title in the body.
    interface Props {
        onClose: () => void;
        children: Snippet;
        foot?: Snippet;
        maxWidth?: string;
        labelledby?: string;
        label?: string;
        closeLabel?: string;
        padded?: boolean;
        /** Retained for callers. The shared close button always has an opaque header. */
        closeTone?: 'default' | 'inverse' | 'overlay';
    }

    let {
        onClose, children, foot, maxWidth = '520px', labelledby, label, closeLabel, padded = true
    }: Props = $props();
</script>

<Dialog open {labelledby} title={labelledby ? '' : label || '안내'} {maxWidth} {closeLabel} onclose={onClose} footer={foot}>
    <div class:bare={!padded}>{@render children()}</div>
</Dialog>

<style>
    .bare { margin-inline: calc(-1 * var(--pad)); }
</style>
