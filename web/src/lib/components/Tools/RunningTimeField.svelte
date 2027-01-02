<script lang="ts">
	import { tick } from 'svelte';
	import { Button } from '$lib/components/eh';
	import { runningTimeParts, type RunningTime } from '$lib/tools';

	interface Props {
		label: string;
		time: string;
		reading: RunningTime;
		error?: string;
		compact?: boolean;
		submitted?: boolean;
		onedit?: () => void;
	}

	let {
		label, time = $bindable(), reading, error, compact = false, submitted = $bindable(false), onedit
	}: Props = $props();

	const id = $props.id();
	const units = ['시간', '분', '초'];
	let single = $state(false);
	// Preserve empty fields while editing. A restored or prefilled record replaces the draft.
	let draft = $state<{ time: string; parts: string[] }>();
	const parts = $derived(draft?.time === time ? draft.parts : runningTimeParts(time));
	const message = $derived(!compact || submitted || reading.suggestion ? reading.error ?? error : undefined);
	const description = $derived([single && `${id}-hint`, message && `${id}-error`].filter(Boolean).join(' ') || undefined);

	function edit(value: string, next?: string[]) {
		draft = next ? { time: value, parts: next } : undefined;
		time = value;
		submitted = false;
		onedit?.();
	}

	function editPart(index: number, input: HTMLInputElement) {
		if (!/^\d*$/.test(input.value)) {
			input.value = parts[index];
			return;
		}
		const next = [...parts];
		next[index] = input.value;
		edit(next.map((value, i) => (value || '0').padStart(i ? 2 : 1, '0')).join(':'), next);
	}

	async function switchMode(oneField: boolean) {
		single = oneField;
		await tick();
		document.getElementById(id)?.focus();
	}

	function paste(event: ClipboardEvent) {
		const value = event.clipboardData?.getData('text').trim();
		if (!value || /^\d{1,2}$/.test(value)) return;
		event.preventDefault();
		edit(value);
		submitted = true;
		void switchMode(true);
	}

	function correct(value: string) {
		edit(value);
		submitted = true;
		void switchMode(false);
	}
</script>

<div class="time-field" class:compact>
	<div class="heading">
		<span class="eh-field__label" id={`${id}-label`}>{label}</span>
		<button type="button" class="switch" onclick={() => switchMode(!single)}>
			{single ? '시·분·초 입력' : '한 칸 입력'}
		</button>
	</div>
	<div class="time-row">
		{#if single}
			<input {id} class="eh-input" placeholder="1:45:00" value={time} aria-labelledby={`${id}-label`}
				aria-describedby={description} aria-invalid={!!message} oninput={e => edit(e.currentTarget.value)} />
		{:else}
			<div class="parts" role="group" aria-labelledby={`${id}-label`}>
				{#each units as unit, i}
					<label>
						<input id={i ? `${id}-${i}` : id} class="eh-input" inputmode="numeric" placeholder="0"
							value={parts[i]} maxlength={i ? 2 : undefined} aria-label={`${label} ${unit}`}
							aria-describedby={description} aria-invalid={!!message && (!reading.invalidUnit || unit === reading.invalidUnit)} onpaste={paste}
							onfocus={e => e.currentTarget.select()} oninput={e => editPart(i, e.currentTarget)} />
						<span>{unit}</span>
					</label>
				{/each}
			</div>
		{/if}
		{#if compact}<Button type="submit" variant="signal">페이스 계산</Button>{/if}
	</div>
	{#if single}
		<p class="tool-note" id={`${id}-hint`}>50분은 50:00, 1시간 45분은 1:45:00으로 입력하세요. 숫자만 입력하면 분으로 계산합니다.</p>
	{/if}
	{#if message}
		<p class="tool-error" id={`${id}-error`} role="status">{message}</p>
		{#if reading.suggestion}
			{@const suggestion = reading.suggestion}
			<div><Button variant="secondary" onclick={() => correct(suggestion.value)}>{suggestion.label}으로 적용</Button></div>
		{/if}
	{/if}
</div>

<style>
	.time-field { display: grid; gap: var(--value-gap); min-width: 0; }
	.heading { display: flex; align-items: center; justify-content: space-between; }
	.switch { font-size: var(--text-caption); font-weight: 600; color: var(--text-accent); padding-block: 6px; cursor: pointer; }
	.switch:hover { text-decoration: underline; }
	.time-row, .parts { display: grid; gap: var(--sp-2); min-width: 0; }
	.parts { grid-template-columns: 1.18fr 1fr 1fr; }
	.parts label { position: relative; min-width: 0; }
	.parts span { position: absolute; top: 50%; right: 9px; transform: translateY(-50%); pointer-events: none; font-size: 13px; color: var(--text-muted); }
	.eh-input { min-width: 0; width: 100%; font-size: 16px; }
	.eh-input[aria-invalid="true"] { border-color: var(--danger); }
	.parts input { padding: 0 28px 0 6px; text-align: center; font-variant-numeric: tabular-nums; }
	.parts label:first-child input { padding-right: 38px; }
	@media (min-width: 540px) {
		.compact .heading { max-width: 344px; }
		.compact .time-row { grid-template-columns: minmax(0, 344px) auto; justify-content: start; }
	}
</style>
