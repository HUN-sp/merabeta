import './App.css'
import './apps.css'
import './conversation.css'
import './stage.css'
import { Conversation } from './components/Conversation.tsx'
import { Phone } from './components/Phone.tsx'
import { RecordScreen } from './components/RecordScreen.tsx'
import { SetupScreen } from './components/SetupScreen.tsx'
import { Stage } from './components/Stage.tsx'
import { useState } from 'react'
import { useSession } from './useSession.ts'

// Views (?view=...):
//   (none)  the demo stage: Mom's phone in the centre, family phones beside it, order of calls on top
//   mom     Mom's phone and her helper only (the Session 3 layout)
//   setup   family setup: language pack, relation words, trusted contacts (saved by the backend)
//   record  record your reference voice and test sentences; saves .wav files for you
//   ?observe=1  watch the REAL Android phone's session (family phones ring here; Mom's screen is the real phone)
//   ?start=child  the child sends the task: Mom's phone waits until the child picks one on their (simulated) phone
// Other URL options: ?pack=hindi  ?workflow=...  ?hesitate=15 (idle seconds)  ?panel=1 (open the demo controls)  ?dev=1 (mom view)
const params = new URLSearchParams(location.search)
const view = params.get('view') ?? 'stage'

const DEFAULT_WORKFLOW = 'parent_leave_approval'
const CHILD_START = params.get('start') === 'child'

function Demo({ stage }: { stage: boolean }) {
  // Which task Mom is being helped with. Changing it starts a new session for that task (and updates the URL).
  const [workflow, setWorkflow] = useState(params.get('workflow') ?? DEFAULT_WORKFLOW)
  const pickWorkflow = (id: string) => {
    const url = new URL(location.href)
    url.searchParams.set('workflow', id)
    history.replaceState(null, '', url)
    setWorkflow(id)
  }
  const api = useSession({
    pack: params.get('pack') ?? undefined,
    workflow: CHILD_START ? undefined : workflow,
    childStart: CHILD_START,
    observe: params.get('observe') === '1',
    hesitateSeconds: Number(params.get('hesitate')) || 15,
  })
  if (stage) return <Stage api={api} panelOpen={params.get('panel') === '1'} observing={params.get('observe') === '1'} scenario={workflow} onScenario={CHILD_START ? undefined : pickWorkflow} />
  return (
    <main className="demo-stage mom-view" data-testid="stage" data-pack={api.state.packId} data-view="mom">
      <div className="stage-row">
        <section className="mom-col"><Phone api={api} /></section>
        <section className="convo-col"><Conversation api={api} dev={params.get('dev') === '1'} /></section>
      </div>
    </main>
  )
}

export default function App() {
  if (view === 'setup') return <SetupScreen />
  if (view === 'record') return <RecordScreen />
  return <Demo stage={view !== 'mom'} />
}
