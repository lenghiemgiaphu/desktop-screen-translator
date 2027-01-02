// The page of the finder. The upper part shows stored answers; the lower part asks the models in finder-worker.js.
const $ = (id) => document.getElementById(id);
const make = (tag, props = {}, ...children) => { const e = Object.assign(document.createElement(tag), props); e.append(...children); return e; };
const json = async (name) => (await fetch(name)).json();
const [{ english, languages }, { answers }] = await Promise.all([json("finder-screens.json"), json("finder-answers.json")]);

// ---- stored answers
const sentence = (n) => n === 0 ? "No label is marked: the model found nothing that fits well enough." : `${n === 1 ? "One label is" : `${n} labels are`} marked. Which one would you click?`;

function show() {
  const lang = $("language").value, wanted = Number($("wanted").value), gone = $("gone").checked;
  const { tag, title, labels } = languages[lang], marks = answers[lang][wanted][gone ? "gone" : "there"];
  $("title").textContent = title;
  $("title").lang = $("labels").lang = tag;
  $("labels").replaceChildren(...labels.flatMap((label, i) => gone && i === wanted ? [] : [make("li", { className: marks.includes(i) ? "marked" : "" }, label)]));
  $("found").textContent = sentence(marks.length);
  $("verdict").textContent = "";

  const judge = (choice) => {
    const right = gone ? null : wanted, name = (i) => `${labels[i]} means “${english[i]}”`;
    const meaning = marks.length ? ` ${marks.map(name).join(", ")}.` : "";
    let words;
    if (choice === right) words = gone ? `Right, the button is not on this screen.${meaning}` : `Right.${meaning}`;
    else if (gone) words = `That is the wrong button. “${english[wanted]}” is not on this screen, but the model marked a label anyway.${meaning}`;
    else words = `Not quite. The right label is ${labels[right]}${marks.includes(right) ? "" : ", and the model missed it"}.${meaning}`;
    $("verdict").textContent = words;
    for (const button of $("choices").children) button.setAttribute("aria-pressed", String(button.value === String(choice)));
    [...$("labels").children].forEach((item) => item.classList.toggle("right", !gone && item.textContent === labels[wanted]));
  };
  const option = (value, text, lang = "") => make("button", { type: "button", value: String(value), lang, onclick: () => judge(value) }, text);
  $("choices").replaceChildren(...marks.map((i) => option(i, labels[i], tag)), option(null, "None of these"));
  if (!marks.length) {
    $("choices").replaceChildren();
    $("verdict").textContent = gone ? "Right, the button is not on this screen." : `The button is there: ${labels[wanted]}. The model missed it.`;
  }
}
for (const id of ["language", "wanted", "gone"]) $(id).addEventListener("change", show);
$("task").addEventListener("submit", (event) => event.preventDefault());
show();

// ---- the visitor's own labels
const MOST = 60;                           // labels; the test used 30
const example = ["Drucken…", "Druckvorschau", "Seite einrichten", "Senden an", "Eigenschaften", "Schriftart", "Absatz", "Tabelle einfügen", "Bild einfügen", "Rechtschreibung prüfen"];
let worker = null, busy = false;

function state(ready, text) {
  busy = false;
  $("find").disabled = !ready;
  $("load").disabled = ready;
  $("progress").textContent = text;
}

function answer(marks, labels, tag) {
  const list = make("ol", { lang: tag }, ...marks.map(({ place }) => make("li", {}, labels[place])));
  const note = marks.length ? "Check before you click: the right button may not be among them." : "The model found no label that fits well enough.";
  $("own-answer").replaceChildren(...(marks.length ? [list] : []), make("p", {}, note));
}

if ($("own").dataset.models !== "yes") {
  $("load").hidden = true;
  $("ask").hidden = true;
  $("progress").textContent = "The models are not online yet, so only the prepared screens above work.";
} else {
  $("own-labels").value = example.join("\n");
  $("own-language").value = "de";
  let asked = null;
  $("load").addEventListener("click", () => {
    $("load").disabled = true;
    $("progress").textContent = "Loading…";
    if (!worker) {
      worker = new Worker(new URL("finder-worker.js", import.meta.url), { type: "module" });
      worker.onerror = () => { worker = null; state(false, "This browser could not start the models."); };
      worker.onmessage = ({ data }) => {
        if (data.loaded) $("progress").textContent = `Loading… ${Math.round(data.loaded / 1e6)} MB`;
        else if (data.ready) state(true, "The models are ready.");
        else if (data.marks) { state(true, "The models are ready."); answer(data.marks, asked.labels, asked.tag); }
        else if (data.failed && asked) { state(true, "The models are ready."); $("own-answer").textContent = "That did not work. Check your connection and try again."; }
        else state(false, "Loading failed. Check your connection and try again.");
      };
    }
    worker.postMessage({});
  });
  $("ask").addEventListener("submit", (event) => {
    event.preventDefault();
    if (!worker || busy || $("find").disabled) return;
    const labels = [...new Set($("own-labels").value.split("\n").map((l) => l.trim().slice(0, 200)).filter(Boolean))], wanted = $("own-wanted").value.trim();
    if (labels.length < 3 || labels.length > MOST || !wanted) {
      $("own-answer").textContent = wanted ? `Enter 3 to ${MOST} different labels, one on each line.` : "Enter the English name of the button.";
      return;
    }
    const lang = $("own-language").value;
    asked = { labels, tag: languages[lang].tag };
    busy = true;
    $("find").disabled = true;
    $("own-answer").textContent = "Comparing…";
    worker.postMessage({ wanted, labels, lang });
  });
}
