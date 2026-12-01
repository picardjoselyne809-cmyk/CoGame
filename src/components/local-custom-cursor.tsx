import { useEffect, useRef } from 'react'

type CursorProps = {
  circleSize?: number
  dotSize?: number
  circleColor?: string
  dotColor?: string
  circleBorderWidth?: number
  targetPadding?: number
  targets?: string[]
  showOnTouch?: boolean
  zIndex?: number
}

/** Original implementation, not copied from React Bits Pro. */
export default function LocalCustomCursor({
  circleSize = 30, dotSize = 4, circleColor = 'rgba(255,255,255,.65)',
  dotColor = '#fff', circleBorderWidth = 1, targetPadding = 5,
  targets = ['a', 'button', 'summary', '[data-cursor-target]'], zIndex = 10000,
}: CursorProps) {
  const ringRef = useRef<HTMLDivElement>(null)
  const dotRef = useRef<HTMLDivElement>(null)
  // Stable selector avoids re-registering global listeners on parent renders.
  const selector = targets.join(',')
  useEffect(() => {
    const ring = ringRef.current
    const dot = dotRef.current
    if (!ring || !dot) return
    const root = document.documentElement
    const finePointer = matchMedia('(any-hover: hover) and (any-pointer: fine)')
    const reduced = matchMedia('(prefers-reduced-motion: reduce)')
    let frame = 0
    let active = false
    let initialized = false
    let hovered: Element | null = null
    let mouseX = 0, mouseY = 0
    let x = 0, y = 0, width = circleSize, height = circleSize, radius = circleSize / 2

    const hide = () => {
      active = false
      initialized = false
      root.classList.remove('cg-cursor-enabled')
      ring.style.opacity = '0'
      dot.style.opacity = '0'
      cancelAnimationFrame(frame)
      frame = 0
    }
    const animate = () => {
      frame = 0
      if (!active) return
      const rect = hovered?.isConnected ? hovered.getBoundingClientRect() : null
      const target = rect ? {
        x: rect.x + rect.width / 2, y: rect.y + rect.height / 2,
        width: rect.width + targetPadding * 2, height: rect.height + targetPadding * 2,
        radius: Math.min(18, parseFloat(getComputedStyle(hovered!).borderRadius) || 6) + targetPadding,
      } : { x: mouseX, y: mouseY, width: circleSize, height: circleSize, radius: circleSize / 2 }
      if (!initialized) { x = mouseX; y = mouseY; initialized = true }
      x += (target.x - x) * .22
      y += (target.y - y) * .22
      width += (target.width - width) * .22
      height += (target.height - height) * .22
      radius += (target.radius - radius) * .22
      ring.style.transform = `translate3d(${x}px,${y}px,0) translate(-50%,-50%)`
      ring.style.width = `${width}px`
      ring.style.height = `${height}px`
      ring.style.borderRadius = `${radius}px`
      ring.dataset.morph = rect ? 'true' : 'false'
      const remaining = Math.abs(target.x - x) + Math.abs(target.y - y) + Math.abs(target.width - width) + Math.abs(target.height - height) + Math.abs(target.radius - radius)
      if (remaining > .2) frame = requestAnimationFrame(animate)
    }
    const schedule = () => { if (active && !frame) frame = requestAnimationFrame(animate) }
    const move = (event: PointerEvent) => {
      const element = event.target instanceof Element ? event.target : null
      if (event.pointerType !== 'mouse' || !finePointer.matches || reduced.matches ||
          element?.closest('input,textarea,select,[contenteditable],iframe,button:disabled,[aria-disabled="true"]')) {
        hide()
        return
      }
      mouseX = event.clientX
      mouseY = event.clientY
      hovered = element?.closest(selector) ?? null
      active = true
      root.classList.add('cg-cursor-enabled')
      dot.style.transform = `translate3d(${mouseX}px,${mouseY}px,0) translate(-50%,-50%)`
      ring.style.opacity = '1'
      dot.style.opacity = '1'
      schedule()
    }
    const press = () => { if (active) ring.dataset.pressed = 'true' }
    const release = () => { ring.dataset.pressed = 'false' }
    const visibility = () => { if (document.hidden) hide() }
    document.addEventListener('pointermove', move, { passive: true })
    root.addEventListener('pointerleave', hide)
    document.addEventListener('pointerdown', press, { passive: true })
    document.addEventListener('pointerup', release, { passive: true })
    document.addEventListener('visibilitychange', visibility)
    window.addEventListener('blur', hide)
    window.addEventListener('cogame:cursor-handoff', hide)
    window.addEventListener('scroll', schedule, true)
    window.addEventListener('resize', hide)
    finePointer.addEventListener('change', hide)
    reduced.addEventListener('change', hide)
    return () => {
      hide()
      document.removeEventListener('pointermove', move)
      root.removeEventListener('pointerleave', hide)
      document.removeEventListener('pointerdown', press)
      document.removeEventListener('pointerup', release)
      document.removeEventListener('visibilitychange', visibility)
      window.removeEventListener('blur', hide)
      window.removeEventListener('cogame:cursor-handoff', hide)
      window.removeEventListener('scroll', schedule, true)
      window.removeEventListener('resize', hide)
      finePointer.removeEventListener('change', hide)
      reduced.removeEventListener('change', hide)
    }
  }, [circleSize, selector, targetPadding])
  return <div className="cg-cursor-layer" aria-hidden="true" style={{ zIndex }}>
    <div ref={ringRef} className="cg-cursor-ring" style={{ width: circleSize, height: circleSize, borderColor: circleColor, borderWidth: circleBorderWidth }} />
    <div ref={dotRef} className="cg-cursor-dot" style={{ width: dotSize, height: dotSize, backgroundColor: dotColor }} />
  </div>
}
