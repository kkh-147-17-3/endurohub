<script lang="ts">
	import { onMount } from 'svelte';
	import { noticeEvent, type Notice } from '$lib/notify';

	let notice = $state<Notice>();
	onMount(() => {
		let timer: ReturnType<typeof setTimeout>;
		function receive(event: Event) {
			clearTimeout(timer);
			notice = (event as CustomEvent<Notice>).detail;
			timer = setTimeout(() => { notice = undefined; }, notice.tone === 'error' ? 5000 : 3000);
		}
		window.addEventListener(noticeEvent, receive);
		return () => {
			clearTimeout(timer);
			window.removeEventListener(noticeEvent, receive);
		};
	});
</script>

<div class="eh-notice" role="status" aria-live="polite" aria-atomic="true">
	{#if notice}
		{#key notice}<p class:error={notice.tone === 'error'}>{notice.message}</p>{/key}
	{/if}
</div>

<style>
	.eh-notice {
		position: fixed; top: calc(env(safe-area-inset-top) + 16px); inset-inline: 16px;
		pointer-events: none; z-index: var(--z-toast); display: flex; justify-content: center;
	}
	p {
		max-width: 440px; padding: 12px 18px; margin: 0; border-radius: var(--r-2);
		font-size: 14px; line-height: 1.5; font-weight: 600; text-align: center;
		background: var(--ink-900); color: var(--paper-0); box-shadow: var(--shadow-pop);
	}
	.error { background: var(--danger); }
</style>
