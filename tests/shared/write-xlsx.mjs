// Writes a minimal, valid .xlsx (OOXML) workbook with no dependency beyond Node's own "zlib"
// (for crc32) -- this lab has never needed a package.json, and a spreadsheet library is a lot of
// weight for a handful of small tables. Cells are written as inline strings/numbers (no shared
// strings table) and entries are stored uncompressed, which keeps the writer small; Excel opens
// both just fine. See verify-write-xlsx.mjs for the self-test.
import fs from "node:fs";
import path from "node:path";
import zlib from "node:zlib";

function escapeXml(value) {
  // XML 1.0 forbids most control characters outright (tab/CR/LF are the only ones allowed);
  // an evidence string pulled from command output could contain one (e.g. an ANSI escape byte),
  // and Excel treats that as file corruption, so strip them before escaping the reserved chars.
  return String(value)
    .replace(/[\x00-\x08\x0B\x0C\x0E-\x1F]/g, "")
    .replace(/[&<>"']/g, (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&apos;" }[ch]));
}

function colLetter(index) {
  let n = index + 1;
  let s = "";
  while (n > 0) {
    const rem = (n - 1) % 26;
    s = String.fromCharCode(65 + rem) + s;
    n = Math.floor((n - 1) / 26);
  }
  return s;
}

// A cell this long couldn't widen its column (see PARAGRAPH_LENGTH below) and would otherwise
// just overflow off the edge of the sheet; it wraps onto further lines within its own cell
// instead, and the row grows to fit when Excel opens it.
function cellXml(rowIndex, colIndex, value) {
  const ref = `${colLetter(colIndex)}${rowIndex + 1}`;
  if (value === null || value === undefined || value === "") return `<c r="${ref}"/>`;
  const isObj = typeof value === "object" && value !== null && "v" in value;
  const raw = isObj ? value.v : value;
  const bold = isObj && !!value.bold;
  const wrap = typeof raw === "string" && raw.length > PARAGRAPH_LENGTH;
  const styleIndex = (bold ? 1 : 0) + (wrap ? 2 : 0);
  const style = styleIndex ? ` s="${styleIndex}"` : "";
  if (typeof raw === "number" && Number.isFinite(raw)) return `<c r="${ref}"${style}><v>${raw}</v></c>`;
  return `<c r="${ref}"${style} t="inlineStr"><is><t xml:space="preserve">${escapeXml(raw)}</t></is></c>`;
}

// One width per column, sized to its longest ordinary cell's text so a column is never narrower
// than what it holds (Excel's own "AutoFit Column Width", computed once at write time since the
// OOXML format has no "fit to content" flag). A long sentence (a note or a "Purpose" cell) is
// excluded from this max: it is meant to read across the row, not to set the column's width.
const PARAGRAPH_LENGTH = 60;
function columnWidths(rows) {
  const widths = [];
  for (const row of rows) {
    row.forEach((cell, c) => {
      const raw = cell !== null && typeof cell === "object" && "v" in cell ? cell.v : cell;
      const len = raw === null || raw === undefined ? 0 : String(raw).length;
      if (len > PARAGRAPH_LENGTH) return;
      widths[c] = Math.max(widths[c] ?? 0, len);
    });
  }
  return widths.map((len) => Math.min(Math.max((len ?? 0) + 2, 8), 255)); // 255 is Excel's own column-width ceiling
}

function colsXml(widths) {
  if (!widths.length) return "";
  return `<cols>${widths.map((w, i) => `<col min="${i + 1}" max="${i + 1}" width="${w}" customWidth="1"/>`).join("")}</cols>`;
}

// Excel does not reliably recalculate a wrapped cell's row height on its own for a
// mechanically-written file (unlike one it saved itself), so a wrapped cell would otherwise show
// only its first line until someone double-clicks the row border. Estimate the wrapped line
// count from the cell's own column width and set the row height explicitly instead. 15pt is
// Excel's own default single-line row height for this font/size; the 0.9 factor (average glyphs
// are narrower than the column-width unit's reference digit) biases toward a row too tall rather
// than one that clips real text.
const DEFAULT_ROW_HEIGHT = 15;
function estimateWrappedLines(text, colWidth) {
  const usableCharsPerLine = Math.max(Math.floor(colWidth * 0.9), 1);
  return Math.max(1, Math.ceil(text.length / usableCharsPerLine));
}

function sheetXml(rows) {
  const widths = columnWidths(rows);
  const body = rows.map((row, r) => {
    let lines = 1;
    row.forEach((cell, c) => {
      const raw = cell !== null && typeof cell === "object" && "v" in cell ? cell.v : cell;
      if (typeof raw === "string" && raw.length > PARAGRAPH_LENGTH) {
        lines = Math.max(lines, estimateWrappedLines(raw, widths[c] ?? 8));
      }
    });
    const rowAttr = lines > 1 ? ` ht="${lines * DEFAULT_ROW_HEIGHT}" customHeight="1"` : "";
    return `<row r="${r + 1}"${rowAttr}>${row.map((cell, c) => cellXml(r, c, cell)).join("")}</row>`;
  }).join("");
  return `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n`
    + `<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">${colsXml(widths)}<sheetData>${body}</sheetData></worksheet>`;
}

function sanitizeSheetName(name, used) {
  const clean = String(name).replace(/[:\\/?*[\]]/g, " ").slice(0, 31).trim() || "Sheet";
  let final = clean;
  let i = 2;
  while (used.has(final)) final = `${clean.slice(0, 28)} ${i++}`;
  used.add(final);
  return final;
}

function contentTypesXml(count) {
  const overrides = Array.from({ length: count }, (_, i) =>
    `<Override PartName="/xl/worksheets/sheet${i + 1}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>`).join("");
  return `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n`
    + `<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">`
    + `<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>`
    + `<Default Extension="xml" ContentType="application/xml"/>`
    + `<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>`
    + `<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>`
    + `${overrides}</Types>`;
}

function rootRelsXml() {
  return `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n`
    + `<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">`
    + `<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>`
    + `</Relationships>`;
}

function workbookXml(names) {
  const sheets = names.map((name, i) => `<sheet name="${escapeXml(name)}" sheetId="${i + 1}" r:id="rId${i + 1}"/>`).join("");
  return `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n`
    + `<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" `
    + `xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">`
    + `<sheets>${sheets}</sheets></workbook>`;
}

function workbookRelsXml(count) {
  const sheetRels = Array.from({ length: count }, (_, i) =>
    `<Relationship Id="rId${i + 1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet${i + 1}.xml"/>`).join("");
  return `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n`
    + `<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">${sheetRels}`
    + `<Relationship Id="rId${count + 1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>`
    + `</Relationships>`;
}

function stylesXml() {
  return `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n`
    + `<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">`
    + `<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font></fonts>`
    + `<fills count="1"><fill><patternFill patternType="none"/></fill></fills>`
    + `<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>`
    + `<cellStyleXfs count="1"><xf numFmtId="0" fontId="0"/></cellStyleXfs>`
    + `<cellXfs count="4">`
    + `<xf numFmtId="0" fontId="0" xfId="0"/>`
    + `<xf numFmtId="0" fontId="1" xfId="0" applyFont="1"/>`
    + `<xf numFmtId="0" fontId="0" xfId="0" applyAlignment="1"><alignment wrapText="1"/></xf>`
    + `<xf numFmtId="0" fontId="1" xfId="0" applyFont="1" applyAlignment="1"><alignment wrapText="1"/></xf>`
    + `</cellXfs>`
    + `</styleSheet>`;
}

function localFileHeader(nameBuf, data, crc) {
  const header = Buffer.alloc(30);
  header.writeUInt32LE(0x04034b50, 0);
  header.writeUInt16LE(20, 4);
  header.writeUInt16LE(0x0800, 6);
  header.writeUInt16LE(0, 8);
  header.writeUInt16LE(0, 10);
  header.writeUInt16LE(0x21, 12);
  header.writeUInt32LE(crc, 14);
  header.writeUInt32LE(data.length, 18);
  header.writeUInt32LE(data.length, 22);
  header.writeUInt16LE(nameBuf.length, 26);
  header.writeUInt16LE(0, 28);
  return header;
}

function buildZip(files) {
  const chunks = [];
  const centralEntries = [];
  let offset = 0;
  for (const { name, data } of files) {
    const nameBuf = Buffer.from(name, "utf8");
    const crc = zlib.crc32(data) >>> 0;
    const local = Buffer.concat([localFileHeader(nameBuf, data, crc), nameBuf, data]);
    chunks.push(local);
    centralEntries.push({ nameBuf, data, crc, offset });
    offset += local.length;
  }
  const centralDirStart = offset;
  for (const { nameBuf, data, crc, offset: localOffset } of centralEntries) {
    const entry = Buffer.alloc(46);
    entry.writeUInt32LE(0x02014b50, 0);
    entry.writeUInt16LE(20, 4);
    entry.writeUInt16LE(20, 6);
    entry.writeUInt16LE(0x0800, 8);
    entry.writeUInt16LE(0, 10);
    entry.writeUInt16LE(0, 12);
    entry.writeUInt16LE(0x21, 14);
    entry.writeUInt32LE(crc, 16);
    entry.writeUInt32LE(data.length, 20);
    entry.writeUInt32LE(data.length, 24);
    entry.writeUInt16LE(nameBuf.length, 28);
    entry.writeUInt16LE(0, 30);
    entry.writeUInt16LE(0, 32);
    entry.writeUInt16LE(0, 34);
    entry.writeUInt16LE(0, 36);
    entry.writeUInt32LE(0, 38);
    entry.writeUInt32LE(localOffset, 42);
    chunks.push(Buffer.concat([entry, nameBuf]));
  }
  const centralDirSize = chunks.slice(files.length).reduce((sum, b) => sum + b.length, 0);
  const eocd = Buffer.alloc(22);
  eocd.writeUInt32LE(0x06054b50, 0);
  eocd.writeUInt16LE(0, 4);
  eocd.writeUInt16LE(0, 6);
  eocd.writeUInt16LE(files.length, 8);
  eocd.writeUInt16LE(files.length, 10);
  eocd.writeUInt32LE(centralDirSize, 12);
  eocd.writeUInt32LE(centralDirStart, 16);
  eocd.writeUInt16LE(0, 20);
  chunks.push(eocd);
  return Buffer.concat(chunks);
}

// sheets: [{ name: "Summary", rows: [["A", "B"], [1, 2], ...] }]; a cell may be a plain string/
// number, or { v, bold: true } for a bold header cell.
export function writeXlsx(filePath, sheets) {
  if (!sheets.length) throw new Error("writeXlsx needs at least one sheet.");
  const used = new Set();
  const names = sheets.map((s) => sanitizeSheetName(s.name, used));
  const files = [
    { name: "[Content_Types].xml", data: Buffer.from(contentTypesXml(sheets.length), "utf8") },
    { name: "_rels/.rels", data: Buffer.from(rootRelsXml(), "utf8") },
    { name: "xl/workbook.xml", data: Buffer.from(workbookXml(names), "utf8") },
    { name: "xl/_rels/workbook.xml.rels", data: Buffer.from(workbookRelsXml(sheets.length), "utf8") },
    { name: "xl/styles.xml", data: Buffer.from(stylesXml(), "utf8") },
    ...sheets.map((sheet, i) => ({ name: `xl/worksheets/sheet${i + 1}.xml`, data: Buffer.from(sheetXml(sheet.rows), "utf8") })),
  ];
  fs.mkdirSync(path.dirname(filePath), { recursive: true });
  fs.writeFileSync(filePath, buildZip(files));
}
