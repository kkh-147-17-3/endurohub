import type { StorybookConfig } from '@storybook/sveltekit';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';

const tooling = createRequire(new URL('./dependencies/package.json', import.meta.url));

const config: StorybookConfig = {
    stories: ['../src/stories/**/*.stories.ts'],
    staticDirs: ['../static'],
    framework: { name: '@storybook/sveltekit', options: {} },
    core: {
        disableTelemetry: true,
        builder: {
            name: tooling.resolve('@storybook/builder-vite'),
            options: { viteConfigPath: fileURLToPath(new URL('./vite.config.ts', import.meta.url)) },
        },
    },
    addons: [],
};

export default config;
