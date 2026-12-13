import { execFileSync } from "node:child_process";
import { existsSync } from "node:fs";

const base = process.env.LNCRAWL_API ?? "http://127.0.0.1:8181";
const binary =
  process.platform === "win32"
    ? "node_modules/.bin/openapi-typescript.cmd"
    : "node_modules/.bin/openapi-typescript";

if (!existsSync(binary)) {
  console.error("openapi-typescript is missing; run `npm install` first.");
  process.exit(1);
}

console.log(`Generating src/api/schema.d.ts from ${base}/openapi.json`);
execFileSync(binary, [`${base}/openapi.json`, "-o", "src/api/schema.d.ts"], {
  stdio: "inherit",
});
