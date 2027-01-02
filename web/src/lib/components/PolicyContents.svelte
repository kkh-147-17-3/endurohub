<script lang="ts">
    import { MediaQuery } from 'svelte/reactivity';

    interface Props {
        sections: { num: string; title: string }[];
        collapseOnMobile?: boolean;
    }

    let { sections, collapseOnMobile = false }: Props = $props();
    const wide = new MediaQuery('(min-width: 720px)');
</script>

<nav aria-label="목차">
    <details open={!collapseOnMobile || wide.current}>
        <summary>목차 <span>{sections.length}개 항목</span></summary>
        <ol>
            {#each sections as section (section.num)}
                <li>
                    <a href="#sec-{section.num}" class="toc-link">
                        <span class="toc-num">{section.num}</span>
                        <span>{section.title}</span>
                    </a>
                </li>
            {/each}
        </ol>
    </details>
</nav>

<style>
    details {
        padding: 6px 18px;
        background: var(--bg-section);
        border: var(--border-hair);
        border-radius: var(--r-2);
    }
    summary { padding: 12px 0; cursor: pointer; color: var(--text-strong); font-weight: 700; }
    summary span { margin-left: 6px; color: var(--text-muted); font-size: 13px; font-weight: 500; }
    ol { display: grid; margin: 0 0 8px; padding: 0; list-style: none; }
    @media (min-width: 720px) {
        ol { grid-template-columns: repeat(2, minmax(0, 1fr)); column-gap: 18px; }
    }
    .toc-link {
        display: flex;
        align-items: baseline;
        gap: 10px;
        padding: 10px 0;
        font-size: 14px;
        line-height: 1.45;
        color: var(--text-strong);
        word-break: keep-all;
        overflow-wrap: anywhere;
        text-decoration: none;
    }
    .toc-link:hover { color: var(--text-accent); text-decoration: underline; text-underline-offset: 3px; }
    .toc-num {
        color: var(--text-accent);
        font-size: 13px;
        font-weight: 700;
        font-variant-numeric: tabular-nums;
        flex: none;
        min-width: 20px;
    }
</style>
