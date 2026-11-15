import { useEffect, useState } from 'react'

interface Scenario {
  workflow_id: string
  title: string
  high_risk: boolean
  real_ready: boolean
}

// "What does Mom want help with today?" One list from the backend; choosing one starts that story on a new session.
export function ScenarioPicker({ value, onChange }: { value: string; onChange: (id: string) => void }) {
  const [items, setItems] = useState<Scenario[]>([])
  useEffect(() => {
    let alive = true
    fetch('/api/workflows').then((r) => r.json()).then((list: Scenario[]) => { if (alive) setItems(list) }).catch(() => {})
    return () => { alive = false }
  }, [])
  if (items.length === 0) return null
  return (
    <label className="scenario-picker">
      <span>Task</span>
      <select data-testid="scenario-select" value={value} onChange={(e) => onChange(e.target.value)}>
        {items.map((w) => (
          <option key={w.workflow_id} value={w.workflow_id}>{w.title}</option>
        ))}
      </select>
    </label>
  )
}
