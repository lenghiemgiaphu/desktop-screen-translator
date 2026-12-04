# OCR backend benchmark

- Date: 2026-12-03
- Platform: Linux 6.18.44-fc-v1157, Python 3.12.3
- Samples per case: 5, seed 7; images are synthetic renders, not real screenshots
- Backend availability: tesseract: available, windows: not available, onnx: not available

| Case | Backend | CER | WER | Latency (ms, median) |
| :-- | :-- | --: | --: | --: |
| Light-mode menu + shortcuts (12-14 px) | tesseract | 0.0% | 0.0% | 324 |
| Light-mode menu + shortcuts (12-14 px) | auto | 0.0% | 0.0% | 338 |
| Dark-mode menu + shortcuts (12-14 px) | tesseract | 0.0% | 0.0% | 315 |
| Dark-mode menu + shortcuts (12-14 px) | auto | 0.0% | 0.0% | 313 |
| Dark-mode IDE labels / code (monospace) | tesseract | 0.0% | 0.0% | 342 |
| Dark-mode IDE labels / code (monospace) | auto | 0.0% | 0.0% | 308 |
| Dark-mode nested source code (monospace, indented) | tesseract | 0.0% | 0.0% | 223 |
| Dark-mode nested source code (monospace, indented) | auto | 0.0% | 0.0% | 234 |
| STEM expressions in ASCII notation (14 px) | tesseract | 12.2% | 48.5% | 351 |
| STEM expressions in ASCII notation (14 px) | auto | 12.2% | 48.5% | 372 |
| Small 10 px paragraph (3-4 lines) | tesseract | 0.0% | 0.0% | 189 |
| Small 10 px paragraph (3-4 lines) | auto | 0.0% | 0.0% | 197 |
| 14 px wrapped paragraph, light + dark | tesseract | 0.0% | 0.0% | 184 |
| 14 px wrapped paragraph, light + dark | auto | 0.0% | 0.0% | 191 |
