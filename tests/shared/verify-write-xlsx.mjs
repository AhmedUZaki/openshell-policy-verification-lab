// Self-test for write-xlsx.mjs: writes a small workbook, then parses the zip structure back
// (local headers, central directory, end-of-central-directory) to confirm it is a well-formed
// zip whose stored bytes round-trip, and that the worksheet XML contains the cell values written.
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { writeXlsx } from "./write-xlsx.mjs";

const file = path.join(os.tmpdir(), `write-xlsx-self-test-${process.pid}.xlsx`);
try {
  const longSentence = "Confirm the operations N01, N04, and N05 deny under OpenShell are reachable when nothing but Docker networking stands between the client and the origin, so a denial in the main suite is attributable to OpenShell and not to the test network itself.";
  writeXlsx(file, [
    {
      name: "Summary",
      rows: [
        [{ v: "Metric", bold: true }, { v: "Value", bold: true }],
        ["Coverage", "36 / 36 (100.0%)"],
        ["Count", 36],
        [longSentence],
        ["XmlChars", "a<b>c&d\"e'f\x07\x1Bg"],
      ],
    },
    { name: "Has:Bad/Chars*", rows: [["x"]] },
  ]);

  const buf = fs.readFileSync(file);
  const eocd = buf.subarray(buf.length - 22);
  assert.equal(eocd.readUInt32LE(0), 0x06054b50, "end-of-central-directory signature must be present");
  const entryCount = eocd.readUInt16LE(10);
  assert.equal(entryCount, 7, "expects [Content_Types].xml, _rels/.rels, workbook.xml, workbook.xml.rels, styles.xml, and 2 sheets");
  const centralDirOffset = eocd.readUInt32LE(16);
  const centralDirSize = eocd.readUInt32LE(12);
  assert.equal(centralDirOffset + centralDirSize + 22, buf.length, "central directory + EOCD must reach exactly the end of the file");

  let offset = 0;
  const names = [];
  for (let i = 0; i < entryCount; i += 1) {
    assert.equal(buf.readUInt32LE(offset), 0x04034b50, `local file header ${i} signature`);
    const method = buf.readUInt16LE(offset + 8);
    assert.equal(method, 0, "entries are stored, not deflated");
    const compSize = buf.readUInt32LE(offset + 18);
    const nameLen = buf.readUInt16LE(offset + 26);
    const name = buf.toString("utf8", offset + 30, offset + 30 + nameLen);
    names.push(name);
    const dataStart = offset + 30 + nameLen;
    if (name === "xl/worksheets/sheet1.xml") {
      const xml = buf.toString("utf8", dataStart, dataStart + compSize);
      assert.ok(xml.includes("Coverage"), "sheet1 must contain the Coverage row");
      assert.ok(xml.includes("36 / 36 (100.0%)"), "sheet1 must contain the coverage value");
      assert.ok(xml.includes("<v>36</v>"), "sheet1 must write a numeric cell for Count");
      assert.ok(xml.includes(longSentence.replace(/&/g, "&amp;")), "sheet1 must contain the long sentence cell");
      // Column A's longest ORDINARY cell is "Coverage" (8 chars) -> width 10; column B's is
      // "36 / 36 (100.0%)" (16 chars) -> width 18. The long sentence in column A must not widen
      // the column -- it is excluded from the width calculation, not truncated or rejected.
      assert.ok(xml.includes('<col min="1" max="1" width="10" customWidth="1"/>'), "a long sentence must not widen column A past its ordinary cells");
      assert.ok(xml.includes('<col min="2" max="2" width="18" customWidth="1"/>'), "column B must be sized to its longest cell");
      // The long sentence cell must carry the wrap style (s="2"); an ordinary short cell must not.
      assert.ok(
        new RegExp(`<c r="A4" s="2" t="inlineStr"><is><t xml:space="preserve">${longSentence.replace(/[.*+?^${}()|[\]\\]/g, "\\$&").replace(/&/g, "&amp;")}`).test(xml),
        "a cell longer than the paragraph threshold must get the wrap-text style",
      );
      assert.ok(!xml.includes('<c r="A2" s="2"'), "an ordinary short cell must not get the wrap-text style");
      assert.ok(xml.includes("a&lt;b&gt;c&amp;d&quot;e&apos;fg"), "XML-reserved characters must be escaped and illegal control characters stripped");
      assert.ok(!/[\x00-\x08\x0B\x0C\x0E-\x1F]/.test(xml), "sheet1 must contain no XML-illegal control characters");
      // Row 4 (the long sentence) must get an explicit multi-line height, or Excel shows only
      // its first line until someone manually resizes the row; row 2 (an ordinary short cell)
      // must keep the default height.
      assert.ok(/<row r="4" ht="[0-9]+(\.[0-9]+)?" customHeight="1">/.test(xml), "a wrapped row must get an explicit, taller-than-default row height");
      assert.ok(xml.includes('<row r="2">'), "an ordinary row must not get a custom height");
    }
    offset = dataStart + compSize;
  }
  assert.ok(names.includes("xl/workbook.xml") && names.includes("xl/styles.xml"), "required parts must be present");
  assert.equal(offset, centralDirOffset, "local entries must end exactly where the central directory starts");

  console.log("write-xlsx self-test: PASS (16 checks)");
} finally {
  fs.rmSync(file, { force: true });
}
