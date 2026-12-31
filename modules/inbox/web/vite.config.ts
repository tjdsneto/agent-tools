import react from '@vitejs/plugin-react'
import { storybookTest } from '@storybook/addon-vitest/vitest-plugin'
import { playwright } from '@vitest/browser-playwright'
import path from 'node:path'
import { defineConfig } from 'vitest/config'

const configDir = path.join(import.meta.dirname, '.storybook')

// Every story runs in each of these: both themes, at the two widths a component is reviewed at. The
// names are the ones in .storybook/preview.tsx, which sets the size; one set here has no effect.
const looks = [
	{ viewport: 'phone', theme: 'light' },
	{ viewport: 'phone', theme: 'dark' },
	{ viewport: 'desktop', theme: 'light' },
	{ viewport: 'desktop', theme: 'dark' },
]

export default defineConfig({
	// Where the Inbox serves the built files (ASSETS in ../src/agent_inbox/webapp.py).
	base: '/next/',
	plugins: [react()],
	server: { host: '127.0.0.1' },
	test: {
		projects: [
			{ test: { name: 'unit', environment: 'node', include: ['src/**/*.test.ts'] } },
			...looks.map(({ viewport, theme }) => ({
				extends: true as const,
				plugins: [storybookTest({ configDir })],
				test: {
					name: `${viewport}-${theme}`,
					env: { STORY_THEME: theme, STORY_VIEWPORT: viewport },
					browser: {
						enabled: true,
						headless: true,
						provider: playwright(),
						instances: [{ browser: 'chromium' as const }],
					},
				},
			})),
		],
	},
})
