import { useCallback, useEffect, useState } from 'react'

// Family setup: language pack, the words used for each relation, and the trusted contacts in the order they are called.
// The backend validates and saves it (PUT /api/setup). This screen has English labels: it is for the family member
// setting the product up, and every word spoken to Mom comes from the language pack.

interface ContactRow {
  id?: string
  name: string
  role: string
  number: string
}
interface PackInfo {
  pack_id: string
  display_name: string
  kind: string
  relation_words: Record<string, string>
}
interface SetupView {
  pack_id: string
  relation_words: Record<string, string>
  contacts: ContactRow[]
  packs: PackInfo[]
  max_contacts: number
  number_format: string
}

export function SetupScreen() {
  const [view, setView] = useState<SetupView | null>(null)
  const [packId, setPackId] = useState('')
  const [words, setWords] = useState<Record<string, string>>({})
  const [contacts, setContacts] = useState<ContactRow[]>([])
  const [errors, setErrors] = useState<string[]>([])
  const [saved, setSaved] = useState(false)

  const apply = useCallback((v: SetupView) => {
    setView(v)
    setPackId(v.pack_id)
    setWords(v.relation_words)
    setContacts(v.contacts)
  }, [])

  useEffect(() => {
    fetch('/api/setup').then((r) => r.json()).then(apply).catch(() => setErrors(['Could not reach the backend.']))
  }, [apply])

  if (!view) return <main className="setup" data-testid="setup"><p>{errors[0] ?? 'Loading…'}</p></main>

  const pack = view.packs.find((p) => p.pack_id === packId) ?? view.packs[0]
  const roles = [...Object.keys(pack.relation_words), 'other']

  const touch = () => setSaved(false)
  const update = (i: number, patch: Partial<ContactRow>) => {
    touch()
    setContacts((list) => list.map((c, j) => (j === i ? { ...c, ...patch } : c)))
  }
  const move = (i: number, by: -1 | 1) => {
    touch()
    setContacts((list) => {
      const j = i + by
      if (j < 0 || j >= list.length) return list
      const next = [...list]
      ;[next[i], next[j]] = [next[j], next[i]]
      return next
    })
  }
  const remove = (i: number) => {
    touch()
    setContacts((list) => list.filter((_, j) => j !== i))
  }
  const add = () => {
    touch()
    setContacts((list) => [...list, { name: '', role: 'other', number: '+91-90000-' }])
  }

  const save = async () => {
    setErrors([])
    setSaved(false)
    const res = await fetch('/api/setup', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ pack_id: packId, relation_words: words, contacts }),
    })
    const body: unknown = await res.json().catch(() => null)
    if (res.ok) {
      apply(body as SetupView)
      setSaved(true)
      return
    }
    const detail = (body as { detail?: unknown } | null)?.detail
    setErrors(Array.isArray(detail) ? detail.map(String) : [typeof detail === 'string' ? detail : 'Could not save.'])
  }

  const restoreDefaults = async () => {
    const res = await fetch('/api/setup', { method: 'DELETE' })
    apply((await res.json()) as SetupView)
    setErrors([])
    setSaved(false)
  }

  return (
    <main className="setup" data-testid="setup">
      <h1>Family setup</h1>
      <p className="setup-note">
        Pick the language the helper speaks, the words used for each relation, and who is called first if Mom gets stuck.
        Only synthetic numbers like <code>{view.number_format}</code> are accepted.
      </p>

      <section>
        <h2>Language</h2>
        <select data-testid="setup-pack" value={packId} onChange={(e) => { touch(); setPackId(e.target.value); setWords({}) }}>
          {view.packs.map((p) => <option key={p.pack_id} value={p.pack_id}>{p.display_name}</option>)}
        </select>
        <span className="setup-kind">{pack.kind === 'dialect' ? 'Local dialect: borrows the nearest supported languages' : 'Supported language'}</span>
      </section>

      <section>
        <h2>Relation words</h2>
        <p className="setup-note">Leave a box empty to use the language pack's own word.</p>
        <div className="setup-words">
          {Object.entries(pack.relation_words).map(([key, fallback]) => (
            <label key={key}>
              <span>{key.replace('_', ' ')}</span>
              <input
                data-testid={`setup-word-${key}`}
                value={words[key] ?? ''}
                placeholder={fallback}
                onChange={(e) => { touch(); setWords((w) => ({ ...w, [key]: e.target.value })) }}
              />
            </label>
          ))}
        </div>
      </section>

      <section>
        <h2>Trusted contacts, in calling order</h2>
        <ol className="setup-contacts" data-testid="setup-contacts">
          {contacts.map((c, i) => (
            <li key={c.id ?? `new-${i}`} data-testid={`setup-contact-${i}`}>
              <span className="setup-rank">{i + 1}</span>
              <input aria-label={`Name ${i + 1}`} data-testid={`setup-name-${i}`} value={c.name} placeholder="Name" onChange={(e) => update(i, { name: e.target.value })} />
              <select aria-label={`Relation ${i + 1}`} data-testid={`setup-role-${i}`} value={c.role} onChange={(e) => update(i, { role: e.target.value })}>
                {roles.map((r) => <option key={r} value={r}>{r.replace('_', ' ')}</option>)}
              </select>
              <input aria-label={`Number ${i + 1}`} data-testid={`setup-number-${i}`} value={c.number} placeholder={view.number_format} onChange={(e) => update(i, { number: e.target.value })} />
              <button type="button" aria-label={`Move ${c.name || 'contact'} up`} data-testid={`setup-up-${i}`} disabled={i === 0} onClick={() => move(i, -1)}>↑</button>
              <button type="button" aria-label={`Move ${c.name || 'contact'} down`} data-testid={`setup-down-${i}`} disabled={i === contacts.length - 1} onClick={() => move(i, 1)}>↓</button>
              <button type="button" aria-label={`Remove ${c.name || 'contact'}`} data-testid={`setup-remove-${i}`} onClick={() => remove(i)}>Remove</button>
            </li>
          ))}
        </ol>
        <button type="button" data-testid="setup-add" disabled={contacts.length >= view.max_contacts} onClick={add}>Add a contact</button>
      </section>

      {errors.length > 0 && (
        <ul className="setup-errors" role="alert" data-testid="setup-errors">
          {errors.map((e) => <li key={e}>{e}</li>)}
        </ul>
      )}
      {saved && <p className="setup-saved" role="status" data-testid="setup-saved">Saved by the backend.</p>}

      <div className="setup-actions">
        <button type="button" className="primary" data-testid="setup-save" onClick={() => void save()}>Save</button>
        <button type="button" data-testid="setup-defaults" onClick={() => void restoreDefaults()}>Restore defaults</button>
        <a href="/" data-testid="setup-open-demo">Open the demo</a>
      </div>
    </main>
  )
}
