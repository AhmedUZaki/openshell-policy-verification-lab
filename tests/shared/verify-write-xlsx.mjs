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
  writeXlsx(file, [
    { name: "Summary", rows: [[{ v: "Metric", bold: true }, { v: "Value", bold: true }], ["Coverage", "36 / 36 (100.0%)"], ["Count", 36]] },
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
      // Column A's longest cell is "Coverage" (8 chars) -> width 10; column B's is
      // "36 / 36 (100.0%)" (16 chars) -> width 18. Columns must be wide enough to show their
      // own longest cell, not narrower.
      assert.ok(xml.includes('<col min="1" max="1" width="10" customWidth="1"/>'), "column A must be sized to its longest cell");
      assert.ok(xml.includes('<col min="2" max="2" width="18" customWidth="1"/>'), "column B must be sized to its longest cell");
    }
    offset = dataStart + compSize;
  }
  assert.ok(names.includes("xl/workbook.xml") && names.includes("xl/styles.xml"), "required parts must be present");
  assert.equal(offset, centralDirOffset, "local entries must end exactly where the central directory starts");

  console.log("write-xlsx self-test: PASS (9 checks)");
} finally {
  fs.rmSync(file, { force: true });
}
