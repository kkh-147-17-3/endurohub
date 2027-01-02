<script lang="ts">
	import Modal from './Modal.svelte';

	interface Props {
		open?: boolean;
		index?: number;
		images: string[];
		label: string;
	}

	let { open = $bindable(false), index = $bindable(0), images, label }: Props = $props();

	function move(delta: number) {
		index = Math.max(0, Math.min(images.length - 1, index + delta));
	}

	function onKey(event: KeyboardEvent) {
		if (event.altKey || event.ctrlKey || event.metaKey) return;
		if (event.key === 'ArrowLeft' || event.key === 'ArrowRight') {
			event.preventDefault();
			move(event.key === 'ArrowLeft' ? -1 : 1);
		}
	}
</script>

<svelte:window onkeydown={open ? onKey : undefined} />

{#if images.length}
	<Modal bind:open variant="viewer" title={`${label} 확대 보기`}>
		<div class="frame">
			<div class="photo">
				<button tabindex="-1" aria-label="이미지 바깥 닫기" onclick={() => (open = false)}></button>
				<img src={images[index]} alt="{label} {index + 1}" />
			</div>
			{#if images.length > 1}
				<div class="controls">
					{#each [-1, 1] as step}
						{#if step === 1}<span aria-live="polite" aria-atomic="true">{index + 1} / {images.length}</span>{/if}
						<button
							type="button" aria-label={step === -1 ? '이전 이미지' : '다음 이미지'}
							aria-disabled={step === -1 ? index === 0 : index === images.length - 1}
							onclick={() => move(step)}
						>
							<svg width="20" height="20" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
								<path d={step === -1 ? 'm15 6-6 6 6 6' : 'm9 6 6 6-6 6'}/>
							</svg>
						</button>
					{/each}
				</div>
			{/if}
		</div>
	</Modal>
{/if}

<style>
	.frame { display: flex; flex-direction: column; height: 100%; padding-bottom: max(16px, env(safe-area-inset-bottom)); }
	.photo { flex: 1; min-height: 0; position: relative; display: flex; align-items: center; justify-content: center; padding: 8px 16px; }
	.photo button { position: absolute; inset: 0; background: transparent; }
	img { position: relative; max-width: 100%; max-height: 100%; object-fit: contain; }
	.controls { display: flex; justify-content: center; align-items: center; padding-top: 8px; gap: 16px; }
	.controls span { min-width: 64px; text-align: center; font-size: 14px; font-variant-numeric: tabular-nums; }
	.controls button { width: 44px; height: 44px; border-radius: var(--r-2); background: rgb(255 255 255 / 14%); display: grid; place-items: center; }
	.controls button[aria-disabled="true"] { opacity: .45; cursor: default; }
	@media (hover: hover) and (pointer: fine) {
		.controls button[aria-disabled="false"]:hover { background: rgb(255 255 255 / 24%); }
	}
</style>
