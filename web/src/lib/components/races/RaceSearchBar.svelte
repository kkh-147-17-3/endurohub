<script lang="ts">
	import type { Snippet } from 'svelte';
	import Button from '$lib/components/eh/Button.svelte';

	let {
		value = $bindable(), label, placeholder, onsearch, prefix, children
	}: {
		value: string;
		label: string;
		placeholder: string;
		onsearch: (name: string) => void;
		prefix: Snippet;
		children: Snippet;
	} = $props();
</script>

<div class="search-row">
	<form class="search" role="search" onsubmit={(event) => {
		event.preventDefault();
		onsearch(value.trim());
	}}>
		{@render prefix()}
		<div class="eh-search">
			<svg class="eh-search__icon" aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="11" cy="11" r="7" /><path d="m16.5 16.5 4 4" /></svg>
			<input type="search" enterkeyhint="search" name="name" aria-label={label} {placeholder} bind:value />
		</div>
		<Button type="submit" variant="signal" aria-label="검색">
			<svg class="submit-icon" aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="11" cy="11" r="7" /><path d="m16.5 16.5 4 4" /></svg>
			<span class="submit-label">검색</span>
		</Button>
	</form>
	{@render children()}
</div>

<style>
	.search-row, .search { display: flex; align-items: center; gap: var(--sp-2); }
	.search, .eh-search { flex: 1; min-width: 0; }
	.eh-search { height: 44px; }
	input:placeholder-shown::-webkit-search-cancel-button, .submit-icon { display: none; }
	@media (max-width: 600px) {
		.eh-search { padding-inline: var(--sp-3); }
		.eh-search__icon, .submit-label { display: none; }
		.submit-icon { display: block; }
		.search :global(.eh-btn) { flex: none; width: 44px; padding: 0; }
		input::placeholder { font-size: 14px; }
	}
	@media (max-width: 374px) {
		.search-row, .search { gap: var(--sp-1); }
		.eh-search { padding-inline: var(--sp-2); }
		input::placeholder { font-size: 13px; }
	}
</style>
