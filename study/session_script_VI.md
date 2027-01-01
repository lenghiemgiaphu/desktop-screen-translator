# Kịch bản buổi khảo sát - BẢN NHÁP, chủ dự án đọc lại trước khi chạy thử

Đọc gần đúng nguyên văn phần trong ngoặc kép với mọi người, để ai cũng nhận cùng một lời hướng dẫn. Luật đầy đủ nằm ở `PROTOCOL.md`.

## Trước khi về quê
1. Điền xong `settings.json`, chạy thử với 3 đến 5 người bằng `--pilot`.
2. Cài đúng bản app sẽ dùng, VS Code, LibreOffice và Krita trên cùng một laptop, để giao diện tiếng Anh. Tắt tự động cập nhật.
3. Chuẩn bị tệp mẫu, không có thông tin riêng: một thư mục Git có một tệp đã sửa, một văn bản Writer, một bảng Calc, một ảnh Krita có hai lớp.
4. In phiếu đồng ý và giấy trả lời. Mang sạc, chuột, và điện thoại để phát mạng khi Wi-Fi yếu.

## Đầu mỗi ngày
1. Cắm sạc, tắt thông báo, kiểm tra mạng, mở sẵn bốn phần mềm với tệp mẫu.
2. Mở PowerShell trong thư mục dự án và chạy, thay đường dẫn bằng file app của bạn:
   `python study/session_window.py --app "C:\duong\dan\ContextualUITranslator.exe"`
3. Bấm F8 thử một lần khi công cụ chạy, với một nhãn không có trong bài, và chờ thấy bản dịch. Kéo cửa sổ khảo sát ra góc không che nhãn.

## Với mỗi người
**Mở đầu**

"Cảm ơn bạn đã giúp. Mình muốn biết công cụ này có thật sự giúp ích hay không. Nếu nó không giúp thì kết quả đó cũng có ích như vậy.
Mình kiểm tra công cụ, không kiểm tra bạn. Bạn có thể dừng bất cứ lúc nào, không cần nói lý do. Mình sẽ không kể kết quả của bạn cho ai."

Đưa phiếu đồng ý và chờ đọc xong. Hỏi: "Có ai nói trước cho bạn các từ trong bài chưa?" Rồi điền trang đầu của cửa sổ.

**Giới thiệu công cụ (3 phút)**

"Khi gặp chữ tiếng Anh trên màn hình, bạn nhấn F8 rồi kéo chuột quanh chữ đó. Bản dịch hiện ra bên cạnh. Đóng bằng phím Esc."

Làm mẫu một lần, rồi để người đó tự thử hai nhãn ghi trong cửa sổ. Chỉ giúp thao tác, không giải thích nghĩa.

**Trước 12 thẻ**

"Có 12 mục trong ba phần mềm. Mình chỉ vào một mục, bạn viết một dòng tiếng Việt cho biết mục đó để làm gì trong phần mềm này.
Viết xong thì bấm Xong. Mỗi mục tối đa ba phút. Một nửa bạn được dùng công cụ, một nửa bạn tra theo cách quen thuộc.
Không biết cũng không sao, cứ để trống rồi bấm Xong."

**Mỗi thẻ**
1. Mở đúng phần mềm và bấm **Bắt đầu đếm ngược**. Trong 5 giây đó, mở menu để nhãn hiện ra, chỉ vào nhãn và hỏi:
   "Trong phần mềm này, mục này để làm gì?" Có tiếng bíp là giờ bắt đầu chạy. Người tham gia được mở lại menu nếu nó đóng.
2. Không gợi ý và không nói đúng hay sai. Nếu được hỏi, nói: "Mình không trả lời được lúc này, bạn cứ viết điều bạn nghĩ."
3. Công cụ lỗi thì vẫn để giờ chạy, sau đó đánh dấu ô lỗi. Chỉ bỏ thẻ khi có việc từ bên ngoài chen vào.
4. Hỏi: "Trước hôm nay bạn đã biết mục này chưa?"

**Kết thúc**

Mời người đó tự trả lời 10 câu, còn bạn quay đi. Hỏi: "Có chỗ nào khó hiểu không?" và "Bạn có muốn rút dữ liệu không?"
Cuối cùng nói: "Đừng kể các từ trong bài cho người khác cho tới khi mọi người làm xong nhé."

## Cuối mỗi ngày
1. `python study/collect.py status` để xem số người, mã nhóm và ngày kết thúc. Lệnh này không hiện thời gian hay câu trả lời.
2. Chép thư mục `study/data` sang USB riêng. Cất phiếu đồng ý ở chỗ khác.

## Sau người cuối cùng, hoặc sau ngày kết thúc
1. `python study/collect.py sheets`, rồi gửi `scoring-A.html` và `scoring-B.html` cho hai người chấm. Không gửi file nào khác.
2. Chép `scores-A.csv` và `scores-B.csv` vào `study/data/scoring`, chạy `python study/collect.py compare`.
3. Hai người chấm mở `scoring-final.html`, thống nhất các câu lệch, rồi chép `scores-final.csv` vào cùng thư mục.
4. `python study/collect.py finish`, rồi `python study/analyze.py` đúng một lần.
