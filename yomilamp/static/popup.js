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
const label = p => POS[p] ?? (p.startsWith('v1') ? 'ichidan verb' : p.startsWith('v5') ? 'godan verb' : /^v[24nr]/.test(p) ? 'classical verb' : p)
const MISC = { arch: 'archaic', col: 'colloquial', hum: 'humble', hon: 'honorific', pol: 'polite', derog: 'derogatory', sl: 'slang', vulg: 'vulgar', obs: 'obsolete', dated: 'dated', yoji: 'four-character idiom', id: 'idiom', 'on-mim': 'onomatopoeia', rare: 'rare', male: 'male speech', fem: 'female speech', chn: "children's language", form: 'formal', litf: 'literary' }

const entry = e => {
  const div = el('div', null, { className: 'entry' })
  div.append(el('h3', e.k.length ? `${e.k.slice(0, 3).join('・')}【${e.r.slice(0, 3).join('・')}】` : e.r.slice(0, 3).join('・'), { lang: 'ja' }))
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
export const showWord = (word, entries, onSelect) => {
  $('word').textContent = word.s
  $('reading').textContent = word.r === word.s ? '' : word.r
  $('kind').textContent = word.p + (word.f.length ? `, from ${word.l}` : '')
  $('steps').replaceChildren(...word.f.map(([form, meaning]) => {
    const li = el('li')
    li.append(el('b', form, { lang: 'ja' }), ` ${meaning}`)
    return li
  }))
  const pick = n => {
    const [from, to, ids] = word.m[n]
    ;[...$('choices').children].forEach((b, i) => b.setAttribute('aria-pressed', i === n))
    $('entries').replaceChildren(...ids.map(i => entry(entries[i])))
    $('sheet').querySelector('.body').scrollTop = 0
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
  p.append(el('b', quote, { lang: 'ja' }), ` ${text}`)
  return p
}

// sentence is [start, end, translation, [[quote, note, start of the quote]]]. The word is at offset.
export const showSentence = (sentence, word, offset) => {
  const [, , english, notes] = sentence ?? [0, 0, null, []]
  const here = ([quote, , from]) => from == null ? quote.includes(word.s) : from < offset + word.s.length && offset < from + quote.length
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
