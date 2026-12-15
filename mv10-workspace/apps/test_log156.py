# SPDX-License-Identifier: GPL-3.0-or-later
"""S156-LOG bench: the whole S155 bench (test_log155.py) run on the S156 image, plus S156's own checks.

test_log155 builds its HOOKED image at import with build_log155.build; that function is pointed at the
S156 logger first, so every S155 check (same state as the original for each of the 18 hooks, records,
per-hook limit, capacity, pointer outside RAM, re-arm, declared bytes) runs on EG1630WO. Then: no
exclusive access anywhere in the appended code (the S155 brick), WN's logger had them, and the hooks
change as many body bytes as in WN.
"""
import functools
import sys
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / 'fwpatch'))
import build_log155 as L  # noqa: E402
import build_log156 as M  # noqa: E402

WN_IMAGE, WN_REPORT = L.build(L.SOURCE.read_bytes())
L.build = functools.partial(L.build, logger=M.LOGGER)
import test_log155 as T  # noqa: E402  (builds the S156 image on import)


def appended(image, report):
    start = int(report['append_address'], 16)
    return image[start - L.b.BASE:start - L.b.BASE + report['appended_bytes']], start


def main():
    T.main()
    code, start = appended(T.HOOKED, T.REPORT)
    T.check('S156: no ldrex/strex/clrex/ldaex/stlex in the appended code', not M.exclusive_sites(code, start))
    wn_code, wn_start = appended(WN_IMAGE, WN_REPORT)
    T.check('S155 (WN) logger did use exclusives (the cause being fixed)', bool(M.exclusive_sites(wn_code, wn_start)))
    T.check(f'hook windows: {T.REPORT["changed_body_bytes"]} changed body bytes, as many as in WN',
            T.REPORT['changed_body_bytes'] == WN_REPORT['changed_body_bytes'])
    _, report = M.build(T.ORIGINAL)
    T.check('build_log156 accepts the image (its own exclusive check)', report['exclusive_free'])
    print(f'{sum(T.results)}/{len(T.results)} passed')
    return 0 if all(T.results) else 1


if __name__ == '__main__':
    raise SystemExit(main())
