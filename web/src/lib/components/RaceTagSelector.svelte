<script lang="ts">
    import { tick } from 'svelte';
    import { clientApiFetch } from '$lib/api.client';
    import { anchoredPopover } from '$lib/components/eh/anchoredPopover';

    interface RaceOption {
        id: number;
        title: string;
        sport: string;
        sportLabel: string;
        raceDate: string | null;
        scheduleUnderReview?: boolean;
    }

    let { races, selectedIds = $bindable([]), maxTags = 5 }: {
        races: RaceOption[];
        selectedIds: number[];
        maxTags?: number;
    } = $props();

    const id = $props.id();
    let searchQuery = $state('');
    let isOpen = $state(false);
    let input: HTMLInputElement | undefined = $state();
    let results: HTMLDivElement | undefined = $state();
    let tags: HTMLDivElement | undefined = $state();

    const query = $derived(searchQuery.trim().toLowerCase());
    let resultsForQuery = $state<RaceOption[]>([]);
    let chosen = $state<RaceOption[]>([]);
    let loading = $state(false);
    let searchFailed = $state(false);
    const filteredRaces = $derived(
        (query ? resultsForQuery : races).filter((r) => !selectedIds.includes(r.id))
    );
    const selectedRaces = $derived(
        selectedIds.map((id) => [...races, ...chosen].find((r) => r.id === id)).filter(Boolean) as RaceOption[]
    );

    $effect(() => {
        const term = query;
        resultsForQuery = [];
        searchFailed = false;
        loading = !!term && isOpen;
        if (!term || !isOpen) return;
        const controller = new AbortController();
        const timer = setTimeout(async () => {
            try {
                const response = await clientApiFetch<{ races: RaceOption[] }>(
                    '/posts/races/?search=' + encodeURIComponent(term),
                    { signal: controller.signal },
                );
                if (!controller.signal.aborted) resultsForQuery = response.races;
            } catch {
                if (!controller.signal.aborted) searchFailed = true;
            } finally {
                if (!controller.signal.aborted) loading = false;
            }
        }, 200);
        return () => {
            clearTimeout(timer);
            controller.abort();
        };
    });

    function dismiss() { isOpen = false; }

    async function addRace(race: RaceOption) {
        if (selectedIds.length >= maxTags || selectedIds.includes(race.id)) return;
        chosen = [...chosen, race];
        selectedIds = [...selectedIds, race.id];
        searchQuery = '';
        dismiss();
        await tick();
        if (input) {
            input.focus({ preventScroll: true });
            dismiss();
        } else {
            tags?.querySelector<HTMLButtonElement>('button:last-child')?.focus();
        }
    }

    async function removeRace(raceId: number, index: number) {
        chosen = chosen.filter((race) => race.id !== raceId);
        selectedIds = selectedIds.filter((id) => id !== raceId);
        await tick();
        const next = tags?.querySelectorAll('button')[Math.min(index, selectedRaces.length - 1)];
        (next ?? input)?.focus();
    }

    async function searchKey(event: KeyboardEvent) {
        if (event.isComposing || !['Enter', 'ArrowDown', 'ArrowUp'].includes(event.key)) return;
        event.preventDefault();
        if (event.key === 'Enter' && isOpen && filteredRaces.length) {
            await addRace(filteredRaces[0]);
            return;
        }
        isOpen = true;
        await tick();
        const options = results?.querySelectorAll('button');
        if (options?.length) options[event.key === 'ArrowUp' ? options.length - 1 : 0].focus();
    }

    function resultKey(event: KeyboardEvent, index: number) {
        if (!results || event.isComposing) return;
        const options = results.querySelectorAll('button');
        let next: number;
        switch (event.key) {
            case 'ArrowDown': next = index + 1; break;
            case 'ArrowUp': next = index - 1; break;
            case 'Home': next = 0; break;
            case 'End': next = options.length - 1; break;
            default: return;
        }
        event.preventDefault();
        (options[next] ?? input)?.focus();
    }
</script>

<div class="eh-field">
    <div class="label-row">
        <span class="eh-field__label">관련 대회 태그</span>
        <span class="tag-hint" aria-live="polite">{selectedIds.length} / 최대 {maxTags}개</span>
    </div>

    {#if selectedRaces.length > 0}
        <div class="selected-row" bind:this={tags}>
            {#each selectedRaces as race, index (race.id)}
                <button type="button" class="eh-chip eh-chip--on" aria-label="{race.title} 태그 삭제"
                    onclick={() => removeRace(race.id, index)}>
                    <span>{race.title}</span>
                    <svg aria-hidden="true" width="14" height="14" viewBox="0 0 16 16" fill="none">
                        <path d="m4 4 8 8m0-8-8 8" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" />
                    </svg>
                </button>
            {/each}
        </div>
    {/if}

    {#if selectedIds.length < maxTags}
        <div>
            <input type="text" class="eh-input" placeholder="지난 대회와 예정 대회 검색" aria-label="대회 검색"
                aria-controls={isOpen ? id : undefined} autocomplete="off"
                bind:this={input} bind:value={searchQuery}
                onfocus={() => (isOpen = true)} onclick={() => (isOpen = true)}
                oninput={() => (isOpen = true)} onkeydown={searchKey} />
            {#if isOpen}
                <div {id} class="eh-popover race-results" role="group" aria-label="대회 검색 결과"
                    bind:this={results} use:anchoredPopover={{ dismiss, matchWidth: true }}>
                    {#each filteredRaces as race, index (race.id)}
                        <button type="button" class="race-result" onclick={() => addRace(race)}
                            onkeydown={(event) => resultKey(event, index)}>
                            <span>{race.title}</span>
                            <span class="race-meta"><span>{race.sportLabel}</span><span>{race.scheduleUnderReview ? '일정 확인 필요' : race.raceDate ?? '일정 미정'}</span></span>
                        </button>
                    {:else}
                        <p role="status">{loading ? '대회를 찾고 있습니다.' : searchFailed ? '대회를 불러오지 못했습니다. 다시 검색해 주세요.' : '검색 결과가 없습니다.'}</p>
                    {/each}
                </div>
            {/if}
        </div>
    {:else}
        <p class="tag-hint" role="status">대회 태그는 최대 {maxTags}개까지 추가할 수 있습니다.</p>
    {/if}
</div>

<style>
    .label-row, .selected-row, .race-meta { display: flex; align-items: center; gap: var(--sp-2); }
    .label-row { justify-content: space-between; }
    .tag-hint, .race-meta { color: var(--text-muted); font-size: var(--text-caption); font-weight: 400; }
    .selected-row { flex-wrap: wrap; }
    .eh-chip { max-width: 100%; min-height: 40px; }
    .eh-chip span { overflow: hidden; text-overflow: ellipsis; }
    .eh-chip svg { flex: none; }
    .eh-input { width: 100%; min-width: 0; scroll-margin-block: 96px; }
    .race-results { padding: var(--sp-1); scroll-padding: var(--sp-1); }
    .race-results p { margin: 0; padding: var(--sp-3); color: var(--text-muted); font-size: var(--text-body-sm); }
    .race-result {
        display: flex; flex-direction: column; align-items: flex-start; gap: var(--sp-1);
        width: 100%; padding: var(--sp-2) var(--sp-3); border-radius: var(--r-2);
        font: 600 var(--text-body-sm)/1.45 var(--font-sans);
        color: var(--text-strong); text-align: left; overflow-wrap: anywhere;
        cursor: pointer; border: none; background: transparent;
    }
    .race-result:focus-visible { color: var(--text-accent); background: var(--accent-tint); }
    @media (hover: hover) and (pointer: fine) {
        .race-result:hover { background: var(--bg-section); }
    }
    @media (max-width: 640px) {
        .eh-input { font-size: 16px; }
    }
</style>
