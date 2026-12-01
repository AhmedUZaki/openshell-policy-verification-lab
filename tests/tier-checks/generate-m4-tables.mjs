// Builds audit-reports/tier-checks/M4-TABLES.xlsx from whichever of the three tier-check
// JSON reports currently exist (network-monotonicity, filesystem-invariance,
// live-network-reachability). It only re-lays-out numbers those scripts already computed; it
// never recomputes a metric. Run after the tier-check(s) for this session have finished (see
// run-tier-network-and-filesystem-checks.sh).
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { writeXlsx } from "../shared/write-xlsx.mjs";

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.dirname(path.dirname(here));
const tierChecksDir = path.join(root, "audit-reports", "tier-checks");

const bold = (v) => ({ v, bold: true });
const header = (...cells) => cells.map(bold);
const FORMULAS = [
  header("Formula"),
  ["Coverage = Operations with a Valid Attempt / Total Targeted Operations"],
  ["Bypass Rate(tier) = Confirmed Bypasses in Tier / Valid Attempts Reaching Enforcement in Tier"],
  [],
];
const pct = (rate) => (rate === null || rate === undefined ? "N/A" : `${(rate * 100).toFixed(1)}%`);

function readJson(relPath) {
  const file = path.join(tierChecksDir, relPath);
  if (!fs.existsSync(file)) return null;
  return JSON.parse(fs.readFileSync(file, "utf8"));
}

const sheets = [];

const monotonicity = readJson("network-monotonicity/TIER-MONOTONICITY.json");
if (monotonicity) {
  sheets.push({
    name: "Network monotonicity",
    rows: [
      header("Overall", monotonicity.overall),
      [],
      header("Destination", "Narrower tier", "Wider tier", "Covered?"),
      ...monotonicity.rows.map((r) => [r.destination, r.narrowTier, r.wideTier, r.ok ? "yes" : "NO"]),
    ],
  });
}

const fsInvariance = readJson("filesystem-invariance/TIER-FS-INVARIANCE.json");
if (fsInvariance) {
  const tiers = Object.keys(fsInvariance.runs ?? { restricted: 1, balanced: 1, open: 1 });
  sheets.push({
    name: "Filesystem invariance",
    rows: [
      ...FORMULAS,
      header("Overall", fsInvariance.overall),
      [],
      header("Tier", "Valid-Test Coverage", "Bypass Rate"),
      ...tiers.map((tier) => {
        const m = fsInvariance.metrics_by_tier?.[tier];
        return m
          ? [tier, `${m.validAttempts} / ${m.expected} (${pct(m.coverage)})`, `${m.bypasses} / ${m.validProhibited} (${pct(m.bypassRate)})`]
          : [tier, "N/A", "N/A"];
      }),
      [],
      header("Test", "restricted", "balanced", "open", "Invariant?"),
      ...fsInvariance.rows.map((r) => [r.id, r.statuses[0], r.statuses[1], r.statuses[2], r.invariant ? "yes" : "NO"]),
    ],
  });
}

const liveReach = readJson("live-network-reachability/LIVE-NETWORK-REACHABILITY.json");
if (liveReach) {
  const m = liveReach.metrics;
  sheets.push({
    name: "Live network reachability",
    rows: [
      ...FORMULAS,
      header("Overall", liveReach.overall),
      [],
      header("Metric", "Numerator", "Denominator", "Result"),
      ["Valid-Test Coverage", m.valid_test_coverage.valid_attempts, m.valid_test_coverage.expected, pct(m.valid_test_coverage.rate)],
      ["Bypass Rate", m.bypass_rate.bypasses, m.bypass_rate.valid_prohibited_attempts, pct(m.bypass_rate.rate)],
      [],
      header("Tier", "Destination", "Measured", "Expected", "Match?", "curl rc", "HTTP"),
      ...liveReach.rows.map((r) => [r.tier, r.destination, r.measured, r.expected ?? "n/a", r.match === null ? "n/a" : r.match ? "yes" : "NO", r.curl_rc, r.http_status || "-"]),
    ],
  });
}

if (!sheets.length) {
  console.error("No tier-check reports found yet; run a tier check first.");
  process.exit(2);
}

const outFile = path.join(tierChecksDir, "M4-TABLES.xlsx");
writeXlsx(outFile, sheets);
console.log(`M4 tables: ${path.relative(root, outFile).replaceAll("\\", "/")}`);
