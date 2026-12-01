import { useEffect, useState } from 'react'
import { createPortal } from 'react-dom'
import GhostType from './components/ghost-type'

type Heading = { element: HTMLElement; text: string; panel: number | null }
const fonts = 'KaiTi, STKaiti, "Kaiti SC", 楷体, serif'

export function collectHeadings(): Heading[] {
  return [...document.querySelectorAll<HTMLElement>('.workbench-shell > header h1, .workspace > h2, .block-heading h3')].map(element => {
    const text = element.textContent || ''
    element.setAttribute('aria-label', text)
    element.replaceChildren()
    const panel = element.closest('.workspace')
    return { element, text, panel: panel ? Number(panel.id.replace('area', '')) : null }
  })
}

export default function WorkbenchEnhancements({ headings }: { headings: Heading[] }) {
  const [visit, setVisit] = useState(0)
  const [active, setActive] = useState(() => Number(document.querySelector('.workspace:not([hidden])')?.id.replace('area', '') || 0))
  const [reduced, setReduced] = useState(() => matchMedia('(prefers-reduced-motion: reduce)').matches)
  useEffect(() => {
    const change = (event: Event) => { setActive((event as CustomEvent<{ index: number }>).detail.index); setVisit(value => value + 1) }
    const media = matchMedia('(prefers-reduced-motion: reduce)')
    const sync = () => setReduced(media.matches)
    document.addEventListener('cogame-panel', change)
    media.addEventListener('change', sync)
    return () => { document.removeEventListener('cogame-panel', change); media.removeEventListener('change', sync) }
  }, [])
  return headings.map(({ element, text, panel }, index) => {
    const letters = Array.from(text)
    const split = Math.max(1, Math.floor(letters.length / 2))
    return createPortal(reduced ? text : <GhostType
      key={panel === null ? 'main' : `${panel}-${visit}`}
      as="span" text={letters.slice(0, split).join('')} completions={[letters.slice(split).join('')]}
      className="workbench-ghost" fontFamily={fonts} fontWeight={400} lineHeight={1.35} letterSpacing={0}
      style={{ fontSize: 'inherit', display: 'inline' }} align="left" accentColor="#d8d8d8"
      ghostOpacity={.26} typeSpeed={65} streamSpeed={80} thinkDelay={250} acceptDelay={420}
      streamBy="char" hint={false} loop={false} pauseOnHover={false} clickToAccept={false}
      paused={panel !== null && panel !== active}
    />, element, String(index))
  })
}

/** Retain the actual request promise, including rejects, while marking its card. */
export function attachActivityFeedback() {
  const pending = new WeakMap<HTMLElement, number>()
  for (const button of document.querySelectorAll<HTMLButtonElement>('button')) {
    const handler = button.onclick
    if (!handler || button.dataset.area !== undefined) continue
    button.onclick = function (event) {
      const block = button.closest<HTMLElement>('.work-block, body > section, main > section')
      if (!block) return handler.call(this, event)
      const count = (pending.get(block) || 0) + 1
      pending.set(block, count)
      block.dataset.busy = 'true'
      block.setAttribute('aria-busy', 'true')
      const finish = () => {
        const remaining = Math.max(0, (pending.get(block) || 1) - 1)
        pending.set(block, remaining)
        block.dataset.busy = String(remaining > 0)
        block.setAttribute('aria-busy', String(remaining > 0))
      }
      try {
        const result = handler.call(this, event)
        if (result && typeof result.then === 'function') return Promise.resolve(result).finally(finish)
        finish()
        return result
      } catch (error) { finish(); throw error }
    }
  }
}
