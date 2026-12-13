import { cp, rm } from "node:fs/promises";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const source = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const dist = join(source, "dist");
const target = resolve(source, "../lncrawl/server/web");

await rm(target, { recursive: true, force: true });
await cp(dist, target, { recursive: true });

console.log(`Synced ${dist} -> ${target}`);
