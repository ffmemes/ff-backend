# ADR-0011: Duplicate memes

Status: Accepted

- OCR duplicates need trigram similarity of at least 0.6 after our watermark (and its OCR
  misreads, and `imgflip.com`) is stripped. A 2026-10-31 audit of 152 labelled merges: 0.6 gave
  2.5% false merges at 93.5% recall, the old default 0.3 gave 43% false merges.
- A merge does not recompute `meme_stats` of the original: the full-history recompute scanned
  millions of rows per merge. The scheduled stats flows recount it later.
- Merges run under one advisory transaction lock, so two workers cannot link two memes to
  each other.
