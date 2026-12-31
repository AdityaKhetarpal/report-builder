import { startPython } from "./python.js";

const root = new URL("./", import.meta.url);
const starting = (async () => {
  const { loadPyodide } = await import(new URL("python/pyodide.mjs", root));
  return startPython(loadPyodide, {
    indexURL: new URL("python/", root).href,
    async read(name, kind) {
      const response = await fetch(new URL(`python/${name}`, root));
      if (!response.ok) throw new Error(`${name}: ${response.status}`);
      return kind === "text" ? response.text() : response.arrayBuffer();
    },
  });
})();
starting.then(
  () => postMessage({ ready: true }),
  (error) => postMessage({ failed: String(error) }),
);

onmessage = async ({ data: { files, asOf, scenario } }) => {
  try {
    const python = await starting;
    postMessage(python.make(files, asOf, scenario));
  } catch (error) {
    postMessage({ failed: String(error) });
  }
};
