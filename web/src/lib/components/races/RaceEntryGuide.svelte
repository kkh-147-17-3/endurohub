<script lang="ts">
    import type { RaceGuide } from '$lib/types';
    import { formatDate } from '$lib/date';

    interface Props {
        guide: RaceGuide;
    }

    let { guide }: Props = $props();
</script>

<dl>
    {#each guide.entries as entry (entry.name)}
        <div>
            <dt>{entry.name}</dt>
            <dd class="eh-data">{entry.price.toLocaleString('ko-KR')}원</dd>
            {#if entry.note}<dd class="note">{entry.note}</dd>{/if}
        </div>
    {/each}
</dl>
{#each guide.notes as note}
    <p>{note}</p>
{/each}
<footer>
    {#each guide.sources as source}
        <a href={source.url} target="_blank" rel="noopener noreferrer">{source.label} ↗</a>
    {/each}
    <span>주최 측 자료 확인 <time datetime={guide.checked}>{formatDate(guide.checked)}</time></span>
</footer>

<style>
    dl { border-block: var(--border-hair); }
    dl div {
        display: grid; grid-template-columns: minmax(0, 1fr) auto;
        align-items: baseline; gap: 3px var(--sp-3); padding-block: var(--sp-3);
        color: var(--text-strong); font-size: 15px; font-weight: var(--w-strong);
    }
    dl div + div { border-top: var(--border-hair); }
    dd { margin: 0; }
    .note { grid-column: 1 / -1; font-size: 13px; font-weight: 400; color: var(--text-muted); }
    p { margin-top: var(--sp-3); line-height: 1.7; font-size: 14px; color: var(--text-body); word-break: keep-all; overflow-wrap: anywhere; }
    footer {
        display: flex; flex-wrap: wrap; gap: var(--sp-2) var(--sp-3);
        margin-top: var(--sp-4); font-size: 13px; color: var(--text-muted);
    }
    a { color: var(--text-accent); font-weight: var(--w-strong); }
    a:hover, a:focus-visible { text-decoration: underline; }
</style>
