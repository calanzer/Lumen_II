import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'

import App from '@/App'
import '@/index.css'

// Colour identity preview: ?theme=iris|plum|forest, remembered until ?theme=default.
const THEMES = ['iris', 'plum', 'forest']
const asked = new URLSearchParams(window.location.search).get('theme')
if (asked) {
  if (THEMES.includes(asked)) localStorage.setItem('lumen-theme', asked)
  else localStorage.removeItem('lumen-theme')
}
const theme = localStorage.getItem('lumen-theme')
if (theme && THEMES.includes(theme)) document.documentElement.dataset.theme = theme

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
