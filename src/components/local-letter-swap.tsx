import type { CSSProperties } from 'react'

type LetterSwapProps = {
  children: string
  className?: string
  frontFaceClassName?: string
  backFaceClassName?: string
  staggerInterval?: number
  duration?: number
  respectReducedMotion?: boolean
}

/** Original CSS implementation; this is not the licensed React Bits source. */
export default function LocalLetterSwap({
  children, className = '', frontFaceClassName = '', backFaceClassName = '',
  staggerInterval = 0.035, duration = 0.65,
}: LetterSwapProps) {
  return (
    <span className={`letter-swap ${className}`} aria-label={children}>
      {Array.from(children).map((letter, index) => (
        <span className="letter-viewport" aria-hidden="true" key={`${index}-${letter}`}>
          <span className="letter-prism" style={{
            '--letter-delay': `${index * staggerInterval}s`,
            '--letter-duration': `${duration}s`,
          } as CSSProperties}>
            <span className={`letter-front ${frontFaceClassName}`}>{letter === ' ' ? '\u00a0' : letter}</span>
            <span className={`letter-back ${backFaceClassName}`}>{letter === ' ' ? '\u00a0' : letter}</span>
          </span>
        </span>
      ))}
    </span>
  )
}
