const fs = require("fs");
const file = "src/components/CaseWorkflow.js";
const backup = file + ".before-text-cleanup";

fs.copyFileSync(file, backup);
let s = fs.readFileSync(file, "utf8");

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
  const escaped = heading.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  s = s.replace(
    new RegExp(">(?:[^\\x00-\\x7F]+)\\\\s*(?=" + escaped + ")", "g"),
    ">"
  );
}

const buttonLabels = [
  "Create Case",
  "Generate Policy Plan",
  "Proceed to Sanitization",
  "Proceed to Verification",
  "Run Verification",
  "Proceed to Forensics",
  "Start Forensic Acquisition",
  "Proceed to Risk Assessment",
  "Proceed to Certificate",
  "Execute Sanitization",
  "Run Risk Assessment"
];

for (const label of buttonLabels) {
  const escaped = label.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  s = s.replace(
    new RegExp("(" + escaped + ")[^\\x00-\\x7F]+", "g"),
    "$1"
  );
}

s = s.replace(/[^\\x00-\\x7F]+(?=Yes|No)/g, "");
s = s.replace(/[^\\x00-\\x7F]+(?=\\{error\\})/g, "");
s = s.replace(/[^\\x00-\\x7F]+(?=\\{data\\.rationale\\})/g, "");
s = s.replace(/[^\\x00-\\x7F]+(?=Audit Trail)/g, "");

fs.writeFileSync(file, s, "utf8");
console.log("Workflow display cleanup applied.");
console.log("Backup:", backup);
