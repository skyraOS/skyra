"""Read-only snapshot tools. Return data, never summaries or task-specific selections."""
import datetime
import json
from pathlib import Path
import re
import subprocess
import xml.etree.ElementTree as ET
import zipfile

PAGE = 12000
MAX_MEMBER = 32 * 1024 * 1024


def redact(text):
    text = re.sub(r"-----BEGIN [^-]*PRIVATE KEY-----.*?-----END [^-]*PRIVATE KEY-----", "[PRIVATE KEY REDACTED]", text, flags=re.S)
    text = re.sub(r"\b(?:sk-[A-Za-z0-9_-]{20,}|AKIA[A-Z0-9]{16}|gh[pousr]_[A-Za-z0-9]{20,})\b", "[TOKEN REDACTED]", text)
    return re.sub(r"(?im)(\s*[\"']?(?:password|passwd|api[_-]?key|access[_-]?token|secret[_-]?key|client[_-]?secret)[\"']?\s*[:=]\s*).+$", r"\1[REDACTED]", text)


class Readers:
    def __init__(self, root, manifest=None):
        self.root = Path(root).resolve()
        self.metadata = json.loads(Path(manifest).read_text())["files"] if manifest else {}
        self.cache = {}

    def path(self, value):
        p = Path(value)
        if not p.is_absolute(): p = self.root / p
        p = p.resolve(strict=True)
        if not p.is_relative_to(self.root): raise ValueError("path outside snapshot")
        return p

    def content_allowed(self, p):
        if p.suffix.lower() in (".pem", ".key", ".p12", ".pfx") or p.name in (".env", "credentials", "id_rsa", "id_ed25519"):
            raise ValueError("credential/key file: content reading unavailable; metadata remains available")

    def output(self, text, cursor="", **extra):
        return {"exit": 0, "stdout": redact(text), "stderr": "", "cursor": cursor, **extra}

    def chunk(self, text, cursor="0", **extra):
        start = int(cursor)
        if start < 0 or start > len(text): raise ValueError("cursor outside content")
        end = min(len(text), start + PAGE)
        return self.output(text[start:end], str(end) if end < len(text) else "", **extra)

    def command(self, args):
        p = subprocess.run(args, capture_output=True, text=True, timeout=30)
        if p.returncode: raise ValueError(p.stderr[:1000])
        return p.stdout

    def execute(self, argv):
        args = [v for v in argv if v is not None]
        try:
            if len(args) < 2: raise ValueError("tool requires PATH")
            name, p = args[0], self.path(args[1])
            tail = args[2:]
            methods = {"list_directory": self.list_directory, "file_metadata": self.file_metadata,
                       "read_text": self.read_text, "read_pdf": self.read_pdf, "read_office": self.read_office,
                       "read_archive": self.read_archive, "media_metadata": self.media_metadata}
            if name not in methods: raise ValueError("unknown read-only tool")
            if name not in ("list_directory", "file_metadata"): self.content_allowed(p)
            return methods[name](p, tail)
        except (OSError, ValueError, KeyError, IndexError, RuntimeError, zipfile.BadZipFile, ET.ParseError, subprocess.TimeoutExpired) as e:
            return {"exit": 1, "stdout": "", "stderr": redact(str(e)), "cursor": ""}

    def cursor_arg(self, tail):
        if len(tail) > 1: raise ValueError("expected at most one CURSOR")
        return tail[0] if tail else "0"

    def list_directory(self, p, tail):
        offset = int(self.cursor_arg(tail))
        entries = sorted(p.iterdir(), key=lambda q: q.name)
        if not 0 <= offset <= len(entries): raise ValueError("cursor outside directory")
        selected = entries[offset:offset+100]
        lines = ["PATH\tTYPE\tBYTES"]
        for q in selected:
            lines.append(f"{q.relative_to(self.root)}\t{'directory' if q.is_dir() else 'file'}\t{q.stat().st_size}")
        end = offset + len(selected)
        return self.output("\n".join(lines), str(end) if end < len(entries) else "",
                           total_entries=len(entries), returned_entries=len(selected), paths_relative_to=str(self.root))

    def file_metadata(self, p, tail):
        if tail: raise ValueError("file_metadata takes only PATH")
        captured = self.metadata.get(str(p.relative_to(self.root)), {})
        st = p.stat()
        data = {"path": str(p.relative_to(self.root)), "bytes": st.st_size,
                "format": self.command(["/usr/bin/file", "-b", "--", str(p)]).strip(),
                "modified": datetime.datetime.fromtimestamp(captured.get("mtime", st.st_mtime), datetime.timezone.utc).isoformat(),
                "timestamps_source": "captured original" if captured else "snapshot filesystem"}
        birth = captured.get("birthtime")
        if birth: data["created"] = datetime.datetime.fromtimestamp(birth, datetime.timezone.utc).isoformat()
        return self.output(json.dumps(data, indent=2))

    def read_text(self, p, tail):
        offset = int(self.cursor_arg(tail))
        size = p.stat().st_size
        if not 0 <= offset <= size: raise ValueError("cursor outside file")
        with p.open("rb") as f:
            if b"\x00" in f.read(4096): raise ValueError("binary file: use an appropriate decoder")
            f.seek(0)
            left, line = offset, 1
            while left:
                block = f.read(min(left, 65536))
                line += block.count(b"\n")
                left -= len(block)
            data = f.read(PAGE)
            # Preserve UTF-8 boundaries when the page ends inside a character.
            for _ in range(3):
                try:
                    value = data.decode("utf-8")
                    break
                except UnicodeDecodeError as e:
                    if e.reason == "unexpected end of data" and f.tell() < size:
                        data += f.read(1)
                    else: raise ValueError("text is not UTF-8; unsupported encoding")
            else: value = data.decode("utf-8")
            end = f.tell()
        numbered = "\n".join(f"{line+i}: {v}" for i, v in enumerate(value.splitlines()))
        return self.output(numbered, str(end) if end < size else "", byte_offset=offset,
                           note="Cursor is a byte offset; a page may start/end within a line.")

    def read_pdf(self, p, tail):
        # Cursor is page number and character offset within that page.
        cursor = self.cursor_arg(tail)
        page, _, offset = cursor.partition(":")
        page = max(1, int(page))
        offset = int(offset or "0")
        info = self.command(["/opt/homebrew/bin/pdfinfo", str(p)])
        match = re.search(r"(?m)^Pages:\s+(\d+)", info)
        if not match: raise ValueError("cannot determine PDF page count")
        pages = int(match[1])
        if page > pages: raise ValueError("cursor outside PDF")
        value = self.command(["/opt/homebrew/bin/pdftotext", "-f", str(page), "-l", str(page), "-layout", str(p), "-"])
        if offset > len(value) or offset < 0: raise ValueError("cursor outside page")
        end = min(offset+PAGE, len(value))
        next_cursor = f"{page}:{end}" if end < len(value) else f"{page+1}:0" if page < pages else ""
        return self.output(f"PAGE {page} OF {pages}\n" + (value[offset:end] if value.strip() else "[No extractable text; OCR unavailable]"), next_cursor)

    def xml(self, z, name):
        info = z.getinfo(name)
        if info.file_size > MAX_MEMBER: raise ValueError("XML member exceeds 32 MiB decoder limit")
        return ET.fromstring(z.read(name))

    def xml_text(self, el):
        return " ".join(e.text or "" for e in el.iter() if e.tag.rsplit("}", 1)[-1] == "t")

    def office_text(self, p):
        with zipfile.ZipFile(p) as z:
            suffix = p.suffix.lower()
            if suffix == ".docx":
                tree = self.xml(z, "word/document.xml")
                return "\n".join(f"PARAGRAPH {i}: {self.xml_text(el)}" for i, el in enumerate((e for e in tree.iter() if e.tag.endswith("}p")), 1))
            if suffix == ".pptx":
                rels = self.xml(z, "ppt/_rels/presentation.xml.rels")
                targets = {e.attrib["Id"]: e.attrib["Target"] for e in rels}
                pres = self.xml(z, "ppt/presentation.xml")
                names = []
                for e in pres.iter():
                    if e.tag.endswith("}sldId"):
                        rid = e.attrib["{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"]
                        target = targets[rid]
                        names.append(target.lstrip("/") if target.startswith("/") else "ppt/" + target)
                return "\n".join(f"SLIDE {i}: {self.xml_text(self.xml(z, n))}" for i, n in enumerate(names, 1))
            if suffix == ".xlsx":
                strings = [self.xml_text(el) for el in self.xml(z, "xl/sharedStrings.xml")] if "xl/sharedStrings.xml" in z.namelist() else []
                rels = self.xml(z, "xl/_rels/workbook.xml.rels")
                targets = {e.attrib["Id"]: e.attrib["Target"] for e in rels}
                book = self.xml(z, "xl/workbook.xml")
                lines = []
                for sheet in book.iter():
                    if not sheet.tag.endswith("}sheet"): continue
                    rid = sheet.attrib["{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"]
                    target = targets[rid]
                    target = target.lstrip("/") if target.startswith("/") else "xl/" + target
                    for cell in self.xml(z, target).iter():
                        if not cell.tag.endswith("}c"): continue
                        value = next((e.text or "" for e in cell if e.tag.endswith("}v")), "")
                        if cell.attrib.get("t") == "s": value = strings[int(value)]
                        elif cell.attrib.get("t") == "inlineStr": value = self.xml_text(cell)
                        formula = next((e.text or "" for e in cell if e.tag.endswith("}f")), None)
                        if formula is not None: value = f"cached value={value}; formula={formula} [not recalculated]"
                        lines.append(f"SHEET {sheet.attrib['name']} CELL {cell.attrib.get('r', '?')}: {value}")
                return "\n".join(lines)
        raise ValueError("unsupported Office format; supported: DOCX, PPTX, XLSX")

    def read_office(self, p, tail):
        if p not in self.cache: self.cache[p] = self.office_text(p)
        return self.chunk(self.cache[p], self.cursor_arg(tail))

    def read_archive(self, p, tail):
        member, cursor = None, "0"
        if len(tail) % 2: raise ValueError("expected --member MEMBER and/or --cursor CURSOR")
        for flag, value in zip(tail[::2], tail[1::2]):
            if flag == "--member": member = value
            elif flag == "--cursor": cursor = value
            else: raise ValueError("unknown archive flag")
        with zipfile.ZipFile(p) as z:
            if member is None:
                return self.chunk("\n".join(f"{i.filename}\t{i.file_size} bytes" for i in z.infolist()), cursor)
            self.content_allowed(Path(member))
            info = z.getinfo(member)
            if info.file_size > MAX_MEMBER: raise ValueError("member exceeds 32 MiB text limit")
            raw = z.read(member)
            if b"\x00" in raw[:4096]: raise ValueError("binary archive member; decoder unavailable through this tool")
            try: value = raw.decode("utf-8")
            except UnicodeDecodeError: raise ValueError("binary or non-UTF-8 member; decoder unavailable through this tool")
            return self.chunk(value, cursor, member=member)

    def media_metadata(self, p, tail):
        if tail: raise ValueError("media_metadata takes only PATH")
        raw = self.command(["/opt/homebrew/bin/ffprobe", "-v", "error", "-protocol_whitelist", "file", "-show_format", "-show_streams", "-of", "json", str(p)])
        if len(raw) > PAGE: raise ValueError("media metadata exceeds response limit")
        return self.output(raw)
