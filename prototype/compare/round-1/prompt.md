Translate consecutive sentences from the Japanese novel 吾輩は猫である by Natsume Sōseki into English, and add grammar notes for a learner. The narrator is a nameless cat.

Input: `input.txt` has numbered sentences, with text before and after them for context only.

Translation:
- Translate each numbered sentence on its own line of output. Do not merge or skip sentences.
- Be faithful and natural. The reader uses the translation to understand the Japanese sentence, so do not embellish.
- Spell a character's name the same way every time.

Notes, for a reader at about JLPT N3:
- Many sentences need no note. Write a note only when the form or the word choice carries a meaning that the translation and a dictionary entry do not show.
- Explain grammar from about N3 upward, nuance, word choice, and literary forms. Skip basic forms such as the て-form and the plain passive.
- Write one to three sentences in English. Explain why the form or word is used here, not only what it is called.
- `quote` must be copied exactly from the sentence, and be as short as possible.

Output: a JSON array with one object per numbered sentence, in order:
{"id": 1, "translation": "...", "notes": [{"quote": "...", "note": "..."}]}
Use an empty list when there is no note.
