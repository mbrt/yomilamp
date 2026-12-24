# Public domain books

Each book is an EPUB in Japanese and a Markdown file with its English translation and grammar notes. Claude made the translations. Nobody has checked them fully.

| Book | Author | Source | Translated |
| --- | --- | --- | --- |
| こころ (`kokoro`) | 夏目漱石 (1867–1916) | [Aozora Bunko, card 773](https://www.aozora.gr.jp/cards/000148/card773.html) | Chapters 一 to 四 of part 上 |
| 吾輩は猫である (`wagahai`) | 夏目漱石 (1867–1916) | [Aozora Bunko, card 789](https://www.aozora.gr.jp/cards/000148/card789.html) | The first 200 sentences, in chapter 一, and 90 sentences of chapter 五 from the [model comparison](../../prototype/compare/round-1) |

To read a book, add the EPUB to the library. Then select **Translate** under the book, and import the Markdown file.

Do not replace an EPUB here. The ID of a book comes from the bytes of the file, so the translation fits only that EPUB.

## Sources

The copyright of these works has expired in Japan. Before you add a book or share one, check the rules of your country. A modern translation, a cover, or a recorded reading can have its own copyright.

Aozora Bunko [allows copies and other formats](https://www.aozora.gr.jp/guide/kijyunn.html) of its files for such works, and asks to keep the notes about the source. They are on the last page of each EPUB.

The conversion keeps the text and the furigana, and leaves out the indents.

- `kokoro.epub` is made from `773_ruby_5968.zip`. It also leaves out two page breaks and three notes about differences from the print edition.
- `wagahai.epub` is made from `789_ruby_5639.zip`. It also leaves out six notes about the text of the print edition and the emphasis marks of one passage. Small digits below the line, as in chemical formulas, have the normal size.
