<script lang="ts">
	import Modal from './Modal.svelte';
	import Button from './Button.svelte';

	interface Props {
		open?: boolean;
		title: string;
		onkakao: () => void;
		oncopy: () => void;
	}

	let { open = $bindable(false), title, onkakao, oncopy }: Props = $props();

	function choose(action: () => void) {
		open = false;
		action();
	}
</script>

<Modal bind:open title="공유하기" description={title} maxWidth="400px">
	<div class="actions">
		<Button variant="signal" fullWidth onclick={() => choose(onkakao)}>카카오톡으로 공유</Button>
		<Button variant="secondary" fullWidth onclick={() => choose(oncopy)}>링크 복사</Button>
	</div>
</Modal>

<style>
	.actions { display: grid; gap: 10px; }
</style>
