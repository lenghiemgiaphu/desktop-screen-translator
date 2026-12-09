"""Small dict-based UI translation (English + Vietnamese). Qt-free.

``tr("key", n=3)`` looks the key up in the active language, falls back to English, and finally to the key
itself (so a missing translation is visible but never crashes). ``tests/test_i18n.py`` fails when a key is
missing in a language or when the two languages disagree on ``{placeholders}``.
"""
from __future__ import annotations

import locale
import re
from typing import Dict, List, Optional

LANGUAGES = {"en": "English", "vi": "Tiếng Việt"}
DEFAULT = "en"
_active = DEFAULT

EN: Dict[str, str] = {
    # tray menu
    "tray.capture": "Capture Screen to Translate", "tray.retranslate": "Re-translate Last Capture",
    "tray.clipboard": "Translate Clipboard Text", "tray.history": "Translation History (Last 100)",
    "tray.glossary": "Glossary Manager…", "tray.study": "Study…", "tray.lens": "Lens (toggle)",
    "tray.export": "Export Glossary…", "tray.database": "Database Manager…",
    "tray.open_db": "Open database.json", "tray.settings": "Settings…", "tray.whatsnew": "What's new…",
    "tray.update": "Check for updates…", "tray.exit": "Exit", "tray.disabled": "{label} (disabled)",
    "tray.failed": "{label} (failed)",
    # popup
    "popup.rescan": "Re-scan", "popup.export": "Export", "popup.glossary": "Glossary", "popup.save": "Save",
    "popup.save_n": "Save ({n})", "popup.saved_n": "Saved {n}", "popup.already_saved": "Already saved",
    "popup.partly_saved": "Saved {ok} - {failed} failed", "popup.recognizing": "Recognizing text…",
    "popup.translating": "Translating…", "popup.rescanned": "Re-scanned - {n} lines",
    "popup.nothing_found": "Nothing found", "popup.compact": "Compact view", "popup.pin": "Pin",
    "popup.swap": "Swap languages", "popup.history": "History", "popup.close": "Close",
    "popup.retry": "Retry", "popup.copy": "Copy", "popup.speak": "Speak", "popup.more": "More",
    "popup.copy_source": "Copy source", "popup.copy_both": "Copy both", "popup.search_web": "Search the web",
    "popup.add_note": "Add note…", "popup.report_ocr": "Report wrong OCR", "popup.select_all": "Select all",
    "popup.save_selected": "Save selected", "popup.export_selected": "Export selected",
    "popup.copy_selected": "Copy selected", "popup.n_selected": "{n} selected",
    "popup.hint_changed": "The area changed (menu closed?) - re-scanned the original snapshot",
    # empty / error states
    "state.empty_title": "Nothing readable here", "state.empty_hint": "Try a wider selection or a clearer area.",
    "state.error_title": "Translation unavailable", "state.offline_title": "You look offline",
    "state.offline_hint": "Check your connection or enable an offline engine in Settings.",
    "state.try_wider": "Try wider selection", "state.open_settings": "Open Settings",
    # command palette
    "palette.placeholder": "Type a command…", "palette.none": "No matching command",
    "palette.rescan": "Re-scan", "palette.save": "Save results to Glossary", "palette.export_csv": "Export Anki CSV",
    "palette.export_md": "Export Markdown", "palette.export_json": "Export JSON", "palette.pin": "Toggle pin",
    "palette.theme": "Switch theme", "palette.settings": "Open Settings", "palette.glossary": "Open Glossary",
    "palette.database": "Open Database", "palette.study": "Start studying", "palette.clear_history": "Clear history",
    "palette.target": "Change target language", "palette.lens": "Toggle Lens", "palette.compact": "Toggle compact view",
    "palette.hint": "↑↓ choose · Enter run · Esc close",
    # manager
    "mgr.glossary_title": "Glossary Manager", "mgr.database_title": "Database Manager",
    "mgr.banner_db": "Bundled database - changes affect lookups", "mgr.search": "Search…",
    "mgr.add": "Add", "mgr.edit": "Edit", "mgr.delete": "Delete", "mgr.duplicate": "Duplicate",
    "mgr.import": "Import…", "mgr.export": "Export", "mgr.undo": "Undo", "mgr.redo": "Redo",
    "mgr.entries": "{shown} of {total} entries", "mgr.compact": "Compact rows", "mgr.details": "Details",
    "mgr.empty_title": "Your Glossary is empty", "mgr.empty_hint": "Press F8, scan something, then press Save",
    "mgr.import_db": "Import from Database…", "mgr.duplicates": "Find duplicates…", "mgr.bulk": "Bulk edit…",
    "mgr.replace": "Find & replace…", "mgr.starred": "Starred", "mgr.today": "Added today",
    "mgr.columns": "Columns", "mgr.reset_db": "Reset to bundled…",
    # study
    "study.title": "Study", "study.show": "Show answer", "study.again": "Again", "study.hard": "Hard",
    "study.good": "Good", "study.easy": "Easy", "study.due": "{n} due", "study.new": "{n} new",
    "study.done_title": "Session complete", "study.summary": "{reviewed} reviews · {accuracy}% correct · {minutes} min",
    "study.nothing": "Nothing to study right now", "study.nothing_hint": "Save a few terms, then come back.",
    "study.streak": "{n}-day streak", "study.retention": "Retention (30 days)", "study.stats": "Statistics",
    "study.quiz": "Quiz", "study.mode": "Card type", "study.speak": "Speak", "study.next": "Next",
    "study.score": "Score {ok}/{total}", "study.listen_prompt": "Listen and recall the term",
    # settings
    "set.title": "Settings", "set.appearance": "Appearance", "set.hotkeys": "Hotkeys", "set.ocr": "OCR",
    "set.engines": "Translation engines", "set.glossary": "Glossary", "set.privacy": "Privacy",
    "set.advanced": "Advanced", "set.reset_section": "Reset section", "set.theme": "Theme",
    "set.effects": "Visual effects", "set.effects_full": "Full", "set.effects_reduced": "Reduced",
    "set.effects_off": "Off", "set.accent": "Use Windows accent colour", "set.opacity": "Popup opacity",
    "set.language": "Interface language", "set.language_auto": "Automatic",
    "set.engine_test": "Test connection", "set.engine_key": "API key", "set.engine_ok": "Works: {sample}",
    "hint.engine_title": "About the default translation engine",
    "hint.engine_body": "Google (default) is an unofficial web endpoint: it can rate-limit or stop working, and its terms of use are not a stable API contract. Settings > Engines lets you add an offline engine or another service.",
    "set.engine_fail": "Failed: {reason}", "set.engine_privacy": "Privacy", "set.engine_off_device": "Sends text off this computer",
    "set.engine_local": "Stays on this computer", "set.cost": "Estimated cost so far: ${cost}",
    "set.ocr_engine": "OCR engine", "set.ocr_auto": "Auto", "set.hotkey_backend": "Hotkey method",
    "set.autostart": "Start with Windows", "set.updates": "Check for updates (contacts GitHub)",
    "set.diagnostics": "Copy diagnostics", "set.run_check": "Run environment check", "set.sync_folder": "Sync folder",
    "set.backup": "Back up every (hours)", "set.open_backups": "Open backup folder", "set.app_rules": "Per-application rules",
    "set.custom_domains": "Custom domains", "set.keep_examples": "Keep the scanned sentence as an example",
    "set.hover": "Hover translate (hold the modifier key)", "set.auto_hide": "Auto-hide popup after (s)",
    "set.rerun_wizard": "Run the welcome guide again", "set.conflict": "Already used by: {other}",
    "set.press_keys": "Press the keys…",
    # onboarding
    "wiz.title": "Welcome", "wiz.next": "Next", "wiz.back": "Back", "wiz.finish": "Finish",
    "wiz.step1": "OCR engine", "wiz.step2": "Language and look", "wiz.step3": "Hotkey", "wiz.step4": "Privacy",
    "wiz.tess_ok": "Tesseract found ({version})", "wiz.tess_missing": "Tesseract was not found. Install it and pick its folder in Settings.",
    "wiz.langs": "Installed OCR languages: {langs}", "wiz.target": "Translate into", "wiz.hotkey_hint": "Click the box and press your shortcut",
    "wiz.privacy_telemetry": "Share anonymous usage numbers (never text or screenshots)",
    "wiz.privacy_engines": "Only Google is enabled by default; other engines send text only when you turn them on.",
    # lens / hover
    "lens.on": "Lens on", "lens.off": "Lens off", "lens.esc": "Esc or click to dismiss", "hover.hint": "Hold {key} and point at text",
    # generic
    "ok": "OK", "cancel": "Cancel", "yes": "Yes", "no": "No", "close": "Close", "copied": "Copied",
    "update.available": "Version {version} is available", "update.latest": "You are up to date",
    "update.open": "Open release page", "crash.title": "Something went wrong",
    "crash.body": "The app hit an unexpected error. A redacted report is ready to copy.",
    "crash.copy": "Copy diagnostics", "whatsnew.title": "What's new in {version}",
    "sync.done": "Synced ({added} new, {updated} updated)", "sync.conflicts": "{n} conflict(s) kept in {file}",
    "sync.failed": "Sync paused: {reason}", "backup.done": "Backup saved",
}

VI: Dict[str, str] = {
    "tray.capture": "Chụp màn hình để dịch", "tray.retranslate": "Dịch lại lần chụp trước",
    "tray.clipboard": "Dịch văn bản trong clipboard", "tray.history": "Lịch sử dịch (100 gần nhất)",
    "tray.glossary": "Quản lý Glossary…", "tray.study": "Ôn tập…", "tray.lens": "Kính dịch (bật/tắt)",
    "tray.export": "Xuất Glossary…", "tray.database": "Quản lý Database…",
    "tray.open_db": "Mở database.json", "tray.settings": "Cài đặt…", "tray.whatsnew": "Có gì mới…",
    "tray.update": "Kiểm tra cập nhật…", "tray.exit": "Thoát", "tray.disabled": "{label} (đã tắt)",
    "tray.failed": "{label} (lỗi)",
    "popup.rescan": "Quét lại", "popup.export": "Xuất", "popup.glossary": "Glossary", "popup.save": "Lưu",
    "popup.save_n": "Lưu ({n})", "popup.saved_n": "Đã lưu {n}", "popup.already_saved": "Đã lưu từ trước",
    "popup.partly_saved": "Đã lưu {ok} - {failed} lỗi", "popup.recognizing": "Đang nhận dạng chữ…",
    "popup.translating": "Đang dịch…", "popup.rescanned": "Đã quét lại - {n} dòng",
    "popup.nothing_found": "Không tìm thấy chữ", "popup.compact": "Chế độ gọn", "popup.pin": "Ghim",
    "popup.swap": "Đổi chiều ngôn ngữ", "popup.history": "Lịch sử", "popup.close": "Đóng",
    "popup.retry": "Thử lại", "popup.copy": "Sao chép", "popup.speak": "Đọc", "popup.more": "Thêm",
    "popup.copy_source": "Sao chép bản gốc", "popup.copy_both": "Sao chép cả hai", "popup.search_web": "Tìm trên web",
    "popup.add_note": "Thêm ghi chú…", "popup.report_ocr": "Báo lỗi nhận dạng", "popup.select_all": "Chọn tất cả",
    "popup.save_selected": "Lưu mục đã chọn", "popup.export_selected": "Xuất mục đã chọn",
    "popup.copy_selected": "Sao chép mục đã chọn", "popup.n_selected": "Đã chọn {n}",
    "popup.hint_changed": "Vùng quét đã thay đổi (menu đã đóng?) - đã quét lại ảnh chụp gốc",
    "state.empty_title": "Không đọc được gì ở đây", "state.empty_hint": "Thử chọn vùng rộng hơn hoặc rõ hơn.",
    "state.error_title": "Chưa dịch được", "state.offline_title": "Có vẻ bạn đang ngoại tuyến",
    "state.offline_hint": "Kiểm tra kết nối hoặc bật engine ngoại tuyến trong Cài đặt.",
    "state.try_wider": "Chọn vùng rộng hơn", "state.open_settings": "Mở Cài đặt",
    "palette.placeholder": "Gõ một lệnh…", "palette.none": "Không có lệnh phù hợp",
    "palette.rescan": "Quét lại", "palette.save": "Lưu kết quả vào Glossary", "palette.export_csv": "Xuất CSV cho Anki",
    "palette.export_md": "Xuất Markdown", "palette.export_json": "Xuất JSON", "palette.pin": "Bật/tắt ghim",
    "palette.theme": "Đổi giao diện", "palette.settings": "Mở Cài đặt", "palette.glossary": "Mở Glossary",
    "palette.database": "Mở Database", "palette.study": "Bắt đầu ôn tập", "palette.clear_history": "Xoá lịch sử",
    "palette.target": "Đổi ngôn ngữ đích", "palette.lens": "Bật/tắt Kính dịch", "palette.compact": "Bật/tắt chế độ gọn",
    "palette.hint": "↑↓ chọn · Enter chạy · Esc đóng",
    "mgr.glossary_title": "Quản lý Glossary", "mgr.database_title": "Quản lý Database",
    "mgr.banner_db": "Database đi kèm - thay đổi ảnh hưởng đến kết quả tra cứu", "mgr.search": "Tìm kiếm…",
    "mgr.add": "Thêm", "mgr.edit": "Sửa", "mgr.delete": "Xoá", "mgr.duplicate": "Nhân bản",
    "mgr.import": "Nhập…", "mgr.export": "Xuất", "mgr.undo": "Hoàn tác", "mgr.redo": "Làm lại",
    "mgr.entries": "{shown} / {total} mục", "mgr.compact": "Dòng gọn", "mgr.details": "Chi tiết",
    "mgr.empty_title": "Glossary của bạn đang trống", "mgr.empty_hint": "Nhấn F8, quét một đoạn chữ rồi bấm Lưu",
    "mgr.import_db": "Nhập từ Database…", "mgr.duplicates": "Tìm mục trùng…", "mgr.bulk": "Sửa hàng loạt…",
    "mgr.replace": "Tìm và thay thế…", "mgr.starred": "Gắn sao", "mgr.today": "Thêm hôm nay",
    "mgr.columns": "Cột", "mgr.reset_db": "Đặt lại về bản gốc…",
    "study.title": "Ôn tập", "study.show": "Hiện đáp án", "study.again": "Quên", "study.hard": "Khó",
    "study.good": "Được", "study.easy": "Dễ", "study.due": "{n} đến hạn", "study.new": "{n} mới",
    "study.done_title": "Hoàn thành phiên ôn", "study.summary": "{reviewed} lượt ôn · đúng {accuracy}% · {minutes} phút",
    "study.nothing": "Hiện chưa có gì để ôn", "study.nothing_hint": "Hãy lưu vài từ rồi quay lại.",
    "study.streak": "Chuỗi {n} ngày", "study.retention": "Tỉ lệ nhớ (30 ngày)", "study.stats": "Thống kê",
    "study.quiz": "Trắc nghiệm", "study.mode": "Kiểu thẻ", "study.speak": "Đọc", "study.next": "Tiếp",
    "study.score": "Điểm {ok}/{total}", "study.listen_prompt": "Nghe và nhớ lại từ",
    "set.title": "Cài đặt", "set.appearance": "Giao diện", "set.hotkeys": "Phím tắt", "set.ocr": "OCR",
    "set.engines": "Engine dịch", "set.glossary": "Glossary", "set.privacy": "Quyền riêng tư",
    "set.advanced": "Nâng cao", "set.reset_section": "Đặt lại mục này", "set.theme": "Giao diện màu",
    "set.effects": "Hiệu ứng hình ảnh", "set.effects_full": "Đầy đủ", "set.effects_reduced": "Giảm",
    "set.effects_off": "Tắt", "set.accent": "Dùng màu nhấn của Windows", "set.opacity": "Độ mờ của popup",
    "set.language": "Ngôn ngữ giao diện", "set.language_auto": "Tự động",
    "set.engine_test": "Kiểm tra kết nối", "set.engine_key": "Khoá API", "set.engine_ok": "Hoạt động: {sample}",
    "hint.engine_title": "Về công cụ dịch mặc định",
    "hint.engine_body": "Google (mặc định) là endpoint web không chính thức: có thể bị giới hạn tốc độ hoặc ngừng hoạt động, và điều khoản sử dụng không phải là một cam kết API ổn định. Vào Cài đặt > Công cụ dịch để thêm engine offline hoặc dịch vụ khác.",
    "set.engine_fail": "Lỗi: {reason}", "set.engine_privacy": "Quyền riêng tư", "set.engine_off_device": "Gửi văn bản ra khỏi máy này",
    "set.engine_local": "Chỉ chạy trên máy này", "set.cost": "Chi phí ước tính đến nay: ${cost}",
    "set.ocr_engine": "Engine OCR", "set.ocr_auto": "Tự động", "set.hotkey_backend": "Cách đăng ký phím tắt",
    "set.autostart": "Khởi động cùng Windows", "set.updates": "Kiểm tra cập nhật (kết nối GitHub)",
    "set.diagnostics": "Sao chép chẩn đoán", "set.run_check": "Chạy kiểm tra môi trường", "set.sync_folder": "Thư mục đồng bộ",
    "set.backup": "Sao lưu mỗi (giờ)", "set.open_backups": "Mở thư mục sao lưu", "set.app_rules": "Quy tắc theo ứng dụng",
    "set.custom_domains": "Lĩnh vực tuỳ chỉnh", "set.keep_examples": "Giữ câu đã quét làm ví dụ",
    "set.hover": "Dịch khi rê chuột (giữ phím bổ trợ)", "set.auto_hide": "Tự ẩn popup sau (giây)",
    "set.rerun_wizard": "Chạy lại hướng dẫn làm quen", "set.conflict": "Đang được dùng bởi: {other}",
    "set.press_keys": "Nhấn tổ hợp phím…",
    "wiz.title": "Chào mừng", "wiz.next": "Tiếp", "wiz.back": "Quay lại", "wiz.finish": "Hoàn tất",
    "wiz.step1": "Engine OCR", "wiz.step2": "Ngôn ngữ và giao diện", "wiz.step3": "Phím tắt", "wiz.step4": "Quyền riêng tư",
    "wiz.tess_ok": "Đã tìm thấy Tesseract ({version})", "wiz.tess_missing": "Không tìm thấy Tesseract. Hãy cài đặt và chọn thư mục của nó trong Cài đặt.",
    "wiz.langs": "Ngôn ngữ OCR đã cài: {langs}", "wiz.target": "Dịch sang", "wiz.hotkey_hint": "Bấm vào ô và nhấn tổ hợp phím bạn muốn",
    "wiz.privacy_telemetry": "Chia sẻ số liệu sử dụng ẩn danh (không bao giờ gửi văn bản hay ảnh chụp)",
    "wiz.privacy_engines": "Mặc định chỉ bật Google; các engine khác chỉ gửi văn bản khi bạn bật chúng.",
    "lens.on": "Đã bật Kính dịch", "lens.off": "Đã tắt Kính dịch", "lens.esc": "Nhấn Esc hoặc bấm chuột để tắt", "hover.hint": "Giữ {key} và trỏ vào chữ",
    "ok": "OK", "cancel": "Huỷ", "yes": "Có", "no": "Không", "close": "Đóng", "copied": "Đã sao chép",
    "update.available": "Đã có phiên bản {version}", "update.latest": "Bạn đang dùng bản mới nhất",
    "update.open": "Mở trang phát hành", "crash.title": "Đã xảy ra sự cố",
    "crash.body": "Ứng dụng gặp lỗi bất ngờ. Báo cáo đã được ẩn thông tin cá nhân, sẵn sàng để sao chép.",
    "crash.copy": "Sao chép chẩn đoán", "whatsnew.title": "Có gì mới ở {version}",
    "sync.done": "Đã đồng bộ ({added} mới, {updated} cập nhật)", "sync.conflicts": "{n} xung đột được giữ trong {file}",
    "sync.failed": "Tạm dừng đồng bộ: {reason}", "backup.done": "Đã sao lưu",
}

# --- v3.1: site rules, translation memory, corrections, packs, selected text -------------------------------
EN.update({
    "tray.selection": "Translate Selected Text", "tray.packs": "Domain Packs…",
    "set.context": "Context",
    "ctx.web_rules": "Website rules",
    "ctx.web_rules_hint": "The first matching rule wins. A host rule matches the site and its sub-domains (github.com also "
                          "matches gist.github.com); a title rule matches the page title. Plain text only, no regular expressions.",
    "ctx.col_kind": "Kind", "ctx.col_pattern": "Pattern", "ctx.col_domain": "Domain", "ctx.col_label": "Label",
    "ctx.kind_host": "Host", "ctx.kind_title_contains": "Title contains", "ctx.kind_title_starts": "Title starts with",
    "ctx.add": "Add", "ctx.delete": "Delete", "ctx.up": "Move up", "ctx.down": "Move down",
    "ctx.import": "Import JSON…", "ctx.export": "Export JSON…",
    "ctx.test": "Test", "ctx.test_placeholder": "Type a window title or a host name (github.com)",
    "ctx.uia": "Read the browser address bar to get the site (EXPERIMENTAL, off by default)",
    "ctx.uia_hint": "Only the host name is used and kept for 2 seconds; the full address never leaves the function. "
                    "Not verified on every browser.",
    "ctx.share_site": "Share the short site name with AI engines (off: they only see the domain)",
    "ctx.sensitive": "Sensitive applications",
    "ctx.sensitive_guard": "When one of these is in front: no history, no translation-memory file and no online engine",
    "ctx.sensitive_procs": "Process names (one per line)", "ctx.sensitive_titles": "Title keywords (one per line)",
    "ctx.profiles": "Application profiles",
    "ctx.profiles_hint": "Applied when a capture starts. Engines: comma separated ids in the order to use (e.g. offline,google).",
    "ctx.col_process": "Process", "ctx.col_lang": "Target language", "ctx.col_engines": "Engines",
    "ctx.col_ocr": "OCR", "ctx.col_compact": "Compact",
    "ctx.shield": "sensitive app: offline only",
    "ctx.import_failed": "That file is not a list of rules.",
    "priv.tm": "Translation memory", "priv.tm_persist": "Keep the memory on disk (tm.sqlite)",
    "priv.tm_auto": "Automatic (follows the history setting)", "priv.tm_on": "Always", "priv.tm_off": "Never (memory only)",
    "priv.tm_stats": "Memory answered {lines} lines (saved ~{requests} requests)",
    "priv.tm_note": "Stored: templates such as \"{0} files changed\" and their translation. Numbers and file names are not stored.",
    "priv.clear_tm": "Clear translation memory", "priv.clear_corr": "Clear corrections",
    "priv.corr_suggest": "Suggest saving a correction that I make twice",
    "priv.ocr_fixes": "OCR fixes", "priv.ocr_fixes_none": "No OCR fixes stored.",
    "priv.cleared": "Cleared.",
    "sel.uia_only": "Selected text: use UI Automation only (never send Ctrl+C)",
    "sel.note": "The copy fallback sends Ctrl+C. The application's own copy may stay in Windows clipboard history; this app "
                "restores your clipboard and marks its restore so that it stays out of history.",
    "sel.empty": "Nothing is selected", "sel.password": "Not translated: the selection is in a password field",
    "sel.elevated": "Not translated: the window runs as administrator and this app does not",
    "sel.sensitive": "Not translated: this application is on the sensitive list",
    "sel.clipboard_skipped": "Not copied: the clipboard holds large or delayed data that cannot be restored safely",
    "sel.unavailable": "Selection capture is not available here",
    "card.edit_translation": "Edit translation", "card.edit_source": "Edit recognised text",
    "card.autocorrected": "auto-corrected", "card.undo": "Undo",
    "corr.applied": "Translation updated.", "corr.always": "Always use this",
    "corr.suggest": "You corrected this twice. Always use it in {domain}?",
    "corr.save": "Save", "corr.not_now": "Not now", "corr.never": "Never for this term",
    "corr.ocr_remembered": "Recognised text fixed - remembered for next time",
    "packs.title": "Domain packs", "packs.import": "Import pack…", "packs.enable": "Enabled (lookup order, top first)",
    "packs.remove": "Remove", "packs.export": "Export my Glossary as a pack…", "packs.up": "Move up", "packs.down": "Move down",
    "packs.starter": "Starter packs…", "packs.unreviewed": "NOT reviewed - check the terms before relying on them",
    "packs.preview": "{name} {version}: {entries} entries. {conflicts} differ from your Glossary. Licence: {license}",
    "packs.replace": "This replaces version {version}.", "packs.invalid": "Cannot import: {reason}",
    "packs.imported": "Imported {name}.", "packs.none": "No packs installed.",
    "packs.export_filter": "Domain to export (empty = all)", "packs.keep_notes": "Include my notes",
    "packs.exported": "Exported {n} entries (personal fields removed).",
})
VI.update({
    "tray.selection": "Dịch văn bản đã chọn", "tray.packs": "Gói chuyên ngành…",
    "set.context": "Ngữ cảnh",
    "ctx.web_rules": "Quy tắc theo trang web",
    "ctx.web_rules_hint": "Quy tắc khớp đầu tiên sẽ thắng. Quy tắc host khớp trang web và các tên miền con (github.com cũng "
                          "khớp gist.github.com); quy tắc tiêu đề khớp tiêu đề trang. Chỉ văn bản thường, không dùng biểu thức chính quy.",
    "ctx.col_kind": "Loại", "ctx.col_pattern": "Mẫu", "ctx.col_domain": "Lĩnh vực", "ctx.col_label": "Nhãn",
    "ctx.kind_host": "Host", "ctx.kind_title_contains": "Tiêu đề chứa", "ctx.kind_title_starts": "Tiêu đề bắt đầu bằng",
    "ctx.add": "Thêm", "ctx.delete": "Xóa", "ctx.up": "Lên", "ctx.down": "Xuống",
    "ctx.import": "Nhập JSON…", "ctx.export": "Xuất JSON…",
    "ctx.test": "Thử", "ctx.test_placeholder": "Nhập tiêu đề cửa sổ hoặc tên host (github.com)",
    "ctx.uia": "Đọc thanh địa chỉ trình duyệt để biết trang web (THỬ NGHIỆM, mặc định tắt)",
    "ctx.uia_hint": "Chỉ dùng tên host và giữ trong 2 giây; địa chỉ đầy đủ không rời khỏi hàm đọc. "
                    "Chưa kiểm chứng trên mọi trình duyệt.",
    "ctx.share_site": "Chia sẻ tên ngắn của trang web với engine AI (tắt: chỉ thấy lĩnh vực)",
    "ctx.sensitive": "Ứng dụng nhạy cảm",
    "ctx.sensitive_guard": "Khi một trong số này ở phía trước: không lưu lịch sử, không ghi file bộ nhớ dịch và không dùng engine trực tuyến",
    "ctx.sensitive_procs": "Tên tiến trình (mỗi dòng một tên)", "ctx.sensitive_titles": "Từ khóa tiêu đề (mỗi dòng một từ)",
    "ctx.profiles": "Hồ sơ theo ứng dụng",
    "ctx.profiles_hint": "Áp dụng khi bắt đầu một lần chụp. Engine: các mã cách nhau bởi dấu phẩy, theo thứ tự dùng (ví dụ offline,google).",
    "ctx.col_process": "Tiến trình", "ctx.col_lang": "Ngôn ngữ đích", "ctx.col_engines": "Engine",
    "ctx.col_ocr": "OCR", "ctx.col_compact": "Gọn",
    "ctx.shield": "ứng dụng nhạy cảm: chỉ ngoại tuyến",
    "ctx.import_failed": "Tệp đó không phải danh sách quy tắc.",
    "priv.tm": "Bộ nhớ dịch", "priv.tm_persist": "Lưu bộ nhớ trên đĩa (tm.sqlite)",
    "priv.tm_auto": "Tự động (theo cài đặt lịch sử)", "priv.tm_on": "Luôn luôn", "priv.tm_off": "Không bao giờ (chỉ trong bộ nhớ)",
    "priv.tm_stats": "Bộ nhớ đã trả lời {lines} dòng (tiết kiệm ~{requests} yêu cầu)",
    "priv.tm_note": "Lưu: các mẫu như \"{0} files changed\" cùng bản dịch. Không lưu số và tên tệp cụ thể.",
    "priv.clear_tm": "Xóa bộ nhớ dịch", "priv.clear_corr": "Xóa các chỉnh sửa",
    "priv.corr_suggest": "Gợi ý lưu khi tôi sửa cùng một chỗ hai lần",
    "priv.ocr_fixes": "Sửa lỗi OCR", "priv.ocr_fixes_none": "Chưa lưu sửa lỗi OCR nào.",
    "priv.cleared": "Đã xóa.",
    "sel.uia_only": "Văn bản đã chọn: chỉ dùng UI Automation (không bao giờ gửi Ctrl+C)",
    "sel.note": "Cách dự phòng bằng sao chép sẽ gửi Ctrl+C. Bản sao của ứng dụng đích có thể còn trong lịch sử clipboard của "
                "Windows; ứng dụng này khôi phục clipboard của bạn và đánh dấu để bản khôi phục không vào lịch sử.",
    "sel.empty": "Chưa chọn văn bản nào", "sel.password": "Không dịch: vùng chọn nằm trong ô mật khẩu",
    "sel.elevated": "Không dịch: cửa sổ chạy với quyền quản trị còn ứng dụng này thì không",
    "sel.sensitive": "Không dịch: ứng dụng này nằm trong danh sách nhạy cảm",
    "sel.clipboard_skipped": "Không sao chép: clipboard chứa dữ liệu lớn hoặc dữ liệu hoãn không thể khôi phục an toàn",
    "sel.unavailable": "Không dùng được chức năng lấy văn bản đã chọn ở đây",
    "card.edit_translation": "Sửa bản dịch", "card.edit_source": "Sửa văn bản nhận dạng",
    "card.autocorrected": "đã tự sửa", "card.undo": "Hoàn tác",
    "corr.applied": "Đã cập nhật bản dịch.", "corr.always": "Luôn dùng bản này",
    "corr.suggest": "Bạn đã sửa mục này hai lần. Luôn dùng trong {domain}?",
    "corr.save": "Lưu", "corr.not_now": "Để sau", "corr.never": "Không bao giờ với mục này",
    "corr.ocr_remembered": "Đã sửa văn bản nhận dạng - sẽ nhớ cho lần sau",
    "packs.title": "Gói chuyên ngành", "packs.import": "Nhập gói…", "packs.enable": "Đang bật (thứ tự tra cứu, trên cùng trước)",
    "packs.remove": "Gỡ", "packs.export": "Xuất Glossary của tôi thành gói…", "packs.up": "Lên", "packs.down": "Xuống",
    "packs.starter": "Gói mẫu…", "packs.unreviewed": "CHƯA được rà soát - hãy kiểm tra thuật ngữ trước khi dựa vào",
    "packs.preview": "{name} {version}: {entries} mục. {conflicts} mục khác với Glossary của bạn. Giấy phép: {license}",
    "packs.replace": "Thao tác này thay thế phiên bản {version}.", "packs.invalid": "Không nhập được: {reason}",
    "packs.imported": "Đã nhập {name}.", "packs.none": "Chưa cài gói nào.",
    "packs.export_filter": "Lĩnh vực cần xuất (để trống = tất cả)", "packs.keep_notes": "Kèm ghi chú của tôi",
    "packs.exported": "Đã xuất {n} mục (đã bỏ các trường cá nhân).",
})


CATALOGS = {"en": EN, "vi": VI}
_PLACEHOLDER = re.compile(r"\{(\w+)\}")


def placeholders(text: str) -> List[str]:
    return sorted(set(_PLACEHOLDER.findall(text)))


def resolve_language(setting: str, system_locale: Optional[str] = None) -> str:
    """``"auto"`` follows the OS locale (``vi*`` -> Vietnamese, anything else English)."""
    if setting in CATALOGS:
        return setting
    loc = system_locale
    if loc is None:
        try:
            loc = locale.getdefaultlocale()[0] or ""
        except Exception:  # noqa: BLE001
            loc = ""
    return "vi" if loc.lower().startswith("vi") else DEFAULT


def set_language(code: str) -> str:
    global _active
    _active = code if code in CATALOGS else DEFAULT
    return _active


def active_language() -> str:
    return _active


def tr(key: str, **values) -> str:
    text = CATALOGS.get(_active, EN).get(key) or EN.get(key) or key
    if values:
        try:
            return text.format(**values)
        except (KeyError, IndexError, ValueError):
            return text
    return text
