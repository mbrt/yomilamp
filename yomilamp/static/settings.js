// Settings belong to the device, so they stay in this browser.
export const read = (key, fallback) => {
  try { return JSON.parse(localStorage.getItem(key)) ?? fallback } catch { return fallback }
}
export const write = (key, value) => localStorage.setItem(key, JSON.stringify(value))

const { size, ...saved } = read('reader-settings', {})
// Older versions saved their default of 20 as "size", even when the reader never chose it.
if (size && size !== 20) saved.textSize ??= size
export const settings = { textSize: 24, margin: 7, flow: 'paginated', furigana: 'unknown', theme: 'auto', ...saved }
export const saveSettings = () => write('reader-settings', settings)
export const applyTheme = () => {
  if (settings.theme === 'auto') delete document.documentElement.dataset.theme
  else document.documentElement.dataset.theme = settings.theme
}
