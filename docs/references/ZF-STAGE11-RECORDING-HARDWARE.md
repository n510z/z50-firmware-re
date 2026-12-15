# Z50 S138: the live recording path and the verified output file

[Русская версия](ZF-STAGE11-RECORDING-HARDWARE.ru.md)

> Archival document. Original: [`Z:\proshivka\zf-research\STAGE11-RECORDING-HARDWARE-RU.md`](https://github.com/n510z/z50-open-gate/blob/main/collection/workspace-archive/zf-research/STAGE11-RECORDING-HARDWARE-RU.md), 2026-11-13.

13 November 2026. A real test was performed on a connected Z50.
No new firmware was installed. No arbitrary memory writes and no MMIO reads
were performed. The memory snapshots are sequential, not atomic.

## What was done

The first StartMovieRecord attempt in the initial state received `0xA004`.
It did not start recording. The second attempt temporarily set the stock property
ApplicationMode D1F0 from 0 to 1 and enabled USB LiveView. StartMovieRecord and
EndMovieRecord returned `0x2001`. Then USB LiveView was switched off, D1F0 was returned
to 0 and read back for confirmation. The D0A0 size remained 0.

Important: D1A2 in the logs is the USB LiveView state, not proof of recording.
Recording is confirmed by the completed file and the MovieRecordComplete event
`C108`. Separately, an ObjectAdded event `4002` was received, handle `591900C7`.

Logs: `stage11-20261113-135447.json` (the failure),
`stage11-20261113-135524.json` (the successful cycle).

## New result: the real mode differs from the earlier candidate

Before the recording the working list: `C18B00E0`, 21 nodes, list structure `C2353AA0`.
During the recording: `C18B3848`, 28 nodes. The latter list is created by `1012D19A`,
called for internal mode 9 from `1012E0CE`.
The allocator context remains number 8: the context number, the internal mode
and the DMA channel must not be mixed up.

During the recording the following type-0 node states were read:

| Channel | State address | Size | Two-plane strides | Second-plane offset |
|---:|---|---|---|---:|
| 8 | C18B2B80 | 3980×2240 | 3984 / 3984 | 8924160 |
| 1 | C18B35B0 | 3840×2160 | 3984 / 3984 | 8685312 |
| 2 | C18B35F0 | 1920×1080 | 1920 / 1920 | 8685312 |
| 3 | C18B3770 | 720×404 | 768 / 768 | 1233920 |
| 4 | C18B37B0 | 640×360 | 640 / 640 | 790528 |

In all these states the bytes +21/+22 equal 2/0.
For channel 1 the second-plane offset equals `3984*2180`, which agrees with the
previously disassembled allocation of a buffer with extra lines.
This does not mean a visible height of 2180: the state shows the height 2160.

The reconstructed `1012D19A` links `C18B35B0` with the object descriptor
`configuration+8D8` in the normal branch; it also has an alternative branch that
builds the descriptor. The observation of the sizes and the channel is a direct
measurement; the full pointer chain from the current object to the encoder queue
has not been captured yet.

The type-0 mask = `011E` before/during/after the recording: the set of channels remains
1,2,3,4,8, but the states and the processing graph change.
The encoder queue indices `C1D774BC/C1D774C0`:
before 0/0, during 16/12, after 0/0. Only the first 256 bytes of the ring were read;
the current entries at indices 12–16 did not fall into that range.
Zeros in the read part of the ring do not mean the absence of input frames.

After the stop the preview list came back. One of its outputs changed its
size from 1024×576 to 640×360; therefore one cannot claim a byte-for-byte restoration
of all internal buffers. The video size setting was not changed.

## The file from the camera

`DSC_0199.MOV` was fully downloaded, 78,263,359 bytes.
SHA-256: `a3f8b6d21a722377d234717b19ca36a4db2c624ec4be71921b17f4ab533e20a8`.

- 3840×2160, 30000/1001 frames per second;
- 150 frames, container duration 5.005 s;
- H.264 High, level 5.1;
- SPS: `profile_idc=100`, `level_idc=51`, `chroma_format_idc=1`;
- SPS: luma and chroma components 8 bit each;
- the decoder identified `yuvj420p`;
- all 150 video frames decoded without an exception;
- the overall container bitrate is about 125.1 Mbit/s, not a separately measured
  bitrate of the video stream.

The SPS was parsed independently by the script `stage11_sps.py`.
The full decoding checks the readability of the stream, but does not replace a visual
check of colour/detail against a specially shot test chart.

## Conclusion and the remaining question

There is a measured connection between the current S138 recording and channel 1, the state
`C18B35B0`, the state format 2/0 and a real H.264 8-bit 4:2:0 file.
This is a confirmed starting point, not proof of the chip's maximum.
4:2:2, 10 bit and HEVC were not exercised and are not disproved by this test.
The exact SoC/CPU model and the video-codec IP are still not identified.

The next narrow question: obtain the full current recording of the encoder queue
and the descriptor of the current buffer, then match them against the H.264-driver settings.
Reading the MIDR will require separate executable diagnostic code;
plain USB reading of regular RAM does not return that CPU register.
