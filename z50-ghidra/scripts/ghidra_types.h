/*
 * Reconstruction project — Nikon Z50 C2.60.
 * ghidra_types.h — типы, которыми декомпилятор Ghidra (ARM Thumb-2) записывал код.
 * Нужен, чтобы импортированный auto-код компилировался «как есть».
 * Порядок байт: little-endian (Cortex-A15).
 */
#ifndef RECON_GHIDRA_TYPES_H
#define RECON_GHIDRA_TYPES_H

typedef unsigned char   undefined1;
typedef unsigned short  undefined2;
typedef unsigned int    undefined4;
typedef unsigned long long undefined8;

/* 3-байтный тип Гидры: примитива нет, представляем структурой (размер верный).
 * Режим проверки (RECON_CC_CHECK, ставит scripts/cc_check.py): Гидра обращается с
 * ними как с целыми — `(uint3)x`, `CONCAT12(…)` в `undefined3`, `(uint)*(uint3 *)p`;
 * со структурой это ~150 ложных ошибок gcc. В этом режиме — 32-битные скаляры:
 * для синтаксической проверки годится, для сборки — нет (sizeof 4, не 3). */
#ifdef RECON_CC_CHECK
typedef unsigned int undefined3;
typedef unsigned int uint3;
typedef int          int3;
typedef unsigned long long undefined5;
typedef unsigned long long undefined6;
typedef unsigned long long uint6;
typedef unsigned long long undefined7;
#else
typedef struct { unsigned char b[3]; } undefined3;
typedef struct { unsigned char b[3]; } uint3;
typedef struct { signed   char b[3]; } int3;
typedef struct { unsigned char b[5]; } undefined5;
typedef struct { unsigned char b[6]; } undefined6;
typedef struct { unsigned char b[6]; } uint6;
typedef struct { unsigned char b[7]; } undefined7;
#endif

/* символы Гидры: wchar16 — UTF-16 (строки u_…), wchar32 — UTF-32 */
typedef unsigned short wchar16;
typedef unsigned int   wchar32;
/* BADSPACEBASE — тип Гидры для «плохой» базы стека (`*(BADSPACEBASE **)p = SP`) */
typedef undefined1 BADSPACEBASE;
/* PNG_Image — тип из архива Гидры, встречается только указателем (1 файл) */
typedef struct PNG_Image PNG_Image;

typedef undefined1  undefined;      /* байт — базовый тип Гидры */
typedef unsigned char  byte;
typedef unsigned short word;
typedef unsigned int   dword;
typedef unsigned long long qword;

typedef signed char    sbyte;
typedef unsigned char  uchar;
typedef unsigned short ushort;
typedef unsigned int   uint;
typedef unsigned long  ulong;
typedef long long      longlong;
typedef unsigned long long ulonglong;
#if !defined(__cplusplus) && (defined(__STDC_VERSION__) && __STDC_VERSION__ >= 202311L)
/* C23: bool — ключевое слово, typedef не нужен и запрещён */
#else
typedef unsigned char  bool;
enum { false = 0, true = 1 };   /* gnu89: литералы false/true в декомпиляте */
#endif

/* code — ТИП ФУНКЦИИ неизвестной сигнатуры (как в Гидре), НЕ указатель:
 * `code *p` — указатель на функцию, `(**(code **)(obj + 0x18))(a, b)` —
 * вызов по указателю из поля с любыми аргументами (gnu89, без прототипа).
 * До 2026-11-09 здесь был `void (*code)(void)` — лишний уровень
 * разыменования и запрет аргументов (≈1/3 ошибок «too many arguments»).
 * Возврат — undefined4 (r0 по AAPCS): Гидра пишет `uVar1 = (*(code *)p)();`.
 * Байтовые переменные `code cVarN` (артефакт Гидры) cc_check правит в копии. */
typedef undefined4 code();

/* size_t и др.: с Decompiler Parameter ID (2026-11-09) Гидра подставляет
 * стандартные типы в сигнатуры (malloc-подобные функции) */
#include <stddef.h>

#ifndef NULL
#define NULL ((void*)0)
#endif

/* Сращивания регистровых пар декомпилятора */
#define CONCAT44(a, b) (((unsigned long long)(unsigned)(a) << 32) | (unsigned)(b))
#define CONCAT48(a, b) (((unsigned long long)(unsigned)(a) << 32) | (unsigned long long)(b))
#define CONCAT84(a, b) (((unsigned long long)(a) << 32) | (unsigned)(b))
#define CONCAT88(a, b) (((unsigned long long)(a) << 32) | (unsigned long long)(b))

/* Доступ к MMIO (маленькая надстройка для курированных модулей) */
static inline unsigned int  mmio_r32(unsigned a) { return *(volatile unsigned int  *)a; }
static inline void          mmio_w32(unsigned a, unsigned v) { *(volatile unsigned int  *)a = v; }
static inline unsigned short mmio_r16(unsigned a) { return *(volatile unsigned short *)a; }
static inline void          mmio_w16(unsigned a, unsigned short v) { *(volatile unsigned short *)a = v; }
static inline unsigned char mmio_r8 (unsigned a) { return *(volatile unsigned char *)a; }
static inline void          mmio_w8 (unsigned a, unsigned char v) { *(volatile unsigned char *)a = v; }

#endif /* RECON_GHIDRA_TYPES_H */
