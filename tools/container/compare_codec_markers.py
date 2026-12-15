import json, re
from pathlib import Path
ROOT = Path(__file__).resolve().parent
TOKENS = ['AHevcDriver', 'HevcSem0', 'HEVC_0', 'HEVC_1',
          'eDSID_Setting_H265Mov10bitToneMode', 'H264EV1',
          'vdi_allocate_common_memory', 'vdi_allocate_dma_memory',
          'VCE_BIN_PIC_PARAM', 'ENC_SET_PARAM', 'INIT_VPU', 'hevc_vcore_irq']
out = {}
for model in ['Z_50_0260','Z_8_0312','Z_9_0533']:
    path = next((ROOT/model).glob('eg*.payload'))
    data = path.read_bytes()
    row = {}
    for token in TOKENS:
        row[token] = [hex(m.start()) for m in re.finditer(re.escape(token.encode()),data)]
    out[model] = row
    # Save surrounding diagnostic strings, including hardware-specific context.
    anchor = data.find(b'HevcSem0')
    if anchor >= 0:
        lines = [f'{m.start():#x}\t{m.group().decode()}' for m in re.finditer(rb'[ -~]{8,}',data)
                 if anchor <= m.start() < anchor+0x4000]
        (ROOT/model/'hevc-vpu-context.txt').write_text('\n'.join(lines),encoding='utf-8')
(ROOT/'codec-marker-comparison.json').write_text(json.dumps(out,indent=2),encoding='utf-8')
print(json.dumps(out,indent=2))
