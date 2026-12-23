<script lang="ts">
    let {
        value,
        save,
    }: {
        value: string[] | null;
        save: (field: string, val: string[]) => Promise<void>;
    } = $props();

    function clone(src: string[] | null): string[] {
        return (src ?? []).map((s) => String(s));
    }

    const inputId = $props.id();
    let edits = $state<string[] | null>(null);
    let tags = $derived(edits ?? clone(value));
    let draft = $state('');
    let saving = $state(false);
    let error = $state('');
    let dirty = $derived(edits !== null || draft.trim() !== '');

    function setTags(next: string[]) {
        // Resume following server updates when the user undoes the last edit.
        edits = JSON.stringify(next) === JSON.stringify(value ?? []) ? null : next;
    }

    function parseList(text: string): string[] {
        const trimmed = text.trim();
        if (!trimmed) return [];
        let parts: string[];
        if (/[,，]/.test(trimmed)) {
            parts = trimmed.split(/[,，]/);
        } else if (/\n/.test(trimmed)) {
            parts = trimmed.split(/\n+/);
        } else if (/\t/.test(trimmed)) {
            parts = trimmed.split(/\t+/);
        } else {
            // Avoid splitting two-word names like "기념 티셔츠";
            // only split on whitespace when there are 3+ tokens.
            const tokens = trimmed.split(/\s+/);
            parts = tokens.length >= 3 ? tokens : [trimmed];
        }
        return parts.map((s) => s.trim()).filter(Boolean);
    }

    function addMany(newOnes: string[]) {
        if (newOnes.length === 0) return;
        const seen = new Set(tags);
        const merged = [...tags];
        for (const t of newOnes) {
            if (!seen.has(t)) {
                merged.push(t);
                seen.add(t);
            }
        }
        setTags(merged);
    }

    function commitDraft() {
        const items = parseList(draft);
        if (items.length > 0) {
            addMany(items);
        }
        draft = '';
    }

    function removeAt(i: number) {
        setTags(tags.filter((_, idx) => idx !== i));
    }

    function onKey(e: KeyboardEvent) {
        if (e.isComposing) return;
        if (e.key === 'Enter' || e.key === ',' || e.key === 'Tab') {
            // Tab: only intercept if there's a draft to commit.
            if (e.key === 'Tab' && !draft.trim()) return;
            e.preventDefault();
            commitDraft();
        } else if (e.key === 'Backspace' && draft === '' && tags.length > 0) {
            e.preventDefault();
            setTags(tags.slice(0, -1));
        }
    }

    function onPaste(e: ClipboardEvent) {
        const text = e.clipboardData?.getData('text');
        if (!text) return;
        const items = parseList(text);
        // Only intercept if it looks like a list — otherwise let normal paste happen.
        if (items.length > 1) {
            e.preventDefault();
            addMany(items);
            draft = '';
        }
    }

    async function commit() {
        if (saving) return;
        // Flush any in-progress draft first.
        if (draft.trim()) commitDraft();
        if (edits === null) return;
        saving = true;
        error = '';
        try {
            await save('giveaways', tags.slice());
            edits = null;
        } catch (e) {
            error = e instanceof Error ? e.message : '저장 실패';
        } finally {
            saving = false;
        }
    }

    function reset() {
        edits = null;
        draft = '';
        error = '';
    }
</script>

<div class="editor">
    <div class="header">
        <label class="label" for={inputId}>기념품</label>
        <span class="hint">쉼표·줄바꿈·탭으로 여러 개 한 번에 붙여넣기 가능</span>
    </div>

    <div class="chips">
        {#each tags as tag, i (i)}
            <span class="chip">
                <span class="chip-text">{tag}</span>
                <button
                    type="button"
                    class="chip-x"
                    disabled={saving}
                    onclick={() => removeAt(i)}
                    aria-label={`${tag} 삭제`}
                >×</button>
            </span>
        {/each}
        <input
            id={inputId}
            disabled={saving}
            bind:value={draft}
            placeholder={tags.length === 0 ? '예: 기념 티셔츠, 메달, 완주증' : '추가…'}
            onkeydown={onKey}
            onpaste={onPaste}
            onblur={() => draft.trim() && commitDraft()}
        />
    </div>

    <div class="actions">
        <span class="count">{tags.length}개</span>
        <div class="spacer"></div>
        {#if dirty}
            <span class="dirty-tag">미저장 변경</span>
            <button type="button" class="reset" onclick={reset} disabled={saving}>되돌리기</button>
            <button type="button" class="commit" onclick={commit} disabled={saving}>
                {saving ? '저장중…' : '저장'}
            </button>
        {/if}
    </div>

    {#if error}<div class="error">{error}</div>{/if}
</div>

<style>
    .editor {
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
    .hint { font-size: 11px; color: var(--arena-ink-mute, #aaa); }
    .chips {
        all: unset;
        display: flex;
        flex-wrap: wrap;
        gap: 6px;
        align-items: center;
        padding: 6px 8px;
        min-height: 36px;
        border: 1px solid var(--arena-line, #ddd);
        background: var(--arena-paper, #fff);
        cursor: text;
        width: 100%;
        box-sizing: border-box;
    }
    .chips:focus-within { border-color: var(--arena-ink, #111); }
    .chip {
        display: inline-flex;
        align-items: center;
        gap: 4px;
        padding: 3px 4px 3px 10px;
        background: var(--arena-paper-alt, #f4f4f0);
        border: 1px solid var(--arena-line-soft, #e5e5e5);
        border-radius: 14px;
        font-size: 12px;
        line-height: 1.2;
        max-width: 100%;
    }
    .chip-text {
        white-space: nowrap;
        overflow: hidden;
        text-overflow: ellipsis;
        max-width: 200px;
    }
    .chip-x {
        all: unset;
        cursor: pointer;
        width: 18px;
        height: 18px;
        line-height: 16px;
        text-align: center;
        border-radius: 50%;
        color: var(--arena-ink-mute, #888);
        font-size: 14px;
    }
    .chip-x:hover:not(:disabled) { background: #ef4444; color: #fff; }
    .chip-x:focus-visible { outline: 2px solid currentColor; }
    input {
        flex: 1;
        min-width: 120px;
        border: 0;
        outline: none;
        padding: 4px 0;
        font-size: 13px;
        font-family: inherit;
        background: transparent;
    }
    .actions {
        display: flex;
        flex-wrap: wrap;
        align-items: center;
        gap: 8px;
        margin-top: 8px;
    }
    .count {
        font-family: var(--arena-f-mono, ui-monospace);
        font-size: 11px;
        color: var(--arena-ink-mute, #888);
    }
    .spacer { flex: 1; }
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
    .chip-x:disabled, .reset:disabled, .commit:disabled { opacity: 0.5; cursor: not-allowed; }
    .error {
        margin-top: 8px;
        padding: 6px 8px;
        background: #fef2f2;
        border: 1px solid #fecaca;
        color: #b91c1c;
        font-size: 12px;
    }
</style>
