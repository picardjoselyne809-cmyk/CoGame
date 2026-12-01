import { useEffect, useState, type CSSProperties } from 'react'

type Props = {
  text: string
  completions: string[]
  as?: 'span'
  className?: string
  style?: CSSProperties
  textColor?: string
  accentColor?: string
  fontFamily?: string
  fontWeight?: number
  lineHeight?: number
  letterSpacing?: number
  align?: 'left'
  ghostOpacity?: number
  typeSpeed?: number
  streamSpeed?: number
  thinkDelay?: number
  acceptDelay?: number
  streamBy?: 'char'
  hint?: boolean
  loop?: boolean
  pauseOnHover?: boolean
  clickToAccept?: boolean
  paused?: boolean
}

/** Original one-shot ghost completion. No model request or generated claims. */
export default function LocalGhostType({ text, completions, className = '', style, paused = false,
  typeSpeed = 65, streamSpeed = 80, thinkDelay = 250, acceptDelay = 420, ghostOpacity = .26,
}: Props) {
  const [elapsed, setElapsed] = useState(0)
  const [reduced, setReduced] = useState(() => matchMedia('(prefers-reduced-motion: reduce)').matches)
  const ending = completions[0] || ''
  const prefix = Array.from(text), suffix = Array.from(ending)
  const prefixTime = prefix.length * typeSpeed
  const streamStart = prefixTime + thinkDelay
  const streamEnd = streamStart + suffix.length * streamSpeed
  const finish = streamEnd + acceptDelay
  useEffect(() => {
    const media = matchMedia('(prefers-reduced-motion: reduce)')
    const sync = () => setReduced(media.matches)
    media.addEventListener('change', sync)
    return () => media.removeEventListener('change', sync)
  }, [])
  useEffect(() => {
    if (paused || reduced) return
    const start = performance.now()
    const timer = setInterval(() => {
      const time = performance.now() - start
      setElapsed(Math.min(time, finish))
      if (time >= finish) clearInterval(timer)
    }, 32)
    return () => clearInterval(timer)
  }, [paused, reduced, finish])
  const done = reduced || elapsed >= finish
  const typed = done ? prefix.length : Math.floor(elapsed / typeSpeed)
  const streamed = done ? suffix.length : Math.max(0, Math.floor((elapsed - streamStart) / streamSpeed))
  return <span className={`cg-ghost ${className}`} style={style} data-phase={done ? 'complete' : elapsed < streamStart ? 'typing' : 'suggesting'} aria-label={text + ending}>
    <span className="ghost-reserve" aria-hidden="true">{text + ending}</span>
    <span className="ghost-ink" aria-hidden="true">
      <span>{prefix.slice(0, typed).join('')}</span>
      <span className="ghost-pending" style={{ opacity: ghostOpacity }}>{prefix.slice(typed).join('')}</span>
      <span className={done ? 'ghost-accepted' : 'ghost-suggestion'} style={{ opacity: done ? 1 : ghostOpacity }}>{suffix.slice(0, streamed).join('')}</span>
      <span className="ghost-pending" style={{ opacity: ghostOpacity * .4 }}>{suffix.slice(streamed).join('')}</span>
    </span>
  </span>
}
