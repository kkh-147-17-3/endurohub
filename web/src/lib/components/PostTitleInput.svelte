<script lang="ts">
    interface Props {
        value: string;
    }

    let { value = $bindable('') }: Props = $props();
</script>

<label class="eh-textarea">
    <textarea
        id="title"
        name="title"
        placeholder="제목을 입력하세요"
        rows="2"
        maxlength="100"
        required
        onkeydown={(event) => {
            if (event.key === 'Enter' && !event.isComposing) event.preventDefault();
        }}
        oninput={(event) => {
            const field = event.currentTarget;
            if (field.value.includes('\n')) field.value = field.value.replaceAll('\n', ' ');
        }}
        bind:value
    ></textarea>
</label>

<style>
    /* Keep the vertical padding outside the scrolling area so a third line cannot peek through. */
    label.eh-textarea { display: block; padding-block: 9px; cursor: text; resize: none; }
    label:focus-within { border-color: var(--text-accent); box-shadow: var(--focus-ring); }
    textarea {
        display: block;
        field-sizing: content;
        width: 100%;
        min-width: 0;
        min-height: 24px;
        max-height: 48px;
        padding: 0;
        background: transparent;
        border: 0;
        color: inherit;
        font: inherit;
        font-size: 16px;
        line-height: 24px;
        resize: none;
        overflow-wrap: anywhere;
    }
    textarea:focus { outline: none; }
    textarea::placeholder { color: var(--text-faint); }
</style>
