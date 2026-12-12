<script lang="ts">
    import HomeCommunityHighlights from '$lib/components/home/HomeCommunityHighlights.svelte';

    let { data, children } = $props();
</script>

{@render children()}

<HomeCommunityHighlights
    reviews={data.recentReviews}
    records={data.recentRecords}
/>
