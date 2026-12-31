import type { Preview } from '@storybook/react-vite'
import { expect } from 'storybook/test'
import '../src/theme.css'

const preview: Preview = {
	globalTypes: {
		theme: {
			description: 'Theme',
			toolbar: {
				title: 'Theme',
				icon: 'mirror',
				dynamicTitle: true,
				items: [
					{ value: 'system', title: 'System theme' },
					{ value: 'light', title: 'Light' },
					{ value: 'dark', title: 'Dark' },
				],
			},
		},
	},
	// The tests set both. By hand, the toolbar does.
	initialGlobals: {
		theme: import.meta.env.STORY_THEME ?? 'system',
		viewport: { value: import.meta.env.STORY_VIEWPORT, isRotated: false },
	},
	parameters: {
		layout: 'fullscreen',
		controls: { expanded: true },
		// A violation fails `npm test`, and shows in the Accessibility panel.
		a11y: { test: 'error' },
		viewport: {
			options: {
				small: { name: 'Small phone, 320', styles: { width: '320px', height: '640px' } },
				phone: { name: 'Phone, 390', styles: { width: '390px', height: '844px' } },
				pane: { name: 'List pane, 445', styles: { width: '445px', height: '900px' } },
				desktop: { name: 'Desktop, 1280', styles: { width: '1280px', height: '900px' } },
			},
		},
	},
	decorators: [
		(Story, { globals, parameters }) => {
			document.documentElement.lang = 'en'
			document.documentElement.dataset.theme = globals.theme
			// A page brings the room around it itself.
			return parameters.isPage ? (
				<Story />
			) : (
				<main className="page">
					<Story />
				</main>
			)
		},
	],
	// Nothing may scroll sideways, at any width a story is opened at.
	afterEach: () => {
		const page = document.documentElement
		const asked = import.meta.env.STORY_VIEWPORT
		if (asked) expect(page.clientWidth, 'the width the test asked for').toBe(asked === 'phone' ? 390 : 1280)
		expect(page.scrollWidth, 'the story scrolls sideways').toBeLessThanOrEqual(page.clientWidth)
	},
}

export default preview
