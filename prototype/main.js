import { makeBook } from './vendor/foliate-js/view.js'

const $ = id => document.getElementById(id)
let view = $('view'), words = [], size = 20, hit = []
const times = []

const styles = () => `
  @namespace epub "http://www.idpf.org/2007/ops";
  html, body, body * { writing-mode: horizontal-tb !important; -webkit-writing-mode: horizontal-tb !important; text-combine-upright: none !important }
  html { font-size: ${size}px !important; color-scheme: light dark; background: none !important; color: light-dark(#222, #ddd) !important; max-height: none !important }
  body { background: none !important; font-size: 1rem !important }
  /* Side margins in a vertical book are gaps between lines or chapters. */
  body *:not(img) { margin-inline: 0 !important; padding-inline: 0 !important; max-height: none !important }
  p, li { line-height: 2.1 !important }
  img { max-width: 100% !important; height: auto }
  rt { font-size: .5em; user-select: none; -webkit-user-select: none }
  ${$('furi').value === 'book' ? 'ruby.gen > rt { display: none !important }' : ''}
  ${$('furi').value === 'none' ? 'rt { display: none !important }' : ''}
  [data-t] { cursor: pointer; -webkit-tap-highlight-color: transparent }
  ::highlight(hit) { background-color: light-dark(#ffdf80, #6b5310) }`

// A CSS class on the word would make Chrome lay out the whole chapter again on each tap.
const highlight = (doc, els) => {
  const { CSS, Highlight } = doc.defaultView
  CSS.highlights.set('hit', new Highlight(...els.map(el => {
    const range = doc.createRange()
    range.selectNodeContents(el)
    return range
  })))
}

const close = () => {
  $('sheet').hidden = true
  hit[0]?.ownerDocument.defaultView?.CSS.highlights.delete('hit')
  hit = []
}

const onClick = (doc, e) => {
  const el = e.target.closest('[data-t]') ?? e.target.closest('ruby')?.querySelector('[data-t]')
  close()
  if (!el) return
  hit = [...doc.querySelectorAll(`[data-t="${el.dataset.t}"]`)]
  highlight(doc, hit)
  const [surface, lemma, reading, pos] = words[el.dataset.w]
  $('word').textContent = surface
  $('reading').textContent = reading
  $('info').textContent = `${lemma} · ${pos}`
  const y = doc.defaultView.frameElement.getBoundingClientRect().top + el.getBoundingClientRect().bottom
  $('sheet').hidden = false
  $('sheet').classList.toggle('top', y > innerHeight - $('sheet').offsetHeight - 10)
  // Tap to paint: the frame after the next one starts once the sheet is on screen.
  requestAnimationFrame(() => requestAnimationFrame(() => {
    times.push(doc.defaultView.performance.now() - e.timeStamp)
    const s = [...times].sort((a, b) => a - b)
    const p = q => Math.round(s[Math.ceil(q * s.length) - 1])
    $('ms').textContent = `${Math.round(times.at(-1))} ms. ${s.length} taps: median ${p(.5)}, 95th percentile ${p(.95)}`
  }))
}

const open = async name => {
  close()
  const [book, w] = await Promise.all([makeBook(`out/${name}.epub`), fetch(`out/${name}.json`).then(r => r.json())])
  words = w
  book.dir = 'ltr' // The books say right to left, which fits only vertical text.
  const fresh = document.createElement('foliate-view')
  view.close?.()
  view.replaceWith(fresh)
  view = fresh
  await view.open(book)
  view.addEventListener('load', ({ detail: { doc, index } }) => {
    $('chapter').value = index
    doc.addEventListener('click', e => onClick(doc, e))
  })
  // foliate-js also sends relocate after a tap that does not move the page.
  let place
  view.addEventListener('relocate', ({ detail }) => {
    const now = `${view.renderer.getContents()[0]?.index}:${detail.fraction}`
    if (now !== place) close()
    place = now
  })
  view.renderer.setAttribute('flow', $('flow').value)
  view.renderer.setAttribute('max-column-count', '1')
  view.renderer.setAttribute('gap', '8%')
  view.renderer.setStyles(styles())
  $('chapter').replaceChildren(...book.sections.map((s, i) => new Option(s.id.split('/').pop().replace('.xhtml', ''), i)))
  await view.goTo(1)
  window.view = view
}

const restyle = () => { close(); view.renderer.setStyles(styles()) }
$('book').onchange = e => open(e.target.value)
$('chapter').onchange = e => view.goTo(+e.target.value)
$('flow').onchange = e => { close(); view.renderer.setAttribute('flow', e.target.value) }
$('furi').onchange = restyle
$('small').onclick = () => { size = Math.max(12, size - 2); restyle() }
$('big').onclick = () => { size = Math.min(40, size + 2); restyle() }
addEventListener('keydown', e => e.key === 'ArrowRight' ? view.next() : e.key === 'ArrowLeft' && view.prev())
open($('book').value)
