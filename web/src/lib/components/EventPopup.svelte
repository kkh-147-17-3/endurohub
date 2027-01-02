<script lang="ts">
	import Modal from './eh/Modal.svelte';
	import Button from './eh/Button.svelte';
	import EventBanner from './EventBanner.svelte';
	import { dismissFor, type EventBanner as EventBannerData } from '$lib/popup';
	import { page } from '$app/state';

	interface Props {
		banner: EventBannerData;
		onClose: () => void;
	}

	let { banner, onClose }: Props = $props();
	let open = $state(true);
	let dontShow = $state(false);
	const hasAction = $derived(banner.targetUrl && banner.targetUrl !== page.url.pathname && banner.ctaLabel);

	function close() {
		if (dontShow) dismissFor(banner, banner.dismissDays);
		onClose();
	}
</script>

<Modal bind:open title="이벤트 안내" maxWidth="480px" onclose={close}>
	<EventBanner {banner} variant="popup" onCta={onClose} />
	{#snippet footer()}
		<div class="event-controls">
			{#if hasAction}
				<a class="event-cta eh-btn eh-btn--signal eh-btn--md" href={banner.targetUrl} onclick={onClose}>{banner.ctaLabel}</a>
			{/if}
			<div class="event-dismiss">
				<label>
					<input type="checkbox" bind:checked={dontShow} />
					{banner.dismissDays === 1 ? '오늘 하루 보지 않기' : `${banner.dismissDays}일 동안 보지 않기`}
				</label>
				<Button variant="secondary" onclick={close}>닫기</Button>
			</div>
		</div>
	{/snippet}
</Modal>

<style>
	.event-controls { display: grid; gap: var(--sp-3); width: 100%; min-width: 0; }
	.event-cta { height: auto; min-height: 44px; padding: 8px 14px; text-align: center; white-space: normal; }
	.event-dismiss { display: flex; align-items: center; justify-content: space-between; gap: var(--sp-2); }
	label { display: inline-flex; gap: 8px; align-items: center; min-height: 44px; font-size: 14px; color: var(--text-body); cursor: pointer; }
	input { width: 18px; height: 18px; flex: none; accent-color: var(--accent); }
	@media (max-height: 480px) and (min-width: 560px) {
		.event-controls { display: flex; align-items: center; flex-wrap: wrap; }
		.event-dismiss { flex: 1; gap: 12px; }
	}
</style>
