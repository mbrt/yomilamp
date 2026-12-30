// The word popup: reading, form breakdown, dictionary matches.
const $ = id => document.getElementById(id)
const el = (tag, text, props = {}) => Object.assign(document.createElement(tag), text == null ? {} : { textContent: text }, props)

const POS = {
  n: 'noun', pn: 'pronoun', 'adj-i': 'adjective', 'adj-ix': 'adjective', 'adj-na': 'na-adjective', 'adj-no': 'no-adjective', 'adj-t': 'taru-adjective',
  'adj-pn': 'prenominal', 'adj-f': 'prenominal', adv: 'adverb', 'adv-to': 'adverb with と', vs: 'suru verb', 'vs-i': 'suru verb', 'vs-s': 'suru verb',
  vk: 'kuru verb', vz: 'ichidan verb', vt: 'transitive', vi: 'intransitive', exp: 'expression', prt: 'particle', conj: 'conjunction', int: 'interjection',
  aux: 'auxiliary', 'aux-v': 'auxiliary verb', 'aux-adj': 'auxiliary adjective', cop: 'copula', ctr: 'counter', pref: 'prefix', suf: 'suffix',
  'n-suf': 'noun suffix', 'n-pref': 'noun prefix', num: 'number', unc: 'unclassified',
}
const GERMAN = { noun: 'noun', name: 'name', verb: 'verb', adj: 'adjective', adv: 'adverb', prep: 'preposition', pron: 'pronoun', det: 'determiner', intj: 'interjection' }
const label = p => POS[p] ?? GERMAN[p] ?? (p.startsWith('v1') ? 'ichidan verb' : p.startsWith('v5') ? 'godan verb' : /^v[24nr]/.test(p) ? 'classical verb' : p)
const MISC = { arch: 'archaic', col: 'colloquial', hum: 'humble', hon: 'honorific', pol: 'polite', derog: 'derogatory', sl: 'slang', vulg: 'vulgar', obs: 'obsolete', dated: 'dated', yoji: 'four-character idiom', id: 'idiom', 'on-mim': 'onomatopoeia', rare: 'rare', male: 'male speech', fem: 'female speech', chn: "children's language", form: 'formal', litf: 'literary' }

// --- kanji ---

let kanji = {}
const link = (text, href, props) => el('a', text, { href, target: '_blank', rel: 'noreferrer', ...props })

const showView = name => {
  for (const id of ['about-word', 'status', 'word-credit']) $(id).hidden = name !== 'word'
  for (const id of ['about-kanji', 'kanji-credit']) $(id).hidden = name !== 'kanji'
}

// The text, with a button on each kanji that has a page.
const tappable = text => [...text].map(c => kanji[c] ? el('button', c, { className: 'kanji', onclick: () => showKanji([c]) }) : c)

const story = ([text, author, votes]) => {
  const p = el('p', null, { className: 'note story', lang: 'en' })
  // Only these two tags are markup. Everything else is text that somebody wrote.
  p.append(...text.split(/(<em>.*?<\/em>|<strong>.*?<\/strong>)/).map(part => {
    const [, tag, inside] = part.match(/^<(em|strong)>(.*)<\/\1>$/) ?? []
    return tag ? el(tag, inside) : part
  }))
  const by = el('small', 'by ')
  by.append(link(author, `https://kanji.koohii.com/profile/${encodeURIComponent(author)}`), votes ? ` · ${votes} ${votes === 1 ? 'vote' : 'votes'}` : '')
  p.append(by)
  return p
}

// trail has the kanji that the reader went through. The last one is shown.
const showKanji = trail => {
  const c = trail.at(-1), k = kanji[c], up = trail.slice(0, -1)
  const top = el('div', null, { className: 'trail' })
  const back = el('button', `‹ ${up.at(-1) ?? $('word').textContent}`, { className: 'back', lang: 'ja', onclick: () => {
    if (up.length) return showKanji(up)
    showView('word')
    $('about-word').querySelector('.kanji')?.focus({ preventScroll: true })
  } })
  back.setAttribute('aria-label', `Back to ${up.at(-1) ?? $('word').textContent}`)
  top.append(back)
  if (k.strokes) top.append(el('span', `${k.strokes} ${k.strokes === 1 ? 'stroke' : 'strokes'}`, { className: 'pos' }))

  const head = el('div', null, { className: 'glyph' }), facts = el('div'), readings = el('dl')
  for (const kind of ['on', 'kun']) if (k[kind]?.length) readings.append(el('dt', kind), el('dd', k[kind].join('・'), { lang: 'ja' }))
  facts.append(el('strong', (k.m ?? [k.name ?? 'No meaning of its own']).join(', ')), readings)
  head.append(el('h2', c, { lang: 'ja' }), facts)

  const parts = el('div', null, { className: 'parts' })
  parts.append(...(k.parts ?? []).map(p => {
    const button = el(kanji[p] ? 'button' : 'span', null, kanji[p] ? { onclick: () => showKanji([...trail, p]) } : {})
    button.append(el('b', p, { lang: 'ja' }), kanji[p]?.name ?? '')
    return button
  }))

  $('about-kanji').replaceChildren(top, head, ...(k.parts ? [parts] : []), ...(k.stories ?? []).map(story),
    ...(k.stories ? [link('More stories at Kanji Koohii', `https://kanji.koohii.com/study/kanji/${c}`, { className: 'more' })] : []))
  showView('kanji')
  $('about-kanji').scrollTop = 0
  back.focus({ preventScroll: true })
}

const entry = e => {
  const div = el('div', null, { className: 'entry' })
  const heading = el('h3', null, { lang: e.r.length ? 'ja' : 'de' })
  heading.append(...(!e.r.length ? e.k : e.k.length ? tappable(`${e.k.slice(0, 3).join('・')}【${e.r.slice(0, 3).join('・')}】`) : [e.r.slice(0, 3).join('・')]))
  div.append(heading)
  if (e.h) div.append(el('div', e.h, { lang: 'de' })) // the article and the plural, or the forms of a verb
  let list, last
  const senses = more => (more ? e.s : e.s.slice(0, 4)).forEach((s, i) => {
    const pos = [...new Set(s.p.map(label))].join(', ')
    if (pos !== last) {
      div.append(el('div', pos, { className: 'pos' }), list = el('ol', null, { start: i + 1 }))
      last = pos
    }
    const notes = s.m.map(m => MISC[m]).filter(Boolean)
    list.append(el('li', (notes.length ? `(${notes.join(', ')}) ` : '') + s.g.join('; ')))
  })
  senses(false)
  if (e.s.length > 4) div.append(el('button', `${e.s.length - 4} more meanings`, { onclick: () => {
    div.querySelectorAll(':scope > :not(h3)').forEach(x => x.remove())
    last = null
    senses(true)
  } }))
  return div
}

// onSelect(from, to, ids) runs when the reader picks a longer or shorter match.
export const showWord = (word, { entries, kanji: known = {}, language }, onSelect) => {
  kanji = known
  showView('word')
  const base = word.l.replace(/^de:/, '')
  if (language === 'de') {
    $('word-credit').hidden = true
    $('german-credit').hidden = false
    $('german-credit').querySelector('a').href = `https://en.wiktionary.org/wiki/${encodeURIComponent(entries[word.m[0]?.[2][0]]?.k[0] ?? base)}#German`
  }
  $('word').replaceChildren(...tappable(word.s))
  $('reading').textContent = word.r === word.s ? '' : word.r
  $('kind').textContent = word.p + ((language === 'de' ? base !== word.s : word.f.length) ? `, from ${base}` : '')
  $('steps').replaceChildren(...word.f.map(([form, meaning]) => {
    const li = el('li')
    li.append(el('b', form, { lang: language ?? 'ja' }), ` ${meaning}`)
    return li
  }))
  const pick = n => {
    const [from, to, ids] = word.m[n]
    ;[...$('choices').children].forEach((b, i) => b.setAttribute('aria-pressed', i === n))
    $('entries').replaceChildren(...ids.map(i => entry(entries[i])))
    $('about-word').scrollTop = 0
    onSelect(from, to, ids)
  }
  $('choices').replaceChildren(...(word.m.length > 1 ? word.m.map(([, , ids], n) => {
    const e = entries[ids[0]]
    return el('button', e.k[0] ?? e.r[0], { onclick: () => pick(n) })
  }) : []))
  if (word.m.length) pick(0)
  else {
    $('entries').replaceChildren(el('p', 'Not in the dictionary. It may be a name.'))
    onSelect(0, word.s.length, [])
  }
}

const note = ([quote, text]) => {
  const p = el('p', null, { className: 'note' })
  p.append(el('b', quote), ` ${text}`)
  return p
}

// sentence is [start, end, translation, [[quote, note, start of the quote]]]. The word is at offset.
export const showSentence = (sentence, word, offset) => {
  const [, , english, notes] = sentence ?? [0, 0, null, []]
  const text = word.s.split(' … ')[0] // of a separated German verb, only the verb is at the offset
  const here = ([quote, , from]) => from == null ? quote.includes(text) : from < offset + text.length && offset < from + quote.length
  const about = notes.filter(here), others = notes.filter(n => !here(n))
  $('sentence').querySelector('summary').textContent = about.length ? 'Translation, and a note on this word' : 'Translation'
  $('translation').textContent = english ?? 'This sentence is not translated yet. You can translate the book from the library page.'
  $('notes').replaceChildren(...about.map(note))
  if (others.length) {
    const more = el('details')
    more.append(el('summary', others.length === 1 ? 'Another note on this sentence' : `${others.length} other notes on this sentence`), ...others.map(note))
    $('notes').append(more)
  }
}
