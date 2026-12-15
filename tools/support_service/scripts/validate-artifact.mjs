import assert from "node:assert/strict";
import { cp, mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import path from "node:path";
import { resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const projectRoot = resolve(fileURLToPath(new URL("..", import.meta.url)));
const workerPath = resolve(projectRoot, "dist/server/index.js");
const manifestPath = resolve(projectRoot, "dist/.openai/hosting.json");

const [source, manifest] = await Promise.all([
  readFile(workerPath, "utf8"),
  readFile(manifestPath, "utf8"),
]);
JSON.parse(manifest);

// Validate the complete emitted module tree in isolation. A data URL cannot
// resolve the restore module's relative import and can hide missing build files.
const temporary = await mkdtemp(path.join(tmpdir(), "kidde-worker-check-"));
try {
  await cp(resolve(projectRoot, "dist/server"), resolve(temporary, "server"), { recursive: true });
  await writeFile(resolve(temporary, "package.json"), JSON.stringify({ type: "module" }));
  const workerModule = await import(pathToFileURL(resolve(temporary, "server/index.js")).href);
  assert.equal(typeof workerModule.default?.fetch, "function", "Worker must export default.fetch");
  console.log("Artifact module tree is valid ESM and exports default.fetch");
} finally {
  await rm(temporary, { recursive: true, force: true });
}
