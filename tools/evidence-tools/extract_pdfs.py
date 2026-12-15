# Полное извлечение текста выбранных PDF (по номерам страниц) в отдельные файлы.
# Запуск: python -I extract_pdfs.py "<папка с PDF>" "<выходная папка>"
import os
import sys

import fitz

src_dir = sys.argv[1]
out_dir = sys.argv[2]

# (файл, начальная страница, конечная страница включительно или None = все)
JOBS = [
    ("PG06-00119-1E.pdf", 0, None),
    ("AD00-00002-11E.pdf", 0, None),
    ("Camera-Solution-Catalogue-AD04-00101-1E.pdf", 0, None),
    ("SC2000__SNA-Info_high-res-.pdf", 0, None),
    ("SC2000M10V_factsheet_Jul-2020.pdf", 0, None),
    ("M11S-Factsheet_Jul-2018-.pdf", 0, None),
    ("документация.pdf", 0, None),
    ("sn_pr20170719_01e.pdf", 0, None),
    ("sn_pr20170411_01e.pdf", 0, None),
    ("mb86m30-ad04-00110-1e.pdf", 0, None),
    ("socionext-mb86m31-codeclsi-ad04-00099-1e.pdf", 0, None),
    ("Gid1962Pdf_LI-M10V-360-USB30_datasheet.pdf", 0, None),
    ("LI-M10V-DUAL-USB30_Datasheet.pdf", 0, None),
    # крупные даташиты — только оглавление и ключевые разделы, чтобы понять ценность
    ("ds-MB86R11F-12-13-rev1-00.pdf", 0, 12),
    ("ds-SC1701BK3-BH5-200-300-rev0-70-1.pdf", 0, 12),
    ("Wayback Machine - URLs of socionextus.com.pdf", 0, None),
]

for fname, p0, p1 in JOBS:
    path = os.path.join(src_dir, fname)
    if not os.path.exists(path):
        print(f"SKIP missing: {fname}")
        continue
    doc = fitz.open(path)
    last = doc.page_count if p1 is None else min(p1 + 1, doc.page_count)
    parts = []
    for i in range(p0, last):
        parts.append(f"\n===== page {i + 1} =====\n")
        parts.append(doc[i].get_text("text"))
    doc.close()
    base = fname.rsplit(".", 1)[0].replace(" ", "_")
    out_name = f"{base}.txt"
    with open(os.path.join(out_dir, out_name), "w", encoding="utf-8") as f:
        f.write("".join(parts))
    print(f"OK {fname} -> {out_name} ({last - p0} pages)")
