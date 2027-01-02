<script lang="ts">
    interface Props {
        compact?: boolean;
    }

    let { compact = false }: Props = $props();
</script>

<span class="brand-logo" class:compact>
    <img src="/brand/endurohub-logo-color.svg" alt="EnduroHub" width="1876" height="327" />
    <img class="reverse" src="/brand/endurohub-logo-reverse.svg" alt="EnduroHub" width="1876" height="327" />
</span>

<style>
    .brand-logo { display: block; width: 155px; max-width: 100%; }
    .compact { width: 126px; }
    img { display: block; width: 100%; height: auto; }
    .reverse, :global([data-theme="dark"]) img:not(.reverse) { display: none; }
    :global([data-theme="dark"]) .reverse { display: block; }
    @media (max-width: 900px) {
        .brand-logo:not(.compact) { width: clamp(115px, 34vw, 130px); }
    }
</style>
