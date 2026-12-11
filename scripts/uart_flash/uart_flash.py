#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
uart_flash.py — UART-инструмент для NETGEAR JWNR2000v2 (Realtek RTL8196C).

Работает со стоковым загрузчиком RealTek (v1.1f, 38400 8N1, приглашение <RealTek>).
Подтверждённый набор команд загрузчика: ?, DW/DB, EB/EW, CMP, IPCONFIG, AUTOBURN,
LOADADDR, J, FLR (flash -> RAM, длина в HEX, подтверждение Y/N), FLW (RAM -> flash).

Режимы:
  log                  — прозрачный лог UART: первые включения, поиск момента для ESC
  dump <out.bin>       — дамп flash через FLR + DW (по умолчанию 0..0x400000)
  flash <img.bin>      — заливка: LOADADDR -> TFTP-put с ПК -> FLW (+ верификация DW)
  cmd                  — интерактивный мост: вводите команды загрузчика сами

Зависимость: pip install pyserial

Примеры:
  python uart_flash.py log --port COM5
  python uart_flash.py dump flash_backup.bin --port COM5
  python uart_flash.py flash openwrt-realtek-lexra-jwnr2000-squashfs-factory.bin --port COM5

Внимание: заливка через UART необратима. Перед первой заливкой сделайте
полный дамп стока (режим dump) — это единственный откат, если что-то пойдёт не так.
По умолчанию скрипт запрещает запись в boot/MAC-раздел (0x00000..0x20000).
"""

import argparse
import binascii
import os
import re
import sys
import time

try:
    import serial
    HAS_SERIAL = True
except ImportError:
    HAS_SERIAL = False

# ---------------------------------------------------------------- constants

FLASH_SIZE = 0x400000            # MX25L3206E, 4 MiB
SAFE_WRITE_START = 0x20000       # ниже лежат boot и MAC-разделы
RAM_LOAD = 0x80500000            # стандартный LOADADDR для kernel
RAM_VERIFY = 0x80800000          # RAM для FLR-верификации
DW_CHUNK_WORDS = 0x400           # слов на одну команду DW (4 КиБ)
DW_WORD_ORDER = 'big'            # порядок байтов в hex-словах DW; для BE-системы — big
FLR_BLOCK = 0x10000              # длина FLR за один вызов (64 КиБ)

PROMPT_RE = re.compile(rb'(?:<\s*RealTek\s*>|RealTek\s*>)\s*$')
DW_LINE_RE = re.compile(r'^\s*([0-9A-Fa-f]{8})\s*:\s*((?:[0-9A-Fa-f]{8}[\s,]*)+)$')
HEX_WORD_RE = re.compile(r'\b[0-9A-Fa-f]{8}\b')


def h2(x: int) -> str:
    """hex-строка без префикса, как ждёт загрузчик."""
    return '%x' % x


# ---------------------------------------------------------------- DW parser

def parse_dw_lines(lines):
    """Извлекает 32-битные слова из вывода команды DW.

    Формат вывода загрузчика известен неточно; поддержаны два варианта:
      '00000000: 40806800 40086000 ...'   (адрес: слова)
      '40806800 40086000 ...'             (только слова)
    Возвращает (bytes, addresses) — addresses: адреса в порядке появления.
    """
    out = bytearray()
    addrs = []
    for ln in lines:
        s = ln.strip()
        if not s:
            continue
        m = DW_LINE_RE.match(s)
        if m:
            addrs.append(int(m.group(1), 16))
            words = HEX_WORD_RE.findall(m.group(2))
        else:
            tokens = s.split()
            if len(tokens) < 2:
                continue
            words = []
            ok = True
            for tok in tokens:
                if not re.fullmatch(r'[0-9A-Fa-f]{8}', tok):
                    ok = False
                    break
                words.append(tok)
            if not ok:
                continue
        for w in words:
            out += int(w, 16).to_bytes(4, DW_WORD_ORDER)
    return bytes(out), addrs


# ---------------------------------------------------------------- console

class BootConsole:
    def __init__(self, port, baud=38400, logfile=None):
        self.ser = serial.Serial(port, baud, timeout=0.2)
        self.logf = open(logfile, 'ab') if logfile else None

    def write_log(self, data: bytes):
        if self.logf:
            self.logf.write(data)
            self.logf.flush()

    def send(self, line: str):
        data = line.encode('ascii') + b'\r\n'
        self.ser.write(data)
        self.write_log(b'>>> ' + data)

    def expect(self, patterns, timeout=10.0, echo=True):
        """Читает порт до совпадения одного из паттернов (regex на bytes)
        или таймаута. Возвращает (index, matched, all_lines)."""
        buf = bytearray()
        t0 = time.time()
        while time.time() - t0 < timeout:
            chunk = self.ser.read(512)
            if chunk:
                buf += chunk
                if echo:
                    sys.stdout.write(chunk.decode('ascii', errors='replace'))
                    sys.stdout.flush()
                self.write_log(chunk)
                for i, p in enumerate(patterns):
                    m = p.search(bytes(buf))
                    if m:
                        return i, m, buf
        return -1, None, buf

    def wait_prompt(self, timeout=30.0):
        """Ждёт подсказку загрузчика; при появлении лога загрузки подсказывает ESC."""
        i, m, buf = self.expect([PROMPT_RE, re.compile(rb'Booting|Decompressing|Linux version')],
                                timeout=timeout, echo=True)
        if i == 0:
            return True
        if i == 1:
            print('\n>>> Идёт загрузка стока. Перезапустите роутер и сразу жмите ESC;')
            print('>>> затем повторите команду.')
        return False

    def close(self):
        self.ser.close()
        if self.logf:
            self.logf.close()


# ---------------------------------------------------------------- режимы

def mode_log(c: BootConsole, args):
    print('Лог UART. Ctrl+C для выхода. Нажмите ESC вручную при включении,')
    print('чтобы попасть в <RealTek>.')
    try:
        while True:
            data = c.ser.read(1024)
            if data:
                sys.stdout.write(data.decode('ascii', errors='replace'))
                sys.stdout.flush()
                c.write_log(data)
    except KeyboardInterrupt:
        print('\nВыход.')


def mode_dump(c: BootConsole, args):
    out = args.out
    start = args.start
    length = args.length
    if start + length > FLASH_SIZE:
        print(f'Обрезаю до конца flash: 0x{FLASH_SIZE:X}')
        length = FLASH_SIZE - start
    ram = args.ram

    print(f'Дамп flash 0x{start:X}..0x{start+length:X} -> {out}')
    print(f'RAM-буфер 0x{ram:X}, FLR-блок 0x{args.block:X}, DW-кусок {DW_CHUNK_WORDS} слов.')
    mode = 'ab' if os.path.exists(out) and args.append else 'wb'
    f = open(out, mode)
    total = 0
    t0 = time.time()
    try:
        off = start
        while off < start + length:
            chunk_len = min(args.block, start + length - off)
            print(f'\n[FLR] flash 0x{off:X} -> RAM 0x{ram:X}, {chunk_len} байт (hex {h2(chunk_len)})')
            c.send(f'FLR {h2(ram)} {h2(off)} {h2(chunk_len)}')
            i, m, buf = c.expect([re.compile(rb'\(Y\)es\s*,\s*\(N\)o'),
                                  PROMPT_RE], timeout=15)
            if i == 0:
                c.send('y')
                i2, _, _ = c.expect([re.compile(rb'[Ss]uccess'), PROMPT_RE], timeout=20)
                if i2 == -1:
                    print('  ! не дождался Success, повтор блока')
                    continue
            elif i == -1:
                print('  ! нет ответа FLR, повтор')
                continue

            got = bytearray()
            want = chunk_len
            while len(got) < want:
                remain_words = (want - len(got)) // 4
                n = min(DW_CHUNK_WORDS, remain_words)
                ram_cur = ram + len(got)
                c.send(f'DW {h2(ram_cur)} {n}')
                _, _, buf = c.expect([PROMPT_RE], timeout=30)
                lines = buf.decode('ascii', errors='replace').splitlines()
                data, addrs = parse_dw_lines(lines)
                if data:
                    got += data
                    pct = 100.0 * (off - start + len(got)) / length
                    sys.stdout.write(f'\r[дамп] 0x{off+len(got):06X} / 0x{start+length:06X} '
                                     f'({pct:5.1f}%)  ')
                    sys.stdout.flush()
                else:
                    print('\n  ! DW не вернул данные, повтор')
            f.write(got)
            crc = binascii.crc32(got) & 0xFFFFFFFF
            print(f'\n  блок 0x{off:X}: {len(got)} байт, crc32=0x{crc:08X}')
            total += len(got)
            off += chunk_len
    finally:
        f.close()
        dt = time.time() - t0
        print(f'\nИтого: {total} байт за {dt:.0f} с ({dt/max(total,1):.2e} с/байт)')
    # общий crc всего файла
    f = open(out, 'rb')
    crc = binascii.crc32(f.read()) & 0xFFFFFFFF
    f.close()
    print(f'Файл {out}: crc32 всего файла 0x{crc:08X}')


def mode_flash(c: BootConsole, args):
    img = args.image
    offset = args.offset
    if offset < SAFE_WRITE_START and not args.i_know:
        print(f'Запись в 0x{offset:X} запрещена по умолчанию: там boot и MAC-раздел.')
        print('Если вы точно понимаете, что делаете, добавьте --i-know.')
        sys.exit(2)
    size = os.path.getsize(img)
    if offset + size > FLASH_SIZE:
        print(f'! образ не влезает: 0x{offset:X}+0x{size:X} > 0x{FLASH_SIZE:X}')
        sys.exit(2)

    print(f'Образ: {img}, {size} байт (0x{size:X}); запись на flash 0x{offset:X}.')
    print('Шаг 1: AUTOBURN 0 (чтобы загрузчик не записал файл сам, куда захочет).')
    c.send('AUTOBURN 0')
    c.expect([PROMPT_RE], timeout=5)

    if args.boot_ip:
        c.send(f'IPCONFIG {args.boot_ip}')
        c.expect([PROMPT_RE], timeout=5)
    c.send('IPCONFIG')
    c.expect([PROMPT_RE], timeout=5)
    print('Если адрес загрузчика не тот же сегмент, что у ПК, — задайте --boot-ip '
          'или выполните IPCONFIG вручную и повторите.')

    print(f'Шаг 2: LOADADDR {h2(RAM_LOAD)}')
    c.send(f'LOADADDR {h2(RAM_LOAD)}')
    c.expect([PROMPT_RE], timeout=5)

    print('\nШаг 3: с ПК отправьте файл по TFTP (загрузчик — сервер):')
    print(f'  Windows:  tftp -i {args.boot_ip or "192.168.1.6"} put {os.path.basename(img)}')
    print(f'  Linux:    tftp {args.boot_ip or "192.168.1.6"} -m binary -c put {img}')
    print('Жду приём файла на UART...')
    i, m, buf = c.expect([re.compile(rb'\*\*TFTP Client Upload[^\n]*\n[^\n]*'),
                          re.compile(rb'Success!'),
                          PROMPT_RE], timeout=180)
    if i == -1:
        print('! TFTP-приём не подтверждён. Проверьте сеть и повторите (шаг 3).')
        return
    print('\nШаг 4: запись в flash.')
    len_arg = str(size) if args.dec_length else h2(size)
    cmd = f'FLW {h2(offset)} {h2(RAM_LOAD)} {len_arg} 1'
    print(f'  команда: {cmd}')
    ok = input('  Записывать? [y/N] ').strip().lower() == 'y'
    if not ok:
        print('Отмена.')
        return
    c.send(cmd)
    i, m, buf = c.expect([re.compile(rb'\(Y\)es\s*,\s*\(N\)o'),
                          re.compile(rb'[Ss]uccess'),
                          PROMPT_RE], timeout=120)
    if i == 0:
        c.send('y')
        c.expect([re.compile(rb'[Ss]uccess'), PROMPT_RE], timeout=300)
    print('Завершено. Если выше нет сообщения об ошибке, запись прошла.')
    if args.verify:
        print('\nВерификация: FLR первого и последнего блока + DW.')
        for vo in (0, max(0, size - args.block)):
            ro = offset + vo
            rl = min(args.block, size - vo)
            c.send(f'FLR {h2(RAM_VERIFY)} {h2(ro)} {h2(rl)}')
            i, m, buf = c.expect([re.compile(rb'\(Y\)es\s*,\s*\(N\)o'), PROMPT_RE], timeout=15)
            if i == 0:
                c.send('y')
                c.expect([re.compile(rb'[Ss]uccess'), PROMPT_RE], timeout=20)
            got = bytearray()
            while len(got) < rl:
                n = min(DW_CHUNK_WORDS, (rl - len(got)) // 4)
                c.send(f'DW {h2(RAM_VERIFY + len(got))} {n}')
                _, _, buf = c.expect([PROMPT_RE], timeout=30)
                data, _ = parse_dw_lines(buf.decode('ascii', errors='replace').splitlines())
                if not data:
                    print('  ! DW пуст, повтор')
                    continue
                got += data
            fimg = open(img, 'rb')
            fimg.seek(vo)
            ref = fimg.read(rl)
            fimg.close()
            same = ref == bytes(got[:rl])
            crc = binascii.crc32(got[:rl]) & 0xFFFFFFFF
            print(f'  блок 0x{ro:X}: {"OK" if same else "MISMATCH"} crc32=0x{crc:08X}')
            if not same:
                print('  !!! Блок не совпал — НЕ перезагружайте роутер. Повторите FLW.')


def mode_cmd(c: BootConsole, args):
    print('Интерактивный мост. Пустая строка — просто Enter в консоль. Ctrl+C — выход.')
    import threading

    def reader():
        while True:
            data = c.ser.read(1024)
            if data:
                sys.stdout.write(data.decode('ascii', errors='replace'))
                sys.stdout.flush()
                c.write_log(data)

    t = threading.Thread(target=reader, daemon=True)
    t.start()
    try:
        while True:
            line = input()
            c.send(line)
    except (KeyboardInterrupt, EOFError):
        print('\nВыход.')


# ---------------------------------------------------------------- main

def main():
    if not HAS_SERIAL:
        print('Нужен pyserial: pip install pyserial')
        sys.exit(1)
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('mode', choices=['log', 'dump', 'flash', 'cmd'])
    ap.add_argument('target', nargs='?', help='файл: для dump — вывод, для flash — образ')
    ap.add_argument('--port', required=True, help='COM5 / /dev/ttyUSB0')
    ap.add_argument('--baud', type=int, default=38400)
    ap.add_argument('--start', type=lambda x: int(x, 0), default=0)
    ap.add_argument('--length', type=lambda x: int(x, 0), default=FLASH_SIZE)
    ap.add_argument('--ram', type=lambda x: int(x, 0), default=RAM_LOAD)
    ap.add_argument('--offset', type=lambda x: int(x, 0), default=SAFE_WRITE_START)
    ap.add_argument('--boot-ip', default='192.168.1.6')
    ap.add_argument('--block', type=lambda x: int(x, 0), default=FLR_BLOCK)
    ap.add_argument('--little-words', action='store_true',
                    help='если DW печатает слова little-endian (проверьте по известному стоку)')
    ap.add_argument('--append', action='store_true')
    ap.add_argument('--dec-length', action='store_true',
                    help='длину FLW передавать десятичным числом (если загрузчик не понимает hex)')
    ap.add_argument('--i-know', action='store_true',
                    help='разрешить запись в boot/MAC-раздел (0x0..0x20000) — опасно')
    ap.add_argument('--verify', action='store_true', help='DW-верификация после записи')
    ap.add_argument('--log', help='файл журнала сессии (по умолчанию uart_session.log)')
    args = ap.parse_args()

    if args.little_words:
        globals()['DW_WORD_ORDER'] = 'little'

    logfile = args.log or 'uart_session.log'
    c = BootConsole(args.port, args.baud, logfile)
    try:
        print(f'Порт {args.port} @ {args.baud}. Ctrl+C — выход.')
        print('Убедитесь, что вы в командном режиме загрузчика (<RealTek>).')
        if not c.wait_prompt(timeout=60):
            print('Подсказка <RealTek> не найдена. Перезапустите роутер, жмите ESC,')
            print('затем повторите команду.')
            return
        if args.mode == 'log':
            mode_log(c, args)
        elif args.mode == 'dump':
            mode_dump(c, args)
        elif args.mode == 'flash':
            mode_flash(c, args)
        elif args.mode == 'cmd':
            mode_cmd(c, args)
    finally:
        c.close()


if __name__ == '__main__':
    main()
