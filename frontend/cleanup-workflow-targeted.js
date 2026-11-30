const fs = require("fs");

const file = "src/components/CaseWorkflow.js";
const backup = file + ".before-targeted-cleanup";

fs.copyFileSync(file, backup);
let s = fs.readFileSync(file, "utf8");

// Remove decorative prefixes from the seven workflow headings.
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
  const pattern = new RegExp(
    ">(?:[^\\x00-\\x7F]+)\\s*(?=" +
    heading.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") +
    ")",
    "g"
  );
  s = s.replace(pattern, ">");
}

// Remove decorative arrow characters from the workflow progress line.
s = s.replace(
  /(<span style=\{\{ color: '#475569' \}\}>)[^<]*(<\/span>)/g,
  "$1$2"
);

// Remove arrow suffixes from known button labels.
const labels = [
  "Create Case",
  "Generate Policy Plan",
  "Proceed to Sanitization",
  "Execute Sanitization",
  "Proceed to Verification",
  "Run Verification",
  "Proceed to Forensics",
  "Start Forensic Acquisition",
  "Proceed to Risk Assessment",
  "Proceed to Certificate",
  "Run Risk Assessment"
];

for (const label of labels) {
  const escaped = label.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  s = s.replace(new RegExp("(" + escaped + ")[^\\x00-\\x7F]+(?=')", "g"), "$1");
}

// Clean compatibility display while preserving the boolean conditions.
s = s.replace(
  /(\{data\.capability_compatible\s*\?\s*)'[^']*Yes'(\s*:\s*)'[^']*No'/g,
  "$1'Yes'$2'No'"
);
s = s.replace(
  /(\{data\.baseline_compatible\s*\?\s*)'[^']*Yes'(\s*:\s*)'[^']*No'/g,
  "$1'Yes'$2'No'"
);

// Clean decorative prefixes in error and rationale messages.
s = s.replace(/>[^<]*?(?=\{error\})/g, ">");
s = s.replace(/>[^<]*?(?=\{data\.rationale\})/g, ">");

// Replace corrupted dash characters in known display values.
s = s.replace(/'[^']*'(?=\s*\})/g, (value) => {
  if (/^[^\x00-\x7F]+$/.test(value.slice(1, -1))) return "'-'";
  return value;
});

fs.writeFileSync(file, s, "utf8");

console.log("Targeted workflow text cleanup completed.");
console.log("Backup created:", backup);
