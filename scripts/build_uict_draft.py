"""Regenerate data/uict/uict_draft.jsonl (the AI-DRAFTED candidate items of the UICT dataset).

EVERY item written here has status "draft_ai": the terms, cues and gold translations were drafted by an AI
assistant from general knowledge of the applications and have NOT been checked by a native speaker or against
the current UI of the applications. Only items promoted to "reviewed" by scripts/uict_tools.py (after the owner or
a named reviewer confirms them) may be used for headline results.

Row format:  term | dom:vi:zh:cue ; dom:vi:zh:cue ; ...      (dom = ide | office | design | gaming | browser | academic)
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "uict" / "uict_draft.jsonl"

# (process image, window title, address-bar host, application label)
PROFILES = {
    "ide": ("code.exe", "main.py - project - Visual Studio Code", "", "VS Code"),
    "office": ("winword.exe", "Document1 - Word", "", "Word"),
    "design": ("figma.exe", "Untitled - Figma", "", "Figma"),
    "gaming": ("genshinimpact.exe", "Genshin Impact", "", "game client"),
    "browser": ("chrome.exe", "New Tab - Google Chrome", "", "Chrome"),
    "academic": ("chrome.exe", "Attention paper - arXiv - Google Chrome", "arxiv.org", "arXiv in Chrome"),
}
# the same sense met inside a browser tab: only the site tells the application context
WEB_PROFILES = {
    "ide": ("chrome.exe", "Pull requests - GitHub - Google Chrome", "github.com", "GitHub in Chrome"),
    "office": ("chrome.exe", "Untitled document - Google Docs - Google Chrome", "docs.google.com", "Google Docs in Chrome"),
    "design": ("chrome.exe", "Design file - Figma - Google Chrome", "figma.com", "Figma in Chrome"),
}
WEB_TERMS = {"ide": {"Branch", "Merge", "Pull", "Clone", "Stash", "Stage", "Patch", "Master", "Block", "Filter"},
             "office": {"Page", "Table", "Template", "Share", "Field", "Group"},
             "design": {"Frame", "Layer", "Group", "Mask", "Instance", "Pen", "Guide"}}

TABLE = """
Branch|ide:Nhánh:分支:git branch picker in the status bar;office:Chi nhánh:分公司:company directory form field
Merge|ide:Hợp nhất:合并:git merge command;office:Gộp:合并:mail merge button
Stage|ide:Thêm vào vùng chờ:暂存:git stage changes;gaming:Màn chơi:关卡:level select screen;design:Sân khấu:舞台:animation stage panel
Format|office:Định dạng:格式:Home tab formatting group;ide:Định dạng:格式化:Format Document command
Cell|office:Ô:单元格:spreadsheet grid;gaming:Phòng giam:牢房:prison escape level;ide:Ô:单元格:notebook cell
Table|office:Bảng:表格:Insert table;ide:Bảng:表:database table in the explorer;gaming:Bàn chơi:牌桌:poker lobby
Field|office:Trường:域:Insert field in a document;ide:Trường:字段:class member field in the outline
Tab|browser:Thẻ:标签页:browser tab strip;ide:Tab:制表符:indent-with-Tab setting;office:Tab:制表位:paragraph tab stops
Extension|browser:Tiện ích mở rộng:扩展程序:extensions page;office:Phần mở rộng:扩展名:file name extensions option;ide:Tiện ích mở rộng:扩展:extensions view
Share|office:Chia sẻ:共享:share a document with colleagues;gaming:Chia sẻ:分享:share button on a console-style UI
Mask|design:Mặt nạ:蒙版:layer mask;gaming:Mặt nạ:面具:cosmetic item
Pen|design:Bút:钢笔:vector pen tool;office:Bút:笔:Draw tab pens
Guide|design:Đường gióng:参考线:ruler guides;gaming:Hướng dẫn:攻略:strategy guide tab;office:Hướng dẫn:指南:help guide pane
Save|gaming:Lưu game:存档:save slot menu;office:Lưu:保存:Save document
Load|gaming:Tải game:读档:load slot menu;ide:Tải:加载:load launch configuration
Run|ide:Chạy:运行:Run menu;gaming:Chạy:奔跑:movement key binding
Build|ide:Biên dịch:构建:build task;gaming:Cấu hình nhân vật:配装:character build page
Class|ide:Lớp:类:class declaration in the outline;gaming:Lớp nhân vật:职业:class selection screen;academic:Lớp học:班级:course listing
Thread|ide:Luồng:线程:debugger threads view;browser:Chủ đề:主题帖:forum thread page
Pull|ide:Kéo về:拉取:git pull;gaming:Lượt quay:抽卡:gacha pull button
Clone|ide:Sao chép kho:克隆:git clone repository;design:Nhân bản:仿制:clone stamp tool
Stash|ide:Lưu tạm:贮藏:git stash;gaming:Kho chứa:仓库:stash tab
Inventory|gaming:Hành trang:背包:inventory screen;office:Kho hàng:库存:inventory spreadsheet template
Task|office:Tác vụ:任务:Outlook task list;gaming:Nhiệm vụ:任务:daily task list
Character|gaming:Nhân vật:角色:character select;office:Ký tự:字符:word count dialog
Level|gaming:Cấp độ:等级:player level;design:Mức:色阶:Levels adjustment;office:Cấp:级别:paragraph outline level
Group|design:Nhóm:编组:group objects;office:Nhóm:组合:group shapes;gaming:Nhóm:队伍:party menu
Profile|browser:Hồ sơ:用户:browser profile menu;ide:Hồ sơ:配置文件:editor profiles;gaming:Hồ sơ:个人资料:player profile
Console|ide:Bảng điều khiển:控制台:debug console;gaming:Máy console:主机:platform filter
Element|browser:Phần tử:元素:developer tools Elements panel;gaming:Nguyên tố:元素:elemental reaction
Page|office:Trang:页:Page Layout tab;browser:Trang:网页:page info;design:Trang:页面:pages list
Record|office:Bản ghi:记录:database record;gaming:Ghi hình:录制:record gameplay
Template|office:Mẫu:模板:new document from template;ide:Khuôn mẫu:模板:C++ template snippet
Master|office:Bản cái:母版:Slide Master view;ide:Nhánh chính:主分支:master branch;gaming:Bậc Cao thủ:大师:ranked tier
Handle|ide:Handle:句柄:debugger handle;design:Tay cầm:控制点:bezier handles
Pattern|design:Họa tiết:图案:pattern fill;ide:Mẫu:模式:search pattern field
Filter|design:Bộ lọc:滤镜:Filter menu;office:Lọc:筛选:spreadsheet filter;ide:Lọc:过滤:filter the problems view
Block|ide:Khối mã:代码块:code block;browser:Chặn:屏蔽:block a site;gaming:Đỡ đòn:格挡:combat control
Dodge|gaming:Né:闪避:combat key;design:Làm sáng:减淡:Dodge tool
Burn|design:Làm tối:加深:Burn tool;office:Ghi đĩa:刻录:burn to disc;gaming:Bỏng:灼烧:status effect
Drop|gaming:Vật phẩm rơi:掉落:loot drop;ide:Xóa:删除:SQL drop table
Patch|ide:Bản vá:补丁:git patch;gaming:Bản cập nhật:更新公告:patch notes
Mod|gaming:Bản mod:模组:workshop mods;ide:Chia lấy dư:取模:modulo operator
Stack|ide:Ngăn xếp:栈:call stack;design:Xếp chồng:堆叠:stack layers;office:Xếp chồng:堆积:stacked chart type
Frame|design:Khung:画框:frame tool;ide:Khung ngăn xếp:栈帧:call stack frame;gaming:Khung hình:帧:FPS counter
Layer|design:Lớp:图层:layers panel;ide:Lớp:层:container image layer
Instance|design:Phiên bản:实例:component instance;ide:Thể hiện:实例:cloud virtual machine instance
Abstract|academic:Tóm tắt:摘要:paper abstract;ide:Trừu tượng:抽象:abstract class modifier
Reference|academic:Tài liệu tham khảo:参考文献:reference list;ide:Tham chiếu:引用:find all references;office:Tài liệu tham khảo:引用:References tab
Settings|ide:Cài đặt:设置:settings editor;office:Cài đặt:设置:options dialog;browser:Cài đặt:设置:browser settings
History|browser:Lịch sử:历史记录:browsing history;office:Lịch sử:历史记录:version history;ide:Lịch sử:历史记录:timeline view
Bookmarks|browser:Dấu trang:书签:bookmarks bar;ide:Dấu trang:书签:bookmarks view
Preview|office:Xem trước:预览:print preview;design:Xem trước:预览:preview prototype;ide:Xem trước:预览:markdown preview
Export|design:Xuất:导出:export frames;office:Xuất:导出:export to PDF;ide:Xuất:导出:export data
Component|design:Thành phần:组件:component library;ide:Thành phần:组件:UI component tree
Object|design:Đối tượng:对象:object menu;ide:Đối tượng:对象:object inspector
Scene|design:Cảnh:场景:scene tab;gaming:Cảnh:场景:scene select
Appendix|academic:Phụ lục:附录:appendix section
Citation|academic:Trích dẫn:引用文献:citation export
Quest|gaming:Nhiệm vụ:任务:quest log
Skill|gaming:Kỹ năng:技能:skill tree
Merge Cells|office:Gộp ô:合并单元格:table tools layout
Source Control|ide:Quản lý nguồn:源代码管理:side bar view
Incognito window|browser:Cửa sổ ẩn danh:无痕窗口:browser menu
Downloads|browser:Tải xuống:下载:browser menu
"""


def build():
    items = []
    n = 0
    senses_by_term = {}
    for line in TABLE.strip().splitlines():
        term, senses = line.split("|", 1)
        parsed = []
        for s in senses.split(";"):
            dom, vi, zh, cue = s.split(":", 3)
            parsed.append((dom, vi, zh, cue))
        senses_by_term[term] = parsed
    for term, parsed in senses_by_term.items():
        vi_set = {p[1] for p in parsed}
        zh_set = {p[2] for p in parsed}
        if len(parsed) == 1:
            kind = "unambiguous"
        elif len(vi_set) > 1:
            kind = "polysemy"             # the Vietnamese gold differs between senses
        elif len(zh_set) > 1:
            kind = "zh_variant"           # same Vietnamese gold, different Chinese gold
        else:
            kind = "control_same"         # context cannot matter: a sanity control
        for dom, vi, zh, cue in parsed:
            variants = [("native", PROFILES[dom])]
            if term in WEB_TERMS.get(dom, ()):
                variants.append(("web", WEB_PROFILES[dom]))
            for variant, (proc, title, host, app) in variants:
                n += 1
                items.append({
                    "id": f"UICT-{n:04d}", "term": term, "domain": dom, "variant": variant,
                    "process": proc, "window_title": title, "host": host, "app": app, "cue": cue,
                    "ambiguity_type": kind,
                    "gold": {"vi": [vi], "zh-CN": [zh]},
                    "source": {"type": "ai_draft_general_knowledge", "verified": False,
                               "note": "term believed to occur in the named application; not checked against a current release"},
                    "annotators": ["ai_draft_1"], "status": "draft_ai",
                })
    return items


def main() -> int:
    items = build()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", encoding="utf-8", newline="\n") as fh:
        for it in items:
            fh.write(json.dumps(it, ensure_ascii=False, sort_keys=True) + "\n")
    print(f"wrote {len(items)} draft items to {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
