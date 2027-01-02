<script lang="ts">
    import type { Snippet } from 'svelte';
    import type { NoticeMeta } from './NoticeModal.svelte';

    interface Props {
        description: Snippet;
        meta?: NoticeMeta[];
        children?: Snippet;
    }

    let { description, meta = [], children }: Props = $props();
</script>

<div class="details">
    <div class="copy">{@render description()}</div>
    {@render children?.()}
    {#if meta.length}
        <dl>
            {#each meta as item}
                <div>
                    <dt>{item.k}</dt>
                    <dd class:warn={item.tone === 'warn'} class:mute={item.tone === 'mute'}>
                        {#if item.old}<del>{item.old}</del>{/if}
                        {#if item.strike}<s>{item.v}</s>{:else}{item.v}{/if}
                    </dd>
                </div>
            {/each}
        </dl>
    {/if}
</div>

<style>
    .details { display: grid; gap: var(--sp-4); }
    .copy { color: var(--text-muted); font-size: 15px; line-height: 1.6; }
    .copy :global(b), .copy :global(strong) { color: var(--text-strong); }
    dl {
        display: grid; gap: var(--sp-3); padding: var(--sp-4); margin: 0;
        background: var(--bg-section); border-radius: var(--r-2);
        grid-template-columns: repeat(auto-fit, minmax(min(140px, 100%), 1fr));
    }
    dt { color: var(--text-muted); font-size: var(--text-caption); }
    dd { margin: var(--sp-1) 0 0; font-weight: 600; font-variant-numeric: tabular-nums; }
    del { margin-right: var(--sp-2); color: var(--text-muted); font-weight: 400; }
    .warn { color: var(--danger); }
    .mute { color: var(--text-muted); }
</style>
