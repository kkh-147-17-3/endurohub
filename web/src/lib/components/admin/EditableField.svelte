<script lang="ts">
    import { tick } from 'svelte';
    import { numericField } from './race-edit';
    import ConfirmDialog from '$lib/components/eh/ConfirmDialog.svelte';
    type FieldType = 'text' | 'textarea' | 'date' | 'time' | 'number' | 'url' | 'email';

    interface Props {
        label: string;
        value: string | number | null;
        displayText?: string;
        field: string;
        type?: FieldType;
        placeholder?: string;
        save: (field: string, value: string | number | null) => Promise<void>;
        locked?: boolean;
        onUnlock?: (field: string) => Promise<void>;
    }

    let {
        label,
        value,
        displayText,
        field,
        type = 'text',
        placeholder = '',
        save,
        locked = false,
        onUnlock,
    }: Props = $props();

    let showUnlock = $state(false);
    let unlockError = $state('');
    let displayButton: HTMLButtonElement | undefined = $state();
    let unlocking = $state(false);

    async function handleUnlock() {
        if (!onUnlock || unlocking) return;
        unlockError = '';
        unlocking = true;
        try {
            await onUnlock(field);
            showUnlock = false;
            await tick();
            displayButton?.focus({ preventScroll: true });
        } catch (e) {
            unlockError = e instanceof Error ? e.message : '보호를 해제하지 못했습니다.';
        } finally {
            unlocking = false;
        }
    }

    let editing = $state(false);
    let draft = $state('');
    let saving = $state(false);
    let error = $state('');
    let inputEl = $state<HTMLInputElement | HTMLTextAreaElement | null>(null);

    function startEdit() {
        draft = value == null ? '' : String(value);
        editing = true;
        error = '';
        queueMicrotask(() => inputEl?.focus());
    }

    function cancel() {
        editing = false;
        error = '';
    }

    async function commit() {
        if (!editing || saving) return;
        if (type === 'number' && inputEl?.validity.badInput) {
            error = '유효한 숫자를 입력해 주세요.';
            return;
        }
        const trimmed = type === 'textarea' ? draft : draft.trim();
        const original = value == null ? '' : String(value);
        if (trimmed === original) {
            editing = false;
            return;
        }
        saving = true;
        error = '';
        try {
            const out = type === 'number' ? numericField(field, trimmed) : trimmed || null;
            await save(field, out);
            editing = false;
        } catch (e) {
            error = e instanceof Error ? e.message : '저장 실패';
        } finally {
            saving = false;
        }
    }

    async function onKey(e: KeyboardEvent) {
        if (e.isComposing || e.keyCode === 229 || saving) return;
        if (e.key === 'Escape') {
            e.preventDefault();
            cancel();
        } else if (e.key === 'Enter' && (type === 'textarea' ? e.metaKey || e.ctrlKey : !e.shiftKey)) {
            e.preventDefault();
            await commit();
        } else {
            return;
        }
        await tick();
        if (document.activeElement === document.body) {
            (editing ? inputEl : displayButton)?.focus({ preventScroll: true });
        }
    }

    let displayValue = $derived(value == null || value === '' ? '—' : displayText ?? String(value));
</script>

<div class="field" class:editing class:locked>
    <div class="label">
        <span>{label}</span>
        {#if locked}
            <button
                type="button"
                class="lock-badge"
                title={onUnlock ? '클릭하여 크롤러 보호 해제' : '크롤러 자동 갱신에서 보호 중'}
                disabled={!onUnlock || unlocking}
                onclick={() => { unlockError = ''; showUnlock = true; }}
                aria-haspopup="dialog"
                aria-label={`${label} 보호 중${onUnlock ? ', 크롤러 보호 해제' : ''}`}
            >
                {unlocking ? '…' : '🔒 보호'}
            </button>
        {/if}
    </div>
    {#if editing}
        {#if type === 'textarea'}
            <textarea
                bind:this={inputEl as any}
                bind:value={draft}
                onkeydown={onKey}
                onblur={commit}
                {placeholder}
                aria-label={label}
                rows="4"
                disabled={saving}
            ></textarea>
        {:else}
            <input
                bind:this={inputEl as any}
                {type}
                aria-label={label}
                aria-invalid={!!error}
                step={type === 'number' ? 'any' : undefined}
                value={draft}
                oninput={(event) => { draft = event.currentTarget.value; error = ''; }}
                onkeydown={onKey}
                onblur={commit}
                {placeholder}
                disabled={saving}
            />
        {/if}
        {#if saving}<div class="hint">저장 중…</div>{/if}
        {#if error}<div class="error" role="alert">{error}</div>{/if}
    {:else}
        <button bind:this={displayButton} class="display" type="button" onclick={startEdit}>
            <span class="sr-only">{label}</span>
            <span class:empty={value == null || value === ''}>{displayValue}</span>
            <span class="edit-hint">편집</span>
        </button>
    {/if}
</div>

<ConfirmDialog
    bind:open={showUnlock}
    title="크롤러 보호를 해제할까요?"
    description={`‘${label}’ 필드의 보호를 해제하면 다음 수집 때 외부 데이터로 덮어쓸 수 있습니다.`}
    confirmLabel="보호 해제"
    busy={unlocking}
    error={unlockError}
    onconfirm={handleUnlock}
/>

<style>
    .field {
        min-width: 0;
        display: flex;
        flex-direction: column;
        gap: 4px;
        padding: 10px 12px;
        background: var(--paper-0, #fff);
        border: 1px solid var(--line, #ddd);
    }
    .field.editing {
        border-color: var(--accent, #22c55e);
    }
    .field.locked {
        background: #fffaf0;
        border-color: #fbbf24;
    }
    :global([data-theme="dark"]) .field.locked { background: var(--caution-bg); }
    .label {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 8px;
        font-family: var(--font-mono, ui-monospace);
        font-size: var(--text-xs);
        letter-spacing: 1px;
        text-transform: uppercase;
        color: var(--text-faint, #888);
    }
    .lock-badge {
        all: unset;
        cursor: pointer;
        font-family: var(--font-mono, ui-monospace);
        font-size: var(--text-xs);
        letter-spacing: 0.5px;
        padding: 1px 6px;
        border: 1px solid #fbbf24;
        background: #fef3c7;
        color: #92400e;
        border-radius: 2px;
    }
    .lock-badge:focus-visible, .display:focus-visible { outline: 2px solid var(--text-accent); outline-offset: 3px; }
    .lock-badge:hover:not(:disabled) {
        background: #fde68a;
    }
    .lock-badge:disabled {
        cursor: default;
        opacity: 0.6;
    }
    .display {
        all: unset;
        cursor: text;
        display: flex;
        justify-content: space-between;
        align-items: baseline;
        gap: 12px;
        font-size: 14px;
        line-height: 1.4;
        color: var(--text-strong, #111);
        white-space: pre-wrap;
        word-break: break-word;
        min-height: 20px;
    }
    .display .empty { color: var(--text-faint, #888); font-style: italic; }
    .edit-hint {
        font-family: var(--font-mono, ui-monospace);
        font-size: var(--text-xs);
        color: var(--text-faint, #ccc);
        letter-spacing: 0.5px;
        flex-shrink: 0;
    }
    .display:hover .edit-hint { color: var(--text-accent); }
    input, textarea {
        width: 100%;
        padding: 4px 6px;
        border: 1px solid var(--line, #ddd);
        background: var(--paper-0, #fff);
        font-size: 14px;
        font-family: inherit;
        line-height: 1.4;
        resize: vertical;
    }
    input:focus, textarea:focus {
        outline: none;
        border-color: var(--text-strong, #111);
    }
    .hint { font-size: var(--text-xs); color: var(--text-faint, #888); }
    .error { font-size: 11px; color: var(--danger); }
</style>
