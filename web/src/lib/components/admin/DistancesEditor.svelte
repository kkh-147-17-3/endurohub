<script lang="ts">
    import { untrack } from 'svelte';
    import { courseRows, type CourseRow, type CourseInput } from './race-edit';

    let {
        value,
        save,
    }: {
        value: CourseInput[] | null;
        save: (field: string, val: CourseRow[]) => Promise<void>;
    } = $props();

    let rows = $state<CourseRow[]>(untrack(() => courseRows(value)));
    let saving = $state(false);
    let error = $state('');
    let dirty = $state(false);

    function addRow() {
        rows = [...rows, { name: '', fee: null, cutoff: null }];
        dirty = true;
    }

    function removeRow(i: number) {
        rows = rows.filter((_, idx) => idx !== i);
        dirty = true;
    }

    function update(i: number, key: keyof CourseRow, raw: string) {
        const next = [...rows];
        const trimmed = raw.trim();
        if (key === 'fee' || key === 'distance_meter') {
            next[i] = { ...next[i], [key]: trimmed === '' ? null : Number(trimmed) };
        } else {
            next[i] = { ...next[i], [key]: trimmed === '' ? null : trimmed };
        }
        rows = next;
        dirty = true;
    }

    async function commit() {
        if (saving) return;
        saving = true;
        error = '';
        try {
            if (rows.some((row) => !row.name?.trim())) {
                throw new Error('코스 이름을 입력하거나 빈 행을 삭제해 주세요.');
            }
            const clean = rows.map((row) => ({ ...row, name: row.name.trim() }));
            await save('distances', clean);
            rows = courseRows(clean);
            dirty = false;
        } catch (e) {
            error = e instanceof Error ? e.message : '저장 실패';
        } finally {
            saving = false;
        }
    }

    function reset() {
        rows = courseRows(value);
        dirty = false;
        error = '';
    }
</script>

<div class="editor">
    <div class="header">
        <span class="label">거리 / 참가비</span>
        <span class="hint">각 종목별 이름·미터·참가비·컷오프</span>
    </div>

    <div class="table-wrap">
        <table aria-label="코스별 참가 정보">
            <thead>
                <tr>
                    <th>이름</th>
                    <th class="num">거리(m)</th>
                    <th class="num">참가비</th>
                    <th>컷오프</th>
                    <th class="time">출발 시간</th>
                    <th><span class="sr-only">삭제</span></th>
                </tr>
            </thead>
            <tbody>
                {#each rows as row, i (i)}
                    <tr>
                        <td>
                            <span class="mobile-label" aria-hidden="true">이름</span>
                            <input
                                aria-label={i + 1 + '번째 코스 이름'}
                                disabled={saving}
                                value={row.name}
                                placeholder="예: 10km"
                                oninput={(e) => update(i, 'name', (e.target as HTMLInputElement).value)}
                            />
                        </td>
                        <td class="num">
                            <span class="mobile-label" aria-hidden="true">거리(m)</span>
                            <input
                                aria-label={i + 1 + '번째 코스 거리(m)'}
                                disabled={saving}
                                type="number"
                                value={row.distance_meter ?? ''}
                                placeholder="자동"
                                oninput={(e) => update(i, 'distance_meter', (e.target as HTMLInputElement).value)}
                            />
                        </td>
                        <td class="num">
                            <span class="mobile-label" aria-hidden="true">참가비(원)</span>
                            <input
                                aria-label={i + 1 + '번째 코스 참가비(원)'}
                                disabled={saving}
                                type="number"
                                value={row.fee ?? ''}
                                placeholder="원"
                                oninput={(e) => update(i, 'fee', (e.target as HTMLInputElement).value)}
                            />
                        </td>
                        <td>
                            <span class="mobile-label" aria-hidden="true">컷오프</span>
                            <input
                                aria-label={i + 1 + '번째 코스 컷오프'}
                                disabled={saving}
                                value={row.cutoff ?? ''}
                                placeholder="예: 1시간 20분"
                                oninput={(e) => update(i, 'cutoff', (e.target as HTMLInputElement).value)}
                            />
                        </td>
                        <td class="time">
                            <span class="mobile-label" aria-hidden="true">출발 시간</span>
                            <input
                                aria-label={i + 1 + '번째 코스 출발 시간'}
                                disabled={saving}
                                value={row.start_time ?? ''}
                                placeholder="HH:MM"
                                oninput={(e) => update(i, 'start_time', (e.target as HTMLInputElement).value)}
                            />
                        </td>
                        <td class="del-col">
                            <button
                                type="button"
                                class="del"
                                disabled={saving}
                                onclick={() => removeRow(i)}
                                aria-label={i + 1 + '번째 코스 삭제'}
                            >×</button>
                        </td>
                    </tr>
                {/each}
                {#if rows.length === 0}
                    <tr><td colspan="6" class="empty">아직 종목이 없습니다.</td></tr>
                {/if}
            </tbody>
        </table>
    </div>

    <div class="actions">
        <button type="button" class="add" onclick={addRow} disabled={saving}>+ 행 추가</button>
        <div class="spacer"></div>
        {#if dirty}
            <span class="dirty-tag">미저장 변경</span>
            <button type="button" class="reset" onclick={reset} disabled={saving}>되돌리기</button>
            <button type="button" class="commit" onclick={commit} disabled={saving}>
                {saving ? '저장 중…' : '저장'}
            </button>
        {/if}
    </div>

    {#if error}<div class="error" role="alert">{error}</div>{/if}
</div>

<style>
    .editor {
        container-type: inline-size;
        min-width: 0;
        background: var(--arena-paper, #fff);
        border: 1px solid var(--arena-line, #ddd);
        padding: 12px;
    }
    .header {
        display: flex;
        flex-wrap: wrap;
        align-items: baseline;
        gap: 8px;
        margin-bottom: 8px;
    }
    .label {
        font-family: var(--arena-f-mono, ui-monospace);
        font-size: 10px;
        letter-spacing: 1px;
        text-transform: uppercase;
        color: var(--arena-ink-mute, #888);
    }
    .hint {
        font-size: 11px;
        color: var(--arena-ink-mute, #aaa);
    }
    .mobile-label { display: none; }
    .table-wrap {
        overflow-x: auto;
        border: 1px solid var(--arena-line-soft, #eee);
    }
    table {
        width: 100%;
        border-collapse: collapse;
        font-size: 13px;
    }
    th {
        padding: 8px;
        text-align: left;
        background: var(--arena-paper-alt, #f4f4f0);
        border-bottom: 1px solid var(--arena-line, #ddd);
        font-family: var(--arena-f-mono, ui-monospace);
        font-size: 10px;
        text-transform: uppercase;
        letter-spacing: 0.5px;
        color: var(--arena-ink-soft, #555);
        font-weight: 600;
    }
    td {
        padding: 4px;
        border-bottom: 1px solid var(--arena-line-soft, #f3f3f3);
    }
    .num { text-align: right; width: 100px; }
    .time { width: 80px; }
    .del-col { width: 32px; }
    input {
        width: 100%;
        padding: 4px 6px;
        border: 1px solid transparent;
        background: transparent;
        font-size: 13px;
        font-family: inherit;
    }
    input:hover { border-color: var(--arena-line-soft, #eee); }
    input:focus { outline: none; border-color: var(--arena-ink, #111); background: var(--arena-paper, #fff); }
    .num input { text-align: right; }
    .del {
        width: 22px; height: 22px;
        border-radius: 50%;
        background: transparent;
        border: 0;
        color: var(--arena-ink-mute, #ccc);
        font-size: 16px;
        cursor: pointer;
        line-height: 1;
    }
    .del:focus-visible { color: var(--danger); }
    @media (hover: hover) and (pointer: fine) {
        .del:hover:enabled { color: var(--danger); background: var(--danger-bg); }
    }
    .empty { text-align: center; color: var(--arena-ink-mute, #888); padding: 16px; }
    .actions {
        display: flex;
        flex-wrap: wrap;
        align-items: center;
        gap: 8px;
        margin-top: 8px;
    }
    .spacer { flex: 1; }
    .add {
        padding: 6px 10px;
        background: transparent;
        border: 1px dashed var(--arena-line, #ddd);
        cursor: pointer;
        font-size: 11px;
        font-family: var(--arena-f-mono, ui-monospace);
        color: var(--arena-ink-soft, #555);
    }
    .add:hover { border-color: var(--arena-ink, #111); color: var(--arena-ink, #111); }
    .dirty-tag {
        font-size: 11px;
        font-family: var(--arena-f-mono, ui-monospace);
        color: var(--caution);
    }
    .reset, .commit {
        padding: 6px 12px;
        cursor: pointer;
        font-size: 11px;
        font-family: var(--arena-f-mono, ui-monospace);
        letter-spacing: 0.5px;
        border: 1px solid var(--arena-line, #ddd);
    }
    .reset { background: var(--arena-paper, #fff); }
    .commit {
        background: var(--arena-ink, #111);
        color: var(--arena-paper, #fff);
        border-color: var(--arena-ink, #111);
    }
    .reset:disabled, .commit:disabled { opacity: 0.5; cursor: not-allowed; }
    .error {
        margin-top: 8px;
        padding: 6px 8px;
        background: #fef2f2;
        border: 1px solid #fecaca;
        color: #b91c1c;
        font-size: 12px;
    }
    @container (max-width: 579px) {
        .table-wrap { border: none; }
        table, tbody { display: block; min-width: 0; }
        thead { position: absolute; width: 1px; height: 1px; clip-path: inset(50%); overflow: hidden; }
        tbody tr {
            display: grid;
            grid-template-columns: repeat(2, minmax(0, 1fr));
            gap: 8px;
            padding-block: 12px;
            border-top: 1px solid var(--arena-line);
        }
        .mobile-label { display: block; font-size: 12px; color: var(--text-muted); margin-bottom: 4px; }
        tbody td, tbody .num, tbody .time, tbody .del-col { padding: 0; width: auto; border: none; text-align: left; }
        .del-col { grid-column: 2; grid-row: 1; align-self: end; justify-self: end; }
        .del { width: 40px; height: 40px; font-size: 20px; }
        .empty { grid-column: 1 / -1; }
        input { min-width: 0; min-height: 40px; border-color: var(--arena-line); font-size: 14px; }
        .num input { text-align: left; }
    }
</style>
