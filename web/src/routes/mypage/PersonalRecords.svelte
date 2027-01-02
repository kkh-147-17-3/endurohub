<script lang="ts">
    import { untrack } from 'svelte';
    import { clientApiFetch } from '$lib/api.client';
    import { Button } from '$lib/components/eh';
    import FreeRecordForm, { type FreeRecordInput } from '$lib/components/FreeRecordForm.svelte';
    import type { RaceRecord, RaceRecordListResponse } from '$lib/types';

    interface Props {
        initial: RaceRecord[] | null;
    }

    let { initial }: Props = $props();
    // Parent invalidations (e.g. changing the nickname) may finish after an
    // edit. Keep the API's latest save response for the current account.
    let rows = $state.raw<RaceRecord[]>(untrack(() => initial ?? []));
    let editing = $state<RaceRecord | 'new' | null>(null);
    let saved = $state(false);

    async function save(input: FreeRecordInput) {
        if (!editing) return;
        if (editing === 'new') {
            const result = await clientApiFetch<RaceRecordListResponse>('/me/records/', {
                method: 'POST', body: input
            });
            if (!result.records?.length) throw new Error();
            rows = [...result.records, ...rows];
        } else {
            const result = await clientApiFetch<{ record: RaceRecord }>(`/me/records/${editing.id}/`, {
                method: 'PUT', body: input
            });
            if (!result.record) throw new Error();
            rows = rows.map((row) => row.id === result.record.id ? result.record : row);
        }
        editing = null;
        saved = true;
    }
</script>

<div class="v-sechead">
    <h2 class="eh-h3">직접 입력한 기록</h2>
    <Button variant="secondary" size="sm" disabled={!!editing} onclick={() => editing = 'new'}>기록 추가</Button>
</div>
<p>이 기록은 나만 볼 수 있습니다. 대회와 연결한 기록은 <a href="/timeline">내 시즌</a>에서 수정하세요.</p>
{#if initial === null}<p role="alert">기록 목록을 불러오지 못했습니다. 새로고침해 주세요.</p>{/if}
{#if editing === 'new'}
    <FreeRecordForm onsave={save} oncancel={() => editing = null} />
{/if}
{#if !editing && saved}<p role="status">완주 기록을 저장했습니다.</p>{/if}
{#each rows as record (record.id)}
    {#if editing && editing !== 'new' && editing.id === record.id}
        <FreeRecordForm {record} onsave={save} oncancel={() => editing = null} />
    {:else}
        <div class="record-row">
            <div>
                <strong>{record.name || record.sportLabel} {record.distance}</strong>
                {#if record.recordDate}<p>{record.recordDate}</p>{/if}
            </div>
            <span class="eh-data">{record.time}</span>
            <Button variant="ghost" size="sm" disabled={!!editing} aria-label={`${record.distance} 기록 수정`}
                onclick={() => editing = record}>수정</Button>
        </div>
    {/if}
{/each}

<style>
    .v-sechead { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: var(--sp-2); }
    p { color: var(--text-muted); font-size: var(--text-body-sm); }
    p a { color: var(--text-accent); text-decoration: underline; }
    [role="alert"] { color: var(--danger); }
    [role="status"] { color: var(--positive); }
    .v-sechead + p { margin-block: var(--sp-3); }
    .record-row { display: flex; align-items: center; gap: var(--sp-3); padding-block: var(--sp-2); border-bottom: var(--border-hair); }
    .record-row > div { flex: 1; min-width: 0; overflow-wrap: anywhere; }
</style>
