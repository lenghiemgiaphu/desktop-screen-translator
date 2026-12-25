# Contextual UI Screen Translator - tóm tắt một trang (bản nháp tiếng Việt - chủ dự án rà soát)

**Vấn đề.** Chữ trên màn hình rất ngắn và thiếu ngữ cảnh nên dịch thuật ngữ giao diện dễ sai ("Branch" trong trình soạn mã khác với
"Branch" trong biểu mẫu công ty). **Ý tưởng.** Đọc ứng dụng/trang web đang dùng để chọn thuật ngữ; thêm bộ nhớ dịch tự học và OCR
tối ưu cho chữ giao diện. **Phạm vi khẳng định.** Đây là phép thử các cơ chế đó, không phải tuyên bố vượt trội so với công cụ dịch chung.

**Đã xây dựng.** Ứng dụng khay hệ thống cho Windows (Python, PyQt5, Tesseract): phím tắt -> kéo chọn chữ -> cửa sổ dịch theo ngữ cảnh;
bảng thuật ngữ theo ứng dụng, chuỗi công cụ dịch (online / offline / AI), bộ nhớ dịch SQLite, học lặp lại ngắt quãng.

**Bằng chứng (mọi số do `python scripts/build_report.py` sinh từ `results/`).**
- Dữ liệu: bản dịch do người dịch của 17 chương trình mã nguồn mở, tám ngôn ngữ, cố định bằng mã băm. So sánh việc chọn theo lĩnh vực của chương trình với việc chọn bản dịch phổ biến nhất.
- Các thuật ngữ còn tranh chấp, chênh lệch theo điểm phần trăm, khoảng tin cậy 95 %: tiếng Việt {{natural.vi.effect}}, tiếng Trung giản thể {{natural.zh_CN.effect}}: **chưa thấy lợi ích**.
- Dùng làm trọng số mềm trên sáu ngôn ngữ mới: {{soft.effect}}. Trên {{senses.marked.n_terms}} thuật ngữ có nhiều nghĩa được đánh dấu: {{senses.marked.effect}}. Chưa thấy lợi ích.
- Tìm một nút được nêu tên trong 30 nhãn ở ngôn ngữ khác, bộ mã hoá đã huấn luyện so với phương pháp nền tốt nhất: tiếng Việt {{guide.vi.effect}}, tiếng Trung giản thể {{guide.zh_CN.effect}}: được ủng hộ. Từ chối khi nút không có trên màn hình: **bị bác bỏ**,
  kể cả khi thêm mô hình thứ hai trên sáu chương trình mới ở tám ngôn ngữ. Cả hai mô hình đều không nằm trong ứng dụng. Dữ liệu là danh sách nhãn, không phải màn hình thật.
<!-- if study != not run -->
- Khảo sát {{study.n_participants}} người quen, mỗi người 12 nhãn. Kết luận "ứng dụng có ích" (tiết kiệm ít nhất 20 % thời gian để có câu trả lời đúng, không giảm đáng kể số câu đúng), theo tiêu chí chốt trước:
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
- Chưa chạy: khảo sát người dùng.
<!-- end -->
- Chưa chạy: nhận dạng chữ trên ảnh chụp màn hình thật. Bộ nhớ dịch và chế độ theo dõi: chỉ kiểm tra trên dữ liệu tổng hợp.

**Giới hạn trung thực.** Tính năng riêng của Windows chưa được kiểm chứng bằng test tự động; engine Google mặc định là endpoint không chính
thức; ít chương trình trong mỗi lĩnh vực; việc dùng AI hỗ trợ được nêu trong `docs/AI_ASSISTANCE.md`.
