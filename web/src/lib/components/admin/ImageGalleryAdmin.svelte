<script lang="ts">
    import { tick, untrack } from 'svelte';
    import ConfirmDialog from '$lib/components/eh/ConfirmDialog.svelte';
    import { dndzone, TRIGGERS, type DndEvent } from 'svelte-dnd-action';
    import { flip } from 'svelte/animate';

    type Kind = 'course' | 'giveaway';
    interface Item { id: string; path: string; url: string; }

    let {
        slug,
        kind,
        title,
        initialPaths,
        initialUrls,
    }: {
        slug: string;
        kind: Kind;
        title: string;
        initialPaths: string[];
        initialUrls: string[];
    } = $props();

    function toItems(paths: string[], urls: string[]): Item[] {
        return paths.map((p, i) => ({ id: p, path: p, url: urls[i] || '' }));
    }

    let savedItems = $state<Item[]>(untrack(() => toItems(initialPaths, initialUrls)));
    let preview = $state<Item[] | null>(null);
    const items = $derived(preview ?? savedItems);
    let uploading = $state(false);
    let ordering = $state(false);
    let deleting = $state(false);
    const busy = $derived(uploading || ordering || deleting);
    let error = $state('');
    let fileInput = $state<HTMLInputElement | null>(null);
    let dragging = $state(false);
    let pasteFocused = $state(false);

    async function uploadFiles(files: File[]) {
        if (!files.length || busy || dragging) return;
        const fd = new FormData();
        fd.append('kind', kind);
        for (const f of files) fd.append('images', f);

        error = '';
        uploading = true;
        try {
            const res = await fetch(`/admin/api/races/${slug}/images`, {
                method: 'POST',
                body: fd,
            });
            const data = await res.json();
            if (!res.ok) {
                error = data?.errors?.images?.[0] || data?.detail || '업로드 실패';
                return;
            }
            savedItems = (data.images as { path: string; url: string }[]).map(
                (x) => ({ id: x.path, ...x })
            );
        } catch {
            error = '업로드 결과를 확인하지 못했습니다. 다시 올리기 전에 새로고침해 확인해 주세요.';
        } finally {
            uploading = false;
        }
    }

    async function handleUpload(e: Event) {
        const input = e.target as HTMLInputElement;
        const files = input.files ? Array.from(input.files) : [];
        try {
            await uploadFiles(files);
        } finally {
            input.value = '';
        }
    }

    /** Clipboard often lists the same image in both `items` and `files` with different File refs. */
    function imageFilesFromClipboard(cd: DataTransfer): File[] {
        const seen = new Set<string>();
        const out: File[] = [];
        const push = (f: File | null) => {
            if (!f || !f.type.startsWith('image/')) return;
            const key = `${f.size}\0${f.lastModified}\0${f.type}`;
            if (seen.has(key)) return;
            seen.add(key);
            out.push(f);
        };
        for (const item of Array.from(cd.items)) {
            if (item.kind === 'file' && item.type.startsWith('image/')) {
                push(item.getAsFile());
            }
        }
        // Only use `files` when `items` yielded nothing (avoid duplicate paths of the same blob).
        if (out.length === 0) {
            for (const f of Array.from(cd.files)) {
                push(f);
            }
        }
        return out;
    }

    async function handlePaste(e: ClipboardEvent) {
        if (busy || dragging) return;
        const cd = e.clipboardData;
        if (!cd) return;
        const files = imageFilesFromClipboard(cd);
        if (files.length === 0) return;
        e.preventDefault();
        await uploadFiles(files);
    }

    let deleteOpen = $state(false);
    let deleteTarget = $state<Item>();
    let deleteError = $state('');
    let uploadButton: HTMLButtonElement;

    async function deleteImage() {
        if (!deleteTarget || busy || dragging) return;
        deleting = true;
        deleteError = '';
        try {
            const url = `/admin/api/races/${slug}/images?kind=${kind}&path=${encodeURIComponent(deleteTarget.path)}`;
            const res = await fetch(url, { method: 'DELETE' });
            const data = await res.json();
            if (!res.ok || !Array.isArray(data.images)) {
                deleteError = data?.detail || '이미지를 삭제하지 못했습니다.';
                return;
            }
            savedItems = data.images.map((x: { path: string; url: string }) => ({ id: x.path, ...x }));
            error = '';
            deleteOpen = false;
            await tick();
            uploadButton.focus({ preventScroll: true });
        } catch {
            deleteError = '이미지를 삭제하지 못했습니다. 잠시 후 다시 시도해 주세요.';
        } finally {
            deleting = false;
        }
    }

    function onConsider(e: CustomEvent<DndEvent<Item>>) {
        if (busy) return;
        dragging = e.detail.info.trigger !== TRIGGERS.DRAG_STOPPED;
        preview = dragging ? e.detail.items : null;
    }

    async function onFinalize(e: CustomEvent<DndEvent<Item>>) {
        if (busy) return;
        dragging = false;
        const paths = e.detail.items.map((x) => x.path);
        if (paths.length === savedItems.length && paths.every((path, i) => path === savedItems[i].path)) {
            preview = null;
            return;
        }
        preview = e.detail.items;
        ordering = true;
        error = '';
        try {
            const res = await fetch(`/admin/api/races/${slug}/images`, {
                method: 'PUT',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ kind, paths }),
            });
            const data = await res.json();
            if (!res.ok) {
                error = '이미지 순서를 저장하지 못했습니다. 새로고침해 현재 순서를 확인해 주세요.';
                return;
            }
            savedItems = data.images.map((x: { path: string; url: string }) => ({ id: x.path, ...x }));
        } catch {
            error = '순서 저장 결과를 확인하지 못했습니다. 새로고침해 현재 순서를 확인해 주세요.';
        } finally {
            preview = null;
            ordering = false;
        }
    }
</script>

<!-- svelte-ignore a11y_no_noninteractive_tabindex (The keyboard-accessible gallery receives pasted images.) -->
<section
    class="gallery"
    class:paste-focused={pasteFocused}
    tabindex="0"
    aria-label="{title} 갤러리 (Ctrl+V로 붙여넣기 가능)"
    onpaste={handlePaste}
    onfocus={() => (pasteFocused = true)}
    onblur={() => (pasteFocused = false)}
>
    <header>
        <h3>{title}</h3>
        <span class="count">{items.length}장</span>
        {#if pasteFocused}
            <span class="paste-hint">Ctrl+V 붙여넣기 가능</span>
        {/if}
        <div class="spacer"></div>
        <button
            type="button"
            class="upload-btn"
            bind:this={uploadButton}
            onclick={() => fileInput?.click()}
            disabled={uploading || ordering || dragging}
        >
            {uploading ? '업로드중…' : '+ 이미지 추가'}
        </button>
        <input
            bind:this={fileInput}
            type="file"
            accept="image/*"
            multiple
            hidden
            onchange={handleUpload}
        />
    </header>

    {#if error}
        <div class="error" role="alert">{error}</div>
    {/if}

    {#if items.length === 0}
        <div class="empty">
            아직 이미지가 없습니다. 버튼으로 추가하거나 여기를 클릭한 뒤 <kbd>Ctrl</kbd>+<kbd>V</kbd>로 붙여넣어 보세요.
        </div>
    {:else}
        <div
            class="grid"
            class:dragging
            use:dndzone={{ items, type: kind, dragDisabled: busy, flipDurationMs: 180, dropTargetStyle: {} }}
            onconsider={onConsider as any}
            onfinalize={onFinalize as any}
        >
            {#each items as item, i (item.id)}
                <div class="thumb" animate:flip={{ duration: 180 }}>
                    <img src={item.url} alt="" />
                    <span class="ord">{i + 1}</span>
                    <button
                        type="button"
                        class="del"
                        disabled={busy || dragging}
                        onpointerdown={(event) => event.stopPropagation()}
                        onmousedown={(event) => event.stopPropagation()}
                        ontouchstart={(event) => event.stopPropagation()}
                        onclick={() => { deleteTarget = item; deleteError = ''; deleteOpen = true; }}
                        aria-haspopup="dialog"
                        aria-label={`${title} ${i + 1}번 이미지 삭제`}
                    >×</button>
                </div>
            {/each}
        </div>
        <div class="hint">드래그해서 순서를 바꿀 수 있어요. 갤러리 클릭 후 <kbd>Ctrl</kbd>+<kbd>V</kbd>로 이미지 붙여넣기도 가능.</div>
    {/if}
</section>

<ConfirmDialog
    bind:open={deleteOpen}
    title="이미지를 삭제할까요?"
    description={`${title} ${items.findIndex(item => item.path === deleteTarget?.path) + 1}번 이미지를 삭제하면 복구할 수 없습니다.`}
    confirmLabel="이미지 삭제"
    busy={deleting}
    error={deleteError}
    onconfirm={deleteImage}
/>

<style>
    .gallery {
        background: var(--arena-paper, #fff);
        border: 1px solid var(--arena-line, #ddd);
        padding: 16px;
        outline: none;
        transition: border-color 0.12s, box-shadow 0.12s;
    }
    .gallery.paste-focused {
        border-color: var(--arena-accent, #22c55e);
        box-shadow: var(--focus-ring);
    }
    .paste-hint {
        font-family: var(--arena-f-mono, ui-monospace);
        font-size: 10px;
        letter-spacing: 0.5px;
        color: var(--text-accent);
    }
    kbd {
        display: inline-block;
        padding: 1px 5px;
        background: var(--arena-paper-alt, #f4f4f0);
        border: 1px solid var(--arena-line, #ddd);
        border-radius: 3px;
        font-family: var(--arena-f-mono, ui-monospace);
        font-size: 10px;
        color: var(--arena-ink, #111);
    }
    header {
        flex-wrap: wrap;
        display: flex;
        align-items: baseline;
        gap: 12px;
        margin-bottom: 12px;
    }
    h3 {
        font-family: var(--arena-f-display, system-ui);
        font-size: 14px;
        font-weight: 700;
        margin: 0;
    }
    .count {
        font-family: var(--arena-f-mono, ui-monospace);
        font-size: 11px;
        color: var(--arena-ink-mute, #888);
    }
    .spacer { flex: 1; }
    .upload-btn {
        padding: 6px 12px;
        background: var(--arena-ink, #111);
        color: var(--arena-paper, #fff);
        border: 0;
        cursor: pointer;
        font-size: 11px;
        font-family: var(--arena-f-mono, ui-monospace);
        letter-spacing: 0.5px;
    }
    .upload-btn:disabled { opacity: 0.5; cursor: not-allowed; }
    .error {
        padding: 8px;
        margin-bottom: 8px;
        background: #fef2f2;
        border: 1px solid #fecaca;
        color: #b91c1c;
        font-size: 12px;
    }
    .empty {
        padding: 32px;
        text-align: center;
        color: var(--arena-ink-mute, #888);
        font-size: 13px;
        background: var(--arena-paper-alt, #f4f4f0);
    }
    .grid {
        display: grid;
        grid-template-columns: repeat(auto-fill, minmax(140px, 1fr));
        gap: 8px;
        min-height: 100px;
    }
    .thumb {
        position: relative;
        aspect-ratio: 1;
        background: var(--arena-paper-alt, #f4f4f0);
        cursor: grab;
        overflow: hidden;
        border: 1px solid var(--arena-line-soft, #eee);
    }
    .thumb:active { cursor: grabbing; }
    .thumb img {
        width: 100%;
        height: 100%;
        object-fit: cover;
        display: block;
    }
    .ord {
        position: absolute;
        top: 4px;
        left: 4px;
        background: rgba(0, 0, 0, 0.7);
        color: #fff;
        font-family: var(--arena-f-mono, ui-monospace);
        font-size: 10px;
        padding: 2px 6px;
        border-radius: 2px;
    }
    .del {
        position: absolute;
        top: 4px;
        right: 4px;
        width: 40px;
        height: 40px;
        border-radius: 50%;
        background: var(--danger);
        color: var(--text-inverse);
        border: 0;
        font-size: 22px;
        line-height: 1;
        cursor: pointer;
        transition: opacity var(--dur-fast);
    }
    @media (hover: hover) and (pointer: fine) {
        .thumb:not(:hover, :focus-within) .del { opacity: 0; }
    }
    .del:focus-visible { outline: 2px solid white; outline-offset: 1px; }
    .hint {
        margin-top: 8px;
        font-size: 11px;
        color: var(--arena-ink-mute, #888);
        font-family: var(--arena-f-mono, ui-monospace);
    }
</style>
