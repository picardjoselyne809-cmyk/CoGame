import { createRoot } from 'react-dom/client'
import SiteCursor from './components/SiteCursor'
import WorkbenchEnhancements, { attachActivityFeedback, collectHeadings } from './WorkbenchEnhancements'
import './legacy.css'

// A small React island for the existing HTML tools, including the evidence frame.
const mount = document.createElement('div')
if (window.self !== window.top) document.documentElement.dataset.embedded = 'true'
mount.id = 'cogame-cursor-root'
document.body.append(mount)
attachActivityFeedback()
const headings = collectHeadings()
createRoot(mount).render(<><SiteCursor /><WorkbenchEnhancements headings={headings} /></>)
