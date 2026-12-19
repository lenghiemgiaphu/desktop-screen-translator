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
WEB_TERMS = {"ide": {"Branch", "Merge", "Pull", "Clone", "Stash", "Stage", "Patch", "Master", "Block", "Filter",
                     "Issue", "Comment", "Version", "Sync"},
             "office": {"Page", "Table", "Template", "Share", "Field", "Group", "Review", "Comment", "Draft", "Style"},
             "design": {"Frame", "Layer", "Group", "Mask", "Instance", "Pen", "Guide", "Constraint", "Prototype", "Fill"}}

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
# ---- 4.0.1: added to balance the domains (browser, academic) and raise the number of distinct terms. Appended at the END so
# the ids of the 167 earlier items do not change. Every row is still a draft_ai guess: nothing here was checked.
Cookie|browser:Cookie:Cookie:site data and cookies settings;gaming:Bánh quy:饼干:cookie item in a cooking game
Sync|browser:Đồng bộ hóa:同步:Chrome sync settings;ide:Đồng bộ hóa:同步:sync changes button in the status bar
Window|browser:Cửa sổ:窗口:new window menu item;office:Cửa sổ:窗口:View tab window group;ide:Cửa sổ:窗口:Window menu
Cast|browser:Truyền:投放:cast tab to a device;gaming:Dàn diễn viên:演员表:credits screen
Zoom|browser:Thu phóng:缩放:page zoom control;design:Thu phóng:缩放:Zoom tool;gaming:Ngắm bắn:开镜:scope key binding
Home|browser:Trang chủ:主页:Home button setting;office:Trang chủ:开始:Home tab
Permissions|browser:Quyền:权限:site permissions;ide:Quyền:权限:file permissions in the explorer
Feed|browser:Nguồn cấp dữ liệu:订阅源:RSS feed reader page;gaming:Cho ăn:喂食:pet feeding button
Crash|browser:Sự cố:崩溃:tab crashed page;gaming:Sập game:闪退:crash report dialog
Compatibility|browser:Tương thích:兼容性:compatibility view setting;office:Tương thích:兼容性:Compatibility Mode banner
Snippet|ide:Đoạn mã mẫu:代码片段:user snippets;browser:Đoạn trích:摘要:search result snippet
Breakpoint|ide:Điểm ngắt:断点:breakpoints view;browser:Điểm ngắt:断点:DevTools Sources breakpoints
Header|office:Đầu trang:页眉:Insert header;browser:Tiêu đề:标头:DevTools request headers
Theme|office:Giao diện:主题:Design tab themes;ide:Giao diện màu:颜色主题:color theme picker;browser:Chủ đề:主题:browser theme
Hyperlink|office:Siêu kết nối:超链接:Insert hyperlink;browser:Liên kết:链接:copy link address
Volume|academic:Tập:卷:journal volume;browser:Âm lượng:音量:media volume control;gaming:Âm lượng:音量:audio settings
Submit|academic:Nộp bài:提交:submit manuscript;browser:Gửi:提交:submit form button
Autofill|browser:Tự động điền:自动填充:autofill settings
Passwords|browser:Mật khẩu:密码:password manager page
Languages|browser:Ngôn ngữ:语言:browser language settings;office:Ngôn ngữ:语言:Review tab language
Appearance|browser:Giao diện:外观:appearance settings;ide:Giao diện:外观:Appearance menu
Privacy|browser:Quyền riêng tư:隐私:privacy and security;office:Quyền riêng tư:隐私:privacy options
Network|browser:Mạng:网络:DevTools Network panel;gaming:Mạng:网络:network error message
Reload|browser:Tải lại:重新加载:reload this page;ide:Tải lại:重新加载:Reload Window command
Back|browser:Quay lại:后退:Back button;gaming:Lùi:后退:move backward key
Forward|browser:Tiến:前进:Forward button;gaming:Tiến:前进:move forward key
Stop|browser:Dừng:停止:stop loading this page;ide:Dừng:停止:stop debugging
Pin|browser:Ghim:固定:pin tab;office:Ghim:固定:pin to recent files;ide:Ghim:固定:pin editor tab
Mute|browser:Tắt tiếng:静音:mute site;gaming:Tắt tiếng:静音:mute voice chat
Certificates|browser:Chứng chỉ:证书:manage HTTPS certificates
Channel|gaming:Kênh:频道:server channel list;browser:Kênh:频道:video channel page
Voice|gaming:Giọng nói:语音:voice chat settings;browser:Giọng nói:语音:speech settings
Server|gaming:Máy chủ:服务器:server select;ide:Máy chủ:服务器:language server;browser:Máy chủ:服务器:proxy server settings
Refresh|browser:Làm mới:刷新:refresh the page;gaming:Làm mới:刷新:refresh the shop;ide:Làm mới:刷新:refresh explorer
Discussion|academic:Thảo luận:讨论:discussion section of a paper;browser:Thảo luận:讨论:forum discussion page
Keywords|academic:Từ khóa:关键词:paper keywords;browser:Từ khóa:关键词:search keywords field
Margin|office:Lề:页边距:Page Layout margins;browser:Lề:外边距:DevTools box model margin
Journal|academic:Tạp chí:期刊:journal list;gaming:Nhật ký:日志:quest journal
Issue|academic:Số:期:journal issue;ide:Vấn đề:议题:GitHub issues tab
Paper|academic:Bài báo:论文:search results paper;office:Giấy:纸张:paper size setting
Review|academic:Phản biện:评审:peer review status;office:Xem lại:审阅:Review tab;gaming:Đánh giá:评价:store review
Title|academic:Tiêu đề:标题:paper title;gaming:Danh hiệu:称号:player title;office:Tiêu đề:标题:Title style
Author|academic:Tác giả:作者:author list;office:Tác giả:作者:Author document property
Proceedings|academic:Kỷ yếu:会议论文集:conference proceedings
Section|academic:Mục:章节:paper section;office:Phần:分节符:section break
Chapter|academic:Chương:章:book chapter;gaming:Chương:章节:story chapter
Bibliography|academic:Thư mục tham khảo:参考文献:bibliography list;office:Thư mục:书目:Insert bibliography
Preprint|academic:Bản in trước:预印本:preprint server
Cited by|academic:Được trích dẫn bởi:被引用次数:scholar results
Model|academic:Mô hình:模型:machine learning model;design:Mô hình:模型:3D model;gaming:Mô hình nhân vật:模型:character model viewer
Dataset|academic:Tập dữ liệu:数据集:dataset download
Training|academic:Huấn luyện:训练:model training curve;gaming:Luyện tập:训练:training mode
Loss|academic:Hàm mất mát:损失:training loss plot;gaming:Thua:失败:match loss screen
Sample|academic:Mẫu:样本:sample size;design:Lấy mẫu:取样:sample colour eyedropper
Variable|academic:Biến:变量:statistical variable;ide:Biến:变量:variables panel
Function|academic:Hàm:函数:plot of a function;office:Hàm:函数:Insert function;ide:Hàm:函数:function in the outline
Axis|academic:Trục:轴:plot axis;office:Trục:坐标轴:chart axis
Legend|academic:Chú giải:图例:figure legend;gaming:Huyền thoại:传奇:legend rank
Cite|academic:Trích dẫn:引用:Cite button;office:Trích dẫn:引文:Insert citation
Equation|office:Phương trình:公式:Insert equation;academic:Phương trình:方程:equation numbering
Rank|gaming:Hạng:段位:ranked ladder;academic:Xếp hạng:排名:journal ranking
Draft|office:Bản nháp:草稿:drafts folder;academic:Bản thảo:草稿:draft submission
Version|academic:Phiên bản:版本:arXiv versions;office:Phiên bản:版本:version history;ide:Phiên bản:版本:version control
Corpus|academic:Ngữ liệu:语料库:text corpus
Related articles|academic:Bài viết liên quan:相关文章:scholar results
Conclusion|academic:Kết luận:结论:paper section
Supplementary|academic:Tài liệu bổ sung:补充材料:supplementary material
Workspace|ide:Không gian làm việc:工作区:Workspace menu;design:Không gian làm việc:工作区:Photoshop workspace menu
Terminal|ide:Terminal:终端:integrated terminal
Outline|ide:Dàn ý:大纲:Outline view;office:Dàn bài:大纲:Outline view tab;design:Đường viền:轮廓:outline stroke
Selection|ide:Vùng chọn:选择:Selection menu;design:Vùng chọn:选区:selection tool
Wrap|office:Ngắt dòng:环绕:text wrapping;ide:Ngắt dòng:自动换行:word wrap
Columns|office:Cột:分栏:Layout columns;ide:Cột:列:database columns
Row|office:Hàng:行:table row;ide:Hàng:行:database rows
Range|office:Phạm vi:范围:cell range;gaming:Tầm đánh:射程:attack range
Sheet|office:Trang tính:工作表:worksheet tab;gaming:Bảng nhân vật:角色面板:character sheet
Notebook|office:Sổ tay:笔记本:OneNote notebook;ide:Notebook:笔记本:Jupyter notebook
Comment|office:Nhận xét:批注:Review tab comments;ide:Chú thích:注释:comment out lines
Style|office:Kiểu:样式:styles gallery;design:Kiểu:样式:text styles
Transition|office:Chuyển tiếp:切换:Transitions tab;ide:Chuyển tiếp:过渡:CSS transition property
Slide|office:Trang chiếu:幻灯片:PowerPoint slide;gaming:Trượt:滑铲:slide key binding
Constraint|design:Ràng buộc:约束:Figma constraints;ide:Ràng buộc:约束:database constraint
Prototype|design:Nguyên mẫu:原型:Prototype tab;ide:Nguyên mẫu:原型:JavaScript prototype
Fill|design:Tô màu:填充:Fill colour;office:Tô màu:填充:Shape Fill
Crop|design:Cắt:裁剪:Crop tool;office:Cắt:裁剪:Crop picture
Rotate|design:Xoay:旋转:Rotate tool;gaming:Xoay:旋转:rotate camera
Align|design:Căn chỉnh:对齐:Align left;office:Căn chỉnh:对齐:Align text
Canvas|design:Khung vẽ:画布:Canvas Size;ide:Canvas:画布:HTML canvas element
Artboard|design:Bảng vẽ:画板:Illustrator artboards
Stroke|design:Nét viền:描边:Stroke setting
Quality|gaming:Chất lượng:画质:graphics quality;design:Chất lượng:质量:JPEG export quality
Resolution|gaming:Độ phân giải:分辨率:video settings;design:Độ phân giải:分辨率:Image Size dialog
Map|gaming:Bản đồ:地图:world map;ide:Ánh xạ:映射:map function
Match|gaming:Trận đấu:比赛:match history;ide:Khớp:匹配:search match count
Target|gaming:Mục tiêu:目标:lock target;ide:Mục tiêu:目标:build target
Boss|gaming:Trùm:首领:boss fight tracker
Lobby|gaming:Sảnh chờ:大厅:multiplayer lobby
Cooldown|gaming:Thời gian hồi chiêu:冷却时间:skill cooldown
Buff|gaming:Hiệu ứng tăng cường:增益:status buff
Guild|gaming:Bang hội:公会:guild menu
Season|gaming:Mùa:赛季:battle pass season
Equipment|gaming:Trang bị:装备:equipment slots
Mission|gaming:Nhiệm vụ:任务:mission select
"""


def build():
    items = []
    n = 0
    senses_by_term = {}
    for line in TABLE.strip().splitlines():
        if not line.strip() or line.lstrip().startswith("#"):       # comments inside TABLE are allowed
            continue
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
                    "source": {"type": "ai_draft_general_knowledge", "verified": False, "checked_against_documentation": False,
                               "note": "term believed to occur in the named application; NOT checked against the application's "
                                       "documentation or a current release (drafted without network access)"},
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
