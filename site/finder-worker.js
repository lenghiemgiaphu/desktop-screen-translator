// Runs the models beside the page, so that it stays responsive. Messages: see finder.js.
import { Finder } from "./finder-model.js";

const FOLDER = new URL("finder/", import.meta.url);
let finder = null, loaded = 0;

async function load(name) {
  const reply = await fetch(new URL(name, FOLDER));
  if (!reply.ok) throw new Error(`${name}: ${reply.status}`);
  const parts = [];
  for (const reader = reply.body.getReader(); ;) {
    const { done, value } = await reader.read();
    if (done) break;
    parts.push(value);
    loaded += value.length;
    postMessage({ loaded });
  }
  return new Blob(parts).arrayBuffer();
}

async function start() {
  const ort = await import(new URL("ort.wasm.min.mjs", FOLDER));
  ort.env.wasm.wasmPaths = FOLDER.href;
  ort.env.wasm.numThreads = 1;             // more threads need headers that GitHub Pages does not send
  return new Finder(load, ort).start();
}

onmessage = async ({ data }) => {
  try {
    finder ??= start();
    const ready = await finder;
    postMessage(data.wanted ? { marks: await ready.find(data.wanted, data.labels, data.lang) } : { ready: true });
  } catch (error) {
    if (!data.wanted) finder = null;       // loading can be tried again
    postMessage({ failed: String(error) });
  }
};
