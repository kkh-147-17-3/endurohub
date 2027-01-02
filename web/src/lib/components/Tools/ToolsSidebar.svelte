<script lang="ts">
    interface Props {
        current?: string;
    }

    let {
        current = '',
    }: Props = $props();

    const tools = [
        { name: '페이스 계산기', href: '/tools/pace-calculator', key: 'pace-calculator' },
        { name: '훈련 플랜', href: '/tools/training-plan', key: 'training-plan' },
        { name: 'VDOT 계산기', href: '/tools/vo2max', key: 'vo2max' },
        { name: '대회 기록 예측기', href: '/tools/race-predictor', key: 'race-predictor' },
        { name: '러닝 용어 사전', href: '/running-terms', key: 'glossary' },
    ];

    let otherTools = $derived(tools.filter((t) => t.key !== current));
</script>

<aside class="tools-aside">
    <div class="aside-head">
        <div class="eh-micro">다른 도구</div>
    </div>
    <ul class="tool-list">
        {#each otherTools as tool, i (tool.key)}
            <li>
                <a class="tool-link" href={tool.href}>
                    <span class="tool-code">{String(i + 1).padStart(2, '0')}</span>
                    <span class="tool-name">{tool.name}</span>
                    <span class="tool-arrow">→</span>
                </a>
            </li>
        {/each}
    </ul>
</aside>

<style>
    .tools-aside {
        background: var(--paper-0);
        border: 1px solid var(--line);
    }
    .aside-head {
        padding: 14px 16px;
        border-bottom: 1px solid var(--line);
        background: var(--paper-50);
    }
    .tool-list {
        margin: 0;
        padding: 0;
        list-style: none;
        display: flex;
        flex-direction: column;
    }
    .tool-link {
        display: grid;
        grid-template-columns: 56px 1fr 24px;
        align-items: center;
        gap: 12px;
        padding: 12px 16px;
        text-decoration: none;
        color: var(--text-strong);
        border-bottom: 1px solid var(--line);
        transition: background 0.1s, color 0.1s;
    }
    .tool-list li:last-child .tool-link {
        border-bottom: none;
    }
    .tool-link:hover {
        background: var(--paper-50);
    }
    .tool-link:hover .tool-arrow {
        color: var(--text-accent);
    }
    .tool-code {
        font-family: var(--font-mono);
        font-size: 11px;
        font-weight: 700;
        letter-spacing: 1.5px;
        color: var(--text-muted);
    }
    .tool-name {
        font-family: var(--font-sans);
        font-size: 14px;
        font-weight: 500;
        letter-spacing: -0.2px;
    }
    .tool-arrow {
        font-family: var(--font-mono);
        font-size: 13px;
        color: var(--text-faint);
        text-align: right;
        transition: color 0.1s;
    }
</style>
