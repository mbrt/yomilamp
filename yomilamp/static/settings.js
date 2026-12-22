// Settings and positions stay in this browser until the server stores them (build step 3).
const read = (key, fallback) => {
  try { return JSON.parse(localStorage.getItem(key)) ?? fallback } catch { return fallback }
}
const write = (key, value) => localStorage.setItem(key, JSON.stringify(value))

export const settings = { size: 20, margin: 7, flow: 'paginated', furigana: 'all', theme: 'auto', ...read('settings', {}) }
export const saveSettings = () => write('settings', settings)
export const applyTheme = () => {
  if (settings.theme === 'auto') delete document.documentElement.dataset.theme
  else document.documentElement.dataset.theme = settings.theme
}

// A position is { section, offset, fraction, time }. Section and offset refer to the original book.
export const getPosition = book => read(`position:${book}`, null)
export const setPosition = (book, position) => write(`position:${book}`, { ...position, time: Date.now() })
export const forgetPosition = book => localStorage.removeItem(`position:${book}`)
