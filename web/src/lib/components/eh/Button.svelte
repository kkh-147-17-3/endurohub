<script lang="ts">
	import type { Snippet } from 'svelte';

	type Variant = 'primary' | 'signal' | 'secondary' | 'ghost' | 'danger';
	type Size = 'sm' | 'md' | 'lg';

	interface Props {
		variant?: Variant;
		size?: Size;
		fullWidth?: boolean;
		disabled?: boolean;
		type?: 'button' | 'submit' | 'reset';
		href?: string;
		onclick?: (e: MouseEvent) => void;
		children: Snippet;
		[key: string]: unknown;
	}

	let {
		variant = 'primary',
		size = 'md',
		fullWidth = false,
		disabled = false,
		type = 'button',
		href = undefined,
		onclick = undefined,
		children,
		...rest
	}: Props = $props();

	const cls = $derived(
		['eh-btn', `eh-btn--${size}`, `eh-btn--${variant}`, fullWidth ? 'eh-btn--full' : '']
			.filter(Boolean)
			.join(' ')
	);
</script>

{#if href}
	<a class={cls} {...rest} href={disabled ? undefined : href} onclick={disabled ? undefined : onclick} aria-disabled={disabled} tabindex={disabled ? -1 : undefined}>{@render children()}</a>
{:else}
	<button class={cls} {type} {disabled} {onclick} {...rest}>{@render children()}</button>
{/if}
