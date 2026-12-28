// The drawn desktop of the first screen. Without this script both results are simply shown.
{
  const stage = document.getElementById("stage");
  const hint = document.getElementById("hint");
  const programs = [...stage.querySelectorAll(".program")];
  const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const mouse = matchMedia("(hover: hover) and (pointer: fine)").matches;
  const cut = stage.appendChild(Object.assign(document.createElement("div"), { className: "cut" }));
  const wait = (ms) => new Promise((done) => setTimeout(done, ms));
  let touched = false;                     // the visitor has started: the opening scene must not interfere

  const inStage = (rect) => {
    const s = stage.getBoundingClientRect();
    return { left: rect.left - s.left, top: rect.top - s.top, right: rect.right - s.left, bottom: rect.bottom - s.top };
  };
  const place = (r) => Object.assign(cut.style, { left: `${r.left}px`, top: `${r.top}px`, width: `${r.right - r.left}px`, height: `${r.bottom - r.top}px` });
  const labels = (program) => [...program.querySelectorAll(".window li")];
  const hide = (program) => program.classList.add("waiting");

  function show(program, terms) {
    for (const row of program.querySelectorAll(".result li")) row.hidden = !terms.includes(row.dataset.term);
    program.classList.remove("waiting", "fresh");
    void program.offsetWidth;              // restarts the opening animation
    program.classList.add("fresh");
    const left = programs.find((p) => p.classList.contains("waiting"));
    hint.textContent = left ? `Now ${mouse ? "drag over" : "tap"} the same words in the ${left.dataset.name}`
      : "The same two words, and two different translations";
  }

  function area(program) {                 // the rectangle around all labels of a program
    const all = labels(program).map((li) => inStage(li.getBoundingClientRect()));
    return { left: all[0].left - 8, top: all[0].top + 4, right: all[0].right - 40, bottom: all[all.length - 1].bottom - 4 };
  }

  function fade() {
    cut.className = "cut on off";
    requestAnimationFrame(() => cut.classList.remove("on"));
  }

  async function capture(program, scene) {
    hide(program);
    const end = area(program);
    if (!still) {
      cut.className = "cut on";
      const start = performance.now(), length = 650;
      for (let t = 0; t < 1;) {
        t = Math.min(1, (performance.now() - start) / length);
        const eased = 1 - (1 - t) ** 3;
        place({ left: end.left, top: end.top, right: end.left + (end.right - end.left) * eased, bottom: end.top + (end.bottom - end.top) * eased });
        await new Promise(requestAnimationFrame);
        if (scene && touched) return;
      }
      await wait(250);
      if (scene && touched) return;
      fade();
    }
    show(program, labels(program).map((li) => li.dataset.term));
  }

  for (const program of programs) {
    const button = program.querySelector(".capture");
    const screen = program.querySelector(".window");
    button.hidden = false;
    button.addEventListener("click", () => { touched = true; capture(program); });

    screen.addEventListener("pointerdown", (down) => {
      if (down.button !== 0) return;
      touched = true;
      if (down.pointerType !== "mouse") return;            // a finger scrolls; its tap arrives as a click below
      down.preventDefault();
      screen.setPointerCapture(down.pointerId);
      const box = (e) => inStage({ left: Math.min(down.clientX, e.clientX), right: Math.max(down.clientX, e.clientX),
                                   top: Math.min(down.clientY, e.clientY), bottom: Math.max(down.clientY, e.clientY) });
      let last = null;
      hide(program);
      const move = (e) => { last = box(e); cut.className = "cut on"; place(last); };
      const up = (e) => {
        for (const [name, f] of [["pointermove", move], ["pointerup", up], ["pointercancel", up]]) screen.removeEventListener(name, f);
        if (!last || last.right - last.left < 8 || last.bottom - last.top < 8) { capture(program); return; }     // a plain click
        fade();
        const hit = labels(program).filter((li) => {
          const text = document.createRange();
          text.selectNodeContents(li);
          const r = inStage(text.getBoundingClientRect());
          return r.left < last.right && r.right > last.left && r.top < last.bottom && r.bottom > last.top;
        });
        if (hit.length) show(program, hit.map((li) => li.dataset.term));
        else hint.textContent = "No text in that area. Drag over the words in one of the windows";
      };
      for (const [name, f] of [["pointermove", move], ["pointerup", up], ["pointercancel", up]]) screen.addEventListener(name, f);
    });
    screen.addEventListener("click", (e) => { if (e.pointerType !== "mouse") capture(program); });
  }

  // One opening scene: the editor is captured, the spreadsheet is left for the visitor.
  if (!still) {
    programs.forEach(hide);
    document.fonts.ready.then(() => wait(700)).then(() => { if (!touched) capture(programs[0], true); });
  }
}
