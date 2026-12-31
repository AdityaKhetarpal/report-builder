// Loads Python and the report_builder package. Runs in a browser worker and in build.mjs.

export async function startPython(loadPyodide, { indexURL, read }) {
  const python = await loadPyodide(indexURL ? { indexURL } : {});
  for (const name of ["xlsxwriter.whl", "tzdata.whl"]) {
    python.unpackArchive(await read(name, "bytes"), "wheel");
  }
  const site = python.runPython("import site; site.getsitepackages()[0]");
  const sources = JSON.parse(await read("package.json", "text"));
  for (const [path, text] of Object.entries(sources)) {
    const full = `${site}/${path}`;
    python.FS.mkdirTree(full.slice(0, full.lastIndexOf("/")));
    python.FS.writeFile(full, text);
  }
  python.runPython("import importlib; importlib.invalidate_caches()");
  const demo = python.pyimport("demo");
  return {
    template: () => demo.template().toJs({ dict_converter: Object.fromEntries }),
    withManagers: (sql) => demo.with_managers(sql),
    make(files, asOf, scenario) {
      const result = JSON.parse(demo.make(python.toPy(files), asOf, scenario));
      const bytes = result.written ? python.FS.readFile(result.path) : null;
      return { result, bytes };
    },
  };
}
