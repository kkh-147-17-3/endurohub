<script lang="ts">
    import { goto } from '$app/navigation';

    let { data } = $props();

    let appliedQuery = $derived(data.q);
    let q = $derived(appliedQuery);

    function submitSearch(e: Event) {
        e.preventDefault();
        const params = new URLSearchParams();
        if (q) params.set('q', q);
        goto(`/admin/races${params.size ? '?' + params : ''}`);
    }

    function gotoPage(p: number) {
        const params = new URLSearchParams();
        if (data.q) params.set('q', data.q);
        if (p > 1) params.set('page', String(p));
        goto(`/admin/races${params.size ? '?' + params : ''}`);
    }

    let lastPage = $derived(Math.max(1, Math.ceil(data.total / data.perPage)));
</script>

<svelte:head>
    <title>대회 관리 · Admin</title>
</svelte:head>

<div class="page">
    <div class="page-head">
        <h1>대회 관리</h1>
        <span class="count">{data.total.toLocaleString()}개</span>
    </div>

    <form class="search" onsubmit={submitSearch}>
        <input
            type="search"
            aria-label="대회 이름 검색"
            placeholder="대회 이름 검색"
            bind:value={q}
        />
        <button type="submit">검색</button>
    </form>

    <div class="table-wrap">
        <table>
            <thead>
                <tr>
                    <th class="thumb-col"><span class="sr-only">대회 이미지</span></th>
                    <th>제목</th>
                    <th class="date-col">대회일</th>
                    <th>지역</th>
                    <th class="sport-col">종목</th>
                    <th class="status-col">검수 및 수정</th>
                </tr>
            </thead>
            <tbody>
                {#each data.races as r (r.id)}
                    <tr class="race">
                        <td class="thumb-col">
                            {#if r.imageSrcThumb}
                                <img src={r.imageSrcThumb} alt="" />
                            {:else}
                                <div class="thumb-empty"></div>
                            {/if}
                        </td>
                        <td class="race-info">
                            <a class="title" href={`/admin/races/${r.slug}`}>{r.title}</a>
                            {#if r.location}<div class="loc">{r.location}</div>{/if}
                        </td>
                        <td class="date-col mono">{r.raceDate ?? '—'}</td>
                        <td>{r.region ?? '—'}</td>
                        <td class="sport-col"><span class="badge">{r.sportLabel}</span></td>
                        <td class="status-col">
                            {#if r.isVerified}
                                <span class="verified">완료</span>
                            {:else}
                                <span class="unverified">미확인</span>
                            {/if}
                            <a class="edit" href={`/admin/races/${r.slug}`} aria-label={r.title + ' 수정'}>수정</a>
                        </td>
                    </tr>
                {/each}
                {#if data.races.length === 0}
                    <tr><td colspan="6" class="empty">결과 없음</td></tr>
                {/if}
            </tbody>
        </table>
    </div>

    {#if lastPage > 1}
        <div class="pagination">
            <button onclick={() => gotoPage(data.page - 1)} disabled={data.page <= 1}>‹ 이전</button>
            <span class="mono">{data.page} / {lastPage}</span>
            <button onclick={() => gotoPage(data.page + 1)} disabled={data.page >= lastPage}>다음 ›</button>
        </div>
    {/if}
</div>

<style>
    .page-head {
        display: flex;
        align-items: baseline;
        gap: 12px;
        margin-bottom: 16px;
    }
    h1 {
        font-family: var(--arena-f-display, system-ui);
        font-size: 24px;
        font-weight: 700;
        margin: 0;
    }
    .count {
        font-family: var(--arena-f-mono, ui-monospace);
        font-size: 12px;
        color: var(--arena-ink-mute, #888);
    }
    .search {
        display: flex;
        gap: 8px;
        margin-bottom: 16px;
    }
    .search input {
        min-width: 0;
        flex: 1;
        max-width: 360px;
        padding: 8px 12px;
        border: 1px solid var(--arena-line, #ddd);
        background: var(--surface-card);
        font-size: 13px;
    }
    .search button {
        padding: 8px 16px;
        background: var(--arena-ink, #111);
        color: var(--arena-paper, #fff);
        border: 0;
        cursor: pointer;
        font-size: 12px;
        font-family: var(--arena-f-mono, ui-monospace);
        letter-spacing: 0.5px;
    }
    .table-wrap {
        background: var(--surface-card);
        border: 1px solid var(--arena-line, #ddd);
        overflow-x: auto;
    }
    table {
        min-width: 600px;
        width: 100%;
        border-collapse: collapse;
        font-size: 13px;
    }
    th {
        text-align: left;
        padding: 10px 12px;
        background: var(--arena-paper-alt, #f4f4f0);
        border-bottom: 1px solid var(--arena-line, #ddd);
        font-family: var(--arena-f-mono, ui-monospace);
        font-size: 10px;
        letter-spacing: 1px;
        text-transform: uppercase;
        color: var(--arena-ink-soft, #555);
        font-weight: 600;
    }
    td {
        padding: 10px 12px;
        border-bottom: 1px solid var(--arena-line-soft, #eee);
        vertical-align: middle;
    }
    .race { position: relative; }
    @media (prefers-reduced-motion: no-preference) {
        .race { transition: background-color var(--dur-fast) var(--ease-out); }
    }
    .title::after {
        content: '';
        position: absolute;
        inset: 0;
    }
    .title:focus-visible { box-shadow: none; }
    .title:focus-visible::after { outline: 2px solid var(--accent-indicator); outline-offset: -2px; }
    @media (hover: hover) and (pointer: fine) {
        .race:hover { background: var(--paper-100); }
        .race:hover .title { color: var(--text-accent); }
    }
    .thumb-col { width: 60px; }
    .date-col { width: 110px; white-space: nowrap; }
    .sport-col { width: 100px; }
    .status-col { width: 120px; text-align: right; white-space: nowrap; }
    .edit {
        position: relative;
        display: inline-flex;
        align-items: center;
        justify-content: center;
        min-height: 40px;
        min-width: 42px;
        margin-left: 6px;
        font-size: 14px;
        font-weight: 650;
        color: var(--text-accent);
        text-decoration: underline;
        text-underline-offset: 3px;
    }
    .thumb-col img {
        width: 44px;
        height: 44px;
        object-fit: cover;
        border-radius: 4px;
    }
    .thumb-empty {
        width: 44px;
        height: 44px;
        background: var(--arena-paper-alt, #f4f4f0);
        border-radius: 4px;
    }
    .title { font-weight: 600; text-decoration: none; }
    .loc { font-size: 11px; color: var(--arena-ink-mute, #888); margin-top: 2px; }
    .mono { font-family: var(--arena-f-mono, ui-monospace); font-size: 11px; }
    .badge {
        display: inline-block;
        padding: 2px 8px;
        background: var(--arena-paper-alt, #f4f4f0);
        border: 1px solid var(--arena-line, #ddd);
        font-size: 10px;
        font-family: var(--arena-f-mono, ui-monospace);
        letter-spacing: 0.5px;
    }
    .verified {
        color: var(--arena-ink, #111);
        font-size: 12px;
        font-weight: 700;
    }
    .unverified { color: var(--arena-ink-soft, #555); font-size: 12px; }
    .empty { text-align: center; color: var(--arena-ink-mute, #888); padding: 40px; }
    .pagination {
        display: flex;
        align-items: center;
        justify-content: center;
        gap: 16px;
        margin-top: 16px;
    }
    .pagination button {
        padding: 6px 12px;
        background: var(--arena-paper, #fff);
        border: 1px solid var(--arena-line, #ddd);
        cursor: pointer;
        font-size: 12px;
    }
    .pagination button:disabled {
        opacity: 0.4;
        cursor: not-allowed;
    }
    @media (max-width: 660px) {
        table, tbody { display: block; min-width: 0; }
        thead { position: absolute; width: 1px; height: 1px; clip-path: inset(50%); overflow: hidden; }
        tbody tr {
            display: grid;
            grid-template-columns: auto minmax(0, 1fr) auto;
            gap: 4px 12px;
            padding: 14px;
            font-size: 12px;
            color: var(--text-muted);
        }
        tbody tr + tr { border-top: 1px solid var(--arena-line); }
        tbody td { padding: 0; border: none; min-width: 0; overflow-wrap: anywhere; }
        tbody .thumb-col { display: none; }
        tbody .thumb-col:has(img) { display: block; grid-area: 1 / 1; width: 44px; }
        tbody .thumb-col:has(img) + .race-info { padding-left: 56px; }
        tbody .race-info { grid-area: 1 / 1 / 2 / 3; }
        tbody .title { font-size: 15px; color: var(--text-strong); }
        tbody .status-col { grid-column: 3; grid-row: 1; text-align: right; }
        .edit { display: flex; margin-left: auto; justify-content: flex-end; }
        tbody .sport-col { text-align: right; }
        tbody .date-col, tbody .sport-col, tbody .status-col { width: auto; }
        tbody .empty { grid-column: 1 / -1; }
    }
</style>
