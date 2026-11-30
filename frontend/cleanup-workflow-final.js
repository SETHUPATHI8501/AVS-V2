const fs = require("fs");

const file = "src/components/CaseWorkflow.js";
const backup = file + ".before-final-display-cleanup";

fs.copyFileSync(file, backup);
let s = fs.readFileSync(file, "utf8");

// The inspection confirmed the remaining non-ASCII characters
// are corrupted decorative symbols and punctuation.
s = s.replace(/[^\x00-\x7F]/g, "");

// Normalize the policy heading after removing its corrupted dash.
s = s.replace("Policy Plan  NIST", "Policy Plan - NIST");

// Remove the now-empty workflow progress separator.
s = s.replace(
  /<span style=\{\{ color: '#475569' \}\}><\/span>/g,
  ""
);

fs.writeFileSync(file, s, "utf8");

console.log("Remaining corrupted display characters removed.");
console.log("Backup:", backup);
