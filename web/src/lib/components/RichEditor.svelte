<script lang="ts">
    import { browser } from '$app/environment';
    import { anchoredPopover } from '$lib/components/eh/anchoredPopover';
    import { clientApiFetch, ClientApiError } from '$lib/api.client';

    interface Props {
        content: string;
        textLength: number;
        maxLength?: number;
        placeholder?: string;
        error?: boolean;
        isUploading?: boolean;
    }

    let {
        content = $bindable(''),
        textLength = $bindable(0),
        maxLength = 10000,
        placeholder = '내용을 입력하세요',
        error = false,
        isUploading = $bindable(false),
    }: Props = $props();

    let editorElement: HTMLDivElement | undefined = $state();
    let editor: any = $state(null);
    let uploadError = $state('');
    let showMore = $state(false);

    function revealEditor() {
        if (!editorElement?.contains(document.activeElement)) return;
        const viewport = window.visualViewport;
        const bottom = viewport ? viewport.offsetTop + viewport.height : window.innerHeight;
        // Keep the first few lines above the keyboard and the bottom navigation.
        if (editorElement.getBoundingClientRect().top > bottom - 208) {
            editorElement.scrollIntoView({ block: 'start', behavior: 'instant' });
        }
    }

    // Color palette presets
    const textColors = [
        { label: '기본', value: '' },
        { label: '빨강', value: '#dc2626' },
        { label: '주황', value: '#ea580c' },
        { label: '노랑', value: '#ca8a04' },
        { label: '초록', value: '#16a34a' },
        { label: '파랑', value: '#2563eb' },
        { label: '남색', value: '#4f46e5' },
        { label: '보라', value: '#9333ea' },
        { label: '회색', value: '#6b7280' },
    ];

    const highlightColors = [
        { label: '제거', value: '' },
        { label: '노랑', value: '#fef08a' },
        { label: '초록', value: '#bbf7d0' },
        { label: '파랑', value: '#bfdbfe' },
        { label: '분홍', value: '#fbcfe8' },
        { label: '보라', value: '#e9d5ff' },
    ];

    const id = $props.id();
    let panel = $state<'link' | 'text' | 'highlight' | null>(null);
    let linkUrl = $state('');
    let linkError = $state('');
    let linkTrigger: HTMLButtonElement | undefined = $state();
    let transactionCounter = $state(0);

    function closePanel() {
        panel = null;
    }

    function paletteKey(event: KeyboardEvent, index: number) {
        const buttons = (event.currentTarget as HTMLElement).parentElement!.querySelectorAll('button');
        let next: number;
        switch (event.key) {
            case 'ArrowDown': next = index + 3; break;
            case 'ArrowUp': next = index - 3; break;
            case 'ArrowLeft': next = index - 1; break;
            case 'ArrowRight': next = index + 1; break;
            case 'Home': next = 0; break;
            case 'End': next = buttons.length - 1; break;
            default: return;
        }
        event.preventDefault();
        buttons[(next + buttons.length) % buttons.length].focus();
    }

    $effect(() => {
        if (!browser || !editorElement) return;

        let destroyed = false;

        (async () => {
            // Load toolbar extensions together so the first popover is ready with the editor.
            const [
                { Editor }, { default: StarterKit }, { default: Underline }, { default: Link },
                { default: Placeholder }, { default: CharacterCount }, { TextStyle }, { Color },
                { default: Highlight }, { default: Image }
            ] = await Promise.all([
                import('@tiptap/core'), import('@tiptap/starter-kit'), import('@tiptap/extension-underline'),
                import('@tiptap/extension-link'), import('@tiptap/extension-placeholder'),
                import('@tiptap/extension-character-count'), import('@tiptap/extension-text-style'),
                import('@tiptap/extension-color'), import('@tiptap/extension-highlight'), import('@tiptap/extension-image')
            ]);

            if (destroyed) return;

            const instance = new Editor({
                element: editorElement,
                editorProps: {
                    attributes: { role: 'textbox', 'aria-label': '글 내용', 'aria-multiline': 'true' },
                },
                extensions: [
                    StarterKit.configure({
                        heading: { levels: [2, 3] },
                        link: false,
                        underline: false,
                    }),
                    Underline,
                    Link.configure({
                        openOnClick: false,
                        HTMLAttributes: {
                            rel: 'nofollow noopener noreferrer',
                            target: '_blank',
                        },
                    }),
                    Placeholder.configure({ placeholder }),
                    CharacterCount,
                    TextStyle,
                    Color,
                    Highlight.configure({ multicolor: true }),
                    Image.configure({
                        HTMLAttributes: {
                            style: 'max-width: 100%; height: auto;',
                        },
                    }),
                ],
                content: content || '',
                onTransaction: () => { transactionCounter++; },
                onUpdate: ({ editor: e }) => {
                    content = e.getHTML();
                    textLength = e.storage.characterCount.characters();
                },
                onFocus: () => requestAnimationFrame(revealEditor),
                onCreate: ({ editor: e }) => {
                    textLength = e.storage.characterCount.characters();
                },
            });

            if (destroyed) {
                instance.destroy();
                return;
            }
            editor = instance;
        })();

        window.visualViewport?.addEventListener('resize', revealEditor);
        return () => {
            window.visualViewport?.removeEventListener('resize', revealEditor);
            destroyed = true;
            if (editor) {
                editor.destroy();
                editor = null;
            }
        };
    });

    // Toolbar action helpers
    function toggleBold() { editor?.chain().focus().toggleBold().run(); }
    function toggleItalic() { editor?.chain().focus().toggleItalic().run(); }
    function toggleUnderline() { editor?.chain().focus().toggleUnderline().run(); }
    function toggleStrike() { editor?.chain().focus().toggleStrike().run(); }
    function toggleH2() { editor?.chain().focus().toggleHeading({ level: 2 }).run(); }
    function toggleH3() { editor?.chain().focus().toggleHeading({ level: 3 }).run(); }
    function toggleBulletList() { editor?.chain().focus().toggleBulletList().run(); }
    function toggleOrderedList() { editor?.chain().focus().toggleOrderedList().run(); }
    function toggleBlockquote() { editor?.chain().focus().toggleBlockquote().run(); }
    function toggleCodeBlock() { editor?.chain().focus().toggleCodeBlock().run(); }
    function undo() { editor?.chain().focus().undo().run(); }
    function redo() { editor?.chain().focus().redo().run(); }

    function setTextColor(color: string) {
        if (!editor) return;
        if (color) {
            editor.chain().focus().setColor(color).run();
        } else {
            editor.chain().focus().unsetColor().run();
        }
        closePanel();
    }

    function setHighlight(color: string) {
        if (!editor) return;
        if (color) {
            editor.chain().focus().setHighlight({ color }).run();
        } else {
            editor.chain().focus().unsetHighlight().run();
        }
        closePanel();
    }

    function openLinkInput() {
        if (panel === 'link') return closePanel();
        linkUrl = editor.getAttributes('link').href || '';
        linkError = '';
        panel = 'link';
    }

    function applyLink() {
        if (!editor || !linkUrl.trim()) return;
        let url = linkUrl.trim();
        if (!/^(?:https?:\/\/|mailto:)/i.test(url)) url = `https://${url}`;
        try {
            new URL(url);
        } catch {
            linkError = '올바른 링크 주소를 입력해 주세요.';
            return;
        }
        editor.chain().focus().extendMarkRange('link').setLink({ href: url }).run();
        closePanel();
    }

    function removeLink() {
        editor?.chain().focus().extendMarkRange('link').unsetLink().run();
        closePanel();
    }

    let fileInput: HTMLInputElement | undefined = $state();

    function triggerImageUpload() {
        fileInput?.click();
    }

    async function handleImageUpload(e: Event) {
        const input = e.target as HTMLInputElement;
        const file = input.files?.[0];
        if (!file || !editor) return;

        uploadError = '';
        if (file.size > 5 * 1024 * 1024) {
            uploadError = '이미지 크기는 최대 5MB까지 가능합니다.';
            input.value = '';
            return;
        }
        isUploading = true;
        try {
            const formData = new FormData();
            formData.append('image', file);
            const result = await clientApiFetch<{ url: string }>('/posts/upload-image/', {
                method: 'POST',
                body: formData,
            });
            if (!result.url || !editor?.chain().focus().setImage({ src: result.url }).run()) {
                uploadError = '이미지를 삽입하지 못했습니다. 다시 시도해 주세요.';
            }
        } catch (err) {
            uploadError = err instanceof ClientApiError ? err.message : '이미지를 업로드하지 못했습니다. 다시 시도해 주세요.';
        } finally {
            isUploading = false;
            input.value = '';
        }
    }

    function isActive(name: string, attrs?: Record<string, any>): boolean {
        void transactionCounter;
        return editor?.isActive(name, attrs) ?? false;
    }

    // Reactive active states
    let isBold = $derived(editor ? isActive('bold') : false);
    let isItalicActive = $derived(editor ? isActive('italic') : false);
    let isUnderlineActive = $derived(editor ? isActive('underline') : false);
    let isStrikeActive = $derived(editor ? isActive('strike') : false);
    let isH2 = $derived(editor ? isActive('heading', { level: 2 }) : false);
    let isH3 = $derived(editor ? isActive('heading', { level: 3 }) : false);
    let isBulletListActive = $derived(editor ? isActive('bulletList') : false);
    let isOrderedListActive = $derived(editor ? isActive('orderedList') : false);
    let isBlockquoteActive = $derived(editor ? isActive('blockquote') : false);
    let isCodeBlockActive = $derived(editor ? isActive('codeBlock') : false);
    let isLinkActive = $derived(editor ? isActive('link') : false);

    function activeColor(kind: 'text' | 'highlight') {
        void transactionCounter;
        return editor?.getAttributes(kind === 'text' ? 'textStyle' : 'highlight').color ?? '';
    }
</script>

{#snippet palette(kind: 'text' | 'highlight', label: string, colors: typeof textColors)}
    {#if panel === kind}
        {@const selected = activeColor(kind)}
        <div class="eh-popover dropdown-panel color-panel" role="group" aria-label={label} id="{id}-{kind}"
            use:anchoredPopover={{ dismiss: closePanel, focus: '[aria-pressed="true"]' }}>
            <strong>{label}</strong>
            <div class="color-grid">
                {#each colors as color, index (color.value)}
                    <button type="button" class="color-swatch" aria-pressed={selected === color.value}
                        title={color.label} onkeydown={(event) => paletteKey(event, index)}
                        onclick={() => kind === 'text' ? setTextColor(color.value) : setHighlight(color.value)}>
                        {#if color.value}
                            <span class="swatch" style:background-color={color.value}></span>
                        {:else}
                            <svg width="18" height="18" aria-hidden="true" viewBox="0 0 18 18" fill="none" stroke="currentColor">
                                <circle cx="9" cy="9" r="7.5" /><path d="M4 4l10 10" />
                            </svg>
                        {/if}
                        {color.label}
                    </button>
                {/each}
            </div>
        </div>
    {/if}
{/snippet}

<input
    type="file"
    accept="image/jpeg,image/png,image/gif,image/webp"
    class="hidden"
    bind:this={fileInput}
    onchange={handleImageUpload}
/>

<div class="rich-editor" class:rich-editor-error={error}>
    <!-- Toolbar -->
    {#if editor}
        <div class="toolbar" role="group" aria-label="글 서식">
            <div class="toolbar-group primary">
                <button type="button" class="toolbar-btn" class:active={isBold} onclick={toggleBold} aria-pressed={isBold} aria-label="굵게" title="굵게">
                    <strong>B</strong>
                </button>
                <button type="button" class="toolbar-btn" class:active={isUnderlineActive} onclick={toggleUnderline} aria-pressed={isUnderlineActive} aria-label="밑줄" title="밑줄">
                    <u>U</u>
                </button>
                <button type="button" class="toolbar-btn" class:active={isBulletListActive} onclick={toggleBulletList} aria-pressed={isBulletListActive} aria-label="목록" title="목록">
                    <svg xmlns="http://www.w3.org/2000/svg" class="h-4 w-4" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M4 6h16M4 12h16M4 18h16" /></svg>
                </button>
                <button type="button" class="toolbar-btn" onclick={triggerImageUpload} aria-label="이미지 삽입" title="이미지 삽입" disabled={isUploading}>
                    {#if isUploading}
                        <span class="editor-spinner" aria-hidden="true"></span>
                    {:else}
                        <svg xmlns="http://www.w3.org/2000/svg" class="h-4 w-4" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M4 16l4.586-4.586a2 2 0 012.828 0L16 16m-2-2l1.586-1.586a2 2 0 012.828 0L20 14m-6-6h.01M6 20h12a2 2 0 002-2V6a2 2 0 00-2-2H6a2 2 0 00-2 2v12a2 2 0 002 2z" /></svg>
                    {/if}
                </button>
                <button type="button" class="toolbar-btn more" aria-expanded={showMore}
                    aria-controls="{id}-more" onclick={() => { closePanel(); showMore = !showMore; }}>
                    {showMore ? '서식 접기' : '서식 더보기'}
                </button>
            </div>
            <div class="extra" class:expanded={showMore} id="{id}-more">
                <div class="toolbar-divider"></div>
                <!-- Text formatting -->
                <div class="toolbar-group">
                    <button type="button" class="toolbar-btn" class:active={isItalicActive} onclick={toggleItalic} aria-pressed={isItalicActive} aria-label="기울임" title="기울임">
                        <em>I</em>
                    </button>
                    <button type="button" class="toolbar-btn" class:active={isStrikeActive} onclick={toggleStrike} aria-pressed={isStrikeActive} aria-label="취소선" title="취소선">
                        <s>S</s>
                    </button>
                </div>

                <div class="toolbar-divider"></div>

                <!-- Headings -->
                <div class="toolbar-group">
                    <button type="button" class="toolbar-btn text-xs font-bold" class:active={isH2} onclick={toggleH2} aria-pressed={isH2} aria-label="H2 제목 2" title="제목 2">
                        H2
                    </button>
                    <button type="button" class="toolbar-btn text-xs font-bold" class:active={isH3} onclick={toggleH3} aria-pressed={isH3} aria-label="H3 제목 3" title="제목 3">
                        H3
                    </button>
                </div>

                <div class="toolbar-divider"></div>

                <!-- Lists & Block -->
                <div class="toolbar-group">
                    <button type="button" class="toolbar-btn" class:active={isOrderedListActive} onclick={toggleOrderedList} aria-pressed={isOrderedListActive} aria-label="번호 목록" title="번호 목록">
                        <svg aria-hidden="true" xmlns="http://www.w3.org/2000/svg" class="h-4 w-4" viewBox="0 0 20 20" fill="currentColor"><text x="1" y="7" font-size="6" font-weight="bold">1.</text><line x1="8" y1="5" x2="19" y2="5" stroke="currentColor" stroke-width="1.5"/><text x="1" y="13" font-size="6" font-weight="bold">2.</text><line x1="8" y1="11" x2="19" y2="11" stroke="currentColor" stroke-width="1.5"/><text x="1" y="19" font-size="6" font-weight="bold">3.</text><line x1="8" y1="17" x2="19" y2="17" stroke="currentColor" stroke-width="1.5"/></svg>
                    </button>
                    <button type="button" class="toolbar-btn" class:active={isBlockquoteActive} onclick={toggleBlockquote} aria-pressed={isBlockquoteActive} aria-label="인용" title="인용">
                        <svg xmlns="http://www.w3.org/2000/svg" class="h-4 w-4" viewBox="0 0 20 20" fill="currentColor"><path fill-rule="evenodd" d="M18 13V5a2 2 0 00-2-2H4a2 2 0 00-2 2v8a2 2 0 002 2h3l3 3 3-3h3a2 2 0 002-2zM5 7a1 1 0 011-1h8a1 1 0 110 2H6a1 1 0 01-1-1zm1 3a1 1 0 100 2h3a1 1 0 100-2H6z" clip-rule="evenodd" /></svg>
                    </button>
                </div>

                <div class="toolbar-divider"></div>

                <!-- Link & Code -->
                <div class="toolbar-group">
                    <div class="link-input-wrapper">
                        <button type="button" class="toolbar-btn" class:active={isLinkActive} bind:this={linkTrigger}
                            aria-expanded={panel === 'link'} aria-controls={panel === 'link' ? id : undefined}
                            onclick={openLinkInput} aria-label="링크" title="링크">
                            <svg xmlns="http://www.w3.org/2000/svg" class="h-4 w-4" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M13.828 10.172a4 4 0 00-5.656 0l-4 4a4 4 0 105.656 5.656l1.102-1.101m-.758-4.899a4 4 0 005.656 0l4-4a4 4 0 00-5.656-5.656l-1.1 1.1" /></svg>
                        </button>
                        {#if panel === 'link'}
                            <div {id} class="eh-popover dropdown-panel link-panel" role="group" aria-label="링크 편집"
                                use:anchoredPopover={{ dismiss: closePanel, focus: 'input' }}>
                                <label for="{id}-url">링크 주소</label>
                                <input id="{id}-url" type="text" inputmode="url" class="eh-input"
                                    autocomplete="off" placeholder="https://example.com" bind:value={linkUrl}
                                    aria-invalid={!!linkError} aria-describedby={linkError ? `${id}-error` : undefined}
                                    oninput={() => (linkError = '')}
                                    onkeydown={(event) => {
                                        if (event.key === 'Enter' && !event.isComposing) {
                                            event.preventDefault();
                                            applyLink();
                                        }
                                    }} />
                                {#if linkError}
                                    <p id="{id}-error" role="alert">{linkError}</p>
                                {/if}
                                <div class="link-actions">
                                    {#if isLinkActive}
                                        <button type="button" class="eh-btn eh-btn--md eh-btn--ghost remove-link"
                                            onclick={removeLink}>제거</button>
                                    {/if}
                                    <button type="button" class="eh-btn eh-btn--md eh-btn--ghost"
                                        onclick={() => { closePanel(); linkTrigger?.focus(); }}>취소</button>
                                    <button type="button" class="eh-btn eh-btn--md eh-btn--signal"
                                        disabled={!linkUrl.trim()} onclick={applyLink}>적용</button>
                                </div>
                            </div>
                        {/if}
                    </div>
                    <button type="button" class="toolbar-btn" class:active={isCodeBlockActive} onclick={toggleCodeBlock} aria-pressed={isCodeBlockActive} aria-label="코드 블록" title="코드 블록">
                        <svg xmlns="http://www.w3.org/2000/svg" class="h-4 w-4" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M10 20l4-16m4 4l4 4-4 4M6 16l-4-4 4-4" /></svg>
                    </button>
                </div>

                <div class="toolbar-divider"></div>

                <!-- Color & Highlight -->
                <div class="toolbar-group">
                    <div class="color-picker-wrapper">
                        <button type="button" class="toolbar-btn" aria-label="텍스트 색상" title="텍스트 색상"
                            aria-expanded={panel === 'text'} aria-controls={panel === 'text' ? `${id}-text` : undefined}
                            onclick={() => (panel = panel === 'text' ? null : 'text')}>
                            <span class="flex flex-col items-center leading-none">
                                <span class="text-xs font-bold">A</span>
                                <span class="w-4 h-1 rounded-sm mt-0.5" style="background: linear-gradient(90deg, #dc2626, #2563eb, #16a34a)"></span>
                            </span>
                        </button>
                        {@render palette('text', '텍스트 색상', textColors)}
                    </div>

                    <div class="highlight-picker-wrapper">
                        <button type="button" class="toolbar-btn" aria-label="하이라이트" title="하이라이트"
                            aria-expanded={panel === 'highlight'} aria-controls={panel === 'highlight' ? `${id}-highlight` : undefined}
                            onclick={() => (panel = panel === 'highlight' ? null : 'highlight')}>
                            <span class="flex flex-col items-center leading-none">
                                <svg xmlns="http://www.w3.org/2000/svg" class="h-4 w-4" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M15.232 5.232l3.536 3.536m-2.036-5.036a2.5 2.5 0 113.536 3.536L6.5 21.036H3v-3.572L16.732 3.732z" /></svg>
                            </span>
                        </button>
                        {@render palette('highlight', '하이라이트', highlightColors)}
                    </div>
                </div>

                <div class="toolbar-divider"></div>

                <!-- Undo/Redo -->
                <div class="toolbar-group">
                    <button type="button" class="toolbar-btn" onclick={undo} aria-label="되돌리기" title="되돌리기">
                        <svg xmlns="http://www.w3.org/2000/svg" class="h-4 w-4" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M3 10h10a4 4 0 010 8H9" /><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M7 6L3 10l4 4" /></svg>
                    </button>
                    <button type="button" class="toolbar-btn" onclick={redo} aria-label="다시 실행" title="다시 실행">
                        <svg xmlns="http://www.w3.org/2000/svg" class="h-4 w-4" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M21 10H11a4 4 0 100 8h4" /><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M17 6l4 4-4 4" /></svg>
                    </button>
                </div>
            </div>
        </div>
    {/if}

    <!-- Editor area -->
    {#if uploadError}
        <p class="eh-field__hint" role="alert">{uploadError}</p>
    {/if}
    <div class="editor-content" bind:this={editorElement}></div>

    <!-- Character count -->
    <div class="editor-footer">
        <span class:over-limit={textLength > maxLength}>
            {textLength.toLocaleString()} / {maxLength.toLocaleString()}
        </span>
    </div>
</div>

<style>
    .editor-spinner { display: inline-block; width: 14px; height: 14px; border: 2px solid var(--line); border-top-color: var(--text-accent); border-radius: 50%; animation: editor-spin 0.8s linear infinite; }
    @keyframes editor-spin { to { transform: rotate(360deg); } }
    .rich-editor {
        container-type: inline-size;
        min-width: 0; color: var(--text-strong); background: var(--surface-card);
        border: 1px solid var(--line-control); border-radius: var(--r-2);
    }
    .rich-editor:focus-within { border-color: var(--text-accent); }
    .rich-editor:has(.editor-content :global(.ProseMirror:focus-visible)) { box-shadow: var(--focus-ring); }
    .rich-editor.rich-editor-error { border-color: var(--danger); }
    .extra { display: contents; }
    .toolbar {
        display: flex; align-items: center; flex-wrap: wrap; gap: 6px;
        padding: var(--sp-2); background: var(--bg-section);
        border-bottom: var(--border-hair); border-radius: var(--r-2) var(--r-2) 0 0;
    }
    .toolbar-group { display: flex; align-items: center; gap: 2px; }
    .toolbar-divider { width: 1px; height: 20px; background: var(--line); }
    .toolbar-btn, .color-swatch {
        display: flex; justify-content: center; align-items: center;
        border: 1px solid transparent; border-radius: var(--r-2);
        font-family: var(--font-sans); color: var(--text-body);
        cursor: pointer; background: transparent;
    }
    .toolbar-btn { width: 36px; height: 36px; scroll-margin-block: 96px; }
    .toolbar-btn.more { display: none; }
    @container (max-width: 699px) {
        .primary { width: 100%; }
        .toolbar-btn.more {
            display: flex; width: auto; padding: 0 6px; margin-left: auto;
            font-weight: 600; font-size: 13px; white-space: nowrap;
        }
        .extra:not(.expanded), .toolbar-divider { display: none; }
        .extra.expanded { display: flex; flex-wrap: wrap; gap: 4px; }
    }
    .toolbar-btn:disabled { opacity: 0.5; cursor: progress; }
    .toolbar-btn.active, .toolbar-btn[aria-expanded="true"], .color-swatch[aria-pressed="true"] {
        background: var(--accent-tint); color: var(--text-accent); border-color: var(--accent-border);
    }
    .dropdown-panel {
        padding: var(--sp-3); scroll-padding: var(--sp-2);
        font-size: var(--text-body-sm); line-height: 1.45;
    }
    .link-panel { display: grid; gap: var(--sp-2); width: 304px; }
    .link-panel label { font-weight: 600; }
    .link-panel .eh-input { width: 100%; min-width: 0; }
    .link-panel p { margin: 0; color: var(--danger); font-size: var(--text-caption); }
    .link-actions { display: flex; align-items: center; justify-content: flex-end; gap: var(--sp-2); margin-top: var(--sp-1); }
    .link-actions .eh-btn { padding-inline: var(--sp-3); }
    .link-actions .remove-link { color: var(--danger); margin-right: auto; }
    .color-panel { width: 260px; }
    .color-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: var(--sp-1); margin-top: var(--sp-2); }
    .color-swatch { gap: 6px; padding: 0; min-height: 44px; font-size: var(--text-caption); font-weight: 600; }
    .swatch { width: 18px; height: 18px; border-radius: var(--r-1); border: var(--border-hair); }
    @media (hover: hover) and (pointer: fine) {
        .toolbar-btn:hover:not(:disabled, .active, [aria-expanded="true"]) { background: var(--paper-100); color: var(--text-strong); }
        .color-swatch:hover:not([aria-pressed="true"]) { background: var(--bg-section); }
        .link-actions .remove-link:hover { background: var(--danger-bg); color: var(--danger); }
    }
    @media (max-width: 799px), (pointer: coarse) {
        .toolbar-btn { height: 40px; }
        @container (max-width: 699px) { .toolbar-btn { width: 40px; } }
        .toolbar-divider { display: none; }
        .link-panel .eh-input { font-size: 16px; }
    }

    .editor-content {
        scroll-margin-block: 140px 96px;
        min-height: 240px;
        padding: 12px 16px;
    }

    /* Tiptap ProseMirror styles */
    .editor-content :global(.ProseMirror) {
        outline: none;
        box-shadow: none;
        overflow-wrap: anywhere;
        min-height: 220px;
    }
    .editor-content :global(.ProseMirror p.is-editor-empty:first-child::before) {
        content: attr(data-placeholder);
        float: left;
        color: var(--text-faint);
        pointer-events: none;
        height: 0;
    }
    .editor-content :global(.ProseMirror h2) {
        font-size: 1.5em;
        font-weight: 700;
        margin: 0.75em 0 0.5em;
    }
    .editor-content :global(.ProseMirror h3) {
        font-size: 1.25em;
        font-weight: 600;
        margin: 0.75em 0 0.5em;
    }
    .editor-content :global(.ProseMirror p) {
        margin: 0.5em 0;
    }
    .editor-content :global(.ProseMirror ul),
    .editor-content :global(.ProseMirror ol) {
        padding-left: 1.5em;
        margin: 0.5em 0;
    }
    .editor-content :global(.ProseMirror ul) {
        list-style: disc;
    }
    .editor-content :global(.ProseMirror ol) {
        list-style: decimal;
    }
    .editor-content :global(.ProseMirror blockquote) {
        border-left: 3px solid var(--line);
        padding-left: 1em;
        margin: 0.75em 0;
        color: var(--text-muted);
    }
    .editor-content :global(.ProseMirror pre) {
        background: var(--bg-section);
        border-radius: var(--r-2);
        padding: 0.75em 1em;
        font-family: var(--font-mono);
        font-size: 0.9em;
        overflow-x: auto;
        margin: 0.75em 0;
    }
    .editor-content :global(.ProseMirror code) {
        background: var(--bg-section);
        border-radius: var(--r-1);
        padding: 0.15em 0.3em;
        font-family: var(--font-mono);
        font-size: 0.9em;
    }
    .editor-content :global(.ProseMirror pre code) {
        background: none;
        padding: 0;
    }
    .editor-content :global(.ProseMirror a) {
        color: var(--text-accent);
        text-decoration: underline;
        cursor: pointer;
    }
    .editor-content :global(.ProseMirror img) {
        max-width: 100%;
        height: auto;
        border-radius: var(--r-2);
        margin: 0.5em 0;
    }
    .editor-content :global(.ProseMirror mark) {
        border-radius: 2px;
        padding: 0.1em 0;
    }

    .editor-footer {
        display: flex; justify-content: flex-end; padding: var(--sp-2) var(--sp-3);
        color: var(--text-muted); font-size: var(--text-caption); font-variant-numeric: tabular-nums;
        border-top: var(--border-hair);
    }
    .over-limit { color: var(--danger); }
</style>
