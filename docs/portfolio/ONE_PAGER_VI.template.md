# Contextual UI Screen Translator - tóm tắt một trang (bản nháp tiếng Việt - chủ dự án rà soát)

**Vấn đề.** Chữ trên màn hình rất ngắn và thiếu ngữ cảnh nên dịch thuật ngữ giao diện dễ sai ("Branch" trong trình soạn mã khác với
"Branch" trong biểu mẫu công ty). **Ý tưởng.** Đọc ứng dụng/trang web đang dùng để chọn thuật ngữ; thêm bộ nhớ dịch tự học và OCR
tối ưu cho chữ giao diện. **Phạm vi khẳng định.** Đây là phép thử các cơ chế đó, không phải tuyên bố vượt trội so với công cụ dịch chung.

**Đã xây dựng.** Ứng dụng khay hệ thống cho Windows (Python, PyQt5, Tesseract): phím tắt -> kéo chọn chữ -> cửa sổ dịch theo ngữ cảnh;
bảng thuật ngữ theo ứng dụng, chuỗi công cụ dịch (online / offline / AI), bộ nhớ dịch SQLite, học lặp lại ngắt quãng.

**Bằng chứng (mọi số do `python scripts/build_report.py` sinh từ `results/`).**
- Bộ dữ liệu UICT: {{x1.n_items}} mục thuộc {{x1.n_terms}} thuật ngữ khác nhau (chỉ các mục đã được người duyệt; các mục cùng một thuật ngữ không độc lập nên thống kê lấy mẫu theo thuật ngữ).
- Độ phủ của bảng thuật ngữ đi kèm: {{x1.coverage_shipped_db_packs_vi}} (cơ sở dữ liệu + gói khởi đầu, tiếng Việt).
- Tác động của ngữ cảnh lên thuật ngữ mơ hồ, bảng thuật ngữ "oracle", chỉ các thuật ngữ KHÔNG có trong bảng thuật ngữ đi kèm ({{x1.oracle_ambiguous_unseen_n_terms_vi}} thuật ngữ): {{x1.oracle_ambiguous_unseen_acc_none_vi}} khi không có ngữ cảnh so với {{x1.oracle_ambiguous_unseen_acc_full_vi}} khi có (thử nghiệm cơ chế: độ phủ hoàn hảo theo cách xây dựng).
- Bộ nhớ dịch (chuỗi tổng hợp, engine giả): giảm {{x2.templated_reduction_vs_cache_vi}} số lần gọi engine so với chỉ dùng cache.
- Khảo sát người dùng: {{study.n_participants}} người, SUS trung bình {{study.sus_mean}}.

**Giới hạn trung thực.** Tính năng riêng của Windows chưa được kiểm chứng bằng test tự động; engine Google mặc định là endpoint không chính
thức; chỉ hai ngôn ngữ đích; việc dùng AI hỗ trợ được nêu trong `docs/AI_ASSISTANCE.md`.
