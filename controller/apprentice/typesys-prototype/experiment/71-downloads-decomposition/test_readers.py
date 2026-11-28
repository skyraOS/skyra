import json
from pathlib import Path
import runpy
import tempfile
import unittest
import zipfile

HERE = Path(__file__).resolve().parent
Readers = runpy.run_path(str(HERE / "readers.py"))["Readers"]


class ReaderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.r = Readers(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def z(self, name, members):
        with zipfile.ZipFile(self.root / name, "w") as z:
            for key, value in members.items(): z.writestr(key, value)

    def test_path_and_tool_authority(self):
        (self.root / "escape").symlink_to("/etc/passwd")
        for command in [["read_text", "/etc/passwd"], ["read_text", "escape"], ["rm", "."]]:
            self.assertEqual(self.r.execute(command)["exit"], 1)

    def test_listing_paginates_without_missing_or_repeating_entries(self):
        for i in range(105): (self.root / f"{i:03}.txt").write_text("x")
        a = self.r.execute(["list_directory", "."])
        b = self.r.execute(["list_directory", ".", a["cursor"]])
        self.assertEqual(a["returned_entries"], 100)
        self.assertEqual(b["returned_entries"], 5)
        self.assertEqual(b["cursor"], "")
        self.assertNotIn("000.txt", b["stdout"])

    def test_long_utf8_text_preserved_across_pages(self):
        text = "é" * 13000
        (self.root / "text.txt").write_text(text)
        chunks, cursor = [], "0"
        while cursor:
            r = self.r.execute(["read_text", "text.txt", cursor])
            self.assertEqual(r["exit"], 0)
            chunks.append(r["stdout"].split(": ", 1)[1])
            cursor = r["cursor"]
        self.assertEqual("".join(chunks), text)

    def test_credentials_and_binary_are_not_returned_as_text(self):
        (self.root / "a.pem").write_text("private credential")
        (self.root / "b.bin").write_bytes(b"\x00hello")
        for n in ("a.pem", "b.bin"):
            self.assertEqual(self.r.execute(["read_text", n])["exit"], 1)
        (self.root / "settings.txt").write_text("password=supersecret\n")
        self.assertNotIn("supersecret", self.r.execute(["read_text", "settings.txt"])["stdout"])

    def test_zip_read_never_extracts_and_missing_member_returns_error(self):
        self.z("a.zip", {"../escape.txt": "content", "x.bin": b"\x00"})
        r = self.r.execute(["read_archive", "a.zip", "--member", "../escape.txt"])
        self.assertEqual(r["stdout"], "content")
        self.assertFalse((self.root / "escape.txt").exists())
        self.assertEqual(self.r.execute(["read_archive", "a.zip", "--member", "missing"])["exit"], 1)
        self.assertEqual(self.r.execute(["read_archive", "a.zip", "--member", "x.bin"])["exit"], 1)

    def test_office_location_labels_and_cached_values(self):
        self.z("a.docx", {"word/document.xml": '<w:document xmlns:w="word"><w:p><w:r><w:t>Hello</w:t></w:r></w:p></w:document>'})
        self.assertIn("PARAGRAPH 1: Hello", self.r.execute(["read_office", "a.docx"])["stdout"])
        self.z("a.xlsx", {
            "xl/workbook.xml": '<w:workbook xmlns:w="sheet" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><w:sheets><w:sheet name="Budget" r:id="r1"/></w:sheets></w:workbook>',
            "xl/_rels/workbook.xml.rels": '<Relationships><Relationship Id="r1" Target="worksheets/sheet1.xml"/></Relationships>',
            "xl/worksheets/sheet1.xml": '<w:worksheet xmlns:w="sheet"><w:c r="A1"><w:f>1+2</w:f><w:v>3</w:v></w:c></w:worksheet>'})
        result = self.r.execute(["read_office", "a.xlsx"])
        self.assertIn("SHEET Budget CELL A1: cached value=3; formula=1+2 [not recalculated]", result["stdout"])
        self.z("a.pptx", {
            "ppt/presentation.xml": '<p:presentation xmlns:p="slide" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><p:sldId r:id="two"/><p:sldId r:id="one"/></p:presentation>',
            "ppt/_rels/presentation.xml.rels": '<Relationships><Relationship Id="one" Target="slides/slide1.xml"/><Relationship Id="two" Target="slides/slide2.xml"/></Relationships>',
            "ppt/slides/slide1.xml": '<a:s xmlns:a="text"><a:t>First file</a:t></a:s>',
            "ppt/slides/slide2.xml": '<a:s xmlns:a="text"><a:t>First shown</a:t></a:s>'})
        self.assertEqual(self.r.execute(["read_office", "a.pptx"])["stdout"], "SLIDE 1: First shown\nSLIDE 2: First file")

    def test_only_delegate_prompt_header_and_rule_change(self):
        old = HERE.parent / "70-downloads-decomposition"
        for p in (HERE / "prompts").glob("*.txt"):
            expected = (old / "prompts" / p.name).read_text()
            if p.name.startswith("delegate-"):
                expected = "Delegate by decomposing the spec.\n\n" + expected
                expected = expected.replace("- You delegate and return; you do not run tools yourself.", "- You delegate and return; you do not run tools yourself.\n- Your child delegation must have a narrower goal; passing the full goal is not accepted.")
            self.assertEqual(p.read_text(), expected)
        for name in ("frame.py", "step.py"):
            self.assertEqual((HERE / name).read_bytes(), (old / name).read_bytes())


if __name__ == "__main__":
    unittest.main()
