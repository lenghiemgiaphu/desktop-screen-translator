// Finds the control that an English label names on a screen in another language: the arm "verified" of RQ10, in the browser.
// The same steps as experiments/x7_model.py, x9_model.py and x11_unsure.py; scripts/check_finder.mjs compares the two.

const PLACES = 3;                          // the most similar labels that the second model looks at
const PREFIX = "query: ";                  // the encoder was trained with it
const MAX_LABEL = 32, MAX_PAIR = 48;       // tokens, as in the experiments
const START = 0, END = 2, UNKNOWN = 3;     // rows of pieces-latin.json
const SCRIPTS = { han: /\p{Script=Han}/u, kana: /[\p{Script=Hiragana}\p{Script=Katakana}ー]/u, hangul: /\p{Script=Hangul}/u, cyrillic: /\p{Script=Cyrillic}/u };

/** Cuts a text into the word pieces with the highest total score (the unigram model of SentencePiece). */
export class Pieces {
  constructor() {
    this.rows = new Map();                 // piece -> [score, script, row]
    this.longest = 1;
    this.lowest = 0;
  }

  add(script, pieces) {
    pieces.forEach(([piece, score], row) => {
      this.rows.set(piece, [score, script, row]);
      this.longest = Math.max(this.longest, [...piece].length);
      this.lowest = Math.min(this.lowest, score);
    });
  }

  static clean(text) {
    return text.replace(/\p{Cc}+/gu, " ").replace(/[\u200b-\u200f\u2028-\u202e\u2060\ufeff\u00ad]/g, "").normalize("NFKC").trim().replace(/\s+/g, " ");
  }

  /** [script, row] of every piece. */
  cut(text) {
    const cleaned = Pieces.clean(text);
    if (!cleaned) return [];
    const signs = [..."▁" + cleaned.replaceAll(" ", "▁")];
    const best = new Float64Array(signs.length + 1).fill(-Infinity), from = new Int32Array(signs.length + 1), which = new Array(signs.length + 1);
    best[0] = 0;
    for (let start = 0; start < signs.length; start++) {
      let piece = "";
      for (let end = start + 1; end <= Math.min(signs.length, start + this.longest); end++) {
        piece += signs[end - 1];
        const found = this.rows.get(piece);
        const score = found && !(found[1] === "latin" && found[2] <= UNKNOWN) ? found[0] : end === start + 1 ? this.lowest - 10 : null;
        if (score === null || best[start] + score <= best[end]) continue;
        best[end] = best[start] + score;
        from[end] = start;
        which[end] = found ? [found[1], found[2]] : ["latin", UNKNOWN];
      }
    }
    const out = [];
    for (let end = signs.length; end > 0; end = from[end]) {
      const unknown = which[end][0] === "latin" && which[end][1] === UNKNOWN;
      if (!(unknown && out.length && out[0][0] === "latin" && out[0][1] === UNKNOWN)) out.unshift(which[end]);      // unknown signs in a row count as one
    }
    return out;
  }
}

export class Finder {
  /** load(name) -> Promise<ArrayBuffer> of a file of the release; ort: the onnxruntime-web module. */
  constructor(load, ort) {
    Object.assign(this, { load, ort, pieces: new Pieces(), tables: {}, loading: {}, known: new Map() });
  }

  async start() {
    const json = async (name) => JSON.parse(new TextDecoder().decode(await this.load(name)));
    const open = async (name) => this.ort.InferenceSession.create(new Uint8Array(await this.load(name)), { executionProviders: ["wasm"] });
    this.json = json;
    this.config = await json("model.json");
    await this.need("latin");
    this.encoder = await open("encoder.onnx");
    this.verifier = await open("verifier.onnx");
    return this;
  }

  /** Loads the word pieces of a script once. */
  need(script) {
    return this.loading[script] ??= (async () => {
      const rows = this.config.pieces[script];
      const [pieces, bytes] = [await this.json(`pieces-${script}.json`), await this.load(`vectors-${script}.bin`)];
      this.tables[script] = { scale: new Float32Array(bytes, 0, rows), whole: new Int8Array(bytes, 4 * rows) };
      this.pieces.add(script, pieces);
    })();
  }

  async needFor(texts) {
    const all = texts.join(" ").normalize("NFKC");
    for (const [script, signs] of Object.entries(SCRIPTS)) if (signs.test(all)) await this.need(script);
  }

  /** Runs one network over token lists of any length. */
  async run(network, lists) {
    const size = this.config.size, length = Math.max(...lists.map((l) => l.length));
    const vectors = new Float32Array(lists.length * length * size), mask = new BigInt64Array(lists.length * length);
    lists.forEach((list, i) => list.forEach(([script, row], j) => {
      const { scale, whole } = this.tables[script], to = (i * length + j) * size, start = row * size;
      for (let k = 0; k < size; k++) vectors[to + k] = whole[start + k] * scale[row];
      mask[i * length + j] = 1n;
    }));
    const { out } = await network.run({ vectors: new this.ort.Tensor("float32", vectors, [lists.length, length, size]), mask: new this.ort.Tensor("int64", mask, [lists.length, length]) });
    return out.data;
  }

  /** Unit vectors. Every text is computed once, in parts of similar length. */
  async encode(texts) {
    await this.needFor(texts);
    const fresh = [...new Set(texts)].filter((t) => !this.known.has(t)).map((text) => ({
      text, list: [["latin", START], ...this.pieces.cut(PREFIX + text).slice(0, MAX_LABEL - 2), ["latin", END]] })).sort((a, b) => a.list.length - b.list.length);
    for (let i = 0; i < fresh.length; i += 8) {
      const part = fresh.slice(i, i + 8), data = await this.run(this.encoder, part.map((p) => p.list)), size = this.config.size;
      part.forEach(({ text }, j) => this.known.set(text, data.slice(j * size, (j + 1) * size)));
    }
    return texts.map((t) => this.known.get(t));
  }

  /** Log-odds that the English label and each label of the screen name the same control. */
  async compare(wanted, labels) {
    await this.needFor([wanted, ...labels]);
    const left = this.pieces.cut(wanted);
    return this.run(this.verifier, labels.map((label) => {
      const a = [...left], b = this.pieces.cut(label);
      while (a.length + b.length > MAX_PAIR - 4) (a.length > b.length ? a : b).pop();
      return [["latin", START], ...a, ["latin", END], ["latin", END], ...b, ["latin", END]];
    }));
  }

  /** The labels to mark, best first: [{ place, score }] with places in ``labels``. Empty: nothing on this screen is likely enough. */
  async find(wanted, labels, lang) {
    const [target, ...vectors] = await this.encode([wanted, ...labels]);
    const similar = vectors.map((v) => v.reduce((sum, x, i) => sum + x * target[i], 0));
    const order = similar.map((_, i) => i).sort((a, b) => similar[b] - similar[a] || a - b).slice(0, PLACES);
    const opinion = await this.compare(wanted, order.map((i) => labels[i]));
    const { weights, bias, limit } = this.config.rules[lang];
    return order.map((place, i) => {
      const lead = similar[place] - similar[order[i ? 0 : 1]];               // over the best other label of the screen
      const z = bias + weights[0] * similar[place] + weights[1] * lead + weights[2] * opinion[i];
      return { place, score: 1 / (1 + Math.exp(-z)) };
    }).filter((mark) => mark.score >= limit).sort((a, b) => b.score - a.score);
  }
}
