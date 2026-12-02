// Fantasy preferences kept on your account and cached in this browser: how much a player's past seasons count ("past": less, default or
// more) and the players you marked taken in your real league ("taken": { scope: { id: name } }, scope = 'personal' or 'league-<id>').
// The account is the source of truth: when you open the Fantasy page the account's copy replaces this browser's, unless the account has
// never saved any, in which case this browser's is uploaded (so marks made before syncing existed are kept). Changes are saved at once
// here and sent to the account a moment later; with two devices open the last save wins.
import { useCallback, useSyncExternalStore } from 'react'

const KEY = 'nhl-stats.fantasy-prefs'
const OLD_TAKEN_KEY = 'nhl-stats.taken-marks'      // marks made before they were part of the preferences
export const PAST_CHOICES = ['less', 'default', 'more']

/** The preferences object with only valid parts: { past, taken: { scope: { id: name } } }. */
export function cleanPrefs(raw) {
  const past = PAST_CHOICES.includes(raw?.past) ? raw.past : 'default'
  const taken = {}
  const source = raw?.taken && typeof raw.taken === 'object' && !Array.isArray(raw.taken) ? raw.taken : {}
  for (const [scope, players] of Object.entries(source)) {
    if (!/^(personal|league-\d{1,9})$/.test(scope) || !players || typeof players !== 'object') continue
    const kept = {}
    for (const [id, name] of Object.entries(players)) if (/^\d{1,9}$/.test(id) && typeof name === 'string' && name.trim()) kept[String(Number(id))] = name.trim().slice(0, 100)
    if (Object.keys(kept).length) taken[scope] = kept
  }
  return { past, taken }
}

const isEmpty = (p) => p.past === 'default' && Object.keys(p.taken).length === 0

/**
 * What to do when this browser's preferences meet the account's. server: { saved, past, taken } from the account; local: this browser's;
 * dirty: this browser changed something before the account's copy arrived. Returns { prefs, upload }.
 */
export function reconcilePrefs(server, local, dirty = false) {
  const theirs = cleanPrefs(server)
  if (dirty) return { prefs: local, upload: true }                  // an edit made while loading is the newest word
  if (server?.saved) return { prefs: theirs, upload: false }
  return { prefs: local, upload: !isEmpty(local) }                  // the account has none yet: keep this browser's and save them
}

function readLocal() {
  try {
    const raw = JSON.parse(localStorage.getItem(KEY) ?? 'null')
    if (raw) return cleanPrefs(raw)
    const old = JSON.parse(localStorage.getItem(OLD_TAKEN_KEY) ?? 'null')   // one-time move of marks from the earlier key
    if (old && typeof old === 'object') return cleanPrefs({ taken: old })
  } catch {
    // storage unavailable or damaged: start from the defaults
  }
  return cleanPrefs(null)
}

let state = readLocal()
let synced = false      // the account's copy has been loaded at least once
let dirty = false       // changed here before that happened
const listeners = new Set()
let pushTimer = null

const writeLocal = () => {
  try {
    localStorage.setItem(KEY, JSON.stringify(state))
  } catch {
    // the preferences just won't be remembered in this browser
  }
}
const emit = () => listeners.forEach((l) => l())

const push = () => {
  clearTimeout(pushTimer)
  pushTimer = setTimeout(() => {
    pushTimer = null
    fetch('/api/fantasy/prefs', { method: 'PUT', headers: { 'content-type': 'application/json' }, body: JSON.stringify(state) }).catch(() => {})
  }, 600)
}

function change(next) {
  state = next
  writeLocal()
  if (synced) push()
  else dirty = true
  emit()
}

/** Load the account's preferences (call when signed in); safe to call again, e.g. when the tab comes back into view. */
export async function syncPrefs() {
  if (pushTimer) return                               // a save is waiting: don't overwrite it with older data
  try {
    const r = await fetch('/api/fantasy/prefs')
    if (!r.ok) return
    const { prefs, upload } = reconcilePrefs(await r.json(), state, dirty)
    synced = true
    dirty = false
    state = prefs
    writeLocal()
    emit()
    if (upload) push()
  } catch {
    // offline or the API is older: keep working from this browser's copy
  }
}

const subscribe = (cb) => (listeners.add(cb), () => listeners.delete(cb))
const snapshot = () => state

/** { past, taken, setPast, markTaken, unmarkTaken } with the preferences kept in sync with the account. */
export function usePrefs() {
  const prefs = useSyncExternalStore(subscribe, snapshot)
  const setPast = useCallback((past) => { if (PAST_CHOICES.includes(past)) change({ ...state, past }) }, [])
  const markTaken = useCallback((scope, id, name) => change({ ...state, taken: { ...state.taken, [scope]: { ...state.taken[scope], [id]: name } } }), [])
  const unmarkTaken = useCallback((scope, id) => {
    const { [id]: _gone, ...rest } = state.taken[scope] ?? {}
    const taken = { ...state.taken }
    if (Object.keys(rest).length) taken[scope] = rest
    else delete taken[scope]
    change({ ...state, taken })
  }, [])
  return { past: prefs.past, taken: prefs.taken, setPast, markTaken, unmarkTaken }
}
