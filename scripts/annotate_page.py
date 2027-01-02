#!/usr/bin/env python3
"""Annotate and check real screenshots (RQ3 / X3) in the browser: the picture beside the text that is typed.

    python scripts/annotate_page.py                       # pictures wait in data/screens/inbox/
    python scripts/annotate_page.py --inbox <folder>      # or in any other folder; it is only read

The page has two parts. "Gán nhãn": pick a picture of the inbox, fill in what it shows and type its text. "Kiểm tra": a second
person compares each text with its picture and confirms or corrects it. Every rule is the one of scripts/screens_tools.py;
this file only shows pictures and passes the answers on. The text of an OCR engine is never shown, for the reason given in
scripts/annotate_screens.py. The page is in Vietnamese because the owner and the second person read it.

Nothing leaves the computer: the server listens on 127.0.0.1 only. Any website open in the same browser could still send
requests to that address, so each address contains a random key and the Host header must be the local one.
"""
from __future__ import annotations

import argparse
import json
import secrets
import sys
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock
from typing import Dict, List, Optional, Sequence, Tuple

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import annotate_screens as an  # noqa: E402
import screens_tools as st  # noqa: E402

INBOX = st.DATA / "inbox"
MAX_BODY_BYTES = 200_000
WINDOWS_DPI = 96                        # 100 % scale; the Snipping Tool writes the real value into the PNG


def scale_of(info: Dict[str, object]) -> Optional[int]:
    """Display scale from the resolution stored in a PNG, or None when it says nothing useful."""
    dpi = info.get("dpi")
    if not isinstance(dpi, tuple):
        return None
    percent = round(float(dpi[0]) / WINDOWS_DPI * 100)
    return percent if st.MIN_SCALE_PERCENT <= percent <= st.MAX_SCALE_PERCENT else None


def waiting(inbox: Path, root: Path) -> List[Dict[str, object]]:
    """PNG files of the inbox that are not annotated yet, oldest first."""
    from PIL import Image
    done = {r.get("sha256") for r in st.read_annotations(root)}
    out: List[Dict[str, object]] = []
    files = [p for p in inbox.iterdir() if p.suffix.lower() == ".png" and p.is_file()] if inbox.is_dir() else []
    for path in sorted(files, key=lambda p: (p.stat().st_mtime, p.name)):
        if st.sha256_file(path) in done:
            continue
        try:
            with Image.open(path) as im:
                out.append({"name": path.name, "width": im.width, "height": im.height, "scale_percent": scale_of(im.info)})
        except OSError:
            continue                                # still being written, or not a picture
    return out


def state(inbox: Path, root: Path) -> Dict[str, object]:
    rows = st.read_annotations(root)
    return {"waiting": waiting(inbox, root), "rows": rows, "progress": st.progress(rows), "categories": st.CATEGORIES, "langs": st.LANGS,
            "apps": sorted({str(r["app"]) for r in rows}), "max_cap_height": st.MAX_SMALL_CAP_HEIGHT_PX,
            "problems": st.check_rows(rows, root)}


def picture(kind: str, name: str, inbox: Path, root: Path) -> Optional[Path]:
    """Only files that the page lists itself: a name from the browser is compared, never joined to a path."""
    if kind == "inbox":
        return next((p for p in inbox.iterdir() if p.name == name and p.suffix.lower() == ".png"), None) if inbox.is_dir() else None
    return next((st.paths(root)["root"] / str(r["image"]) for r in st.read_annotations(root) if r["id"] == name), None)


def _whole(value: object) -> Optional[int]:
    text = str(value if value is not None else "").strip()
    if not text:
        return None
    if not text.isdigit():
        raise st.ScreensError(f"{text!r} is not a whole number")
    return int(text)


def save(action: str, data: Dict[str, object], inbox: Path, root: Path) -> Dict[str, object]:
    def text(key: str) -> str:
        return str(data.get(key) or "")
    lines = an.read_lines(text("text"))
    if action == "check":
        return an.mark_checked(text("id"), lines, text("checker"), root)
    source = picture("inbox", text("name"), inbox, root)
    if source is None:
        raise st.ScreensError("the picture is no longer in the inbox")
    category = text("category")
    return an.add(source, category, text("lang"), text("app"), text("annotator"), lines, root,
                  confirm_no_personal_data=data.get("no_personal_data") is True,
                  cap_height_px=_whole(data.get("cap_height_px")) if category == "small_font" else None,
                  theme=text("theme") or None, scale_percent=_whole(data.get("scale_percent")))


def make_server(inbox: Path, root: Path = st.DATA, port: int = 0) -> Tuple[ThreadingHTTPServer, str]:
    """(server, address of the page)."""
    key = secrets.token_urlsafe(16)
    lock = Lock()                                   # two quick clicks must not write the file at the same time

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args) -> None:
            pass

        def answer(self, status: int, body: bytes, kind: str) -> None:
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def answer_json(self, status: int, value: object) -> None:
            self.answer(status, json.dumps(value, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

        def parts(self) -> Optional[List[str]]:
            """The path after the key, or None (already answered) for a request that did not come from the page."""
            from urllib.parse import unquote
            port_now = self.server.server_address[1]
            pieces = [unquote(p) for p in self.path.split("?")[0].split("/")[1:]]
            if self.headers.get("Host") not in (f"127.0.0.1:{port_now}", f"localhost:{port_now}") or pieces[0] != key:
                self.answer(403, b"forbidden", "text/plain")
                return None
            return pieces[1:]

        def do_GET(self) -> None:  # noqa: N802 - name given by the base class
            parts = self.parts()
            if parts is None:
                return
            if parts == [""]:
                self.answer(200, PAGE.encode("utf-8"), "text/html; charset=utf-8")
            elif parts == ["state"]:
                try:
                    self.answer_json(200, state(inbox, root))
                except st.ScreensError as exc:
                    self.answer_json(500, {"error": str(exc)})
            elif len(parts) == 3 and parts[0] == "picture":
                path = picture(parts[1], parts[2], inbox, root)
                if path is not None and path.is_file():
                    self.answer(200, path.read_bytes(), "image/png")
                else:
                    self.answer(404, b"not found", "text/plain")
            else:
                self.answer(404, b"not found", "text/plain")

        def do_POST(self) -> None:  # noqa: N802
            parts = self.parts()
            if parts is None:
                return
            size = int(self.headers.get("Content-Length") or 0)
            if parts not in (["add"], ["check"]) or not 0 < size <= MAX_BODY_BYTES:
                self.answer(404, b"not found", "text/plain")
                return
            try:
                data = json.loads(self.rfile.read(size))
                with lock:
                    record = save(parts[0], data if isinstance(data, dict) else {}, inbox, root)
                self.answer_json(200, {"id": record["id"]})
            except (ValueError, OSError) as exc:    # ScreensError is a ValueError
                self.answer_json(400, {"error": str(exc)})

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    return server, f"http://127.0.0.1:{server.server_address[1]}/{key}/"


PAGE = """<!DOCTYPE html>
<html lang="vi"><head><meta charset="utf-8"><title>Gán nhãn ảnh màn hình</title>
<style>
:root { color-scheme: light; --line:#c9ced6; --blue:#1f5fbf; }
* { box-sizing:border-box } body { margin:0; font:16px/1.5 "Segoe UI",system-ui,sans-serif; color:#1b1f24; background:#f4f5f7 }
header { display:flex; gap:12px; align-items:center; padding:10px 16px; background:#fff; border-bottom:1px solid var(--line) }
button { font:inherit; padding:6px 14px; border:1px solid var(--line); border-radius:6px; background:#fff; cursor:pointer }
button[aria-pressed=true], button.main { background:var(--blue); border-color:var(--blue); color:#fff }
main { display:grid; grid-template-columns:minmax(0,3fr) minmax(360px,2fr); gap:16px; padding:16px }
#view { overflow:auto; height:calc(100vh - 190px); border:1px solid var(--line); background:#d9dde3 }
#view img { display:block; image-rendering:pixelated } #view.measuring img { cursor:crosshair }
label { display:block; margin-bottom:10px } input,select,textarea { font:inherit; width:100%; padding:6px 8px; border:1px solid var(--line); border-radius:6px; background:#fff }
textarea { height:260px; font-family:Consolas,monospace; white-space:pre; overflow:auto } .row { display:grid; grid-template-columns:1fr 1fr; gap:12px }
label.tick { display:flex; gap:8px } label.tick input { width:auto } #message { min-height:1.5em; font-weight:600 } #message.bad { color:#b3261e } #message.good { color:#1d7a3a }
table { border-collapse:collapse; font-size:14px } td,th { padding:2px 12px 2px 0; text-align:left } .bar { display:flex; gap:10px; align-items:center; margin-bottom:8px } .bar input { width:160px }
:focus-visible { outline:3px solid #f0a020 } [hidden] { display:none !important }
</style></head><body>
<header><strong>Ảnh màn hình thật (RQ3)</strong>
<button id="tab-add" aria-pressed="true">Gán nhãn</button><button id="tab-check" aria-pressed="false">Kiểm tra (người thứ hai)</button>
<span id="count"></span></header>
<main><section>
<div class="bar"><button id="before">Trước</button><button id="after">Sau</button><span id="name"></span>
<span>Phóng to</span><input id="zoom" type="range" min="1" max="8" step="1" value="2" aria-label="Phóng to"></div>
<div id="view"><img id="picture" alt=""></div><p id="problems"></p></section>
<section><form id="form">
<div id="only-add">
<label>Loại ảnh<select id="category"></select></label>
<label>Tên app hoặc trang web (luôn viết giống nhau)<input id="app" list="apps" autocomplete="off"><datalist id="apps"></datalist></label>
<div class="row"><label>Nền<select id="theme"><option value="">(chọn)</option><option value="light">sáng</option><option value="dark">tối</option></select></label>
<label>Tỉ lệ màn hình (%)<input id="scale" inputmode="numeric"></label></div>
<div class="row"><label>Ngôn ngữ<select id="lang"></select></label><label>Mã người gõ (không ghi tên thật)<input id="annotator"></label></div>
<div id="cap-box" hidden><label>Chiều cao chữ hoa (px)<input id="cap" inputmode="numeric"></label>
<button type="button" id="measure">Đo: bấm mép trên rồi mép dưới của một chữ hoa</button></div></div>
<label id="only-check" hidden>Mã người kiểm tra (khác người gõ)<input id="checker"></label>
<label>Chữ trong ảnh, mỗi dòng một chuỗi, từ trên xuống dưới, trái sang phải<textarea id="text" spellcheck="false" wrap="off"></textarea></label>
<label class="tick" id="private-box"><input type="checkbox" id="private">Ảnh không có thông tin riêng tư (tên, email, tin nhắn, mã, đường dẫn cá nhân)</label>
<button class="main" id="save">Lưu</button><p id="message" role="status"></p></form>
<table id="progress"></table></section></main>
<script>
const $ = id => document.getElementById(id);
const NAMES = {light_ui:"Giao diện sáng", dark_mode:"Nền tối", small_font:"Chữ nhỏ", menu:"Menu", dialog:"Hộp thoại", code:"Code / terminal",
  web_page:"Trang web", game_hud:"Game", cjk:"Chữ Trung, Nhật, Hàn"};
let data = null, mode = "add", at = 0, edge = null;
const list = () => mode === "add" ? data.waiting : data.rows.filter(r => r.status !== "checked");
function say(text, good) { $("message").textContent = text; $("message").className = good ? "good" : "bad"; }
function zoom() { const i = $("picture"); i.style.width = i.naturalWidth * $("zoom").value / devicePixelRatio + "px"; }
function options(select, values, label) { if (select.options.length) return; for (const v of values) select.add(new Option(label(v), v)); }
function capBox() { $("cap-box").hidden = $("category").value !== "small_font"; }
function show() {
  const items = list(); at = Math.max(0, Math.min(at, items.length - 1)); const item = items[at]; edge = null; $("view").className = "";
  $("count").textContent = (mode === "add" ? "Chưa gán nhãn: " : "Chưa kiểm tra: ") + items.length;
  $("tab-add").setAttribute("aria-pressed", mode === "add"); $("tab-check").setAttribute("aria-pressed", mode === "check");
  $("only-add").hidden = $("private-box").hidden = mode !== "add"; $("only-check").hidden = mode !== "check";
  $("save").disabled = !item; $("save").textContent = mode === "add" ? "Lưu" : "Đúng hết, xác nhận"; $("private").checked = false; $("cap").value = "";
  $("picture").hidden = !item; $("text").value = "";
  if (!item) { $("name").textContent = mode === "add" ? "Thư mục chờ không còn ảnh PNG nào." : "Không còn ảnh nào cần kiểm tra."; return; }
  const name = mode === "add" ? item.name : item.id;
  $("name").textContent = (at + 1) + "/" + items.length + "  " + name + "  " + item.width + "x" + item.height + (mode === "check" ? "  " + item.app : "");
  $("picture").src = "picture/" + (mode === "add" ? "inbox/" : "saved/") + encodeURIComponent(name);
  if (mode === "check") $("text").value = item.lines.join("\\n"); else if (item.scale_percent) $("scale").value = item.scale_percent;
}
async function load() {
  const answer = await fetch("state"); const value = await answer.json(); if (!answer.ok) { say(value.error, false); return; }
  data = value; options($("category"), data.categories, v => NAMES[v] || v); options($("lang"), data.langs, v => v); capBox();
  $("apps").replaceChildren(...data.apps.map(a => new Option(a, a)));
  $("problems").textContent = data.problems.length ? "Cần sửa: " + data.problems.slice(0, 3).join("; ") : "";
  const table = $("progress"); table.replaceChildren();
  const line = (cells, tag) => { const tr = table.insertRow(); for (const c of cells) { const e = document.createElement(tag); e.textContent = c; tr.append(e); } };
  line(["Loại", "Ảnh", "App", "Đã kiểm tra"], "th");
  for (const p of data.progress) line([NAMES[p.category], p.images + "/" + p.target_images, p.apps + (p.target_apps ? "/" + p.target_apps : ""), p.checked], "td");
  show();
}
$("picture").onload = zoom; $("zoom").oninput = zoom; $("category").onchange = capBox;
$("before").onclick = () => { at--; show(); }; $("after").onclick = () => { at++; show(); };
$("tab-add").onclick = () => { mode = "add"; at = 0; say("", true); show(); }; $("tab-check").onclick = () => { mode = "check"; at = 0; say("", true); show(); };
$("measure").onclick = () => { edge = null; $("view").className = "measuring"; $("zoom").value = 8; zoom(); say("Bấm vào mép trên của một chữ hoa.", true); };
$("picture").onclick = e => {
  if ($("view").className !== "measuring") return;
  const i = $("picture"), y = e.offsetY / i.clientHeight * i.naturalHeight;
  if (edge === null) { edge = y; say("Bấm vào mép dưới của chữ đó.", true); return; }
  const height = Math.round(Math.abs(y - edge)); $("cap").value = height; $("view").className = ""; $("zoom").value = 2; zoom();
  say(height > data.max_cap_height ? "Cao " + height + " px: lớn hơn " + data.max_cap_height + " px nên không phải chữ nhỏ." : "Cao " + height + " px.", height <= data.max_cap_height);
};
$("form").onsubmit = async e => {
  e.preventDefault(); const item = list()[at]; if (!item) return;
  const body = mode === "check" ? {id:item.id, text:$("text").value, checker:$("checker").value} :
    {name:item.name, category:$("category").value, app:$("app").value, theme:$("theme").value, scale_percent:$("scale").value, lang:$("lang").value,
     annotator:$("annotator").value, cap_height_px:$("cap").value, text:$("text").value, no_personal_data:$("private").checked};
  if (mode === "add" && (!body.theme || !body.scale_percent)) { say("Hãy chọn nền và điền tỉ lệ màn hình.", false); return; }
  if (mode === "add" && !body.no_personal_data) { say("Hãy xem lại ảnh rồi đánh dấu ô về thông tin riêng tư.", false); return; }
  $("save").disabled = true;
  try {
    const answer = await fetch(mode, {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(body)}); const value = await answer.json();
    if (!answer.ok) { say("Chưa lưu: " + value.error, false); return; }
    await load(); say("Đã lưu " + value.id + ".", true);
  } catch { say("Chưa lưu: chương trình trong PowerShell đã dừng.", false); } finally { $("save").disabled = !list().length; }
};
load();
</script></body></html>
"""


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--inbox", type=Path, default=INBOX, help="folder with the new PNG screenshots")
    ap.add_argument("--data", type=Path, default=st.DATA)
    ap.add_argument("--port", type=int, default=0, help="default: any free port")
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args(argv)
    args.inbox.mkdir(parents=True, exist_ok=True)
    server, address = make_server(args.inbox, args.data, args.port)
    print(f"Page: {address}\nStop with Ctrl+C.", flush=True)
    if not args.no_browser:
        webbrowser.open(address)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
