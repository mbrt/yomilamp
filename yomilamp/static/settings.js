// Settings belong to the device, so they stay in this browser.
export const read = (key, fallback) => {
  try { return JSON.parse(localStorage.getItem(key)) ?? fallback } catch { return fallback }
}
export const write = (key, value) => localStorage.setItem(key, JSON.stringify(value))

export const settings = { size: 20, margin: 7, flow: 'paginated', furigana: 'unknown', theme: 'auto', ...read('reader-settings', {}) }
export const saveSettings = () => write('reader-settings', settings)
export const applyTheme = () => {
  if (settings.theme === 'auto') delete document.documentElement.dataset.theme
  else document.documentElement.dataset.theme = settings.theme
}
