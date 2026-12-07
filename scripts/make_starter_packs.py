"""Regenerate the starter packs in ``starter_packs/`` (run: ``python scripts/make_starter_packs.py``).

Small CURATED en -> vi packs (Git / VS Code, Chrome / Windows settings, Excel / Word). ``reviewed`` is false on
purpose: the Vietnamese terms follow common localisations but must be reviewed by a native speaker before anyone
relies on them. Terms that already exist in the bundled ``database.json`` are skipped, so enabling a pack never
changes an answer the Database already gives.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from core import packs  # noqa: E402
from core.glossary import entry_languages, normalize_for_match  # noqa: E402

NOTE = "Starter pack - NOT reviewed by a native speaker. Check the terms before relying on them."

GIT_VSCODE = [
    ("Stage Changes", "Thêm thay đổi vào vùng chờ"), ("Unstage Changes", "Bỏ thay đổi khỏi vùng chờ"),
    ("Staged Changes", "Thay đổi trong vùng chờ"), ("Changes", "Thay đổi"), ("Commit", "Commit (ghi nhận thay đổi)"),
    ("Push", "Đẩy lên (push)"), ("Pull", "Kéo về (pull)"), ("Fetch", "Tải thông tin (fetch)"), ("Merge", "Hợp nhất"),
    ("Rebase", "Rebase (áp lại thay đổi)"), ("Create Branch", "Tạo nhánh"), ("Checkout", "Chuyển nhánh (checkout)"),
    ("Clone", "Sao chép kho mã (clone)"), ("Repository", "Kho mã"), ("Remote", "Kho từ xa"), ("Stash", "Cất tạm (stash)"),
    ("Pull Request", "Yêu cầu hợp nhất (pull request)"), ("Merge Conflict", "Xung đột hợp nhất"),
    ("Discard Changes", "Hủy thay đổi"), ("Source Control", "Quản lý mã nguồn"), ("Explorer", "Trình khám phá"),
    ("Run and Debug", "Chạy và gỡ lỗi"), ("Command Palette", "Bảng lệnh"), ("Go to Definition", "Đi tới định nghĩa"),
    ("Find All References", "Tìm mọi tham chiếu"), ("Rename Symbol", "Đổi tên ký hiệu"),
    ("Format Document", "Định dạng tài liệu"), ("Problems", "Vấn đề"), ("Output", "Đầu ra"),
    ("Debug Console", "Bảng điều khiển gỡ lỗi"), ("Breakpoint", "Điểm dừng"), ("Keyboard Shortcuts", "Phím tắt"),
    ("Integrated Terminal", "Terminal tích hợp"), ("Split Editor", "Chia đôi trình soạn thảo"),
]
CHROME_WINDOWS = [
    ("New Tab", "Thẻ mới", "browser"), ("New Window", "Cửa sổ mới", "browser"),
    ("New Incognito Window", "Cửa sổ ẩn danh mới", "browser"), ("Bookmarks", "Dấu trang", "browser"),
    ("Zoom", "Thu phóng", "browser"), ("More Tools", "Công cụ khác", "browser"),
    ("Clear Browsing Data", "Xóa dữ liệu duyệt web", "browser"), ("Cookies and Site Data", "Cookie và dữ liệu trang web", "browser"),
    ("Autofill", "Tự động điền", "browser"), ("Privacy and Security", "Quyền riêng tư và bảo mật", "browser"),
    ("Default Browser", "Trình duyệt mặc định", "browser"), ("On Startup", "Khi khởi động", "browser"),
    ("Site Settings", "Cài đặt trang web", "browser"), ("Reset Settings", "Đặt lại cài đặt", "browser"),
    ("Task Manager", "Trình quản lý tác vụ", "browser"), ("Developer Tools", "Công cụ cho nhà phát triển", "browser"),
    ("Reading List", "Danh sách đọc", "browser"),
    ("Bluetooth & devices", "Bluetooth và thiết bị", "global"), ("Network & internet", "Mạng và Internet", "global"),
    ("Personalization", "Cá nhân hóa", "global"), ("Apps", "Ứng dụng", "global"), ("Accounts", "Tài khoản", "global"),
    ("Time & language", "Thời gian và ngôn ngữ", "global"), ("Accessibility", "Trợ năng", "global"),
    ("Privacy & security", "Quyền riêng tư và bảo mật", "global"), ("System", "Hệ thống", "global"),
    ("Display", "Màn hình", "global"), ("Sound", "Âm thanh", "global"), ("Notifications", "Thông báo", "global"),
    ("Storage", "Lưu trữ", "global"), ("Power & battery", "Nguồn và pin", "global"),
]
EXCEL_WORD = [
    ("Page Layout", "Bố cục trang"), ("Formulas", "Công thức"), ("Review", "Xem lại"), ("Font", "Phông chữ"),
    ("Paragraph", "Đoạn văn"), ("Styles", "Kiểu"), ("Track Changes", "Theo dõi thay đổi"), ("Comments", "Nhận xét"),
    ("Header", "Đầu trang"), ("Footer", "Chân trang"), ("Merge Cells", "Gộp ô"), ("Pivot Table", "Bảng tổng hợp (PivotTable)"),
    ("Filter", "Bộ lọc"), ("Sort", "Sắp xếp"), ("Conditional Formatting", "Định dạng có điều kiện"),
    ("Freeze Panes", "Cố định ngăn"), ("Format Cells", "Định dạng ô"), ("Page Break", "Ngắt trang"),
    ("Print Preview", "Xem trước khi in"), ("Word Count", "Đếm từ"), ("Find and Replace", "Tìm và thay thế"),
    ("Paste Special", "Dán đặc biệt"), ("Format Painter", "Sao chép định dạng"), ("Mail Merge", "Trộn thư"),
    ("Table of Contents", "Mục lục"), ("Insert Chart", "Chèn biểu đồ"), ("Protect Sheet", "Bảo vệ trang tính"),
    ("Worksheet", "Trang tính"), ("Workbook", "Sổ làm việc"), ("Cell", "Ô"), ("Row", "Hàng"), ("Column", "Cột"),
]


def _entries(rows, domain, existing):
    out, n = {}, 0
    for row in rows:
        en, vi = row[0], row[1]
        ctx = row[2] if len(row) > 2 else domain
        if normalize_for_match(en) in existing:
            continue                                   # the Database already answers this term
        n += 1
        entry = {"en": en, "vi": vi, "src_lang": "en"}
        if ctx != "global":
            entry["context"] = ctx
        out[f"PK_{n:04d}"] = entry
    return out


def main() -> None:
    db = json.loads((ROOT / "database.json").read_text(encoding="utf-8"))
    existing = {normalize_for_match(t) for e in db.values() for t in entry_languages(e).values()}
    specs = [
        ("starter-git-vscode", "Git and VS Code (starter)", "ide", GIT_VSCODE, "Commands and views of Git and VS Code."),
        ("starter-chrome-windows", "Chrome and Windows settings (starter)", "general", CHROME_WINDOWS,
         "Menus of Chrome and the Windows Settings app."),
        ("starter-excel-word", "Excel and Word menus (starter)", "office", EXCEL_WORD, "Ribbon tabs and commands of Excel and Word."),
    ]
    out_dir = ROOT / "starter_packs"
    out_dir.mkdir(exist_ok=True)
    for pack_id, name, domain, rows, description in specs:
        entries = _entries(rows, domain, existing)
        manifest = packs.Manifest(id=pack_id, name=name, version="1.0", domain=domain, source_lang="en", target_langs=["vi"],
                                  author="Contextual UI Screen Translator", license="MIT",
                                  description=f"{description} {NOTE}", reviewed=False)
        raw = packs.build_pack(manifest, entries)
        packs.parse_pack(raw)                          # must validate
        (out_dir / f"{pack_id}{packs.PACK_SUFFIX}").write_bytes(raw)
        print(f"{pack_id}: {len(entries)} entries")


if __name__ == "__main__":
    main()
