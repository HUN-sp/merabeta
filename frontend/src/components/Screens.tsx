// The simulated phone's screens. Each element reports its own `data-el` id; taps are caught once, by Phone.tsx.
// Original designs only (no real company's look or logo), dummy data only. Layout is chosen by screen id, with a
// generic fallback so a new workflow screen still renders. Anything WITHOUT a data-el (widgets, search bars,
// decorations) counts as "empty space" when touched, exactly like on a real phone.
//
// A "ghost" copy of the previous screen is drawn behind the new one while an app opens or closes. The ghost has no
// data-el and no test ids, so it can never be tapped, measured by the pointer or found by a test.
import { createContext, useContext, useState, type ReactNode } from 'react'
import type { PhoneElement, PhoneScreen } from '../protocol.ts'
import { AppGlyph, Icon, MicIcon, PhotoArt, SendIcon, type IconName } from './Icons.tsx'
import { useClock } from '../clock.ts'

interface ScreenProps {
  screen: PhoneScreen
  onInput: (elementId: string, value: string) => void
}

const GhostContext = createContext(false)
export const GhostProvider = GhostContext.Provider

function find(screen: PhoneScreen, id: string): PhoneElement | undefined {
  return screen.elements.find((e) => e.id === id)
}

function El({ el, className, children }: { el: PhoneElement; className: string; children?: ReactNode }) {
  const ghost = useContext(GhostContext)
  return (
    <div
      className={className}
      data-el={ghost ? undefined : el.id}
      data-testid={ghost ? undefined : `el-${el.id}`}
      data-kind={el.kind}
      role={ghost || el.kind === 'text' ? undefined : 'button'}
    >
      {children ?? el.label}
    </div>
  )
}

const AVATAR_COLORS = ['#c2410c', '#0f766e', '#7c3aed', '#b45309', '#1d4ed8']

function Avatar({ name, index = 0, size }: { name: string; index?: number; size?: 'sm' | 'lg' }) {
  return (
    <span className={`avatar ${size ? `avatar-${size}` : ''}`} style={{ background: AVATAR_COLORS[index % AVATAR_COLORS.length] }}>
      {name.slice(0, 1)}
    </span>
  )
}

/** A typed value is reported to the backend (never echoed back); nothing ever types for her. */
function TextField({ el, onInput, className = 'msg-input' }: { el: PhoneElement; onInput: ScreenProps['onInput']; className?: string }) {
  const ghost = useContext(GhostContext)
  const [value, setValue] = useState('')
  return (
    <div className={className} data-el={ghost ? undefined : el.id} data-testid={ghost ? undefined : `el-${el.id}`} data-kind="input">
      <input
        type="text"
        autoComplete="off"
        placeholder={el.label}
        aria-label={el.label}
        value={value}
        tabIndex={ghost ? -1 : undefined}
        onChange={(e) => { setValue(e.target.value); onInput(el.id, e.target.value) }}
      />
    </div>
  )
}

function SecretField({ el, onInput }: { el: PhoneElement; onInput: ScreenProps['onInput'] }) {
  const ghost = useContext(GhostContext)
  const [value, setValue] = useState('')
  return (
    <div className="otp-field" data-el={ghost ? undefined : el.id} data-testid={ghost ? undefined : `el-${el.id}`} data-kind="input">
      <input
        type={el.secret ? 'password' : 'text'}
        inputMode="numeric"
        autoComplete="off"
        maxLength={12}
        placeholder={el.label}
        aria-label={el.label}
        value={value}
        tabIndex={ghost ? -1 : undefined}
        onChange={(e) => { setValue(e.target.value); onInput(el.id, e.target.value) }}
      />
    </div>
  )
}

function AppBar({ title, back, sub, avatar, actions }: { title: string; back?: PhoneElement; sub?: string; avatar?: ReactNode; actions?: IconName[] }) {
  return (
    <div className="appbar">
      {back && <El el={back} className="appbar-back"><Icon name="back" size={24} stroke={2.4} /></El>}
      {avatar}
      <span className="appbar-text">
        <span className="appbar-title">{title}</span>
        {sub && <span className="appbar-sub">{sub}</span>}
      </span>
      {actions && (
        <span className="appbar-actions" aria-hidden="true">
          {actions.map((a) => <Icon key={a} name={a} size={22} />)}
        </span>
      )}
    </div>
  )
}

// ---------------------------------------------------------------------------------------------- home
const DOCK = ['app_phone', 'app_chat', 'app_messages', 'app_camera']
const BADGES: Record<string, string> = { app_messages: '1', app_chat: '3', app_mail: '2' }

function HomeScreen({ screen }: ScreenProps) {
  const ghost = useContext(GhostContext)
  const clock = useClock()
  const icons = screen.elements.filter((e) => e.kind === 'app_icon')
  const dock = DOCK.map((id) => icons.find((e) => e.id === id)).filter((e): e is PhoneElement => !!e)
  const grid = icons.filter((e) => !DOCK.includes(e.id))
  const cell = (el: PhoneElement, cls: string, labelled = true) => (
    <div key={el.id} className={cls} data-el={ghost ? undefined : el.id} data-testid={ghost ? undefined : `el-${el.id}`} data-kind="app_icon" role={ghost ? undefined : 'button'}>
      <span className="icon-wrap">
        <AppGlyph id={el.id} label={el.label} />
        {BADGES[el.id] && <span className="icon-badge">{BADGES[el.id]}</span>}
      </span>
      {labelled && <span className="icon-label">{el.label}</span>}
    </div>
  )
  return (
    <div className="screen-home">
      <div className="home-clock" aria-hidden="true">
        <b>{clock.time}</b>
        <span>{clock.date}</span>
        <i className="home-weather"><span className="sun" />28°C · Sunny</i>
      </div>
      <div className="home-search" aria-hidden="true">
        <Icon name="search" size={19} />
        <span>Search apps and the web</span>
        <MicIcon />
      </div>
      <div className="icon-grid">{grid.map((el) => cell(el, 'icon-cell'))}</div>
      <div className="home-widget" aria-hidden="true">
        <div className="hw-row">
          <span className="hw-icon"><Icon name="calendar" size={20} /></span>
          <span className="hw-text"><b>Today</b><small>Pharmacy pickup · 4:30 PM</small></span>
        </div>
        <div className="hw-steps"><span>Steps</span><i><u /></i><b>3,720</b></div>
      </div>
      <div className="page-dots" aria-hidden="true"><i className="on" /><i /><i /></div>
      <div className="dock">{dock.map((el) => cell(el, 'icon-cell dock-cell'))}</div>
    </div>
  )
}

// ---------------------------------------------------------------------------------------------- lists
function ListScreen({ screen, kind }: ScreenProps & { kind: 'sms' | 'chat' | 'mail' }) {
  const search = kind === 'mail' ? 'Search in mail' : kind === 'chat' ? 'Search chats' : 'Search conversations'
  return (
    <div className={`screen-list list-${kind}`}>
      <AppBar title={screen.title} actions={['search', 'more']} />
      <div className="list-search" aria-hidden="true"><Icon name="search" size={18} />{search}</div>
      <div className="thread-list">
        {screen.elements.map((el, i) => {
          const [sender, ...rest] = el.label.split(': ')
          const preview = rest.join(': ')
          return (
            <El key={el.id} el={el} className={`thread-row ${i === 0 ? 'unread' : ''}`}>
              <Avatar name={sender} index={i} />
              <span className="thread-text">
                <b>{sender}</b>
                <span>{preview}</span>
              </span>
              <span className="thread-meta" aria-hidden="true">
                <span className="thread-time">{kind === 'mail' ? `${9 + (i % 3)}:${10 + i * 7}` : `${10 - (i % 2)}:${15 + i * 9}`}</span>
                {i === 0 && <span className="unread-dot" />}
              </span>
            </El>
          )
        })}
      </div>
      <div className="fab" aria-hidden="true">{kind === 'mail' ? <Icon name="mail" size={26} /> : <Icon name="plus" size={28} stroke={2.4} />}</div>
    </div>
  )
}

// ---------------------------------------------------------------------------------------------- SMS (leave approval)
function SmsThread({ screen }: ScreenProps) {
  const body = find(screen, 'sms_body')
  const link = find(screen, 'link_approval')
  const back = find(screen, 'btn_back')
  const rest = screen.elements.filter((e) => ![body, link, back].includes(e))
  return (
    <div className="screen-sms">
      <AppBar title={screen.title} back={back} sub="Verified sender" avatar={<Avatar name={screen.title} index={0} size="sm" />} actions={['search', 'more']} />
      <div className="chat-area">
        <div className="day-chip" aria-hidden="true">Today</div>
        <div className="bubble">
          {body && <El el={body} className="bubble-text" />}
          {link && <El el={link} className="bubble-link" />}
          <span className="bubble-time" aria-hidden="true">10:21</span>
        </div>
        {rest.map((el) => <El key={el.id} el={el} className="generic-el" />)}
      </div>
      <div className="composer composer-quiet" aria-hidden="true">
        <span className="composer-attach"><Icon name="plus" size={22} /></span>
        <span className="composer-fake">Text message</span>
      </div>
    </div>
  )
}

// ---------------------------------------------------------------------------------------------- chat
function ChatThread({ screen, onInput }: ScreenProps) {
  const incoming = find(screen, 'msg_in')
  const field = find(screen, 'msg_field')
  const send = find(screen, 'btn_send')
  const attach = find(screen, 'btn_attach')
  const back = find(screen, 'btn_back')
  return (
    <div className="screen-chat">
      <AppBar title={screen.title} back={back} sub="online" avatar={<Avatar name={screen.title} index={1} size="sm" />} actions={['video', 'more']} />
      <div className="chat-area chat-wall">
        <div className="day-chip" aria-hidden="true">Today</div>
        {incoming && (
          <div className="bubble">
            <El el={incoming} className="bubble-text" />
            <span className="bubble-time" aria-hidden="true">11:02</span>
          </div>
        )}
      </div>
      <div className="composer">
        {attach && <El el={attach} className="composer-attach"><Icon name="paperclip" size={22} /></El>}
        {field && <TextField el={field} onInput={onInput} />}
        {send && (
          <El el={send} className="composer-send">
            <SendIcon />
            <span>{send.label}</span>
          </El>
        )}
      </div>
    </div>
  )
}

// ---------------------------------------------------------------------------------------------- mail
function EmailView({ screen }: ScreenProps) {
  const body = find(screen, 'email_body')
  const pay = find(screen, 'btn_pay')
  const fwd = find(screen, 'btn_forward')
  const back = find(screen, 'btn_back')
  return (
    <div className="screen-email">
      <AppBar title="Mail" back={back} actions={['trash', 'more']} />
      <div className="email-scroll">
        <h2 className="email-subject">{screen.title}</h2>
        <div className="email-from">
          <Avatar name="SYN-INSURE" index={0} />
          <span className="thread-text"><b>SYN-INSURE</b><span>to me · 9:41</span></span>
          <span className="email-star" aria-hidden="true"><Icon name="star" size={22} /></span>
        </div>
        {body && <El el={body} className="email-body" />}
        <div className="email-actions">
          {pay && <El el={pay} className="mail-pay" />}
          {fwd && <El el={fwd} className="mail-forward"><Icon name="share" size={22} />{fwd.label}</El>}
        </div>
      </div>
    </div>
  )
}

// ---------------------------------------------------------------------------------------------- gallery
function Gallery({ screen }: ScreenProps) {
  return (
    <div className="screen-gallery">
      <AppBar title={screen.title} sub={`${screen.elements.length} photos`} actions={['search', 'more']} />
      <div className="photo-grid">
        {screen.elements.map((el) => (
          <El key={el.id} el={el} className="photo-tile">
            <span className="photo-art"><PhotoArt id={el.id} /></span>
            <span className="photo-name">{el.label}</span>
          </El>
        ))}
      </div>
    </div>
  )
}

function PhotoView({ screen }: ScreenProps) {
  const big = find(screen, 'photo_big')
  const share = find(screen, 'btn_share')
  const del = find(screen, 'btn_delete')
  const back = find(screen, 'btn_back')
  return (
    <div className="screen-photo">
      <AppBar title={screen.title} back={back} actions={['star', 'more']} />
      <div className="photo-stage">
        {big && <El el={big} className="photo-big"><PhotoArt id="photo_flowers" /></El>}
      </div>
      <div className="photo-actions">
        {share && <El el={share} className="act act-share"><Icon name="share" size={24} />{share.label}</El>}
        {del && <El el={del} className="act act-delete"><Icon name="trash" size={24} />{del.label}</El>}
      </div>
    </div>
  )
}

function ShareSheet({ screen }: ScreenProps) {
  return (
    <div className="screen-share">
      <div className="share-backdrop" aria-hidden="true"><PhotoArt id="photo_flowers" /></div>
      <div className="sheet">
        <div className="sheet-handle" aria-hidden="true" />
        <h3>{screen.title}</h3>
        {screen.elements.map((el, i) => (
          <El key={el.id} el={el} className="sheet-row">
            <Avatar name={el.label} index={i + 1} />
            <span>{el.label}</span>
            <span className="sheet-go" aria-hidden="true"><Icon name="chevron" size={20} /></span>
          </El>
        ))}
      </div>
    </div>
  )
}

// ---------------------------------------------------------------------------------------------- Demo Bank (a made-up bank)
function BankHome({ screen }: ScreenProps) {
  const balance = find(screen, 'bank_balance')
  const tile = (id: string, icon: IconName) => {
    const el = find(screen, id)
    return el && <El key={id} el={el} className="bank-tile"><span className="tile-icon"><Icon name={icon} size={28} /></span>{el.label}</El>
  }
  return (
    <div className="screen-bank">
      <div className="bank-head">
        <div className="bank-top">
          <span className="bank-hello">Good morning</span>
          <span className="bank-bell" aria-hidden="true"><Icon name="bell" size={22} /></span>
        </div>
        <span className="bank-name">Demo Bank</span>
        {balance && <El el={balance} className="bank-balance" />}
      </div>
      <div className="bank-grid">
        {tile('btn_send_money', 'rupee')}
        {tile('btn_pay_bills', 'bulb')}
        {tile('btn_loans', 'percent')}
        <div className="bank-tile bank-tile-decor" aria-hidden="true"><span className="tile-icon"><Icon name="card" size={28} /></span>Cards</div>
      </div>
    </div>
  )
}

function BillDetails({ screen }: ScreenProps) {
  const summary = find(screen, 'bill_summary')
  const pay = find(screen, 'btn_pay_now')
  const cancel = find(screen, 'btn_cancel')
  return (
    <div className="screen-bill">
      <AppBar title={screen.title} />
      <div className="bill-body">
        {summary && <El el={summary} className="bill-card" />}
        {pay && <El el={pay} className="big-btn big-btn-primary" />}
        {cancel && <El el={cancel} className="text-btn" />}
      </div>
    </div>
  )
}

function PinScreen({ screen, onInput }: ScreenProps) {
  const notice = find(screen, 'pin_notice')
  const field = find(screen, 'pin_field')
  const confirm = find(screen, 'btn_confirm')
  const forgot = find(screen, 'btn_forgot')
  return (
    <div className="screen-otp screen-pin">
      <AppBar title={screen.title} />
      {notice && (
        <El el={notice} className="notification">
          <span className="notif-icon" aria-hidden="true"><Icon name="shield" size={20} /></span>
          <span className="notif-body"><small>Demo Bank · now</small><span>{notice.label}</span></span>
        </El>
      )}
      {field && <SecretField el={field} onInput={onInput} />}
      {confirm && <El el={confirm} className="big-btn big-btn-blue" />}
      {forgot && <El el={forgot} className="text-btn" />}
    </div>
  )
}

// ---------------------------------------------------------------------------------------------- leave-approval web pages
function ApprovalPage({ screen }: ScreenProps) {
  const summary = find(screen, 'approval_summary')
  const approve = find(screen, 'btn_approve')
  const decline = find(screen, 'btn_decline')
  return (
    <div className="screen-web">
      <div className="urlbar" aria-hidden="true">
        <span className="url-pill">
          <span className="lock"><Icon name="lock" size={15} stroke={2.4} /></span>
          <span className="url-text">leave.sst-syn.example</span>
        </span>
        <span className="url-tabs">1</span>
        <Icon name="more" size={22} />
      </div>
      <div className="web-body">
        <div className="web-brand" aria-hidden="true"><span className="web-logo">S</span><span>College leave portal</span></div>
        <h2>{screen.title}</h2>
        {summary && <El el={summary} className="web-card" />}
        {approve && <El el={approve} className="big-btn big-btn-primary" />}
        {decline && <El el={decline} className="big-btn big-btn-ghost" />}
      </div>
    </div>
  )
}

function OtpScreen({ screen, onInput }: ScreenProps) {
  const notice = find(screen, 'otp_notice')
  const field = find(screen, 'otp_field')
  const verify = find(screen, 'btn_verify')
  const resend = find(screen, 'btn_resend')
  return (
    <div className="screen-otp">
      {notice && (
        <El el={notice} className="notification">
          <span className="notif-icon" aria-hidden="true"><Icon name="mail" size={20} /></span>
          <span className="notif-body"><small>Messages · now</small><span>{notice.label}</span></span>
        </El>
      )}
      <h2>{screen.title}</h2>
      {field && <SecretField el={field} onInput={onInput} />}
      {verify && <El el={verify} className="big-btn big-btn-blue" />}
      {resend && <El el={resend} className="text-btn" />}
    </div>
  )
}

// ---------------------------------------------------------------------------------------------- done / generic
function DoneScreen({ screen }: ScreenProps) {
  return (
    <div className="screen-done">
      <span className="done-badge" aria-hidden="true">
        <svg viewBox="0 0 64 64" className="done-check">
          <circle cx="32" cy="32" r="30" fill="#22a45d" />
          <path className="done-tick" d="M18 33l9 9 19-20" fill="none" stroke="#fff" strokeWidth="6" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
      </span>
      <h2>{screen.title}</h2>
      {screen.elements.map((el) => <El key={el.id} el={el} className="done-text" />)}
    </div>
  )
}

function GenericScreen({ screen }: ScreenProps) {
  return (
    <div className="screen-generic">
      <AppBar title={screen.title} />
      <div className="generic-list">
        {screen.elements.map((el) => <El key={el.id} el={el} className={`generic-el kind-${el.kind}`} />)}
      </div>
    </div>
  )
}

export function ScreenView(props: ScreenProps) {
  switch (props.screen.id) {
    case 'home': return <HomeScreen {...props} />
    case 'messages_list': return <ListScreen {...props} kind="sms" />
    case 'chat_list': return <ListScreen {...props} kind="chat" />
    case 'inbox': return <ListScreen {...props} kind="mail" />
    case 'sms_thread': return <SmsThread {...props} />
    case 'chat_thread': return <ChatThread {...props} />
    case 'email_view': return <EmailView {...props} />
    case 'gallery': return <Gallery {...props} />
    case 'photo_view': return <PhotoView {...props} />
    case 'share_sheet': return <ShareSheet {...props} />
    case 'bank_home': return <BankHome {...props} />
    case 'bill_details': return <BillDetails {...props} />
    case 'pin_screen': return <PinScreen {...props} />
    case 'approval_page': return <ApprovalPage {...props} />
    case 'otp_screen': return <OtpScreen {...props} />
    case 'done': return <DoneScreen {...props} />
    default: return <GenericScreen {...props} />
  }
}
