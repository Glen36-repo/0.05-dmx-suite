// Run exported functions of browser ES modules in Node (v13 tests): one long-lived process per test module, so the
// tests don't pay Node's start-up for every call (slow on Windows runners). Requests come one per line on stdin as
// JSON {"module": path, "fn": name, "args": [...]}; each gets one line back on stdout: {"ok": true, "result": ...}
// or {"ok": false, "error": "..."}. Stdin is read with readline (async), not readFileSync(0), which can stall or
// throw on Windows pipes. The process ends when stdin closes.
import { createInterface } from "node:readline";
import { pathToFileURL } from "node:url";

const rl = createInterface({ input: process.stdin, crlfDelay: Infinity });
for await (const line of rl) {
  if (!line.trim()) continue;
  let reply;
  try {
    const { module, fn, args = [] } = JSON.parse(line);
    const m = await import(pathToFileURL(module).href);
    reply = { ok: true, result: await m[fn](...args) };
  } catch (e) {
    reply = { ok: false, error: String(e?.stack || e) };
  }
  process.stdout.write(JSON.stringify(reply) + "\n");
}
