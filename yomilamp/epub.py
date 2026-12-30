"""Read an EPUB, and write a copy whose chapters can be split into parts."""
import html
import io
import posixpath
import re
import zipfile
from dataclasses import dataclass
from urllib.parse import quote, unquote

from lxml import etree

XHTML, OPF = "http://www.w3.org/1999/xhtml", "http://www.idpf.org/2007/opf"
DC, ENC = "http://purl.org/dc/elements/1.1/", "http://www.w3.org/2001/04/xmlenc#"
X = "{%s}" % XHTML
NS = {"o": OPF, "d": DC, "e": ENC}
FONT_ALGORITHMS = {"http://www.idpf.org/2008/embedding", "http://ns.adobe.com/pdf/enc#RC"}
COVER_TYPES = {"image/jpeg", "image/png", "image/gif", "image/webp"}  # an SVG could contain scripts
MAX_UNPACKED = 1 << 30


class BadBook(ValueError):
    """The file cannot be imported. The message is for the reader."""


def parse_xml(data: bytes) -> etree._Element:
    # Old books use names such as &nbsp; that only an external DTD defines.
    data = re.sub(rb"&(?!(?:amp|lt|gt|quot|apos);)([A-Za-z]\w*;)",
                  lambda m: (html.entities.html5.get(m[1].decode()) or m[0].decode()).encode("ascii", "xmlcharrefreplace"), data)
    parser = etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False, recover=True, huge_tree=True)
    root = etree.fromstring(data, parser)
    if root is None:
        raise BadBook("A file inside the book is damaged.")
    return root


@dataclass
class Section:
    path: str
    root: etree._Element


class Epub:
    def __init__(self, data: bytes):
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                if sum(i.file_size for i in z.infolist()) > MAX_UNPACKED:
                    raise BadBook("The book is too large.")
                self.files = {i.filename: z.read(i) for i in z.infolist() if not i.is_dir()}
        except (zipfile.BadZipFile, RuntimeError, NotImplementedError) as e:
            raise BadBook("This file is not an EPUB, or it is damaged.") from e
        self._reject_drm()
        try:
            container = parse_xml(self.files["META-INF/container.xml"])
            self.opf_path = container.find(".//{*}rootfile").get("full-path")
            self.opf = parse_xml(self.files[self.opf_path])
            self.items = {i.get("id"): i for i in self.opf.iterfind("o:manifest/o:item", NS)}
            self.spine = self.opf.find("o:spine", NS)
            refs = list(self.spine.iterfind("o:itemref", NS))
        except (KeyError, AttributeError) as e:
            raise BadBook("This file is not a complete EPUB.") from e
        self.sections: list[Section] = []
        self._refs = []
        for ref in refs:
            item = self.items.get(ref.get("idref"))
            path = self.path_of(item) if item is not None else None
            if path in self.files:
                xhtml = item.get("media-type") == "application/xhtml+xml"
                self.sections.append(Section(path, parse_xml(self.files[path]) if xhtml else None))
                self._refs.append((ref, item))
            else:
                self.spine.remove(ref)
        if not any(s.root is not None for s in self.sections):
            raise BadBook("The book has no readable chapters.")

    def _reject_drm(self):
        drm = "META-INF/rights.xml" in self.files or "META-INF/sinf.xml" in self.files
        if enc := self.files.get("META-INF/encryption.xml"):
            methods = parse_xml(enc).iterfind(".//e:EncryptedData/e:EncryptionMethod", NS)
            drm = drm or any(m.get("Algorithm") not in FONT_ALGORITHMS for m in methods)
        if drm:
            raise BadBook("This book is protected with DRM. Yomilamp accepts only DRM-free books.")

    def path_of(self, item) -> str:
        return posixpath.normpath(posixpath.join(posixpath.dirname(self.opf_path), unquote(item.get("href", ""))))

    def _meta(self, name: str) -> str:
        return (self.opf.findtext(f"o:metadata/d:{name}", "", NS) or "").strip()

    @property
    def title(self):
        return self._meta("title") or "Untitled"

    @property
    def author(self):
        return self._meta("creator")

    @property
    def language(self):
        """Such as de. Books without a language are Japanese."""
        return re.split("[-_]", self._meta("language").lower())[0] or "ja"

    def is_nav(self, index: int) -> bool:
        return "nav" in (self._refs[index][1].get("properties") or "").split()

    def cover(self) -> tuple[str, bytes] | None:
        items = [i for i in self.items.values() if "cover-image" in (i.get("properties") or "").split()]
        if (m := self.opf.find("o:metadata/o:meta[@name='cover']", NS)) is not None:
            items.append(self.items.get(m.get("content")))
        for i in items:
            if i is not None and i.get("media-type") in COVER_TYPES and self.path_of(i) in self.files:
                return i.get("media-type"), self.files[self.path_of(i)]
        return None

    def replace(self, parts: list[list[etree._Element]]) -> None:
        """Replace each section with its parts, and point links at the part that holds their target."""
        moved = {}  # (path, element id) -> path of the part
        docs = {}
        for section, (ref, item), roots in zip(self.sections, self._refs, parts):
            if section.root is None:
                continue
            stem, ext = posixpath.splitext(section.path)
            previous = ref
            for n, root in enumerate(roots):
                path = section.path if n == 0 else f"{stem}~{n + 1}{ext}"
                docs[path] = root
                if n == 0:
                    continue
                for el in root.iter():
                    if isinstance(el.tag, str) and el.get("id"):
                        moved[section.path, el.get("id")] = path
                new = etree.SubElement(item.getparent(), f"{{{OPF}}}item", {
                    "id": f"{item.get('id')}-part{n + 1}", "media-type": "application/xhtml+xml",
                    "href": quote(posixpath.relpath(path, posixpath.dirname(self.opf_path) or "."))})
                link = etree.Element(f"{{{OPF}}}itemref", idref=new.get("id"))
                previous.addnext(link)
                previous = link
        for i in self.items.values():  # the table of contents may be outside the spine
            path = self.path_of(i)
            is_toc = "nav" in (i.get("properties") or "").split() or i.get("media-type") == "application/x-dtbncx+xml"
            if is_toc and path in self.files and path not in docs:
                docs[path] = parse_xml(self.files[path])
        for path, root in docs.items():
            if moved:
                for el in root.iter():
                    for attr in ("href", "src"):
                        if isinstance(el.tag, str) and "#" in (value := el.get(attr) or ""):
                            self._relink(el, attr, value, path, moved)
            self.files[path] = etree.tostring(root, encoding="utf-8", xml_declaration=True)
        self.files[self.opf_path] = etree.tostring(self.opf, encoding="utf-8", xml_declaration=True)

    @staticmethod
    def _relink(el, attr, value, path, moved):
        target, fragment = value.split("#", 1)
        if ":" in target:
            return
        full = posixpath.normpath(posixpath.join(posixpath.dirname(path), unquote(target))) if target else re.sub(r"~\d+(?=\.\w+$)", "", path)
        # A link inside a later part to an id in the first part also needs the file name now.
        new = moved.get((full, unquote(fragment)), full if not target else None)
        if new and (new != path or target):
            el.set(attr, quote(posixpath.relpath(new, posixpath.dirname(path) or ".")) + "#" + fragment)

    def write(self, target) -> None:
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("mimetype", self.files.get("mimetype", b"application/epub+zip"), zipfile.ZIP_STORED)
            for path, data in self.files.items():
                if path != "mimetype":
                    z.writestr(path, data)
