<script module lang="ts">
    export interface FreeRecordInput {
        sport: string;
        distance: string;
        name: string;
        record_date: string;
        hours: number;
        minutes: number;
        seconds: number;
    }

    export const sportsOptions = [
        { value: 'running', label: '러닝' },
        { value: 'trail_running', label: '트레일러닝' },
        { value: 'cycling', label: '자전거' },
        { value: 'swimming', label: '수영' },
        { value: 'triathlon', label: '철인3종' }
    ];
    const distances: Record<string, string[]> = {
        running: ['5K', '10K', '하프', '풀코스', '울트라'],
        trail_running: ['10K↓', '10–30K', '30–50K', '50–100K', '100K↑'],
        cycling: ['그란폰도', '100K', '200K', 'MTB XC', 'MTB DH'],
        swimming: ['오픈워터 1.5K', '오픈워터 3K', '오픈워터 5K', '수영장 단축', '수영장 장축'],
        triathlon: ['스프린트', '올림픽', '하프(70.3)', '풀(140.6)']
    };
</script>

<script lang="ts">
    import { untrack } from 'svelte';
    import { Button, Field, Select } from '$lib/components/eh';
    import { durationLabel, fmtTime, parseTime, readRunningTime, recordDistanceToKm } from '$lib/tools';
    import type { RaceRecord } from '$lib/types';

    interface Props {
        record?: RaceRecord;
        onsave: (input: FreeRecordInput) => Promise<void> | void;
        oncancel: () => void;
    }

    let { record, onsave, oncancel }: Props = $props();

    const initial = untrack(() => record);
    let sport = $state(initial?.sport ?? 'running');
    const hasPreset = initial && distances[initial.sport]?.includes(initial.distance);
    let preset = $state(initial ? (hasPreset ? initial.distance : 'custom') : '');
    let custom = $state(initial && !hasPreset ? initial.distance : '');
    let time = $state(initial ? fmtTime(initial.durationSeconds) : '');
    let name = $state(initial?.name ?? '');
    let date = $state(initial?.recordDate ?? '');
    let error = $state('');
    let pending = $state(false);
    const distance = $derived((preset === 'custom' ? custom : preset).trim());
    const km = $derived(['running', 'trail_running'].includes(sport) ? recordDistanceToKm(distance) : 0);
    const checked = $derived(km ? readRunningTime(time, km) : null);
    const total = $derived(checked?.seconds ?? parseTime(time));
    const valid = $derived(Number.isSafeInteger(total) && total > 0 && total < 360000);

    async function save(event: SubmitEvent) {
        event.preventDefault();
        if (pending) return;
        if (!distance || !valid) {
            error = !distance ? '거리 또는 종목 구분을 선택해 주세요.'
                : checked?.error ?? '100시간 미만의 완주 시간을 입력해 주세요.';
            return;
        }
        pending = true;
        error = '';
        try {
            await onsave({
                sport, distance, name: name.trim(), record_date: date,
                hours: Math.floor(total / 3600), minutes: Math.floor(total % 3600 / 60), seconds: total % 60
            });
        } catch {
            error = '기록을 저장하지 못했습니다. 입력한 내용을 확인한 뒤 다시 시도해 주세요.';
        } finally {
            pending = false;
        }
    }
</script>

<form onsubmit={save} oninput={() => error = ''}>
    <fieldset disabled={pending}>
        <legend class="eh-h3">{record ? '직접 입력한 기록 수정' : '완주 기록 추가'}</legend>
        <Select label="종목" options={sportsOptions} bind:value={sport} onchange={() => { preset = ''; custom = ''; }} />
        <Select label="거리 또는 종목 구분" options={[{ value: '', label: '선택' }, ...(distances[sport] ?? []), { value: 'custom', label: '직접 입력' }]} bind:value={preset} />
        {#if preset === 'custom'}<Field label="거리 직접 입력" bind:value={custom} maxlength="80" required />{/if}
        <Field label="완주 시간" placeholder="1:42:15" hint="시:분:초 또는 분:초로 입력하세요." bind:value={time} required />
        {#if time && valid}
            <p role="status">저장할 기록은 {durationLabel(total)}입니다.</p>
        {:else if checked?.suggestion}
            <p role="status">{checked.error}</p>
            <Button variant="secondary" disabled={checked.suggestion.value === time}
                onclick={() => { time = checked?.suggestion?.value ?? time; error = ''; }}>
                {checked.suggestion.label}으로 바꾸기
            </Button>
        {/if}
        <Field label="대회명 (선택)" bind:value={name} maxlength="200" />
        <Field label="대회 날짜 (선택)" type="date" bind:value={date} />
        {#if error && !checked?.suggestion}<p role="alert">{error}</p>{/if}
        <div class="actions">
            <Button variant="secondary" onclick={oncancel}>닫기</Button>
            <Button type="submit" variant="signal" disabled={pending || !!checked?.suggestion}>{pending ? '저장 중…' : '기록 저장'}</Button>
        </div>
    </fieldset>
</form>

<style>
    form { max-width: 560px; background: var(--bg-section); padding: var(--sp-4); border-radius: var(--r-2); }
    fieldset { border: none; min-width: 0; padding: 0; display: grid; grid-template-columns: minmax(0,1fr); gap: var(--sp-3); }
    fieldset :global(input) { width: 100%; min-width: 0; }
    legend { margin-bottom: var(--sp-3); }
    p { color: var(--text-muted); font-size: var(--text-body-sm); }
    [role=alert] { color: var(--danger); }
    .actions { display: flex; flex-wrap: wrap; gap: var(--sp-2); justify-content: flex-end; }
</style>
