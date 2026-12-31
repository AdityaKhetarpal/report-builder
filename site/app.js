import { render } from "./render.js";

const TIME_LIMIT = 30_000;
const $ = (selector) => document.querySelector(selector);
const form = $("#demo");
const output = $("#result");
const status = $("#status");
const button = form.querySelector("[type=submit]");
const editor = $("#editor");
const fileTabs = $("#files");

const start = JSON.parse($("#start").textContent);
const files = { ...start.files };
const STORES = "queries/stores.sql";
let openFile = "report.toml";
let downloadUrl = "";

// --- Python, in a worker so the page never freezes ---------------------------------------------

let worker, ready, settle;

function wake() {
  if (worker) return ready;
  worker = new Worker(new URL("./worker.js", import.meta.url), { type: "module" });
  ready = new Promise((resolve, reject) => {
    worker.onmessage = ({ data }) => {
      if (data.ready) resolve();
      else if (data.failed) {
        reject(new Error(data.failed));
        settle?.reject(new Error(data.failed));
      } else settle?.resolve(data);
    };
    worker.onerror = (event) => {
      reject(new Error(event.message || "Python could not start"));
      settle?.reject(new Error(event.message));
    };
  });
  ready.catch(sleep);
  return ready;
}

function sleep() {
  worker?.terminate();
  worker = undefined;
}

async function make(job) {
  await wake();
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => {
      sleep(); // The only way to stop a query that never ends.
      reject(new Error("slow"));
    }, TIME_LIMIT);
    const done = (finish) => (value) => {
      clearTimeout(timer);
      finish(value);
    };
    settle = { resolve: done(resolve), reject: done(reject) };
    worker.postMessage(job);
  });
}

// --- The form -----------------------------------------------------------------------------------

// Start loading as soon as someone shows interest, so the button feels quick.
for (const type of ["pointerdown", "focusin"]) {
  form.addEventListener(type, () => wake().catch(() => {}), { once: true });
}

form.addEventListener("change", (event) => {
  if (event.target.name !== "scenario") return;
  // One story also changes a query. Leave the visitor's own edits alone.
  const plain = start.files[STORES];
  const story = start.managersSql;
  if (files[STORES] === plain || files[STORES] === story) {
    files[STORES] = event.target.value === "managers" ? story : plain;
    if (openFile === STORES) editor.value = files[STORES];
  }
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (button.disabled) return;
  const choice = new FormData(form);
  button.disabled = true;
  let loaded = false;
  status.textContent = "Starting Python in your browser. The first time takes a few seconds.";
  wake().then(
    () => {
      loaded = true;
      if (button.disabled) status.textContent = "Running the queries and checks…";
    },
    () => {},
  );
  try {
    const { result, bytes } = await make({
      files,
      asOf: choice.get("month"),
      scenario: choice.get("scenario"),
    });
    show(result, bytes);
    status.textContent = "";
  } catch (error) {
    status.textContent =
      error.message === "slow"
        ? "That query ran for 30 seconds, so it was stopped. Try a simpler one."
        : loaded
          ? "Something went wrong while making the report. Please try again."
          : "Python could not load. Check your connection and try again.";
    console.error(error);
  } finally {
    button.disabled = false;
  }
});

function show(result, bytes) {
  output.innerHTML = render(result);
  URL.revokeObjectURL(downloadUrl);
  if (bytes) {
    const type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";
    downloadUrl = URL.createObjectURL(new Blob([bytes], { type }));
    $("#download").href = downloadUrl;
  }
  output.focus({ preventScroll: true });
  const top = output.getBoundingClientRect().top;
  if (top < 0 || top > innerHeight * 0.6) output.scrollIntoView({ block: "start" });
}

// --- Tabs: the sheets in the preview, and the files in the editor --------------------------------

function select(tab, move) {
  const tabs = [...tab.closest("[role=tablist]").querySelectorAll("[role=tab]")];
  for (const other of tabs) {
    const on = other === tab;
    other.setAttribute("aria-selected", on);
    other.tabIndex = on ? 0 : -1;
  }
  if (move) tab.focus();
  if (tab.dataset.file) {
    openFile = tab.dataset.file;
    editor.value = files[openFile];
    editor.setAttribute("aria-label", openFile);
  } else {
    for (const other of tabs) {
      document.getElementById(other.getAttribute("aria-controls")).hidden = other !== tab;
    }
  }
}

document.addEventListener("click", (event) => {
  const tab = event.target.closest("[role=tab]");
  if (tab) select(tab);
});

document.addEventListener("keydown", (event) => {
  const tab = event.target.closest?.("[role=tab]");
  const step = { ArrowRight: 1, ArrowLeft: -1 }[event.key];
  if (!tab || !step) return;
  const tabs = [...tab.closest("[role=tablist]").querySelectorAll("[role=tab]")];
  select(tabs[(tabs.indexOf(tab) + step + tabs.length) % tabs.length], true);
  event.preventDefault();
});

editor.addEventListener("input", () => {
  files[openFile] = editor.value;
});

$("#reset").addEventListener("click", () => {
  Object.assign(files, start.files);
  if (new FormData(form).get("scenario") === "managers") files[STORES] = start.managersSql;
  editor.value = files[openFile];
  status.textContent = "The files are back to the example.";
});

editor.value = files[openFile];
select(fileTabs.querySelector("[role=tab]"));
