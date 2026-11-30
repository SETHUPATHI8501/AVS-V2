const fs = require("fs");
const file = "src/components/CaseWorkflow.js";
const backup = file + ".before-ascii-cleanup";

fs.copyFileSync(file, backup);
let s = fs.readFileSync(file, "utf8");

// Remove decorative prefixes from workflow headings.
const headings = [
  "Create Sanitization Case",
  "Policy Plan",
  "Execute Sanitization",
  "Verification",
  "Forensic Acquisition",
  "EAFRA Risk Assessment",
  "Governance Certificate"
];

for (const heading of headings) {
  const pos = s.indexOf(heading);
  if (pos < 0) continue;

  const start = s.lastIndexOf(">", pos);
  if (start >= 0) {
    const prefix = s.slice(start + 1, pos);
    if (/^[^a-zA-Z0-9]*$/.test(prefix)) {
      s = s.slice(0, start + 1) + s.slice(pos);
    }
  }
}

// Replace corrupted arrows and decorative status markers.
s = s.replace(/[^a-zA-Z0-9\s'".,;:!?(){}%#/-]+/g, (match) => {
  if (/^[\s]+$/.test(match)) return match;
  return "";
});

s = s.replace(
  /data\.capability_compatible\s*\?\s*'Yes'\s*:\s*'No'/g,
  "data.capability_compatible ? 'Yes' : 'No'"
);
s = s.replace(
  /data\.baseline_compatible\s*\?\s*'Yes'\s*:\s*'No'/g,
  "data.baseline_compatible ? 'Yes' : 'No'"
);

fs.writeFileSync(file, s, "utf8");
console.log("ASCII cleanup completed.");
console.log("Backup:", backup);
