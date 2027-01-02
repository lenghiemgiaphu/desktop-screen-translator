// Compares the browser version of the finder with the unchanged models, and writes the answers that site/finder.html shows before the models are loaded.
//
//     node scripts/check_finder.mjs <out>        # <out>: the folder that scripts/export_finder.py made
//
// It runs the same files and the same code as the page. Node.js 20 or newer, no packages.
import { readFileSync, writeFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { Finder } from "../site/finder-model.js";

const site = join(dirname(dirname(fileURLToPath(import.meta.url))), "site");
const out = resolve(process.argv[2]), folder = join(out, "finder");
const read = (path) => JSON.parse(readFileSync(path, "utf8"));
const ort = await import(pathToFileURL(join(folder, "ort.wasm.min.mjs")));
ort.env.wasm.numThreads = 1;                                  // as on GitHub Pages
const finder = await new Finder(async (name) => new Uint8Array(readFileSync(join(folder, name))).buffer, ort).start();

const answers = {};
const { english, languages } = read(join(site, "finder-screens.json"));
for (const [lang, { labels }] of Object.entries(languages)) {
  answers[lang] = [];
  for (let i = 0; i < english.length; i++) {
    const marks = async (screen) => (await finder.find(english[i], screen, lang)).map(({ place }) => labels.indexOf(screen[place]));
    answers[lang].push({ there: await marks(labels), gone: await marks(labels.filter((_, j) => j !== i)) });
  }
}
writeFileSync(join(site, "finder-answers.json"), JSON.stringify({ note: "Written by scripts/check_finder.mjs: places in the lists of finder-screens.json, best first.", answers })
  .replace(/\],"/g, '],\n"').replace(/\[\{/g, "[\n{").replace(/\},\{/g, "},\n{") + "\n");

for (const [lang, screens] of Object.entries(read(join(out, "reference.json")))) {
  const { weights, bias, limit } = finder.config.rules[lang];
  const count = { cases: 0, same: 0, there: 0, shownBefore: 0, shownNow: 0, gone: 0, emptyBefore: 0, emptyNow: 0 };
  for (const { labels, cases } of screens) {
    for (const { wanted, present, found, features } of cases) {
      const size = labels.length - 1, screen = present ? labels.slice(0, size) : labels.filter(([name]) => name !== wanted);
      const before = found.filter((_, i) => 1 / (1 + Math.exp(-(bias + features[i].reduce((sum, x, k) => sum + x * weights[k], 0)))) >= limit);
      const now = (await finder.find(wanted, screen.map(([, local]) => local), lang)).map(({ place }) => screen[place][0]);
      count.cases++;
      count.same += before.length === now.length && before.every((name) => now.includes(name));
      if (present) { count.there++; count.shownBefore += before.includes(wanted); count.shownNow += now.includes(wanted); }
      else { count.gone++; count.emptyBefore += !before.length; count.emptyNow += !now.length; }
    }
  }
  const share = (a, b) => `${(100 * a / b).toFixed(1)} %`;
  console.log(`${lang}: same marks ${share(count.same, count.cases)} of ${count.cases}; control marked ${share(count.shownBefore, count.there)} -> ${share(count.shownNow, count.there)};`,
    `empty without it ${share(count.emptyBefore, count.gone)} -> ${share(count.emptyNow, count.gone)}`);
}
