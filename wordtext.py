"""Convert the main body of a Word .docx to and from UTF-8 text."""
from io import BytesIO
import re
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile, ZIP_DEFLATED

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
TYPES = """<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
</Types>"""
RELS = f"""<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="{REL}/officeDocument" Target="word/document.xml"/>
</Relationships>"""


def extract(data):
    try:
        with ZipFile(BytesIO(data)) as package:
            document = ET.fromstring(package.read("word/document.xml"))
    except (KeyError, BadZipFile, ET.ParseError, RuntimeError) as error:
        raise ValueError("Cannot read Word document. Supply a valid .docx file.") from error
    body = document.find(W + "body")
    if body is None:
        raise ValueError("Word document has no supported document body")
    breaks = {W + "tab": "\t", W + "br": "\n", W + "cr": "\n"}
    paragraphs = []
    parts = []
    # Walk in document order, including tables, hyperlinks and content controls.
    stack = [body]
    while stack:
        item = stack.pop()
        if item.tag in (W + "drawing", W + "pict", W + "object", W + "del", W + "moveFrom"):
            continue
        if item.tag == W + "p":
            parts = []
            paragraphs.append(parts)
        elif item.tag == W + "t":
            parts.append(item.text or "")
        elif item.tag in breaks:
            parts.append(breaks[item.tag])
        stack.extend(reversed(item))
    return "\n".join("".join(parts) for parts in paragraphs).encode("utf-8")


def create(data):
    text = data.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
    if re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]", text):
        raise ValueError("Decoded text contains a character Word cannot represent")
    document = ET.Element(W + "document")
    body = ET.SubElement(document, W + "body")
    for line in text.split("\n"):
        run = ET.SubElement(ET.SubElement(body, W + "p"), W + "r")
        for index, segment in enumerate(line.split("\t")):
            if index:
                ET.SubElement(run, W + "tab")
            if segment:
                node = ET.SubElement(run, W + "t", {"{http://www.w3.org/XML/1998/namespace}space": "preserve"})
                node.text = segment
    output = BytesIO()
    with ZipFile(output, "w", ZIP_DEFLATED) as package:
        package.writestr("[Content_Types].xml", TYPES)
        package.writestr("_rels/.rels", RELS)
        package.writestr("word/document.xml", ET.tostring(document, encoding="utf-8"))
    return output.getvalue()
