<script lang="ts">
    import type { TaggedRace, Sport } from '$lib/types';
    import { arenaSportShort } from '$lib/arena';

    interface Props {
        races: TaggedRace[];
    }

    let { races }: Props = $props();

    function shortTitle(t: string) {
        return t.length > 16 ? `${t.slice(0, 16)}…` : t;
    }
</script>

{#if races && races.length > 0}
    <div class="tag-row">
        {#each races as race}
            <a
                href="/races/{race.slug}"
                class="tag"
                onclick={(e) => e.stopPropagation()}
                title={race.title}
            >
                <span class="sport-code">{arenaSportShort[race.sport as Sport] ?? race.sport}</span>
                <span class="tag-title">{shortTitle(race.title)}</span>
            </a>
        {/each}
    </div>
{/if}

<style>
    .tag-row {
        display: flex;
        flex-wrap: wrap;
        gap: 6px;
    }
    .tag {
        display: inline-flex;
        align-items: center;
        gap: 6px;
        padding: 3px 8px;
        border: 1px solid var(--line);
        background: var(--paper-0);
        font-family: var(--font-mono);
        font-size: var(--text-xs);
        color: var(--text-strong);
        text-decoration: none;
        line-height: 1.3;
        transition: background 0.1s;
    }
    .tag:hover {
        background: var(--paper-50);
    }
    .sport-code {
        font-size: var(--text-xs);
        letter-spacing: 1px;
        color: var(--text-muted);
    }
    .tag-title {
        font-family: var(--font-sans);
        font-size: 12px;
        font-weight: 500;
    }

</style>
