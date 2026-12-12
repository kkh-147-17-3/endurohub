<script lang="ts" module>
	export type TabItem<Id extends string = string> = {
		id: Id;
		label: string;
		count?: number | string | null;
		disabled?: boolean;
		href?: string;
		panelId?: string;
	};
</script>

<script lang="ts" generics="Id extends string">
	let {
		items = [], activeId, label, mode = 'tabs', controls, onchange
	}: {
		items?: readonly TabItem<Id>[];
		activeId: Id;
		label?: string;
		mode?: 'navigation' | 'tabs' | 'group';
		controls?: string;
		onchange?: (id: Id) => void;
	} = $props();

	let track = $state<HTMLElement>();
	let focusedId = $state<Id | null>(null);

	// Scroll only the track. Selecting or restoring a tab must keep the page at its current height.
	function reveal(track: HTMLElement, item: HTMLElement) {
		const bounds = track.getBoundingClientRect();
		const box = item.getBoundingClientRect();
		const gutter = parseFloat(getComputedStyle(track).paddingInlineStart) || 0;
		if (box.left < bounds.left + gutter) track.scrollLeft += box.left - bounds.left - gutter;
		else if (box.right > bounds.right - gutter) track.scrollLeft += box.right - bounds.right + gutter;
	}

	$effect(() => {
		const row = track;
		const index = items.findIndex((item) => item.id === activeId);
		const selected = row?.children.item(index);
		if (!row || !(selected instanceof HTMLElement)) return;
		reveal(row, selected);
		const observer = new ResizeObserver(() => {
			const focused = document.activeElement;
			reveal(row, focused instanceof HTMLElement && focused.parentElement === row ? focused : selected);
		});
		observer.observe(row);
		observer.observe(selected);
		return () => observer.disconnect();
	});

	function onKey(event: KeyboardEvent, index: number) {
		if (!track || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
		let next: number;
		switch (event.key) {
			case 'ArrowRight': next = (index + 1) % items.length; break;
			case 'ArrowLeft': next = (index - 1 + items.length) % items.length; break;
			case 'Home': next = 0; break;
			case 'End': next = items.length - 1; break;
			default: return;
		}
		const target = track.children.item(next);
		if (target instanceof HTMLElement) {
			event.preventDefault();
			target.focus({ preventScroll: true });
			reveal(track, target);
		}
	}
</script>

<svelte:element this={mode === 'navigation' ? 'nav' : 'div'} class="eh-tabs"
	role={mode === 'navigation' ? undefined : mode === 'tabs' ? 'tablist' : 'group'}
	aria-label={label} bind:this={track}
	onfocusout={(event: FocusEvent) => { if (!track?.contains(event.relatedTarget as Node | null)) focusedId = null; }}>
	{#each items as item, index (item.id)}
		{@const active = item.id === activeId}
		{#snippet content()}
			<span>{item.label}</span>
			{#if item.count != null}<span class="eh-tab__count">{item.count}</span>{/if}
		{/snippet}
		{#if item.href}
			<a class="eh-tab" class:eh-tab--on={active} href={item.href} aria-current={active ? 'page' : undefined}>
				{@render content()}
			</a>
		{:else}
			<button class="eh-tab" class:eh-tab--on={active} type="button" disabled={item.disabled}
				id={item.panelId && item.panelId + '-tab'}
				role={mode === 'tabs' ? 'tab' : undefined}
				aria-selected={mode === 'tabs' ? active : undefined}
				aria-pressed={mode === 'group' ? active : undefined}
				aria-controls={item.panelId ?? controls}
				tabindex={mode === 'tabs' ? ((focusedId ?? activeId) === item.id ? 0 : -1) : undefined}
				onfocus={() => focusedId = item.id} onkeydown={(event) => onKey(event, index)}
				onclick={() => { if (!active) onchange?.(item.id); }}>
				{@render content()}
			</button>
		{/if}
	{/each}
</svelte:element>
