import CustomCursor from './custom-cursor'
import { useEffect, useState } from 'react'
import './cursor.css'

const targets = ['a', 'button:not(:disabled)', 'summary', '[data-cursor-target]']
export default function SiteCursor() {
  const [enabled, setEnabled] = useState(false)
  const [insideDocument, setInsideDocument] = useState(true)
  useEffect(() => {
    const media = matchMedia('(hover: hover) and (pointer: fine) and (prefers-reduced-motion: no-preference)')
    const sync = () => setEnabled(media.matches)
    sync()
    media.addEventListener('change', sync)
    return () => media.removeEventListener('change', sync)
  }, [])
  useEffect(() => {
    const resume = () => {
      setInsideDocument(true)
      // The evidence tool has its own cursor. Suspend the parent instance so it
      // cannot remain painted over the frame while this document owns input.
      if (window.parent !== window) {
        try { window.parent.dispatchEvent(new Event('cogame:cursor-handoff')) } catch { /* Cross-origin frames keep independent pointers. */ }
      }
    }
    const suspend = () => setInsideDocument(false)
    document.addEventListener('pointermove', resume, { passive: true })
    window.addEventListener('cogame:cursor-handoff', suspend)
    return () => {
      document.removeEventListener('pointermove', resume)
      window.removeEventListener('cogame:cursor-handoff', suspend)
    }
  }, [])
  if (!enabled) return null
  return <div className="cg-cursor-host" style={{ visibility: insideDocument ? 'visible' : 'hidden' }}><CustomCursor circleSize={30} dotSize={4} circleBorderWidth={1}
    circleColor="rgba(255,255,255,.65)" dotColor="#ffffff"
    targetPadding={5} targets={targets} showOnTouch={false} zIndex={10000} /></div>
}
