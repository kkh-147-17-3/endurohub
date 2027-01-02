<script lang="ts">
	import { page } from '$app/state';
	import { shareImageUrl } from '$lib/og/urls';

	interface Props {
		title: string;
		description: string;
		image?: string;
		imageAlt?: string;
		type?: 'website' | 'article';
		/** A validated absolute photo URL, without a known size or format. */
		customImage?: boolean;
	}

	let {
		title,
		description,
		image = '/images/og-image.png',
		imageAlt,
		type = 'website',
		customImage = false
	}: Props = $props();

	const appUrl = $derived(page.data.appUrl || 'https://www.endurohub.kr');
	const src = $derived(customImage ? image : shareImageUrl(appUrl, image));
	const heading = $derived(title.replace(/\s+/g, ' ').trim() || '엔듀로허브');
	const summary = $derived(description.replace(/\s+/g, ' ').trim() || heading);
	const alt = $derived(imageAlt?.replace(/\s+/g, ' ').trim() || heading);
</script>

<svelte:head>
	<meta property="og:type" content={type} />
	<meta property="og:title" content={heading} />
	<meta property="og:description" content={summary} />
	<meta property="og:image" content={src} />
	{#if !customImage}
		<meta property="og:image:type" content="image/png" />
		<meta property="og:image:width" content="1200" />
		<meta property="og:image:height" content="630" />
	{/if}
	<meta property="og:image:alt" content={alt} />
	<meta name="twitter:title" content={heading} />
	<meta name="twitter:description" content={summary} />
	<meta name="twitter:image" content={src} />
	<meta name="twitter:image:alt" content={alt} />
</svelte:head>
