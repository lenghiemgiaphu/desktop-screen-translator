"""The window that leads through one session of the user study (RQ5).

    python study/session_window.py --app "C:\\path\\to\\ContextualUITranslator.exe"           # a main session
    python study/session_window.py --app "..." --pilot                                       # practice, never counted

The window stays on top and shows one step at a time: questions at the start, demonstration, 12 cards, SUS, end. It draws the next line
of the schedule, keeps the time, and starts the translator with an empty profile for the demonstration and the half with the tool,
and closes it for the other half. Times and scores are never shown. The rules live in study/session.py.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Callable, List, Optional, Sequence

from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtNetwork import QLocalSocket
from PyQt5.QtWidgets import (QApplication, QButtonGroup, QCheckBox, QComboBox, QFormLayout, QGridLayout, QHBoxLayout, QLabel,
                             QLineEdit, QMessageBox, QPlainTextEdit, QPushButton, QRadioButton, QVBoxLayout, QWidget)

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from analyze import TIME_CAP_S  # noqa: E402
from config import APP_SERVER_NAME  # noqa: E402
from session import STUDY, Session, Study, StudyError, load_settings  # noqa: E402

# The first-run questions would take up the participant's time. Nothing that was captured is written to the disk.
# Google may refuse requests for hours, so MyMemory answers when it does. Everything else keeps the default of the released app.
PROFILE = {"onboarding_done": True, "engine_hint_shown": True, "telemetry_prompted": True, "save_history": False,
           "translation_engines": [{"id": "google", "enabled": True}, {"id": "mymemory", "enabled": True}]}
COUNTDOWN_S = 5                 # most labels are in a menu, and a menu closes when this window is clicked: open it during the countdown
USUAL_WAY = "Cách quen thuộc: từ điển, tìm kiếm, công cụ dịch khác, AI, hoặc tự đoán. KHÔNG dùng công cụ của nghiên cứu."
WITH_TOOL = "Được dùng công cụ dịch của nghiên cứu (phím F8). KHÔNG dùng nguồn nào khác."


class Translator:
    """Starts and closes the app under test. Without ``command`` the facilitator does it by hand."""

    def __init__(self, command: Sequence[str], profile: Path):
        self.command, self.profile = list(command), profile
        self.process: Optional[subprocess.Popen] = None

    def running(self) -> bool:
        return self.process is not None and self.process.poll() is None

    def start(self) -> None:
        if not self.command or self.running():
            return
        self.profile.mkdir(parents=True, exist_ok=True)
        config = self.profile / "config.json"
        if not config.exists():
            config.write_text(json.dumps(PROFILE), encoding="utf-8")
        self.process = subprocess.Popen(self.command, env=dict(os.environ, CUT_DATA_DIR=str(self.profile)))

    def stop(self, wait_s: float = 10.0) -> bool:
        """Ask any running copy to quit, the way a second start of the app does it. False if one is still there."""
        socket = QLocalSocket()
        socket.connectToServer(APP_SERVER_NAME)
        if socket.waitForConnected(250):
            socket.write(b"QUIT")
            socket.flush()
            socket.waitForBytesWritten(250)
            socket.disconnectFromServer()
        if self.process is not None:
            try:
                self.process.wait(wait_s)
            except subprocess.TimeoutExpired:
                return False
            self.process = None
        return True

    def forget(self) -> None:
        """Nothing of one participant may reach the next one."""
        shutil.rmtree(self.profile, ignore_errors=True)


def text(content: str, bold: bool = False) -> QLabel:
    label = QLabel(content)
    label.setWordWrap(True)
    label.setTextFormat(Qt.PlainText)
    if bold:
        font = label.font()
        font.setBold(True)
        font.setPointSizeF(font.pointSizeF() * 1.25)
        label.setFont(font)
    return label


def sus_statements() -> List[str]:
    lines = (STUDY / "sus_VI.md").read_text(encoding="utf-8").splitlines()
    return [line.split(". ", 1)[1] for line in lines if line.split(". ", 1)[0].isdigit()]


class SessionWindow(QWidget):
    def __init__(self, study: Study, translator: Translator, clock: Callable[[], float] = time.monotonic):
        super().__init__(None, Qt.WindowStaysOnTopHint)
        self.study, self.translator, self.clock = study, translator, clock
        self.session: Optional[Session] = None
        self.setWindowTitle("Buổi khảo sát" + {"pilot": " - CHẠY THỬ, không tính", "synthetic": " - DỮ LIỆU GIẢ"}.get(study.kind, ""))
        self.setMinimumWidth(460)
        font = self.font()
        font.setPointSizeF(11)
        self.setFont(font)
        self.outer = QVBoxLayout(self)
        self.page = QWidget()
        self.outer.addWidget(self.page)
        self.limit = QTimer(self)
        self.limit.setSingleShot(True)
        self.limit.timeout.connect(self.stop_card)
        self.countdown = QTimer(self)
        self.countdown.setInterval(1000)
        self.countdown.timeout.connect(self.count)
        self.session = study.unfinished()
        if self.session:
            self.show_next()
        else:
            self.show_start()

    # ---------------------------------------------------------------------------------------- helpers
    def new_page(self, title: str) -> QVBoxLayout:
        self.outer.removeWidget(self.page)
        self.page.hide()
        self.page.deleteLater()
        self.page = QWidget()
        layout = QVBoxLayout(self.page)
        layout.addWidget(text(title, bold=True))
        self.outer.addWidget(self.page)
        QTimer.singleShot(0, self.fit)
        return layout

    def fit(self) -> None:
        """Not adjustSize(): it stops at two thirds of the screen and would cut the SUS page on a small laptop."""
        self.outer.activate()
        self.resize(self.outer.totalSizeHint())

    def button(self, layout, label: str, action: Callable[[], None]) -> QPushButton:
        button = QPushButton(label)
        button.clicked.connect(lambda _checked=False: self.guarded(action))
        layout.addWidget(button)
        return button

    def guarded(self, action: Callable[[], None]) -> None:
        try:
            action()
        except StudyError as exc:
            self.warn(str(exc))

    def warn(self, message: str) -> None:
        QMessageBox.warning(self, "Khảo sát", message)

    def confirm(self, question: str) -> bool:
        return QMessageBox.question(self, "Khảo sát", question) == QMessageBox.Yes

    # ------------------------------------------------------------------------------- start of a session
    def show_start(self) -> None:
        layout = self.new_page("Người tiếp theo")
        self.checks = [QCheckBox(line) for line in (
            "Đủ 18 tuổi, đọc được từ tiếng Anh ngắn,\ndùng máy tính ít nhất mỗi tuần một lần",
            "Chưa từng dùng công cụ này và không giúp làm ra nó",
            "Đã đọc và ký phiếu đồng ý",
            "Đã hỏi: \"Có ai nói trước cho bạn các từ trong bài chưa?\" - Chưa")]
        for check in self.checks:
            layout.addWidget(check)
        form = QFormLayout()
        self.group = QLineEdit()
        self.group.setPlaceholderText("g01, g02, ... (nhà hoặc nhóm bạn, không ghi tên)")
        self.age, self.use, self.mode = QComboBox(), QComboBox(), QComboBox()
        for box, options in ((self.age, (("18-29", "18-29"), ("30-49", "30-49"), ("50 trở lên", "50+"))),
                             (self.use, (("Hằng ngày", "daily"), ("Hằng tuần", "weekly"))),
                             (self.mode, (("Gõ vào cửa sổ này", "typed"), ("Viết ra giấy", "paper")))):
            box.addItem("Chọn...", "")
            for shown, value in options:
                box.addItem(shown, value)
        self.usual = QLineEdit()
        self.usual.setPlaceholderText("Ví dụ: Google Dịch trên điện thoại")
        for label, field in (("Mã nhóm", self.group), ("Nhóm tuổi", self.age), ("Dùng máy tính", self.use),
                             ("Thường tra từ bằng", self.usual), ("Trả lời bằng", self.mode)):
            form.addRow(label, field)
        layout.addLayout(form)
        self.start_button = self.button(layout, "Bắt đầu buổi", self.begin)
        row = QHBoxLayout()
        layout.addLayout(row)
        self.button(row, "Không đủ điều kiện", lambda: self.turn_away("not eligible"))
        self.button(row, "Đã biết trước các từ", lambda: self.turn_away("knew the labels"))

    def begin(self) -> None:
        if not all(check.isChecked() for check in self.checks):
            raise StudyError("Cả bốn điều kiện phải được đánh dấu.")
        session = self.study.begin(self.group.text(), self.age.currentData(), self.use.currentData(), self.usual.text(),
                                   self.mode.currentData())
        if not self.translator.stop():
            self.warn("Công cụ dịch cũ chưa thoát. Hãy thoát từ khay hệ thống.")
        self.session = session
        self.translator.forget()
        self.translator.start()
        self.show_demo()

    def turn_away(self, reason: str) -> None:
        if self.confirm("Ghi nhận một người không tham gia? Chỉ đếm số lượng, không ghi tên."):
            self.study.leave_out(reason)
            self.show_start()

    def show_demo(self) -> None:
        layout = self.new_page("Làm quen với công cụ (3 phút)")
        layout.addWidget(text("Đọc phần \"Giới thiệu công cụ\" trong session_script_VI.md. Người tham gia tự thử hai nhãn không có trong bài: "
                              "Word Count (Writer, menu Tools) và Print Preview (Writer, menu File)."))
        layout.addWidget(text(f"Mã người tham gia: {self.session.participant_id}. Ghi mã này lên phiếu đồng ý."))
        self.button(layout, "Đã làm quen xong", self.show_next)

    # -------------------------------------------------------------------------------------------- cards
    def show_next(self) -> None:
        card = self.session.current
        if card is None:
            self.show_sus() if self.session.record["sus"] is None else self.show_end()
        elif card["state"] == "stopped":
            self.show_after_card()
        else:
            self.show_prepare()

    def show_prepare(self) -> None:
        card = self.session.current
        info, with_tool = self.study.cards[card["task_id"]], card["condition"] == "tool"
        if with_tool:
            self.translator.start()
        closed = with_tool or self.translator.stop()
        layout = self.new_page(f"Chuẩn bị thẻ {card['order']} / 12")
        layout.addWidget(text(f"{info['program']}: {info['label']}", bold=True))
        layout.addWidget(text(info["place"]))
        layout.addWidget(text(WITH_TOOL if with_tool else USUAL_WAY))
        if with_tool:
            state = "Kiểm tra biểu tượng công cụ ở khay hệ thống. Nếu công cụ vừa mở, chờ khoảng 10 giây."
        elif closed and self.translator.command:
            state = "Công cụ dịch đã được tắt."
        else:
            state = "Hãy thoát công cụ dịch từ khay hệ thống."
        if with_tool and not self.translator.command:
            state = "Hãy tự mở công cụ dịch với hồ sơ trống."
        layout.addWidget(text(state))
        layout.addWidget(text(f"Bấm nút dưới đây, rồi mở menu hoặc bảng để nhãn hiện ra. Giờ bắt đầu chạy sau {COUNTDOWN_S} giây."))
        self.start_button = self.button(layout, "Bắt đầu đếm ngược", self.start_countdown)
        if card["order"] > 1:
            self.button(layout, "Người tham gia muốn dừng sớm", self.show_end)

    def start_countdown(self) -> None:
        layout = self.new_page("Mở nhãn trên màn hình")
        layout.addWidget(text("Chỉ vào nhãn và hỏi: \"Trong phần mềm này, mục này để làm gì?\""))
        self.remaining = COUNTDOWN_S
        self.seconds = text(str(self.remaining), bold=True)
        layout.addWidget(self.seconds)
        self.button(layout, "Chưa kịp, quay lại", self.cancel_countdown)
        self.countdown.start()

    def count(self) -> None:
        self.remaining -= 1
        self.seconds.setText(str(self.remaining))
        if self.remaining <= 0:
            self.countdown.stop()
            QApplication.beep()
            self.start_card()

    def cancel_countdown(self) -> None:
        self.countdown.stop()
        self.show_prepare()

    def start_card(self) -> None:
        card = self.session.current
        typed = self.session.record["answer_mode"] == "typed"
        layout = self.new_page("Mục đang được chỉ dùng để làm gì?")
        # The label itself is not repeated here: it must be read, or captured, in the program.
        layout.addWidget(text(WITH_TOOL if card["condition"] == "tool" else USUAL_WAY))
        self.answer = QPlainTextEdit()
        self.answer.setPlaceholderText("Viết một dòng bằng tiếng Việt")
        self.answer.setTabChangesFocus(True)
        self.answer.setMaximumHeight(90)
        if typed:
            layout.addWidget(self.answer)
        else:
            layout.addWidget(text("Viết một dòng bằng tiếng Việt lên giấy."))
        self.done_button = self.button(layout, "Xong", self.stop_card)
        self.session.start_card(self.clock())
        self.limit.start(int(TIME_CAP_S * 1000))

    def stop_card(self) -> None:
        now = self.clock()
        self.limit.stop()
        self.session.stop_card(now, self.answer.toPlainText())
        self.show_after_card()

    def show_after_card(self) -> None:
        card = self.session.current
        layout = self.new_page("Hết giờ" if card["timed_out"] else "Đã dừng giờ")
        self.paper = None
        if self.session.record["answer_mode"] == "paper":
            layout.addWidget(text("Chép đúng nguyên văn câu trả lời trên giấy, để trống nếu không có:"))
            self.paper = QLineEdit()
            layout.addWidget(self.paper)
        layout.addWidget(text("Hỏi: \"Trước hôm nay bạn đã biết mục này chưa?\""))
        self.known = QButtonGroup(self.page)
        row = QHBoxLayout()
        for value, label in ((0, "Chưa biết"), (1, "Đã biết")):
            choice = QRadioButton(label)
            self.known.addButton(choice, value)
            row.addWidget(choice)
        layout.addLayout(row)
        self.failed = QCheckBox("Công cụ bị lỗi hoặc đọc sai nhãn (thẻ vẫn được tính)")
        self.failed.setVisible(card["condition"] == "tool")
        self.interrupted = QCheckBox("Bị gián đoạn từ bên ngoài, ví dụ điện thoại\nhay mất điện (bỏ thẻ này)")
        self.note = QLineEdit()
        self.note.setPlaceholderText("Ghi chú, không ghi tên")
        for widget in (self.failed, self.interrupted, self.note):
            layout.addWidget(widget)
        self.next_button = self.button(layout, "Tiếp tục", self.close_card)

    def close_card(self) -> None:
        if self.known.checkedId() < 0:
            raise StudyError("Hãy chọn đã biết hay chưa biết.")
        self.session.close_card(bool(self.known.checkedId()), self.failed.isChecked(), self.interrupted.isChecked(), self.note.text(),
                                self.paper.text() if self.paper else None)
        self.show_next()

    # ------------------------------------------------------------------------------------- SUS and end
    def show_sus(self) -> None:
        layout = self.new_page("10 câu về công cụ dịch vừa dùng")
        layout.addWidget(text("Người tham gia tự chọn, người thực hiện quay đi chỗ khác. 1 = hoàn toàn không đồng ý, 5 = hoàn toàn đồng ý."))
        grid = QGridLayout()
        self.sus: List[QButtonGroup] = []
        for i, statement in enumerate(sus_statements()):
            label = text(f"{i + 1}. {statement}")
            label.setFixedWidth(440)
            label.setMinimumHeight(label.heightForWidth(440))    # a grid does not ask wrapped labels for their height
            grid.addWidget(label, i, 0)
            group = QButtonGroup(self.page)
            for value in range(1, 6):
                choice = QRadioButton(str(value))
                group.addButton(choice, value)
                grid.addWidget(choice, i, value)
            self.sus.append(group)
        layout.addLayout(grid)
        self.next_button = self.button(layout, "Gửi câu trả lời", self.save_sus)

    def save_sus(self) -> None:
        self.session.set_sus([group.checkedId() for group in self.sus])
        self.show_end()

    def show_end(self) -> None:
        layout = self.new_page("Kết thúc buổi")
        layout.addWidget(text("Hỏi: \"Có chỗ nào khó hiểu không?\" Sau đó hỏi người tham gia có muốn rút dữ liệu không."))
        self.comment = QPlainTextEdit()
        self.comment.setPlaceholderText("Tóm tắt ý kiến, không ghi tên")
        self.comment.setMaximumHeight(90)
        layout.addWidget(self.comment)
        self.next_button = self.button(layout, "Lưu và kết thúc", self.finish)
        if self.session.current:
            self.button(layout, "Quay lại làm tiếp", self.show_next)
        self.button(layout, "Rút dữ liệu và xoá", self.withdraw)

    def finish(self) -> None:
        self.session.finish(self.comment.toPlainText())
        self.leave()

    def withdraw(self) -> None:
        if self.confirm("Xoá toàn bộ dữ liệu của người này? Không thể khôi phục."):
            self.study.withdraw(self.session)
            self.leave()

    def leave(self) -> None:
        self.session = None
        if self.translator.stop():
            self.translator.forget()
        else:
            self.warn("Hãy thoát công cụ dịch từ khay hệ thống.")
        self.show_start()

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt name
        if self.session and not self.confirm("Buổi này chưa xong. Đóng cửa sổ? Lần mở sau sẽ làm tiếp, nhưng thẻ đang tính giờ sẽ bị bỏ."):
            event.ignore()
            return
        self.limit.stop()
        self.countdown.stop()
        self.translator.stop()
        event.accept()


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--app", default="", help="the released .exe; without it you start and close the app by hand")
    ap.add_argument("--pilot", action="store_true", help="practice: saved in study/data/pilot, never analysed")
    args = ap.parse_args(argv)
    if args.app and not Path(args.app).is_file():
        ap.error(f"no such file: {args.app}")
    data = STUDY / "data" / "pilot" if args.pilot else STUDY / "data"
    study = Study(data, load_settings(), "pilot" if args.pilot else "main")
    app = QApplication(sys.argv[:1])
    try:
        if not study.unfinished():
            study.check_can_start()
    except StudyError as exc:
        QMessageBox.information(None, "Khảo sát", str(exc))
        return 1
    window = SessionWindow(study, Translator([args.app] if args.app else [], study.data / "profile"))
    window.show()
    area = app.primaryScreen().availableGeometry()
    window.move(area.right() - window.width() - 24, area.top() + 24)
    return app.exec_()


if __name__ == "__main__":
    sys.exit(main())
