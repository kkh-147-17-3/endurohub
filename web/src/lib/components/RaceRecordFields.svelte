<script module lang="ts">
    function invalidUnit(value: number | undefined, max: number) {
        return value == null || !Number.isInteger(value) || value < 0 || value > max;
    }

    /** Same constraints as RaceResultInputSerializer, including review submissions. */
    export function finishTimeError(hours: number | undefined, minutes: number | undefined, seconds: number | undefined): string {
        if (hours == null || minutes == null || seconds == null) return '시간, 분, 초를 모두 입력해주세요. 없는 단위는 0으로 적어주세요.';
        if (invalidUnit(hours, 99)) return '시간은 0부터 99까지 정수로 입력해주세요.';
        if (invalidUnit(minutes, 59)) return '분은 0부터 59까지 정수로 입력해주세요.';
        if (invalidUnit(seconds, 59)) return '초는 0부터 59까지 정수로 입력해주세요.';
        return hours + minutes + seconds === 0 ? '완주 시간은 1초 이상이어야 합니다.' : '';
    }
</script>

<script lang="ts">
    let {
        courses, course = $bindable(), hours = $bindable(), minutes = $bindable(), seconds = $bindable(),
        publish = $bindable(), personalBest = $bindable(), review = false, errors = {},
    }: {
        courses: { code: string; label: string }[];
        course: string;
        hours: number | undefined;
        minutes: number | undefined;
        seconds: number | undefined;
        publish: boolean;
        personalBest?: boolean;
        review?: boolean;
        errors?: Record<string, string[]>;
    } = $props();

    const id = $props.id();
    const invalidTime = $derived(finishTimeError(hours, minutes, seconds));
    const timeError = $derived((errors.time || errors.hours || errors.minutes || errors.seconds)?.[0]
        || (hours === 0 && minutes === 0 && seconds === 0 ? '' : invalidTime));
    const publishError = $derived((errors.is_public || errors.race_record)?.[0]);
</script>

<div class="record-fields">
    <div class="eh-select-wrap">
        <label class="field-label" for="{id}-course">종목 / 코스</label>
        <span class="eh-select-control">
            <select id="{id}-course" class="eh-select" name="course_code" required bind:value={course}
                aria-invalid={errors.course_code ? 'true' : undefined}
                aria-describedby={errors.course_code ? id + '-course-error' : undefined}>
                {#if courses.length > 1}<option value="" disabled>완주한 종목을 선택해주세요</option>{/if}
                {#each courses as item (item.code)}
                    <option value={item.code}>{item.label}</option>
                {/each}
            </select>
            <svg class="eh-select-wrap__chev" aria-hidden="true" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
                <path d="m6 9 6 6 6-6" />
            </svg>
        </span>
        {#if errors.course_code}
            <p id="{id}-course-error" class="error" role="alert">{errors.course_code[0]}</p>
        {/if}
    </div>

    <fieldset aria-describedby="{id}-time-hint">
        <legend class="field-label">완주 시간</legend>
        <div class="time-fields">
            <label>
                <input class="eh-input eh-data" type="number" name="hours" min="0" max="99" step="1"
                    inputmode="numeric" required bind:value={hours} aria-describedby="{id}-time-hint"
                    aria-invalid={timeError && (errors.time || errors.hours || invalidUnit(hours, 99)) ? 'true' : undefined} />
                <span>시간</span>
            </label>
            <label>
                <input class="eh-input eh-data" type="number" name="minutes" min="0" max="59" step="1"
                    inputmode="numeric" required bind:value={minutes} aria-describedby="{id}-time-hint"
                    aria-invalid={timeError && (errors.time || errors.minutes || invalidUnit(minutes, 59)) ? 'true' : undefined} />
                <span>분</span>
            </label>
            <label>
                <input class="eh-input eh-data" type="number" name="seconds" min="0" max="59" step="1"
                    inputmode="numeric" required bind:value={seconds} aria-describedby="{id}-time-hint"
                    aria-invalid={timeError && (errors.time || errors.seconds || invalidUnit(seconds, 59)) ? 'true' : undefined} />
                <span>초</span>
            </label>
        </div>
        <p class="hint" class:error={!!timeError} id="{id}-time-hint" aria-live="polite">
            {timeError || '1초 이상 99시간 59분 59초까지 입력할 수 있어요.'}
        </p>
    </fieldset>

    <div class="options">
        {#if !review}
            <label class="option">
                <input type="checkbox" bind:checked={personalBest} />
                <span>개인 최고 기록 (PB)</span>
            </label>
        {/if}
        <label class="option">
            <input type="checkbox" bind:checked={publish} required={review}
                aria-invalid={publishError ? 'true' : undefined}
                aria-describedby={publishError ? id + '-publish-error' : undefined} />
            <span>
                {review ? '닉네임과 완주 기록 공개에 동의합니다 (필수)' : '닉네임과 완주 기록 공개'}
                <small>{review ? '기록은 리뷰, 대회 기록표와 홈에 공개됩니다. 기록을 숨기거나 삭제해도 닉네임과 리뷰 내용은 남습니다.' : '선택하면 대회 기록표, 홈과 작성한 리뷰에 표시됩니다. 해제해도 닉네임과 리뷰 내용은 남습니다.'}</small>
            </span>
        </label>
        <input type="hidden" name="is_public" value={publish ? 'true' : 'false'} />
        {#if publishError}<p id="{id}-publish-error" class="error" role="alert">{publishError}</p>{/if}
    </div>
</div>

<style>
    .record-fields { display: grid; grid-template-columns: minmax(0, 1fr); gap: var(--sp-5); }
    .field-label, .option {
        font-size: var(--text-body-sm);
        font-weight: var(--w-strong);
        color: var(--text-strong);
    }
    fieldset { min-width: 0; border: 0; padding: 0; margin: 0; }
    legend { padding: 0; margin-bottom: var(--field-gap); }
    .time-fields { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: var(--sp-2); }
    .time-fields label {
        min-width: 0;
        display: flex;
        align-items: center;
        gap: 6px;
        color: var(--text-muted);
        font-size: var(--text-caption);
        white-space: nowrap;
    }
    .time-fields input {
        min-width: 0;
        width: 100%;
        text-align: center;
        padding-inline: 4px;
        font-weight: var(--w-strong);
        appearance: textfield;
        -moz-appearance: textfield;
    }
    .time-fields input::-webkit-inner-spin-button,
    .time-fields input::-webkit-outer-spin-button { appearance: none; margin: 0; }
    .hint { margin-top: var(--field-gap); font-size: var(--text-caption); line-height: 1.5; color: var(--text-muted); }
    .options { display: grid; gap: var(--sp-1); }
    .option {
        display: flex;
        align-items: flex-start;
        gap: 10px;
        min-height: 44px;
        padding-block: 11px;
        line-height: 1.55;
        cursor: pointer;
    }
    .option input { width: 18px; height: 18px; margin: 2px 0 0; flex: none; accent-color: var(--accent); }
    .option small { display: block; color: var(--text-muted); font-size: var(--text-caption); font-weight: var(--w-body); margin-top: var(--sp-1); }
    .error { color: var(--danger); font-size: var(--text-caption); }
    [aria-invalid="true"] { border-color: var(--danger); }
    @media (max-width: 600px) {
        .eh-input, .eh-select { font-size: 16px; }
    }
</style>
