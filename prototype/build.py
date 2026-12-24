# /// script
# requires-python = ">=3.11"
# dependencies = ["sudachipy", "sudachidict_core", "lxml"]
# ///
"""Throwaway: make annotated EPUBs for the foliate-js phone test.

Run: uv run prototype/build.py
"""
import html, json, re, sys, time, zipfile
from pathlib import Path
from lxml import etree
from sudachipy import Dictionary, SplitMode

ROOT = Path(__file__).resolve().parent
BOOKS, OUT = ROOT.parent / "books/other", ROOT / "out"
X = "{http://www.w3.org/1999/xhtml}"
KANJI = r"一-鿿㐀-䶿豈-﫿々〆\U00020000-\U0003ffff"
BLOCKS = {X + t for t in "p h1 h2 h3 h4 h5 h6 li dt dd blockquote div td th section article body br hr nav ol ul dl table tr figure".split()}
SKIP = {X + t for t in ("rt", "rp", "script", "style")}
tagger = Dictionary().tokenizer()


# --- Aozora Bunko text to EPUB ---

def aozora_epub(path, part_words=None):
    with zipfile.ZipFile(path) as z:
        text = z.read(next(n for n in z.namelist() if n.endswith(".txt"))).decode("cp932")
    title, author = text.splitlines()[:2]
    body = re.split(r"^-{20,}\s*$", text, flags=re.M)[2]
    body, colophon = re.split(r"^(?=底本：)", body, maxsplit=1, flags=re.M)
    dropped = {}

    def gaiji(m):
        if p := re.search(r"(\d)-(\d+)-(\d+)", m[0]):
            plane, row, cell = map(int, p.groups())
            raw = (b"\x8f" if plane == 2 else b"") + bytes([0xA0 + row, 0xA0 + cell])
            try:
                return raw.decode("euc_jis_2004")
            except UnicodeDecodeError:
                pass
        if p := re.search(r"U\+([0-9A-Fa-f]{4,6})", m[0]):
            return chr(int(p[1], 16))
        dropped[m[0]] = dropped.get(m[0], 0) + 1
        return "〓"

    def inline(s):
        s = html.escape(re.sub(r"※［＃[^］]*］", gaiji, s), quote=False)
        s = re.sub(r"(?P<x>[^［］]+)［＃「(?P=x)」に傍点］", r'<em class="dots">\g<x></em>', s)
        s = re.sub(r"｜([^《｜]+)《([^》]+)》", r"<ruby>\1<rt>\2</rt></ruby>", s)
        s = re.sub(rf"([{KANJI}]+|[ァ-ヶー]+|[ぁ-ん]+|[A-Za-z]+)《([^》]+)》", r"<ruby>\1<rt>\2</rt></ruby>", s)

        def note(m):
            if "字下げ" not in m[0]:
                dropped[m[0]] = dropped.get(m[0], 0) + 1
            return ""
        return re.sub(r"［＃[^］]*］", note, s)

    chapters = [("扉", [f"<h1>{title}</h1><p>{author}</p>"])]
    for line in body.splitlines():
        if h := re.search(r"［＃「([^」]+)」は[大中小]見出し］", line):
            chapters.append((h[1], [f"<h2>{html.escape(h[1])}</h2>"]))
        elif line.strip():
            chapters[-1][1].append(f"<p>{inline(line)}</p>")
    chapters.append(("底本", [f"<p>{html.escape(l)}</p>" for l in colophon.splitlines() if l.strip()]))
    if part_words:
        split = []
        for name, parts in chapters:
            size, cur = 0, []
            for p in parts:
                # About 1.75 characters per word in this novel, without the furigana.
                n = len(re.sub(r"<rt>.*?</rt>|<[^>]+>", "", p)) / 1.75
                if cur and size + n > part_words:
                    split.append((name, cur))
                    size, cur = 0, []
                cur.append(p)
                size += n
            split.append((name, cur))
        chapters = split
    if dropped and not part_words:
        print("  annotations not converted:", dropped)

    files = {"mimetype": b"application/epub+zip", "META-INF/container.xml":
        b'<?xml version="1.0"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles>'
        b'<rootfile full-path="OPS/package.opf" media-type="application/oebps-package+xml"/></rootfiles></container>',
        # Vertical on purpose, like commercial novels: the reader must override it.
        "OPS/style.css": "html{writing-mode:vertical-rl;-epub-writing-mode:vertical-rl;font-family:serif}"
                         "p{margin:0;line-height:1.8}.dots{font-style:normal;text-emphasis:sesame}".encode()}
    head = '<?xml version="1.0" encoding="utf-8"?><html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" xml:lang="ja" lang="ja"><head><title>%s</title><link rel="stylesheet" href="style.css"/></head><body>%s</body></html>'
    for i, (name, parts) in enumerate(chapters):
        files[f"OPS/c{i}.xhtml"] = (head % (name, "\n".join(parts))).encode()
    links = "".join(f'<li><a href="c{i}.xhtml">{n}</a></li>' for i, (n, _) in enumerate(chapters))
    files["OPS/nav.xhtml"] = (head % ("目次", f'<nav epub:type="toc"><ol>{links}</ol></nav>')).encode()
    r = range(len(chapters))
    files["OPS/package.opf"] = (
        '<?xml version="1.0" encoding="utf-8"?><package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="id">'
        f'<metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:identifier id="id">{path.stem}</dc:identifier><dc:title>{title}</dc:title>'
        f'<dc:creator>{author}</dc:creator><dc:language>ja</dc:language></metadata><manifest>'
        '<item id="nav" properties="nav" href="nav.xhtml" media-type="application/xhtml+xml"/><item id="css" href="style.css" media-type="text/css"/>'
        + "".join(f'<item id="c{i}" href="c{i}.xhtml" media-type="application/xhtml+xml"/>' for i in r)
        + '</manifest><spine page-progression-direction="rtl">' + "".join(f'<itemref idref="c{i}"/>' for i in r) + "</spine></package>").encode()
    return files


# --- Annotation ---

def hira(s):
    return "".join(chr(ord(c) - 96) if "ァ" <= c <= "ヶ" else c for c in s)

def furigana(surface, reading):
    """[(text, ruby or None)], or None when no furigana is needed."""
    if not re.search(f"[{KANJI}]", surface) or not reading:
        return None
    runs = re.findall(f"[{KANJI}]+|[^{KANJI}]+", surface)
    is_k = [bool(re.match(f"[{KANJI}]", r)) for r in runs]
    m = re.fullmatch("".join("(.+?)" if k else re.escape(hira(r)) for r, k in zip(runs, is_k)), reading)
    if not m:
        return [(surface, reading)]
    groups = iter(m.groups())
    return [(r, next(groups) if k else None) for r, k in zip(runs, is_k)]

def text_runs(body):
    """Yield lists of (element, 'text' or 'tail', string, inside printed ruby), one list per block."""
    run = []
    def walk(el, ruby):
        nonlocal run
        if not isinstance(el.tag, str):
            return
        if el.tag in SKIP:
            return
        ruby = ruby or el.tag == X + "ruby"
        if el.tag in BLOCKS:
            yield run
            run = []
        if el.text:
            run.append((el, "text", el.text, ruby))
        for child in el:
            yield from walk(child, ruby)
            if child.tail:
                run.append((child, "tail", child.tail, ruby))
        if el.tag in BLOCKS:
            yield run
            run = []
    yield from walk(body, False)

def tokens(text):
    pos = 0
    for part in re.findall(r"[^。]{1,10000}。?|。", text, flags=re.S):
        for m in tagger.tokenize(part, SplitMode.C):
            yield pos + m.begin(), pos + m.end(), m
        pos += len(part)
    assert pos == len(text)

def annotate(root, words):
    count = 0
    for run in [r for r in text_runs(root.find(X + "body")) if r]:
        cuts, start = [[] for _ in run], 0
        spans = []
        for _, _, s, _ in run:
            spans.append((start, start + len(s)))
            start += len(s)
        seg = 0
        for b, e, m in tokens("".join(s for _, _, s, _ in run)):
            pos = m.part_of_speech()
            if pos[0] in ("補助記号", "空白") or not m.surface().strip():
                continue
            reading = hira(m.reading_form())
            key = (m.surface(), m.dictionary_form(), reading, "・".join(p for p in pos[:2] if p != "*"))
            w = words.setdefault(key, len(words))
            while spans[seg][1] <= b:
                seg += 1
            k = seg
            while k < len(run) and spans[k][0] < e:
                s0, s1 = spans[k]
                whole = s0 <= b and e <= s1 and not run[k][3]
                if min(e, s1) > max(b, s0):
                    cuts[k].append((max(b, s0) - s0, min(e, s1) - s0, w, count, furigana(m.surface(), reading) if whole else None))
                k += 1
            count += 1
        for (el, where, s, _), cs in zip(run, cuts):
            if not cs:
                continue
            new, last = [], 0
            lead = s[:cs[0][0]]
            for i, (b, e, w, t, f) in enumerate(cs):
                sp = etree.Element(X + "span", {"data-w": str(w), "data-t": str(t)})
                if f:
                    prev = None
                    for txt, rt in f:
                        if rt:
                            prev = etree.SubElement(sp, X + "ruby", {"class": "gen"})
                            prev.text = txt
                            etree.SubElement(prev, X + "rt").text = rt
                        elif prev is None:
                            sp.text = txt
                        else:
                            prev.tail = txt
                else:
                    sp.text = s[b:e]
                sp.tail = s[e:cs[i + 1][0] if i + 1 < len(cs) else len(s)]
                new.append(sp)
            if where == "text":
                el.text, parent, at = lead, el, 0
            else:
                el.tail, parent = lead, el.getparent()
                at = parent.index(el) + 1
            for j, sp in enumerate(new):
                parent.insert(at + j, sp)
    return count

def printed(root):
    """Base text and printed ruby, without anything we generated."""
    ruby = ["".join(r.itertext()) for r in root.iter(X + "ruby") if r.get("class") != "gen"]
    text = "".join(t for t in root.find(X + "body").xpath(".//text()")
                   if not (t.getparent().tag == X + "rt" and t.is_text and t.getparent().getparent().get("class") == "gen"))
    return ruby, text

def build(name, files):
    t0, words, total, rubies = time.time(), {}, 0, 0
    parser = etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False)
    sizes = {}
    for fn in [f for f in files if f.endswith(".xhtml")]:
        root = etree.fromstring(files[fn], parser)
        before = printed(root)
        n = annotate(root, words)
        assert printed(root) == before, f"printed text changed in {fn}"
        rubies += len(before[0]); total += n; sizes[fn] = n
        files[fn] = etree.tostring(root, encoding="utf-8", xml_declaration=True)
    with zipfile.ZipFile(OUT / f"{name}.epub", "w", zipfile.ZIP_DEFLATED) as z:
        for fn, data in files.items():
            z.writestr(fn, data, zipfile.ZIP_STORED if fn == "mimetype" else zipfile.ZIP_DEFLATED)
    (OUT / f"{name}.json").write_text(json.dumps(list(words), ensure_ascii=False))
    print(f"{name}: {total} words, {len(words)} distinct, {rubies} printed ruby unchanged, "
          f"largest chapter {max(sizes.values())} words, {time.time() - t0:.1f} s")

OUT.mkdir(exist_ok=True)
with zipfile.ZipFile(BOOKS / "kusamakura.epub") as z:
    build("kusamakura", {n: z.read(n) for n in z.namelist() if not n.endswith(".mp3")})
build("wagahai", aozora_epub(BOOKS / "wagahai_ruby.zip"))
if "--sizes" in sys.argv:
    for n in (8000, 4000, 2000, 1000):
        build(f"wagahai-{n}", aozora_epub(BOOKS / "wagahai_ruby.zip", n))
