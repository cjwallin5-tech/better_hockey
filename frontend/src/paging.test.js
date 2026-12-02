import test from 'node:test'
import assert from 'node:assert/strict'
import { pageWindow } from './paging.js'

test('pageWindow clamps the page into range', () => {
  assert.deepEqual(pageWindow(120, 0, 50), { page: 0, lastPage: 2, offset: 0 })
  assert.deepEqual(pageWindow(120, 2, 50), { page: 2, lastPage: 2, offset: 100 })
  assert.deepEqual(pageWindow(120, 9, 50), { page: 2, lastPage: 2, offset: 100 })
  assert.deepEqual(pageWindow(120, -3, 50), { page: 0, lastPage: 2, offset: 0 })
})

test('pageWindow handles an empty list and an exact multiple', () => {
  assert.deepEqual(pageWindow(0, 4, 50), { page: 0, lastPage: 0, offset: 0 })
  assert.deepEqual(pageWindow(100, 5, 50), { page: 1, lastPage: 1, offset: 50 })
})
