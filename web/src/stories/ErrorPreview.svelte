<script lang="ts">
	import { onMount } from 'svelte';
	import { page } from '$app/state';
	import type { LayoutData } from '../routes/$types';
	import RootLayout from '../routes/+layout.svelte';
	import ErrorRoute from '../routes/+error.svelte';
	import currentComponents from '$lib/styles/eh-components.css?raw';

	onMount(() => {
		const hasTabbar = document.body.classList.contains('has-tabbar');
		document.body.classList.add('has-tabbar');
		return () => {
			if (!hasTabbar) document.body.classList.remove('has-tabbar');
		};
	});
</script>

{@html `<style data-public-preview>${currentComponents}</style>`}
<div class="error-preview">
	<RootLayout data={page.data as LayoutData}><ErrorRoute /></RootLayout>
</div>

<style>
	/* The app's document template wraps its root layout in a full-height flex column. */
	.error-preview { display: flex; flex-direction: column; min-height: 100vh; }
</style>
