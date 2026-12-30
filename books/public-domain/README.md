# Public domain books

Each Japanese book is an EPUB and a Markdown file with its English translation and grammar notes. The German book has no translation yet. Claude made the translations. Nobody has checked them fully.

| Book | Author | Source | Translated |
| --- | --- | --- | --- |
| こころ (`kokoro`) | 夏目漱石 (1867–1916) | [Aozora Bunko, card 773](https://www.aozora.gr.jp/cards/000148/card773.html) | Chapters 一 to 四 of part 上 |
| 吾輩は猫である (`wagahai`) | 夏目漱石 (1867–1916) | [Aozora Bunko, card 789](https://www.aozora.gr.jp/cards/000148/card789.html) | Chapter 一 and the first 60 sentences of chapter 二 |
| Die Verwandlung (`verwandlung`) | Franz Kafka (1883–1924) | [Project Gutenberg, 22367](https://www.gutenberg.org/ebooks/22367) | Not yet |

To read a book, add the EPUB to the library. Then select **Translate** under the book, and import the Markdown file.

Do not replace an EPUB here. The ID of a book comes from the bytes of the file, so the translation fits only that EPUB.

## Sources

The copyright of the Japanese works has expired in Japan. The copyright of *Die Verwandlung* has expired in the USA and in countries that protect a work for 70 years after the author's death. Before you add a book or share one, check the rules of your country. A modern translation, a cover, or a recorded reading can have its own copyright.

Aozora Bunko [allows copies and other formats](https://www.aozora.gr.jp/guide/kijyunn.html) of its files for such works, and asks to keep the notes about the source. They are on the last page of each EPUB.

`verwandlung.epub` is the unchanged file of Project Gutenberg, with its license on the last pages.

The conversion of the Japanese books keeps the text and the furigana, and leaves out the indents.

- `kokoro.epub` is made from `773_ruby_5968.zip`. It also leaves out two page breaks and three notes about differences from the print edition.
- `wagahai.epub` is made from `789_ruby_5639.zip`. It also leaves out six notes about the text of the print edition and the emphasis marks of one passage. Small digits below the line, as in chemical formulas, have the normal size.
