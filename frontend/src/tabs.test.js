import test from 'node:test'
import assert from 'node:assert/strict'
import { resolveTab } from './tabs.js'

const tabs = [{ id: 'profile' }, { id: 'workload' }, { id: 'shots' }]

test('a known id opens that tab', () => {
  assert.equal(resolveTab(tabs, 'workload').id, 'workload')
})

test('an unknown or missing id opens the first tab', () => {
  assert.equal(resolveTab(tabs, 'nope').id, 'profile')
  assert.equal(resolveTab(tabs, null).id, 'profile')
})

test('an old id that was merged into another tab opens that tab', () => {
  const aliases = { zones: 'shots', luck: 'profile' }
  assert.equal(resolveTab(tabs, 'zones', aliases).id, 'shots')
  assert.equal(resolveTab(tabs, 'luck', aliases).id, 'profile')
})

test('an alias to a tab that does not exist falls back to the first tab, and real ids win over nothing', () => {
  assert.equal(resolveTab(tabs, 'old', { old: 'gone' }).id, 'profile')
  assert.equal(resolveTab(tabs, 'shots', { zones: 'shots' }).id, 'shots')
})
