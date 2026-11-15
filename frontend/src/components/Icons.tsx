// Original icon art for the simulated phone and helper. Nothing here copies a real company's logo or branding.
import type { ReactNode } from 'react'

const tile = (bg: string, glyph: ReactNode) => (
  <svg viewBox="0 0 64 64" width="100%" height="100%" aria-hidden="true">
    <defs>
      <linearGradient id="tile-hl" x1="0" y1="0" x2="0" y2="1">
        <stop offset="0" stopColor="#fff" stopOpacity="0.28" />
        <stop offset="1" stopColor="#fff" stopOpacity="0" />
      </linearGradient>
      <linearGradient id={`g-${bg.replace('#', '')}`} x1="0" y1="0" x2="0" y2="1">
        <stop offset="0" stopColor={bg} />
        <stop offset="1" stopColor={bg} stopOpacity="0.82" />
      </linearGradient>
    </defs>
    <rect width="64" height="64" rx="16" fill={`url(#g-${bg.replace('#', '')})`} />
    <rect width="64" height="34" rx="16" fill="url(#tile-hl)" />
    {glyph}
  </svg>
)

const GLYPHS: Record<string, ReactNode> = {
  // handset
  app_phone: tile('#2F7DE1', (
    <path d="M22 16c-3 1-5 4-4 9 2 9 11 19 21 22 5 1 8-1 9-4l-1-5-7-3-4 3c-4-2-8-6-10-10l3-4-3-7z" fill="#fff" />
  )),
  // the green chat app: a speech bubble with three dots (decoy)
  app_chat: tile('#2FB36B', (
    <g>
      <path d="M16 20c0-3 2-5 5-5h22c3 0 5 2 5 5v16c0 3-2 5-5 5H31l-9 8v-8h-1c-3 0-5-2-5-5z" fill="#fff" />
      <circle cx="25" cy="28" r="3" fill="#2FB36B" />
      <circle cx="32" cy="28" r="3" fill="#2FB36B" />
      <circle cx="39" cy="28" r="3" fill="#2FB36B" />
    </g>
  )),
  // the SMS/Messages app: a blue envelope-bubble with text lines
  app_messages: tile('#3D4FD6', (
    <g>
      <rect x="14" y="17" width="36" height="28" rx="6" fill="#fff" />
      <path d="M17 21l15 12 15-12" fill="none" stroke="#3D4FD6" strokeWidth="3.5" strokeLinecap="round" strokeLinejoin="round" />
      <path d="M22 45l-4 7 11-7z" fill="#fff" />
    </g>
  )),
  app_camera: tile('#3A3F4A', (
    <g>
      <path d="M17 24h8l3-5h8l3 5h8c2 0 3 1 3 3v16c0 2-1 3-3 3H17c-2 0-3-1-3-3V27c0-2 1-3 3-3z" fill="#fff" />
      <circle cx="32" cy="35" r="8" fill="#3A3F4A" />
      <circle cx="32" cy="35" r="4" fill="#8FB8FF" />
    </g>
  )),
  app_gallery: tile('#F2A33A', (
    <g>
      <rect x="14" y="16" width="36" height="32" rx="6" fill="#fff" />
      <circle cx="41" cy="26" r="4" fill="#F2A33A" />
      <path d="M16 44l12-14 8 9 5-6 9 11z" fill="#E4572E" />
    </g>
  )),
  // mail: a red tile with an envelope
  app_mail: tile('#D9483B', (
    <g>
      <rect x="13" y="19" width="38" height="27" rx="5" fill="#fff" />
      <path d="M16 23l16 13 16-13" fill="none" stroke="#D9483B" strokeWidth="3.500" strokeLinecap="round" strokeLinejoin="round" />
    </g>
  )),
  // a made-up bank: a roofed building with columns and a rupee mark (no real bank's logo)
  app_bank: tile('#0E7C7B', (
    <g>
      <path d="M32 13l19 9H13z" fill="#fff" />
      <rect x="17" y="26" width="5" height="16" rx="1.500" fill="#fff" />
      <rect x="29.500" y="26" width="5" height="16" rx="1.500" fill="#fff" />
      <rect x="42" y="26" width="5" height="16" rx="1.500" fill="#fff" />
      <rect x="13" y="45" width="38" height="5" rx="2" fill="#fff" />
    </g>
  )),
  app_clock: tile('#8E5BD6', (
    <g>
      <circle cx="32" cy="32" r="17" fill="#fff" />
      <path d="M32 21v12l8 5" fill="none" stroke="#8E5BD6" strokeWidth="4" strokeLinecap="round" strokeLinejoin="round" />
    </g>
  )),
}

export function AppGlyph({ id, label }: { id: string; label: string }) {
  const glyph = GLYPHS[id]
  if (glyph) return <span className="app-glyph">{glyph}</span>
  return <span className="app-glyph app-glyph-letter" aria-hidden="true">{label.slice(0, 1)}</span>
}

export function StatusIcons() {
  return (
    <span className="status-icons" aria-hidden="true">
      <svg viewBox="0 0 20 14" width="18" height="13"><path d="M1 12.500h2.600V9.200H1zM5.600 12.500h2.600V6.800H5.600zM10.200 12.500h2.600V4.200h-2.600zM14.800 12.500h2.600V1.500h-2.600z" fill="currentColor" /></svg>
      <svg viewBox="0 0 22 16" width="18" height="13"><path d="M11 14.200l3.200-3.300a4.600 4.600 0 00-6.400 0zM5.500 8.700a8.200 8.200 0 0111 0l1.700-1.700a10.600 10.600 0 00-14.400 0zM2 5.200a13.200 13.200 0 0118 0L21.700 3.500a15.600 15.600 0 00-21.400 0z" fill="currentColor" /></svg>
      <span className="battery"><i style={{ width: '78%' }} /></span>
      <b className="battery-pct">78%</b>
    </span>
  )
}

export function NavIcons() {
  return <span className="nav-pill" aria-hidden="true" />
}

/** Small original line icons (24x24 grid, round caps). Used by the phone apps, the conversation and the family phones. */
const ICON_PATHS = {
  back: 'M15 5l-7 7 7 7',
  chevron: 'M9 5l7 7-7 7',
  search: 'M11 4a7 7 0 100 14 7 7 0 000-14zM20 20l-4-4',
  plus: 'M12 5v14M5 12h14',
  paperclip: 'M20 11l-8 8a5 5 0 01-7-7l8.500-8.500a3.500 3.500 0 015 5L10 17a2 2 0 01-3-3l7-7',
  smile: 'M12 3a9 9 0 100 18 9 9 0 000-18zM8 14s1.500 2.200 4 2.200S16 14 16 14M9 9.500h.01M15 9.500h.01',
  share: 'M4 12v7a1 1 0 001 1h14a1 1 0 001-1v-7M16 6l-4-4-4 4M12 2.500V15',
  trash: 'M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3',
  star: 'M12 3.500l2.600 5.400 5.900.8-4.300 4.200 1 5.900L12 16.900 6.800 19.800l1-5.900L3.500 9.700l5.900-.8z',
  more: 'M12 5h.01M12 12h.01M12 19h.01',
  lock: 'M7 11V8a5 5 0 0110 0v3M5.500 11h13v9.500h-13z',
  rupee: 'M7 5h10M7 9h10M7 5c5.500 0 7 2 7 4s-1.500 4-7 4l6.500 6',
  bulb: 'M9 18.500h6M10 21.500h4M12 3a6 6 0 00-3.800 10.600c.8.700 1.300 1.500 1.300 2.400h5c0-.9.500-1.700 1.300-2.400A6 6 0 0012 3z',
  percent: 'M6 18L18 6M7.500 9a1.500 1.500 0 100-.01M16.500 18a1.500 1.500 0 100-.01',
  card: 'M3 6.500h18v11H3zM3 10.500h18M7 15h4',
  check: 'M4 12.500l5 5L20 6.500',
  checks: 'M2 12.500l5 5 9-11M10 16.500l1 1 10-12',
  calendar: 'M5 6h14v14H5zM5 10.500h14M9 3.500v4M15 3.500v4',
  mute: 'M9 4a3 3 0 016 0v6a3 3 0 01-.4 1.500M5.500 11a6.500 6.500 0 009 5.800M12 17.500V21M4 4l16 16',
  keypad: 'M6 5h.01M12 5h.01M18 5h.01M6 11h.01M12 11h.01M18 11h.01M6 17h.01M12 17h.01M18 17h.01',
  video: 'M3 7h11v10H3zM14 11l7-4v10l-7-4',
  mail: 'M3 6h18v12H3zM3.500 7l8.500 6.500L20.500 7',
  image: 'M4 5h16v14H4zM4 16l5-5 4 4 3-3 4 4M15 9.500h.01',
  globe: 'M12 3a9 9 0 100 18 9 9 0 000-18zM3 12h18M12 3c3 3 3 15 0 18M12 3c-3 3-3 15 0 18',
  close: 'M6 6l12 12M18 6L6 18',
  user: 'M12 4a4 4 0 100 8 4 4 0 000-8zM4.500 20a7.500 7.500 0 0115 0',
  bell: 'M6 16V11a6 6 0 0112 0v5l1.500 2h-15zM10 21h4',
  shield: 'M12 3l7 3v5.500c0 4.500-3 8-7 9.500-4-1.500-7-5-7-9.500V6z',
  wallet: 'M4 7h15a1 1 0 011 1v10a1 1 0 01-1 1H5a1 1 0 01-1-1zM4 7l11-3v3M16 13.500h.01',
} as const
export type IconName = keyof typeof ICON_PATHS

export function Icon({ name, size = '1em', stroke = 2 }: { name: IconName; size?: string | number; stroke?: number }) {
  return (
    <svg viewBox="0 0 24 24" width={size} height={size} fill="none" stroke="currentColor" strokeWidth={stroke} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d={ICON_PATHS[name]} />
    </svg>
  )
}

/** A handset. `down` turns it for a hang-up / missed-call look. */
export function HandsetIcon({ down }: { down?: boolean }) {
  return (
    <svg viewBox="0 0 24 24" width="1em" height="1em" fill="currentColor" aria-hidden="true" style={down ? { transform: 'rotate(135deg)' } : undefined}>
      <path d="M6.600 10.800a15 15 0 006.600 6.600l2.200-2.200a1 1 0 011-.25 11 11 0 003.500.56 1 1 0 011 1V20a1 1 0 01-1 1A17 17 0 013 4a1 1 0 011-1h3.500a1 1 0 011 1c0 1.200.2 2.400.56 3.500a1 1 0 01-.25 1z" />
    </svg>
  )
}

/** The MeraBeta mark (original): a calm ring (the pointer) holding a small speech bubble. */
export function BrandMark({ size = 30 }: { size?: number }) {
  return (
    <svg viewBox="0 0 40 40" width={size} height={size} aria-hidden="true">
      <defs>
        <linearGradient id="bm-g" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#7c7bff" />
          <stop offset="1" stopColor="#4338ca" />
        </linearGradient>
      </defs>
      <rect width="40" height="40" rx="12" fill="url(#bm-g)" />
      <circle cx="20" cy="19" r="10.500" fill="none" stroke="#ff5d7d" strokeWidth="3" />
      <path d="M14.500 17.500c0-1.700 1.300-3 3-3h5c1.700 0 3 1.300 3 3v3c0 1.700-1.300 3-3 3h-3.200l-3 2.400v-2.500c-1.100-.3-1.800-1.300-1.800-2.400z" fill="#fff" />
    </svg>
  )
}

export function MicIcon() {
  return (
    <svg viewBox="0 0 24 24" width="1em" height="1em" aria-hidden="true">
      <rect x="9" y="3" width="6" height="12" rx="3" fill="currentColor" />
      <path d="M5.500 11a6.500 6.500 0 0013 0M12 17.500V21" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
    </svg>
  )
}

export function SpeakerIcon() {
  return (
    <svg viewBox="0 0 24 24" width="1em" height="1em" aria-hidden="true">
      <path d="M4 9h4l5-4v14l-5-4H4z" fill="currentColor" />
      <path d="M16 8.500a5 5 0 010 7M18.500 6a8.500 8.500 0 010 12" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
    </svg>
  )
}

export function ThinkingIcon() {
  return (
    <span className="think-dots" aria-hidden="true">
      <i /><i /><i />
    </span>
  )
}

export function FreezeIcon({ phase }: { phase: 'calling' | 'connected' | 'informed' | 'declined' }) {
  if (phase === 'connected') {
    return (
      <svg viewBox="0 0 64 64" width="100%" height="100%" aria-hidden="true">
        <circle cx="32" cy="32" r="30" fill="#2FB36B" />
        <path d="M22 18c-3 1-5 4-4 9 2 9 11 19 21 22 5 1 8-1 9-4l-1-5-7-3-4 3c-4-2-8-6-10-10l3-4-3-7z" fill="#fff" />
      </svg>
    )
  }
  if (phase === 'informed') {
    return (
      <svg viewBox="0 0 64 64" width="100%" height="100%" aria-hidden="true">
        <circle cx="32" cy="32" r="30" fill="#2F7DE1" />
        <path d="M18 24c0-3 2-5 5-5h18c3 0 5 2 5 5v12c0 3-2 5-5 5H31l-8 7v-7c-3 0-5-2-5-5z" fill="#fff" />
        <path d="M25 30l5 5 9-9" fill="none" stroke="#2F7DE1" strokeWidth="4" strokeLinecap="round" strokeLinejoin="round" />
      </svg>
    )
  }
  // calling: a soft shield with a heart, calm rather than alarming
  return (
    <svg viewBox="0 0 64 64" width="100%" height="100%" aria-hidden="true">
      <circle cx="32" cy="32" r="30" fill="#E9A23B" />
      <path d="M32 12l16 6v12c0 10-7 18-16 22-9-4-16-12-16-22V18z" fill="#fff" />
      <path d="M32 41c-6-4-9-7-9-11 0-3 2-5 5-5 2 0 3 1 4 3 1-2 2-3 4-3 3 0 5 2 5 5 0 4-3 7-9 11z" fill="#E9A23B" />
    </svg>
  )
}

// Original illustrated "photos" for the gallery (no real people or places).
export function PhotoArt({ id }: { id: string }) {
  const gid = `ph-${id}`
  let scene: ReactNode
  switch (id) {
    case 'photo_flowers':
      scene = (
        <g>
          <rect width="120" height="90" fill={`url(#${gid})`} />
          <path d="M0 70c20-8 40-4 60 0s40 6 60-2v22H0z" fill="#5FA85A" />
          {[[25, 52, '#F46A8E'], [52, 44, '#F9B233'], [80, 54, '#E24E7D'], [100, 46, '#FFFFFF']].map(([x, y, c]) => (
            <g key={String(x)}>
              <line x1={x as number} y1={(y as number) + 6} x2={x as number} y2="78" stroke="#3E8D45" strokeWidth="2.500" />
              {[0, 72, 144, 216, 288].map((a) => (
                <ellipse key={a} cx={x as number} cy={(y as number) - 7} rx="4.500" ry="7" fill={c as string} transform={`rotate(${a} ${x} ${y})`} />
              ))}
              <circle cx={x as number} cy={y as number} r="3.500" fill="#FFD34D" />
            </g>
          ))}
        </g>
      )
      break
    case 'photo_garden':
      scene = (
        <g>
          <rect width="120" height="90" fill={`url(#${gid})`} />
          <circle cx="94" cy="20" r="9" fill="#FFE27A" />
          <path d="M0 62c25-18 50-18 75-6s30 6 45-4v38H0z" fill="#79B866" />
          <path d="M0 74c30-10 60-4 120-8v24H0z" fill="#4E9A4B" />
          <rect x="30" y="40" width="5" height="26" fill="#7A5230" />
          <circle cx="32" cy="34" r="15" fill="#3F8F46" />
        </g>
      )
      break
    case 'photo_festival':
      scene = (
        <g>
          <rect width="120" height="90" fill={`url(#${gid})`} />
          {[18, 42, 66, 90].map((x) => (
            <g key={x}>
              <path d={`M${x - 11} 60h22c0 9-5 14-11 14s-11-5-11-14z`} fill="#C2652A" />
              <path d={`M${x} 40c6 6 6 13 0 18-6-5-6-12 0-18z`} fill="#FFC53D" />
              <path d={`M${x} 46c3 3 3 7 0 10-3-3-3-7 0-10z`} fill="#FF7A1A" />
            </g>
          ))}
          {[[10, 12], [100, 20], [60, 10], [32, 26], [84, 8]].map(([x, y]) => <circle key={`${x}${y}`} cx={x} cy={y} r="1.400" fill="#fff" />)}
        </g>
      )
      break
    default: // photo_food
      scene = (
        <g>
          <rect width="120" height="90" fill={`url(#${gid})`} />
          <ellipse cx="60" cy="50" rx="44" ry="30" fill="#F4F1EA" />
          <ellipse cx="60" cy="50" rx="34" ry="22" fill="#E8E1D2" />
          <circle cx="46" cy="46" r="11" fill="#E3A34B" />
          <circle cx="68" cy="52" r="9" fill="#C8562B" />
          <circle cx="62" cy="38" r="7" fill="#6FAE4F" />
        </g>
      )
  }
  const stops: Record<string, [string, string]> = {
    photo_flowers: ['#BFE6FF', '#FFF1D6'], photo_garden: ['#8EC9FF', '#DDF3FF'],
    photo_festival: ['#1B1A4A', '#3B2A6E'], photo_food: ['#F7D9A8', '#EBB36B'],
  }
  const [a, b] = stops[id] ?? stops.photo_food
  return (
    <svg viewBox="0 0 120 90" width="100%" height="100%" preserveAspectRatio="xMidYMid slice" aria-hidden="true">
      <defs>
        <linearGradient id={gid} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor={a} />
          <stop offset="1" stopColor={b} />
        </linearGradient>
      </defs>
      {scene}
    </svg>
  )
}

export function SendIcon() {
  return (
    <svg viewBox="0 0 24 24" width="1em" height="1em" aria-hidden="true">
      <path d="M3 20l18-8L3 4v6l11 2-11 2z" fill="currentColor" />
    </svg>
  )
}
