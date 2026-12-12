<script lang="ts">
	import type { errorScreen } from '$lib/error-screen';

	let { status, screen, onRetry }: {
		status: number;
		screen: ReturnType<typeof errorScreen>;
		onRetry?: () => void;
	} = $props();

	function retry(event: MouseEvent) {
		if (!onRetry || event.defaultPrevented || event.button || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
		event.preventDefault();
		onRetry();
	}
</script>

<section class="error-page" aria-labelledby="error-title">
	<div class="error-panel" class:with-illustration={status === 404}>
		<div class="error-copy">
			<p class="error-status">오류 {status}</p>
			<h1 id="error-title">{screen.title}</h1>
			<p class="error-description">{screen.description}</p>
			<div class="error-actions">
				<a class="eh-btn eh-btn--md eh-btn--signal" href={screen.primary.href}
					data-sveltekit-reload={screen.primary.href === '' ? true : undefined}
					onclick={screen.primary.href === '' ? retry : undefined}>{screen.primary.label}</a>
				<a class="eh-btn eh-btn--md eh-btn--secondary" href={screen.secondary.href}>{screen.secondary.label}</a>
			</div>
		</div>
		{#if status === 404}
			<img class="error-illustration" src="/images/error-trail.webp" alt="" width="640" height="327" />
		{/if}
	</div>
</section>

<style>
	.error-page {
		display: grid;
		align-content: center;
		min-height: min(65svh, 608px);
		padding: var(--sp-16) var(--container-pad);
		background: var(--bg-section);
	}
	.error-panel {
		display: grid;
		width: min(100%, 640px);
		margin-inline: auto;
		overflow: hidden;
		border: var(--border-hair);
		border-radius: var(--r-panel);
		background: var(--surface-card);
	}
	.error-copy {
		align-self: center;
		min-width: 0;
		padding: var(--sp-12);
		word-break: keep-all;
		overflow-wrap: anywhere;
	}
	.error-status {
		color: var(--text-accent);
		font-size: var(--text-caption);
		font-weight: var(--w-heading);
		font-variant-numeric: tabular-nums;
	}
	h1 {
		margin: var(--sp-3) 0 0;
		color: var(--text-strong);
		font-size: var(--text-h1);
		font-weight: var(--w-heading);
		line-height: var(--leading-heading);
		letter-spacing: var(--track-display);
	}
	.error-description {
		max-width: 40ch;
		margin: var(--sp-4) 0 0;
		color: var(--text-muted);
		font-size: var(--text-body);
		line-height: var(--leading-body);
	}
	.error-actions { display: flex; flex-wrap: wrap; gap: var(--sp-2); margin-top: var(--sp-8); }
	.with-illustration {
		width: min(100%, 864px);
		grid-template-columns: minmax(0, 3fr) minmax(0, 2fr);
	}
	.error-illustration {
		align-self: center;
		justify-self: start;
		width: min(90%, 280px);
		height: auto;
	}
	@media (max-width: 700px) {
		.error-page { padding: var(--sp-8) var(--container-pad-mobile) var(--sp-12); min-height: min(52svh, 430px); }
		.error-copy { padding: var(--sp-8) var(--sp-5); }
		h1 { font-size: 26px; }
		.error-description { font-size: 15px; }
		.error-actions { margin-top: var(--sp-6); }
		.with-illustration {
			width: min(100%, 640px);
			grid-template-columns: 1fr auto;
			padding: var(--sp-5) var(--sp-5) var(--sp-8);
			word-break: keep-all;
		}
		.with-illustration .error-copy { display: contents; }
		.with-illustration .error-status { grid-area: 1 / 1; align-self: center; }
		.with-illustration h1, .with-illustration .error-description, .with-illustration .error-actions { grid-column: 1 / -1; }
		.error-illustration { grid-area: 1 / 2; width: 112px; }
	}
</style>
