/**
 * acp-providers — ACP CLI provider manager for Hermes Desktop.
 *
 * Adds a full page at /acp-providers with a sidebar nav row. Data and actions
 * go through the plugin's Python backend at /api/plugins/acp-providers/*.
 *
 * Plain ESM, loaded uncompiled — UI is jsx() calls, not JSX syntax.
 */

import {
  Badge,
  Button,
  Codicon,
  ConfirmDialog,
  EmptyState,
  Input,
  PALETTE_AREA,
  ROUTES_AREA,
  SIDEBAR_NAV_AREA,
  Switch,
  Textarea,
  host
} from '@hermes/plugin-sdk'
import { useCallback, useEffect, useMemo, useState } from 'react'
import { jsx, jsxs } from 'react/jsx-runtime'

const ID = 'acp-providers'
const PATH = '/acp-providers'
let CTX = null

function rest(path, opts) {
  return CTX.rest(path, opts)
}

function notify(kind, message) {
  host.notify({ kind, message })
}

function toDraft(provider) {
  return {
    id: provider.id || '',
    name: provider.name || '',
    command: provider.command || '',
    args: provider.args || '',
    models: Array.isArray(provider.models) ? provider.models.join('\n') : provider.models || '',
    default_model: provider.default_model || '',
    aliases: Array.isArray(provider.aliases) ? provider.aliases.join(', ') : provider.aliases || '',
    login_hint: provider.login_hint || '',
    auth_hint: provider.auth_hint || '',
    description: provider.description || ''
  }
}

const cardCls = 'rounded-lg border border-(--ui-stroke-secondary) bg-(--ui-bg-card)'
const labelCls = 'text-xs font-medium text-(--ui-text-secondary)'
const hintCls = 'text-[0.6875rem] leading-relaxed text-(--ui-text-tertiary)'
const inputCls = 'mt-1 w-full font-mono text-xs'

function Field({ label, hint, children }) {
  return jsxs('label', {
    className: 'flex flex-col gap-1',
    children: [
      jsx('span', { className: labelCls, children: label }),
      children,
      hint ? jsx('span', { className: hintCls, children: hint }) : null
    ]
  })
}

function StatusBadge({ ok, good, warn, children }) {
  return jsx(Badge, {
    variant: ok ? 'success' : warn ? 'warn' : 'muted',
    size: 'xs',
    children
  })
}

function PresetCard({ preset, onApply, busy }) {
  const installed = !!preset.installed_command
  return jsxs('div', {
    className: cardCls + ' flex flex-col gap-2 p-3',
    children: [
      jsxs('div', {
        className: 'flex items-start justify-between gap-2',
        children: [
          jsxs('div', {
            className: 'min-w-0',
            children: [
              jsx('div', { className: 'truncate text-sm font-medium', children: preset.name }),
              jsx('div', { className: 'mt-0.5 truncate font-mono text-[0.6875rem] text-(--ui-text-tertiary)', children: [preset.command, preset.args].filter(Boolean).join(' ') })
            ]
          }),
          jsx('div', {
            className: 'flex shrink-0 gap-1',
            children: [
              preset.verified ? jsx(StatusBadge, { ok: true, children: 'verified' }) : null,
              jsx(StatusBadge, { ok: installed, warn: true, children: installed ? 'CLI found' : 'CLI missing' })
            ]
          })
        ]
      }),
      jsx('div', { className: 'text-xs leading-relaxed text-(--ui-text-secondary)', children: preset.description }),
      preset.verified_note
        ? jsx('div', { className: hintCls, children: preset.verified_note })
        : null,
      jsxs('div', {
        className: 'mt-auto flex items-center justify-between gap-2 pt-1',
        children: [
          jsx('code', { className: 'truncate text-[0.6875rem] text-(--ui-text-tertiary)', children: preset.login_hint || 'no login hint' }),
          jsx(Button, {
            size: 'xs',
            variant: 'secondary',
            disabled: !!busy,
            onClick: () => onApply(preset),
            children: 'Use preset'
          })
        ]
      })
    ]
  })
}

function ProviderRow({ provider, active, onSelect }) {
  const st = provider.status || {}
  return jsxs('button', {
    type: 'button',
    onClick: () => onSelect(provider.id),
    className:
      'flex w-full flex-col gap-1 border-b border-(--ui-stroke-secondary) px-3 py-2.5 text-left transition-colors ' +
      (active ? 'bg-(--ui-bg-tertiary)' : 'hover:bg-(--ui-bg-secondary)'),
    children: [
      jsxs('div', {
        className: 'flex items-center justify-between gap-2',
        children: [
          jsx('span', { className: 'truncate text-sm font-medium', children: provider.name || provider.id }),
          st.installed
            ? jsx(StatusBadge, { ok: true, children: st.managed ? 'installed' : 'installed · manual' })
            : jsx(StatusBadge, { ok: false, children: 'not installed' })
        ]
      }),
      jsx('span', {
        className: 'truncate font-mono text-[0.6875rem] text-(--ui-text-tertiary)',
        children: [provider.command, provider.args].filter(Boolean).join(' ')
      }),
      jsxs('span', {
        className: 'truncate text-[0.6875rem] text-(--ui-text-tertiary)',
        children: [
          provider.default_model || (provider.models && provider.models.length ? provider.models[0] : 'session default'),
          ' · ',
          provider.command_path ? 'CLI on PATH' : 'CLI not on PATH'
        ]
      })
    ]
  })
}

function ResultsBlock({ result }) {
  if (!result) return null
  if (!result.ok) {
    return jsxs('div', {
      className: 'rounded-md border border-destructive/30 bg-destructive/10 p-3 text-xs',
      children: [
        jsx('div', { className: 'font-medium text-destructive', children: 'Handshake failed' }),
        jsx('pre', { className: 'mt-1 whitespace-pre-wrap break-words font-mono text-[0.6875rem] text-(--ui-text-secondary)', children: String(result.error || 'unknown error') }),
        result.argv ? jsx('div', { className: 'mt-1 font-mono text-[0.6875rem] text-(--ui-text-tertiary)', children: result.argv.join(' ') }) : null,
        typeof result.elapsed_ms === 'number' ? jsx('div', { className: 'mt-1 text-[0.6875rem] text-(--ui-text-tertiary)', children: result.elapsed_ms + ' ms' }) : null
      ]
    })
  }
  return jsxs('div', {
    className: 'rounded-md border border-(--ui-stroke-secondary) bg-(--ui-bg-secondary) p-3 text-xs',
    children: [
      jsx('div', { className: 'flex flex-wrap items-center gap-2', children: [
        jsx(StatusBadge, { ok: true, children: 'handshake ok' }),
        jsx('span', { className: 'font-mono text-[0.6875rem] text-(--ui-text-secondary)', children: [result.agent, result.agent_version].filter(Boolean).join(' ') || 'ACP agent' }),
        result.protocol_version != null ? jsx('span', { className: hintCls, children: 'protocol v' + result.protocol_version }) : null,
        typeof result.elapsed_ms === 'number' ? jsx('span', { className: hintCls, children: result.elapsed_ms + ' ms' }) : null
      ] }),
      result.models && result.models.length
        ? jsxs('div', { className: 'mt-2', children: [
            jsx('div', { className: labelCls, children: 'Models advertised by the session' }),
            jsx('div', { className: 'mt-1 flex flex-wrap gap-1', children: result.models.map(m => jsx('code', { className: 'rounded bg-(--ui-bg-tertiary) px-1.5 py-0.5 font-mono text-[0.6875rem]', children: m }, m)) })
          ] })
        : jsx('div', { className: 'mt-2 ' + hintCls, children: 'Session advertised no model list (the CLI default model will be used).' }),
      result.modes && result.modes.length
        ? jsxs('div', { className: 'mt-2', children: [
            jsx('div', { className: labelCls, children: 'Modes' }),
            jsx('div', { className: 'mt-1 flex flex-wrap gap-1', children: result.modes.map(m => jsx('code', { className: 'rounded bg-(--ui-bg-tertiary) px-1.5 py-0.5 font-mono text-[0.6875rem]', children: m }, m)) })
          ] })
        : null
    ]
  })
}

function Editor({ provider, draft, setDraft, dirty, busy, onSave, onTest, onSync, onUninstall, onDelete, probe, message, syncHint }) {
  const st = provider.status || {}
  const set = (key, value) => setDraft(d => ({ ...d, [key]: value }))
  return jsxs('div', {
    className: 'mx-auto flex w-full max-w-3xl flex-col gap-4 p-4',
    children: [
      jsxs('div', {
        className: 'flex flex-wrap items-start justify-between gap-3',
        children: [
          jsxs('div', { className: 'min-w-0', children: [
            jsxs('div', { className: 'flex items-center gap-2', children: [
              jsx('h2', { className: 'truncate text-base font-semibold', children: provider.name || provider.id }),
              jsx(StatusBadge, { ok: st.installed, children: st.installed ? 'installed' : 'not installed' }),
              provider.command_path ? jsx(StatusBadge, { ok: true, children: 'CLI found' }) : jsx(StatusBadge, { ok: false, warn: true, children: 'CLI missing' }),
              dirty ? jsx(Badge, { variant: 'warn', size: 'xs', children: 'unsaved' }) : null
            ] }),
            jsx('div', { className: 'mt-0.5 font-mono text-[0.6875rem] text-(--ui-text-tertiary)', children: provider.id }),
            st.path ? jsx('div', { className: 'mt-0.5 break-all font-mono text-[0.6875rem] text-(--ui-text-tertiary)', children: st.path }) : null
          ] }),
          jsx('div', { className: 'flex flex-wrap gap-2', children: [
            jsx(Button, { size: 'sm', variant: 'secondary', loading: busy === 'save', disabled: !!busy || !dirty, onClick: onSave, children: 'Save' }),
            jsx(Button, { size: 'sm', variant: 'secondary', loading: busy === 'test', disabled: !!busy, onClick: onTest, children: 'Test handshake' }),
            jsx(Button, { size: 'sm', variant: 'default', loading: busy === 'sync', disabled: !!busy, onClick: onSync, children: st.installed ? 'Re-install in Hermes' : 'Install in Hermes' })
          ] })
        ]
      }),
      message ? jsx('div', { className: 'rounded-md border border-(--ui-stroke-secondary) bg-(--ui-bg-secondary) px-3 py-2 text-xs text-(--ui-text-secondary)', children: message }) : null,
      syncHint ? jsx('div', { className: 'rounded-md border border-(--ui-stroke-secondary) bg-(--ui-bg-secondary) px-3 py-2 text-xs text-(--ui-text-secondary)', children: syncHint }) : null,
      jsx(ResultsBlock, { result: probe }),
      jsxs('div', {
        className: cardCls + ' flex flex-col gap-3 p-3',
        children: [
          jsx('div', { className: 'text-xs font-medium text-(--ui-text-secondary)', children: 'Identity' }),
          jsx('div', { className: 'grid grid-cols-1 gap-3 sm:grid-cols-2', children: [
            jsx(Field, { label: 'Provider ID', hint: 'Lowercase slug; becomes the Hermes provider id and plugin folder name. Reserved / built-in ids are refused.', children: jsx(Input, { className: inputCls, value: draft.id, onChange: e => set('id', e.target.value), placeholder: 'gemini-acp' }) }),
            jsx(Field, { label: 'Display name', children: jsx(Input, { className: inputCls, value: draft.name, onChange: e => set('name', e.target.value), placeholder: 'Gemini CLI' }) }),
            jsx(Field, { label: 'Aliases', hint: 'Optional comma-separated aliases for --provider.', children: jsx(Input, { className: inputCls, value: draft.aliases, onChange: e => set('aliases', e.target.value), placeholder: 'gemini-cli-acp' }) }),
            jsx(Field, { label: 'Default model', hint: 'Leave blank to use the CLI session default.', children: jsx(Input, { className: inputCls, value: draft.default_model, onChange: e => set('default_model', e.target.value), placeholder: 'muse-ember-1.1' }) })
          ] }),
          jsx(Field, { label: 'Description', children: jsx(Input, { className: inputCls, value: draft.description, onChange: e => set('description', e.target.value) }) })
        ]
      }),
      jsxs('div', {
        className: cardCls + ' flex flex-col gap-3 p-3',
        children: [
          jsx('div', { className: 'text-xs font-medium text-(--ui-text-secondary)', children: 'Launch command' }),
          jsx('div', { className: 'grid grid-cols-1 gap-3 sm:grid-cols-2', children: [
            jsx(Field, { label: 'Command', hint: 'Binary name on PATH (or absolute path).', children: jsx(Input, { className: inputCls, value: draft.command, onChange: e => set('command', e.target.value), placeholder: 'gemini' }) }),
            jsx(Field, { label: 'Arguments', hint: 'Arguments that make the CLI serve ACP on stdio.', children: jsx(Input, { className: inputCls, value: draft.args, onChange: e => set('args', e.target.value), placeholder: '--acp' }) })
          ] }),
          jsx(Field, { label: 'Models', hint: 'One per line. Used for the model picker and fallback list; Test handshake shows what the session advertises.', children: jsx(Textarea, { className: inputCls + ' min-h-24', value: draft.models, onChange: e => set('models', e.target.value), placeholder: 'model-one\nmodel-two' }) })
        ]
      }),
      jsxs('div', {
        className: cardCls + ' flex flex-col gap-3 p-3',
        children: [
          jsx('div', { className: 'text-xs font-medium text-(--ui-text-secondary)', children: 'Login hints' }),
          jsx('div', { className: 'grid grid-cols-1 gap-3 sm:grid-cols-2', children: [
            jsx(Field, { label: 'Login command', hint: 'Shown in hints; the CLI keeps its own credential store.', children: jsx(Input, { className: inputCls, value: draft.login_hint, onChange: e => set('login_hint', e.target.value), placeholder: 'gemini' }) }),
            jsx(Field, { label: 'Auth-required hint', hint: 'Displayed if the CLI answers the ACP auth-required error.', children: jsx(Input, { className: inputCls, value: draft.auth_hint, onChange: e => set('auth_hint', e.target.value), placeholder: 'Run `gemini` and sign in.' }) })
          ] })
        ]
      }),
      jsxs('div', {
        className: 'flex flex-wrap items-center justify-between gap-2 pt-1',
        children: [
          jsxs('div', { className: 'flex gap-2', children: [
            st.managed ? jsx(Button, { size: 'xs', variant: 'secondary', disabled: !!busy, onClick: onUninstall, children: 'Remove from Hermes model providers' }) : null,
            jsx(Button, { size: 'xs', variant: 'destructiveOutline', disabled: !!busy, onClick: onDelete, children: 'Delete provider' })
          ] }),
          jsx('span', { className: hintCls, children: 'Settings are stored in ~/.hermes/acp-providers/providers.json (0600).' })
        ]
      })
    ]
  })
}

function AcpProvidersPage() {
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const [selectedId, setSelectedId] = useState(null)
  const [draft, setDraft] = useState(null)
  const [dirty, setDirty] = useState(false)
  const [busy, setBusy] = useState(null)
  const [probe, setProbe] = useState(null)
  const [message, setMessage] = useState(null)
  const [syncHint, setSyncHint] = useState(null)
  const [showPresets, setShowPresets] = useState(false)
  const [confirmDelete, setConfirmDelete] = useState(false)

  const load = useCallback(async (keepSelection) => {
    setError(null)
    try {
      const state = await rest('/state')
      setData(state)
      setSelectedId(prev => {
        const next = keepSelection ? prev : prev
        if (next && state.providers.some(p => p.id === next)) return next
        return state.providers.length ? state.providers[0].id : null
      })
      return state
    } catch (e) {
      setError(e && e.message ? e.message : String(e))
      return null
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    load(true)
  }, [load])

  const selected = useMemo(
    () => (data && data.providers || []).find(p => p.id === selectedId) || null,
    [data, selectedId]
  )

  useEffect(() => {
    if (!selected) {
      setDraft(null)
      setDirty(false)
      return
    }
    setDraft(toDraft(selected))
    setDirty(false)
    setProbe(null)
    setMessage(null)
  }, [selectedId, selected ? selected.id : null])

  const onSelect = useCallback((id) => {
    setShowPresets(false)
    setSyncHint(null)
    setSelectedId(id)
  }, [])

  const payload = useMemo(() => {
    if (!draft) return null
    return {
      id: draft.id,
      name: draft.name,
      command: draft.command,
      args: draft.args,
      models: draft.models,
      default_model: draft.default_model,
      aliases: draft.aliases,
      login_hint: draft.login_hint,
      auth_hint: draft.auth_hint,
      description: draft.description
    }
  }, [draft])

  const updateDraft = useCallback((next) => {
    setDraft(next)
    setDirty(true)
    setProbe(null)
    setMessage(null)
  }, [])

  const save = useCallback(async () => {
    if (!payload) return null
    setBusy('save')
    try {
      const res = await rest('/providers', { method: 'POST', body: payload })
      setMessage('Saved ' + res.provider.id + '.')
      setDirty(false)
      await load(true)
      setSelectedId(res.provider.id)
      return res.provider
    } catch (e) {
      setMessage('Save failed: ' + (e && e.message ? e.message : String(e)))
      throw e
    } finally {
      setBusy(null)
    }
  }, [payload, load])

  const test = useCallback(async () => {
    if (!payload) return
    setBusy('test')
    setProbe(null)
    setMessage(null)
    try {
      const res = await rest('/test', { method: 'POST', body: payload })
      setProbe(res)
    } catch (e) {
      setProbe({ ok: false, error: e && e.message ? e.message : String(e) })
    } finally {
      setBusy(null)
    }
  }, [payload])

  const sync = useCallback(async () => {
    if (!payload) return
    setBusy('sync')
    setMessage(null)
    try {
      let saved = payload
      if (dirty) {
        const res = await rest('/providers', { method: 'POST', body: payload })
        saved = res.provider
        setDirty(false)
      }
      const res = await rest('/sync', { method: 'POST', body: { id: saved.id } })
      setSyncHint(res.path + (data ? ' — ' + data.gateway_reload_hint : ''))
      setMessage('Installed model provider ' + res.id + '.')
      await load(true)
      setSelectedId(res.id)
    } catch (e) {
      setMessage('Install failed: ' + (e && e.message ? e.message : String(e)))
    } finally {
      setBusy(null)
    }
  }, [payload, dirty, data, load])

  const uninstall = useCallback(async () => {
    if (!payload) return
    setBusy('uninstall')
    try {
      const res = await rest('/uninstall', { method: 'POST', body: { id: payload.id } })
      setSyncHint(null)
      setMessage(res.removed ? 'Removed from Hermes model providers.' : 'Nothing to remove.')
      await load(true)
    } catch (e) {
      setMessage('Remove failed: ' + (e && e.message ? e.message : String(e)))
    } finally {
      setBusy(null)
    }
  }, [payload, load])

  const addCustom = useCallback(async () => {
    setBusy('preset')
    try {
      let n = 1
      let id = 'custom-acp'
      while ((data && data.providers || []).some(p => p.id === id)) {
        n += 1
        id = 'custom-acp-' + n
      }
      const res = await rest('/providers', {
        method: 'POST',
        body: {
          id,
          name: 'Custom ACP provider',
          command: 'your-cli',
          args: 'acp',
          models: '',
          default_model: '',
          aliases: '',
          login_hint: '',
          auth_hint: '',
          description: ''
        }
      })
      await load(true)
      setSelectedId(res.provider.id)
      setShowPresets(false)
      setMessage('Added a custom provider. Fill in the command and ACP arguments, then Test handshake.')
    } catch (e) {
      notify('error', 'Could not add custom provider: ' + (e && e.message ? e.message : String(e)))
    } finally {
      setBusy(null)
    }
  }, [data, load])

  const applyPreset = useCallback(async (preset) => {
    setBusy('preset')
    try {
      const res = await rest('/presets/apply', { method: 'POST', body: { preset: preset.preset } })
      await load(true)
      setSelectedId(res.provider.id)
      setShowPresets(false)
      setMessage('Added ' + res.provider.name + ' from preset. Review and Install in Hermes when ready.')
    } catch (e) {
      notify('error', 'Could not apply preset: ' + (e && e.message ? e.message : String(e)))
    } finally {
      setBusy(null)
    }
  }, [load])

  const deleteProvider = useCallback(async () => {
    if (!payload) return
    await rest('/providers/' + encodeURIComponent(payload.id), { method: 'DELETE' })
    setConfirmDelete(false)
    setSyncHint(null)
    const state = await load(false)
    if (state && state.providers.length) setSelectedId(state.providers[0].id)
    else setSelectedId(null)
  }, [payload, load])

  const onDraftChange = useCallback((visitedId) => {
    // The Editor mutates through setDraft; keep dirty in sync via a wrapper.
    return visitedId
  }, [])

  // Wrap the setter passed to Editor so every edit flips dirty and clears stale probe.
  const editorSetters = useMemo(() => ({
    setDraft: (updater) => {
      setDraft(prev => {
        const next = typeof updater === 'function' ? updater(prev) : updater
        return next
      })
      setDirty(true)
      setProbe(null)
      setMessage(null)
    }
  }), [])

  if (loading && !data) {
    return jsxs('div', { className: 'flex h-full items-center justify-center p-6 text-sm text-(--ui-text-tertiary)', children: [
      jsx(Codicon, { name: 'loading', spinning: true }),
      jsx('span', { className: 'ml-2', children: 'Loading ACP providers…' })
    ] })
  }

  if (error && !data) {
    return jsxs('div', { className: 'flex h-full flex-col items-center justify-center gap-3 p-6 text-sm', children: [
      jsx('div', { className: 'font-medium text-destructive', children: 'Could not load ACP providers' }),
      jsx('div', { className: 'max-w-lg text-center text-xs text-(--ui-text-tertiary)', children: error }),
      jsx(Button, { size: 'sm', variant: 'secondary', onClick: () => load(true), children: 'Retry' })
    ] })
  }

  const providers = data ? data.providers : []
  const presets = data ? data.presets : []

  return jsxs('div', {
    className: 'flex h-full min-h-0 flex-col',
    children: [
      jsxs('header', {
        className: 'flex shrink-0 items-start justify-between gap-3 border-b border-(--ui-stroke-secondary) px-4 py-3',
        children: [
          jsxs('div', { className: 'min-w-0', children: [
            jsx('h1', { className: 'text-base font-semibold', children: 'ACP Providers' }),
            jsx('p', { className: 'mt-0.5 text-xs text-(--ui-text-secondary)', children: 'Drive CLI coding agents over ACP with their own subscription login, then install them as Hermes model providers.' })
          ] }),
          jsxs('div', { className: 'flex shrink-0 items-center gap-2', children: [
            jsx(Button, { size: 'xs', variant: 'ghost', loading: busy === 'refresh', disabled: !!busy, onClick: async () => { setBusy('refresh'); try { await load(true) } finally { setBusy(null) } }, children: 'Refresh' }),
            jsx(Button, { size: 'sm', variant: 'default', disabled: !!busy, onClick: () => { setShowPresets(s => !s); setProbe(null) }, children: showPresets ? 'Close presets' : 'Add provider' })
          ] })
        ]
      }),
      jsxs('div', {
        className: 'flex min-h-0 flex-1 overflow-hidden',
        children: [
          jsxs('aside', {
            className: 'flex w-64 shrink-0 flex-col overflow-y-auto border-r border-(--ui-stroke-secondary)',
            children: [
              jsx('div', { className: 'shrink-0 px-3 py-2 text-[0.6875rem] font-medium uppercase tracking-wide text-(--ui-text-tertiary)', children: 'Configured (' + providers.length + ')' }),
              providers.length
                ? providers.map(p => jsx(ProviderRow, { provider: p, active: p.id === selectedId && !showPresets, onSelect }, p.id))
                : jsx('div', { className: 'px-3 py-4 text-xs text-(--ui-text-tertiary)', children: 'No providers yet. Use Add provider to start from a preset.' }),
              jsx('div', { className: 'mt-auto shrink-0 border-t border-(--ui-stroke-secondary) px-3 py-2 text-[0.6875rem] leading-relaxed text-(--ui-text-tertiary)', children: 'Generated plugins live in ' + (data ? data.model_providers_dir : '~/.hermes/plugins/model-providers') })
            ]
          }),
          jsxs('main', {
            className: 'min-w-0 flex-1 overflow-y-auto',
            children: [
              showPresets
                ? jsxs('div', { className: 'mx-auto flex w-full max-w-4xl flex-col gap-3 p-4', children: [
                    jsxs('div', { children: [
                      jsx('h2', { className: 'text-sm font-semibold', children: 'Add from a preset' }),
                      jsx('p', { className: 'mt-0.5 text-xs text-(--ui-text-secondary)', children: 'Pick a preset, adjust its command or models, then test the handshake and install. Verified badges reflect checks on this machine or the upstream ACP docs.' })
                    ] }),
                    jsx('div', { className: 'grid grid-cols-1 gap-3 md:grid-cols-2', children: presets.map(p => jsx(PresetCard, { preset: p, onApply: applyPreset, busy }, p.preset)) }),
                    jsxs('div', { className: cardCls + ' flex items-center justify-between gap-3 p-3', children: [
                      jsxs('div', { children: [
                        jsx('div', { className: 'text-sm font-medium', children: 'Custom ACP CLI' }),
                        jsx('div', { className: 'mt-0.5 text-xs text-(--ui-text-secondary)', children: 'Add a blank provider and fill in the command and arguments yourself.' })
                      ] }),
                      jsx(Button, { size: 'xs', variant: 'secondary', disabled: !!busy, onClick: addCustom, children: 'Add custom' })
                    ] })
                  ] })
                : selected && draft
                  ? jsx(Editor, {
                      provider: Object.assign({}, selected, { status: selected.status }),
                      draft,
                      setDraft: editorSetters.setDraft,
                      dirty,
                      busy,
                      onSave: () => save().catch(() => {}),
                      onTest: test,
                      onSync: sync,
                      onUninstall: uninstall,
                      onDelete: () => setConfirmDelete(true),
                      probe,
                      message,
                      syncHint
                    })
                  : jsx('div', { className: 'flex h-full items-center justify-center p-6', children: jsx(EmptyState, { title: 'No provider selected', description: 'Add a provider from a preset to get started.', action: jsx(Button, { size: 'sm', variant: 'default', onClick: () => setShowPresets(true), children: 'Add provider' }) }) })
            ]
          })
        ]
      }),
      jsx(ConfirmDialog, {
        open: confirmDelete,
        onClose: () => setConfirmDelete(false),
        title: 'Delete provider ' + (payload ? payload.id : '') + '?',
        description: 'Removes its saved configuration. An installed Hermes model-provider plugin stays on disk until you remove it separately.',
        confirmLabel: 'Delete provider',
        busyLabel: 'Deleting…',
        doneLabel: 'Deleted',
        destructive: true,
        onConfirm: deleteProvider
      })
    ]
  })
}

export default {
  id: ID,
  name: 'ACP Providers',
  register(ctx) {
    CTX = ctx
    ctx.registerMany([
      {
        id: 'page',
        area: ROUTES_AREA,
        title: 'ACP Providers',
        data: { path: PATH },
        render: () => jsx(AcpProvidersPage, {})
      },
      {
        id: 'nav',
        area: SIDEBAR_NAV_AREA,
        data: { path: PATH, label: 'ACP Providers', codicon: 'plug' }
      },
      {
        id: 'open',
        area: PALETTE_AREA,
        data: {
          id: 'acp-providers.open',
          label: 'Open ACP Providers',
          keywords: ['acp', 'providers', 'muse', 'gemini', 'grok', 'opencode', 'claude', 'copilot', 'model provider'],
          run: () => host.navigate(PATH)
        }
      }
    ])
  }
}
