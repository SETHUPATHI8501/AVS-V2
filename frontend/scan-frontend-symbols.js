const fs = require("fs");
const path = require("path");

const root = "src";

function scan(dir) {
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name);

    if (entry.isDirectory()) {
      scan(full);
      continue;
    }

    if (!/\.(js|jsx|ts|tsx)$/.test(entry.name)) continue;

    const lines = fs.readFileSync(full, "utf8").split(/\r?\n/);

    lines.forEach((line, index) => {
      if (/[^\x00-\x7F]/.test(line) || /spaan|ð|â€|ï¿½/.test(line)) {
        console.log(`${full}:${index + 1}: ${line.trim()}`);
      }
    });
  }
}

console.log("=== NON-ASCII / POSSIBLE ENCODING ISSUES ===");
scan(root);
