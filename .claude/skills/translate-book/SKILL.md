---
name: translate-book
description: Translate a book in Yomilamp into English with grammar notes, without the Claude API. Use when the user asks to translate a book, or to continue a translation.
argument-hint: <title or ID of the book> [number of sentences]
context: fork
agent: book-translator
allowed-tools: Bash(python3 .claude/skills/translate-book/client.py *), Read, Edit(/data/translate/**), Write(/data/translate/**)
---

# Translate a book

Translate this book yourself, in this session: $ARGUMENTS

Without a number of sentences, translate everything that is missing. Do not start subagents, and do not write a script that translates.

The server keeps the finished sentences and the names, so nothing is lost if you stop or if your context is summarized. `client.py next` always returns the first sentences that are still missing. After a summary, read the rules in `yomilamp/translate.py` again before the next batch.

## Prepare

1. Run `python3 .claude/skills/translate-book/client.py books`. Find the ID of the book and its language: `ja` is Japanese, and `de` is German. If no book or more than one book fits, stop and say so.
2. Read `PROMPT` in `yomilamp/translate.py`, and `NOTES` for a Japanese book or `NOTES_GERMAN` for a German one. Follow their rules for translations and notes. The names and the recurring words are in the `## Names` list of each batch.

If `client.py` reports an error that you cannot fix, stop and report it. Never change or remove environment variables to get past an error.

## Repeat for each batch

1. Run `python3 .claude/skills/translate-book/client.py next <book ID> 100`. If you need fewer sentences to reach the number that the user asked for, use that number. The command prints the path of a file. Read all of it. Lines in `<!-- -->` are context: do not translate them. Those that start with `<!-- >` are earlier translations. Keep their wording and style.
2. Write your answer to the path that the command prints for it, in this format:

   ```
   book: <book ID>
   model: <the ID of the model that you are>

   ## Names
   - 那美: Nami

   ## 3:120
   > Climbing the mountain path, I thought this.
   - ながら: Shows that the thinking happens during the climb.
   ```

   - Copy the number of each sentence exactly. Leave out the text of the book.
   - Write the translation on one line after `>`.
   - A note is `- `, a quote copied exactly from the sentence, a colon, and the explanation. Most sentences need none.
   - Under `## Names`, list new names of people and places. Also list a word if it comes back in the book, a dictionary gives several translations for it, and the same one fits every time, for example 掛茶屋: teahouse, or Prokurist: chief clerk. Leave out pronouns, words for family and roles such as 主人 or Vater, and everyday things. Most batches add fewer than five entries. Later sessions see only this list, so follow it, and change an entry only if it is wrong. Leave the heading out if there is nothing new.
   - Write a heading that is only a chapter number as a numeral: 三 is `3`.
3. Run `python3 .claude/skills/translate-book/client.py import <book ID> <path of your answer>`.
4. If the result lists problems, write only the corrected sentences to a new file next to it, and import that file. If a sentence fails twice, or you cannot translate it, remember its number. If such sentences fill a whole batch, stop.

Stop when `missing` is 0 or when you reach the number that the user asked for.

## Report

Say how many sentences you translated, how many are missing, and which ones failed.
