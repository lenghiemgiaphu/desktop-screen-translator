### Experimental setup

- Date: 2026-11-26
- Platform: Linux 6.18.44-fc-v880, Python 3.12.3, Pillow 13.0.0
- Tesseract 5.3.4, OCR languages: `eng`
- Images: synthetic anti-aliased renders (not real screenshots)
- CJK case skipped (needs the `chi_sim` Tesseract pack and a CJK font)

### OCR accuracy and latency

| Case | Method | CER | WER | Latency (ms, median) |
| :-- | :-- | --: | --: | --: |
| Light-mode menu + shortcuts (12-14 px) | Raw Tesseract | 23.9% | 24.7% | 125 |
| Light-mode menu + shortcuts (12-14 px) | Prototype pipeline | 1.1% | 6.4% | 171 |
| Light-mode menu + shortcuts (12-14 px) | Adaptive pipeline | 0.0% | 0.4% | 227 |
| Dark-mode menu + shortcuts (12-14 px) | Raw Tesseract | 28.4% | 33.7% | 187 |
| Dark-mode menu + shortcuts (12-14 px) | Prototype pipeline | 1.4% | 8.8% | 267 |
| Dark-mode menu + shortcuts (12-14 px) | Adaptive pipeline | 0.1% | 0.6% | 263 |
| Dark-mode IDE labels / code (monospace) | Raw Tesseract | 1.7% | 14.4% | 195 |
| Dark-mode IDE labels / code (monospace) | Prototype pipeline | 0.8% | 10.5% | 284 |
| Dark-mode IDE labels / code (monospace) | Adaptive pipeline | 0.1% | 0.9% | 216 |
| Dark-mode nested source code (monospace, indented) | Raw Tesseract | 3.6% | 10.5% | 203 |
| Dark-mode nested source code (monospace, indented) | Prototype pipeline | 0.2% | 2.4% | 323 |
| Dark-mode nested source code (monospace, indented) | Adaptive pipeline | 0.1% | 0.6% | 188 |
| STEM expressions in ASCII notation (14 px) | Raw Tesseract | 18.7% | 66.1% | 126 |
| STEM expressions in ASCII notation (14 px) | Prototype pipeline | 10.9% | 43.0% | 175 |
| STEM expressions in ASCII notation (14 px) | Adaptive pipeline | 11.3% | 44.6% | 325 |
| Small 10 px paragraph (3-4 lines) | Raw Tesseract | 1.2% | 7.0% | 118 |
| Small 10 px paragraph (3-4 lines) | Prototype pipeline | 0.0% | 0.0% | 172 |
| Small 10 px paragraph (3-4 lines) | Adaptive pipeline | 0.0% | 0.0% | 178 |
| 14 px wrapped paragraph, light + dark | Raw Tesseract | 0.2% | 0.8% | 134 |
| 14 px wrapped paragraph, light + dark | Prototype pipeline | 0.0% | 0.0% | 184 |
| 14 px wrapped paragraph, light + dark | Adaptive pipeline | 0.0% | 0.0% | 173 |

### Summary (mean over cases)

| Subset | Method | CER | WER | Latency (ms) |
| :-- | :-- | --: | --: | --: |
| All cases | Raw Tesseract | 11.1% | 22.4% | 155 |
| All cases | Prototype pipeline | 2.0% | 10.1% | 225 |
| All cases | Adaptive pipeline | 1.7% | 6.7% | 224 |
| All cases | **Error reduction of adaptive vs raw / vs prototype** | 85% / 19% | 70% / 34% | |
| Dark-mode cases | Raw Tesseract | 11.2% | 19.5% | 195 |
| Dark-mode cases | Prototype pipeline | 0.8% | 7.2% | 291 |
| Dark-mode cases | Adaptive pipeline | 0.1% | 0.7% | 222 |
| Dark-mode cases | **Error reduction of adaptive vs raw / vs prototype** | 99% / 88% | 96% / 90% | |

### Structure: output blocks == expected blocks

Menus should come out as one block per item (shortcut attached); a wrapped paragraph as one block.

| Case | Raw | Prototype | Adaptive |
| :-- | --: | --: | --: |
| Light-mode menu + shortcuts (12-14 px) | 45.0% | 100.0% | 100.0% |
| Dark-mode menu + shortcuts (12-14 px) | 40.0% | 100.0% | 100.0% |
| Dark-mode IDE labels / code (monospace) | 100.0% | 100.0% | 100.0% |
| Dark-mode nested source code (monospace, indented) | 60.0% | 100.0% | 100.0% |
| STEM expressions in ASCII notation (14 px) | 85.0% | 100.0% | 100.0% |
| Small 10 px paragraph (3-4 lines) | 0.0% | 0.0% | 100.0% |
| 14 px wrapped paragraph, light + dark | 0.0% | 0.0% | 100.0% |

### Change of the adaptive pipeline vs. the baseline run

| Case | CER (before -> after) | WER (before -> after) | Structure (before -> after) |
| :-- | :-- | :-- | :-- |
| Light-mode menu + shortcuts (12-14 px) | 0.0% -> 0.0% | 0.4% -> 0.4% | 100.0% -> 100.0% |
| Dark-mode menu + shortcuts (12-14 px) | 0.1% -> 0.1% | 0.6% -> 0.6% | 100.0% -> 100.0% |
| Dark-mode IDE labels / code (monospace) | 0.7% -> 0.1% | 10.0% -> 0.9% | 90.0% -> 100.0% |
| Dark-mode nested source code (monospace, indented) | 0.2% -> 0.1% | 2.4% -> 0.6% | 100.0% -> 100.0% |
| STEM expressions in ASCII notation (14 px) | 14.0% -> 11.3% | 49.5% -> 44.6% | 100.0% -> 100.0% |
| Small 10 px paragraph (3-4 lines) | 0.0% -> 0.0% | 0.0% -> 0.0% | 100.0% -> 100.0% |
| 14 px wrapped paragraph, light + dark | 0.0% -> 0.0% | 0.0% -> 0.0% | 100.0% -> 100.0% |

_20 generated samples per case, seed 7. Error reduction = (old - new) / old; negative means the adaptive pipeline is worse._
