// Run one exported function of a browser ES module in Node (v13 tests): node run_module.mjs <module> <function>,
// JSON arguments on stdin (a list), the JSON result on stdout.
import { readFileSync } from "node:fs";
import { pathToFileURL } from "node:url";

const [, , mod, fn] = process.argv;
const args = JSON.parse(readFileSync(0, "utf8") || "[]");
const m = await import(pathToFileURL(mod).href);
const out = await m[fn](...args);
process.stdout.write(JSON.stringify(out));
