import { readdirSync, readFileSync } from 'node:fs'
import path from 'node:path'
import { expect, test } from 'vitest'

const here = import.meta.dirname
const design = readFileSync(path.join(here, '../../DESIGN.md'), 'utf8')
const theme = readFileSync(path.join(here, 'theme.css'), 'utf8')

function designed(name: string): string | undefined {
	return design.match(new RegExp(`^  ${name}: "(#[0-9a-f]{6})"$`, 'm'))?.[1]
}

// DESIGN.md describes the pages Python writes, which keep the lighter grey until they go.
const changed = ['mute']

test('the colours are the ones in DESIGN.md', () => {
	const tokens = [...theme.matchAll(/^\t--([\w-]+): (?:light-dark\((#\w{6}), (#\w{6})\)|(#\w{6}));$/gm)]
	expect(tokens.length).toBeGreaterThan(30)
	for (const [, name, light, dark, both] of tokens) {
		if (!changed.includes(name)) expect(light ?? both, name).toBe(designed(name))
		expect(dark, `${name}, dark`).toBe(designed(`${name}-dark`))
	}
})

test('every component has its stories', () => {
	const files = readdirSync(path.join(here, 'components'))
	const components = files.filter((file) => /^[A-Z]\w*\.tsx$/.test(file))
	expect(components.length).toBeGreaterThan(0)
	expect(components.filter((file) => !files.includes(file.replace('.tsx', '.stories.tsx')))).toEqual([])
})
