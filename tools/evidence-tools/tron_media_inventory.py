# Полный инвентарь медиафайлов tron.org через WordPress REST API + дифф с links.tsv.
# Запуск: python -I tron_media_inventory.py --out <выходной JSON> --links <links.tsv>
import argparse
import json
import os
import subprocess

parser = argparse.ArgumentParser(
    description="Инвентарь медиафайлов tron.org (WordPress REST API) и дифф со списком links.tsv")
parser.add_argument("--out", required=True,
                    help="куда сохранить JSON-инвентарь (в рабочей среде: "
                         "mv10/socionext-docs/downloads/tron_org_media_inventory.json)")
parser.add_argument("--links", required=True,
                    help="файл links.tsv из локальной выгрузки форума TRON (в рабочей среде: "
                         "firewere/third_party/tron_forum/links.tsv)")
args = parser.parse_args()

OUT = args.out
LINKS = args.links

entries = []
page = 1
while True:
    url = f"https://www.tron.org/ja/wp-json/wp/v2/media?per_page=100&page={page}"
    r = subprocess.run(["curl", "-sL", "--max-time", "90", "-A", "Mozilla/5.0", url],
                       capture_output=True, text=True)
    try:
        chunk = json.loads(r.stdout)
    except Exception:
        print(f"page {page}: parse fail (end or error), got {len(r.stdout)} bytes")
        break
    if isinstance(chunk, dict):
        # код ошибки ("rest_no_route" / "rest_post_invalid_page_number")
        print(f"page {page}: {chunk.get('code')}")
        break
    if not chunk:
        break
    for e in chunk:
        entries.append({
            "id": e.get("id"),
            "date": e.get("date"),
            "title": (e.get("title") or {}).get("rendered", ""),
            "mime": e.get("mime_type"),
            "url": (e.get("source_url") or (e.get("guid") or {}).get("rendered", "")),
        })
    print(f"page {page}: +{len(chunk)} (total {len(entries)})")
    page += 1
    if page > 40:
        break

with open(OUT, "w", encoding="utf-8") as f:
    json.dump(entries, f, ensure_ascii=False, indent=1)
print(f"\nsaved {len(entries)} entries -> {OUT}")

# mime-статистика
import collections
mimes = collections.Counter(e["mime"] for e in entries)
print(mimes.most_common(8))

# дифф с links.tsv
crawled = set()
for line in open(LINKS, encoding="utf-8", errors="replace"):
    line = line.strip()
    if not line:
        continue
    u = line.split("\t")[-1]
    crawled.add(u.rsplit("/", 1)[-1].lower())

pdfs = [e for e in entries if (e["mime"] or "").endswith("pdf")]
new_pdfs = []
for e in pdfs:
    name = (e["url"] or "").rsplit("/", 1)[-1].lower()
    name = name.replace("%20", "-").replace("_", "-")
    if not any(name[:20] in c or c in name for c in crawled):
        new_pdfs.append(e)
print(f"\nPDF всего: {len(pdfs)}, не найденных в links.tsv: {len(new_pdfs)}")
for e in sorted(new_pdfs, key=lambda x: x["date"] or ""):
    print(f"- {e['date'][:10]}  {(e['title'] or '?')[:60]:60s}  {e['url']}")
