// Builds the site into ../web. The first report on the page is made here by the real package,
// running in the same Python-for-browsers that visitors get.

import { createHash } from "node:crypto";
import { cp, mkdir, readFile, readdir, rm, writeFile } from "node:fs/promises";
import { dirname, join, relative } from "node:path";
import { fileURLToPath } from "node:url";
import { loadPyodide } from "pyodide";
import { startPython } from "./python.js";
import { render } from "./render.js";

const here = dirname(fileURLToPath(import.meta.url));
const source = join(here, "..", "src");
const web = join(here, "..", "web");
const python = join(web, "python");

const WHEELS = {
  "xlsxwriter.whl": [
    "https://files.pythonhosted.org/packages/ec/ae/fff452ce6310e87e8b94ea9b941123320b0b1567367466afab7c9ef8d60c/xlsxwriter-3.3.7-py3-none-any.whl",
    "84de3a3305e003b4d5a8dfaa48af9b62dc0f3c8a216bda967d032e9e6ec738ae",
  ],
  "tzdata.whl": [
    "https://files.pythonhosted.org/packages/0a/66/9a06c2227fedfd4919f0eaaa8b94377d9730882a7e4f95823c9a331ab5e1/tzdata-2026.6-py2.py3-none-any.whl",
    "0a10eec6e13ef16b627fabed9a5f2ba61a62b1c67f327305f4e7e412a70b4aec",
  ],
};

await rm(web, { recursive: true, force: true });
await mkdir(python, { recursive: true });

// Python itself.
const pyodide = join(here, "node_modules", "pyodide");
for (const name of ["pyodide.mjs", "pyodide.asm.mjs", "pyodide.asm.wasm", "python_stdlib.zip", "pyodide-lock.json"]) {
  await cp(join(pyodide, name), join(python, name));
}

// The two packages it needs, checked against known hashes.
for (const [name, [url, sha256]] of Object.entries(WHEELS)) {
  const response = await fetch(url);
  if (!response.ok) throw new Error(`${url}: ${response.status}`);
  const bytes = Buffer.from(await response.arrayBuffer());
  const found = createHash("sha256").update(bytes).digest("hex");
  if (found !== sha256) throw new Error(`${name} has the wrong hash: ${found}`);
  await writeFile(join(python, name), bytes);
}

// This repository's own package, as text.
const texts = { "demo.py": await readFile(join(here, "demo.py"), "utf8") };
for (const entry of await readdir(join(source, "report_builder"), { recursive: true, withFileTypes: true })) {
  const path = join(entry.parentPath, entry.name);
  if (entry.isFile() && !path.includes("__pycache__")) {
    texts[relative(source, path).replaceAll("\\", "/")] = await readFile(path, "utf8");
  }
}
await writeFile(join(python, "package.json"), JSON.stringify(texts));

// Make the report the page opens with.
const engine = await startPython(loadPyodide, {
  async read(name, kind) {
    const bytes = await readFile(join(python, name));
    return kind === "text" ? bytes.toString("utf8") : new Uint8Array(bytes);
  },
});
const files = engine.template();
const { result, bytes } = engine.make(files, "2027-01-01", "fine");
if (!result.written) throw new Error(`The example report failed: ${JSON.stringify(result)}`);
await mkdir(join(web, "sample"));
await writeFile(join(web, "sample", result.file), bytes);

const start = JSON.stringify({ files, managersSql: engine.withManagers(files["queries/stores.sql"]) });
const tabs = Object.keys(files).map(
  (name) => `<button type="button" role="tab" aria-controls="editor" data-file="${name}">${name.replace("queries/", "")}</button>`,
);
const page = (await readFile(join(here, "index.html"), "utf8"))
  .replace("<!--result-->", () => render(result))
  .replace("<!--files-->", () => tabs.join(""))
  .replace("<!--start-->", () => start.replaceAll("<", "\\u003c"));
await writeFile(join(web, "index.html"), page);

for (const name of ["style.css", "app.js", "render.js", "python.js", "worker.js", "favicon.svg"]) {
  await cp(join(here, name), join(web, name));
}
await mkdir(join(web, "fonts"));
for (const part of ["latin", "latin-ext"]) {
  await cp(
    join(here, "node_modules/@fontsource-variable/anek-latin/files", `anek-latin-${part}-wght-normal.woff2`),
    join(web, "fonts", `${part}.woff2`),
  );
}
console.log(`Built ${web} with ${result.file} and ${result.checks.length} checks.`);
