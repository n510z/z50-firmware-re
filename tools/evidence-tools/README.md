# tools/evidence-tools — scripts that produced the evidence tables

[Русская версия](README.ru.md)

Scripts that produced the small text tables collected under [`evidence/`](../../evidence/README.md)
in this repository: interrupt name tables, CP15 reads, the EG boot-sequence disassembly,
the IPCU command map of the ARM926 auxiliary core (the Bluetooth stack), the EGL/OpenVG
entry tables, the identifier comparison against the public Socionext m10v SDK, and PDF
text extraction for SoC documents. The scripts read local files and print tables to
stdout / a file; they never talk to the camera (`tron_media_inventory.py` talks only to
the public tron.org REST API).

## Files

| File | What it does | How the data is obtained |
|---|---|---|
| [`compare_irq_mb86s7x.py`](compare_irq_mb86s7x.py) | Compares the SPI numbers of the MB86S70/73 DTS (LKML) with the Z50 interrupt table | parsing the DTS HTML + reading [`evidence/irq-name-table-z50-z6-z30.txt`](../../evidence/irq-name-table-z50-z6-z30.txt) |
| [`dump_ranges.py`](dump_ranges.py) | Disassembles given ARM/Thumb ranges of the EG image | capstone over an image file |
| [`dump_sysconf.py`](dump_sysconf.py) | Prints the text SYSCONF table of T-Kernel (0x10552080: TSysPrNum/TKerPrNum and neighbours) | direct byte reads of the image |
| [`extract_pdfs.py`](extract_pdfs.py) | Full text extraction of selected SoC PDFs (by page list) into text files | PyMuPDF (`fitz`) |
| [`find_bl_xrefs.py`](find_bl_xrefs.py) | All direct BL/BLX calls to given addresses in the image | byte-level scan of ARM code words |
| [`find_secondary_core_start.py`](find_secondary_core_start.py) | Literals of the secondary-core mailbox 0x04008FFC and the 0xBABEBABE magic + disassembly of their surroundings | struct search + capstone |
| [`identify_pdfs.py`](identify_pdfs.py) | Identification of a PDF collection: metadata, page count, first-page text | PyMuPDF (`fitz`) |
| [`tron_media_inventory.py`](tron_media_inventory.py) | Inventory of tron.org media files (WordPress REST API) and a diff against a local `links.tsv` crawl | `curl` to the public API |

## Usage

All workspace file paths are passed as command-line arguments — ready-made commands:

```bash
python -m pip install capstone pymupdf     # third-party dependencies, once

python -I tools/evidence-tools/compare_irq_mb86s7x.py \
       --dts-html <mb86s70-dts-lkml-2014.html> \
       --irq-table evidence/irq-name-table-z50-z6-z30.txt
python -I tools/evidence-tools/dump_ranges.py --image <z50-eg-stock.bin> \
       "0x10020000:0x10020400,0x1002bc00:0x1002c040" arm
python -I tools/evidence-tools/dump_sysconf.py --image <z50-eg-stock.bin>
python -I tools/evidence-tools/find_bl_xrefs.py --image <z50-eg-stock.bin> 0x10127e50
python -I tools/evidence-tools/find_secondary_core_start.py --image <z50-eg-stock.bin>
python -I tools/evidence-tools/identify_pdfs.py <pdf-folder> <output.txt>
python -I tools/evidence-tools/extract_pdfs.py <pdf-folder> <output-folder>
python -I tools/evidence-tools/tron_media_inventory.py --out <inventory.json> --links <links.tsv>
```

`<z50-eg-stock.bin>` — the decrypted EG module of the Z50 C2.60 from the local
workspace; firmware images are never committed to the repository
(see the [`README`](../../README.md)).

## Dependencies

- Python 3, standard library — all scripts;
- `capstone` — `dump_ranges.py`, `find_secondary_core_start.py`;
- `pymupdf` (imported as `fitz`) — `extract_pdfs.py`, `identify_pdfs.py`;
- an external `curl` in PATH — `tron_media_inventory.py`.
- Workspace-only dependency (not included): the decrypted EG image
  `z50-eg-stock.bin`; the MB86S70/73 DTS HTML; the SoC PDF folder; the `links.tsv` file.

## Licenses (facts)

The scripts carry no license headers; none were added or removed. The repository license is
GNU GPL v3.0 or later (the [LICENSE](../../LICENSE) file in the repository root); the files without a header are covered by it.

## Provenance

- workspace: [`mv10/tools`](../../mv10-workspace/tools/) — the originals of the scripts (November 2026);
- workspace: [`mv10/evidence`](../../mv10-workspace/evidence/) — the workspace copies of the tables whose
  copies live in [`evidence/`](../../evidence/README.md);
- workspace: [Socionext documentation index](https://github.com/n510z/z50-open-gate/tree/main/collection/nikon-research-landscape/docs/socionext-docs) — SoC PDFs, the DTS HTML
  and the tron.org downloads (the PDFs themselves are public Socionext/TRON documents,
  not copied into the repository);
- workspace: `Z:\proshivka\emulator\firmware\extracted\z50-eg-stock.bin` (local only) — the image
  read by `dump_ranges.py`, `dump_sysconf.py`, `find_bl_xrefs.py` and
  `find_secondary_core_start.py`.
