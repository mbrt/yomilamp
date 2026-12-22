const ROUND = new URLSearchParams(location.search).get('round') ?? 'round-1'
const items = await fetch(`compare/${ROUND}/blind.json`).then(r => r.json())
const KEY = ROUND === 'round-1' ? 'yomilamp-compare' : `yomilamp-compare-${ROUND}`
const saved = await fetch(`compare/${ROUND}/judgement.json`).then(r => r.ok ? r.json() : null)
const ticks = new Set(JSON.parse(localStorage.getItem(KEY) ?? 'null') ?? saved?.ticks ?? [])
const el = (tag, text, cls) => { const e = document.createElement(tag); if (text) e.textContent = text; if (cls) e.className = cls; return e }
const checks = [['t', 'Translation has an error that changes the meaning'], ['n', 'A note is wrong or not useful'], ['m', 'A useful note is missing']]
const count = () => { document.getElementById('count').textContent = `${ticks.size} problems ticked.` }

items.forEach((it, n) => {
  const art = el('article')
  art.append(el('strong', `${n + 1} of ${items.length}`), el('p', it.before, 'before'), el('p', it.ja, 'ja'))
  const row = el('div', '', 'row')
  it.answers.forEach((a, k) => {
    const s = el('section'), ul = el('ul')
    s.append(el('h3', 'ABC'[k]), el('p', a.translation))
    a.notes.forEach(x => { const li = el('li'); li.append(el('b', x.quote), ` ${x.note}`); ul.append(li) })
    if (!a.notes.length) ul.append(el('li', 'No note'))
    s.append(ul)
    checks.forEach(([c, text]) => {
      if (c === 'n' && !a.notes.length) return
      const id = `${it.id}:${a.model}:${c}`, box = el('input'), lab = el('label')
      box.type = 'checkbox'; box.checked = ticks.has(id)
      box.onchange = () => { box.checked ? ticks.add(id) : ticks.delete(id); localStorage.setItem(KEY, JSON.stringify([...ticks])); count() }
      lab.append(box, ` ${text}`); s.append(lab)
    })
    row.append(s)
  })
  art.append(row); document.getElementById('list').append(art)
})
count()
document.getElementById('save').onclick = async () => {
  const status = document.getElementById('status')
  const r = await fetch(`save/${ROUND}`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify([...ticks].sort()) }).catch(() => null)
  status.textContent = r?.ok ? `Saved to prototype/compare/${ROUND}/judgement.json` : 'Not saved. Is the local server running?'
}
document.getElementById('show').onclick = () => {
  const t = el('table'), head = el('tr')
  ;['Model', 'Translations without a serious error', 'Sentences with a bad note', 'Sentences missing a note'].forEach(h => head.append(el('th', h)))
  t.append(head)
  for (const m of ['opus', 'sonnet', 'haiku']) {
    const c = k => items.filter(i => ticks.has(`${i.id}:${m}:${k}`)).length, r = el('tr')
    ;[m, `${items.length - c('t')} of ${items.length}`, c('n'), c('m')].forEach(v => r.append(el('td', String(v))))
    t.append(r)
  }
  document.getElementById('result').replaceChildren(t)
}
