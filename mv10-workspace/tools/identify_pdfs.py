# Идентификация PDF из E:\Новая папка 30: первые страницы, метаданные, число страниц.
# Запуск: python -I identify_pdfs.py "<папка с PDF>" "<выходной текстовый файл>"
import os
import sys

import fitz  # PyMuPDF

src_dir = sys.argv[1]
out_path = sys.argv[2]

MAX_FIRST_PAGES = 2
MAX_CHARS = 2200

lines = []
for name in sorted(os.listdir(src_dir)):
    if not name.lower().endswith(".pdf") or name.startswith("._"):
        continue
    path = os.path.join(src_dir, name)
    size_mb = os.path.getsize(path) / (1024 * 1024)
    lines.append("=" * 100)
    lines.append(f"### {name}  ({size_mb:.1f} MB)")
    try:
        doc = fitz.open(path)
        meta = doc.metadata or {}
        title = (meta.get("title") or "").strip()
        author = (meta.get("author") or "").strip()
        lines.append(f"pages={doc.page_count}  title={title!r}  author={author!r}")
        text = []
        for i in range(min(MAX_FIRST_PAGES, doc.page_count)):
            text.append(doc[i].get_text("text"))
        joined = "\n".join(text)
        joined = joined[:MAX_CHARS]
        lines.append("--- text (first pages) ---")
        lines.append(joined if joined.strip() else "(no extractable text — сканы/графика)")
        doc.close()
    except Exception as e:  # noqa: BLE001
        lines.append(f"ERROR: {e}")
    lines.append("")

with open(out_path, "w", encoding="utf-8") as f:
    f.write("\n".join(lines))
print(f"written {out_path}")
