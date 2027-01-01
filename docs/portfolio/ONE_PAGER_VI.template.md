# Contextual UI Screen Translator - tóm tắt một trang (bản nháp tiếng Việt - chủ dự án rà soát)

**Vấn đề.** Chữ trên màn hình rất ngắn và không có câu văn xung quanh, nên một từ có thể có nhiều cách dịch ("Branch" trong trình soạn mã khác với
"Branch" trong biểu mẫu công ty). **Ý tưởng.** Để ứng dụng đang chạy quyết định cách chọn thuật ngữ. **Kết quả.** Trên các bản dịch do con người viết, chọn theo lĩnh vực của chương trình chưa cho thấy lợi ích.
Một mô hình được huấn luyện tìm nút được nêu tên ở ngôn ngữ khác tốt hơn các phương pháp nền, nhưng không biết từ chối một cách đáng tin cậy khi nút không có trên màn hình. Dự án không tuyên bố vượt trội so với công cụ dịch chung.

**Đã xây dựng.** Ứng dụng khay hệ thống cho Windows (Python, PyQt5, Tesseract): bấm phím, kéo chọn vùng chữ, đọc bản dịch ngay bên cạnh.
Có bảng thuật ngữ theo lĩnh vực, chuỗi công cụ dịch (online, offline, AI), bộ nhớ dịch và thẻ ghi nhớ.

**Bằng chứng** (mọi số do `python scripts/build_report.py` điền từ các tệp kết quả; ngoặc vuông là khoảng tin cậy 95 %)

- **Dữ liệu.** Bản dịch do con người viết của 17 chương trình mã nguồn mở, tám ngôn ngữ, cố định theo commit. Mọi ngưỡng đều được chốt trước mỗi lần chạy.
- **Nghiên cứu A.** Chọn theo lĩnh vực của chương trình so với chọn bản dịch phổ biến nhất, chênh lệch theo điểm phần trăm: tiếng Việt {{natural.vi.effect}}, tiếng Trung giản thể {{natural.zh_CN.effect}}: **chưa thấy lợi ích**.
  Dùng làm trọng số mềm trên sáu ngôn ngữ mới: {{soft.effect}}. Trên {{senses.marked.n_terms}} thuật ngữ có nhiều nghĩa được đánh dấu: {{senses.marked.effect}}. Chưa thấy lợi ích.
- **Nghiên cứu B.** Tìm một nút được nêu tên trong 30 nhãn ở ngôn ngữ khác, bộ mã hoá đã huấn luyện so với phương pháp nền tốt nhất, theo điểm phần trăm: tiếng Việt {{guide.vi.effect}}, tiếng Trung giản thể {{guide.zh_CN.effect}}: **được ủng hộ**. Từ chối khi nút không có trên màn hình: **bị bác bỏ**,
  kể cả khi thêm mô hình thứ hai trên sáu chương trình mới ở tám ngôn ngữ. Cả hai mô hình đều không nằm trong ứng dụng. Dữ liệu là danh sách nhãn, không phải màn hình thật.
<!-- if study != not run -->
- **Nghiên cứu C.** Khảo sát {{study.n_participants}} người quen, mỗi người 12 nhãn. Kết luận "ứng dụng có ích" (tiết kiệm ít nhất 20 % thời gian để có câu trả lời đúng, không giảm đáng kể số câu đúng), theo tiêu chí chốt trước:
<!-- end -->
<!-- if study.H5 = supported -->
  **được ủng hộ**.
<!-- end -->
<!-- if study.H5 = not shown -->
  **chưa chứng minh được**.
<!-- end -->
<!-- if study.H5 = refuted -->
  **bị bác bỏ**.
<!-- end -->
<!-- if study.H5 = insufficient data -->
  **không đủ dữ liệu để kết luận**.
<!-- end -->
<!-- if study = not run -->
- **Nghiên cứu C**, khảo sát người dùng: chưa chạy.
<!-- end -->
- **Chưa chạy:** nhận dạng chữ trên ảnh chụp màn hình thật. Bộ nhớ dịch, chế độ theo dõi và đọc phụ đề phim: chỉ kiểm tra trên dữ liệu tổng hợp. Chất lượng của mô hình dịch offline chưa được đo.

**Giới hạn.** Ít chương trình trong mỗi lĩnh vực. Tính năng riêng của Windows được kiểm tra bằng tay, không phải bằng test tự động. Engine Google mặc định là endpoint không chính thức và có thể từ chối yêu cầu; MyMemory hoặc mô hình offline có thể thay thế.
