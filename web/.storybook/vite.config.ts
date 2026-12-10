import { defineConfig, type Plugin } from 'vite';
import tailwindcss from '@tailwindcss/vite';
import { svelte, vitePreprocess } from '@sveltejs/vite-plugin-svelte';
import { fileURLToPath } from 'node:url';
import { versionedStyles } from './versioned-styles.mjs';

const toolingManifest = fileURLToPath(new URL('./dependencies/package.json', import.meta.url));

const isolatedTooling: Plugin = {
    name: 'isolated-storybook-tooling',
    enforce: 'pre',
    resolveId(id) {
        if (id === 'storybook' || id.startsWith('storybook/') || id.startsWith('@storybook/')) {
            return this.resolve(id, toolingManifest, { skipSelf: true });
        }
    },
};

export default defineConfig({
    envDir: false,
    plugins: [isolatedTooling, versionedStyles(), tailwindcss(), svelte({ configFile: false, preprocess: vitePreprocess() })],
    resolve: {
        dedupe: ['svelte'],
        alias: [
            { find: '$lib/analytics', replacement: fileURLToPath(new URL('./mocks/analytics.ts', import.meta.url)) },
            { find: '$lib/api.client', replacement: fileURLToPath(new URL('./mocks/api.client.ts', import.meta.url)) },
            { find: '$app/environment', replacement: fileURLToPath(new URL('./mocks/environment.ts', import.meta.url)) },
            { find: '$env/dynamic/public', replacement: fileURLToPath(new URL('./mocks/public-env.ts', import.meta.url)) },
            { find: '$before', replacement: fileURLToPath(new URL('../src/stories/before', import.meta.url)) },
            { find: '$lib', replacement: fileURLToPath(new URL('../src/lib', import.meta.url)) },
        ],
    },
});
