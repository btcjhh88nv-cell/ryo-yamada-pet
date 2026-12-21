"""Repair and control the MiniMax Pet floating window on Windows.

Fixes the 'size adjustment sometimes fails' problem: the floating window can end up
with a broken geometry (oversized / hanging off the display), and the plugin anchors
every size change to that geometry, so the Host rejects the whole atomic patch.

Usage:
  python pet-size-fix.py                 diagnose + repair with the saved size
  python pet-size-fix.py --size large    repair and switch the desk size
  python pet-size-fix.py --dry-run       print the plan without changing anything
  python pet-size-fix.py --data-dir <path>  non-default MiniMax data directory
"""

import argparse
import ctypes
import json
import math
import os
from ctypes import wintypes

DESK_WIDTH = 280
CELL_HEIGHT = 208
DESK_EXTRA = 332
MIN_DESK_HEIGHT = 380
SCALES = {'small': 0.5, 'medium': 0.75, 'large': 1.0}
RIGHT_MARGIN = 60
BOTTOM_MARGIN = 100
WINDOW_TITLE = 'MiniMax Pet'

user32 = ctypes.windll.user32


class RECT(ctypes.Structure):
    _fields_ = [('left', ctypes.c_long), ('top', ctypes.c_long),
                ('right', ctypes.c_long), ('bottom', ctypes.c_long)]


def work_area():
    rect = RECT()
    user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(rect), 0)
    return rect.left, rect.top, rect.right, rect.bottom


def desk_height(scale):
    return max(MIN_DESK_HEIGHT, math.ceil(CELL_HEIGHT * scale) + DESK_EXTRA)


def find_pet_window():
    found = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
    def callback(hwnd, _):
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if not length:
            return True
        buffer = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buffer, length + 1)
        if buffer.value == WINDOW_TITLE:
            rect = RECT()
            user32.GetWindowRect(hwnd, ctypes.byref(rect))
            found.append((hwnd, rect))
        return True

    user32.EnumWindows(callback, 0)
    return found


def window_rect(hwnd):
    rect = RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    return rect


def preferences_path(data_dir=None):
    base = data_dir or os.environ.get('MINIMAX_DATA_DIR') or os.path.join(os.path.expanduser('~'), '.minimax')
    return os.path.join(base, 'v2', 'plugin-data', 'liveboards', 'minimax-pet', 'preferences.json')


def read_preferences(path):
    try:
        with open(path, encoding='utf-8') as handle:
            body = json.load(handle)
    except (OSError, ValueError):
        return None

    prefs = body.get('preferences') if isinstance(body, dict) else None
    return prefs if isinstance(prefs, dict) else None


def write_scale(path, scale):
    body = json.loads(open(path, encoding='utf-8').read())
    body.setdefault('preferences', {})['scale'] = scale
    temporary = path + '.tmp'
    with open(temporary, 'w', encoding='utf-8') as handle:
        json.dump(body, handle, ensure_ascii=False)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)


def apply_geometry(hwnd, x, y, width, height):
    HWND_TOPMOST = -1
    SWP_NOACTIVATE = 0x0010
    SWP_SHOWWINDOW = 0x0040
    ok = user32.SetWindowPos(wintypes.HWND(hwnd), wintypes.HWND(HWND_TOPMOST),
                              int(x), int(y), int(width), int(height),
                              SWP_NOACTIVATE | SWP_SHOWWINDOW)
    return bool(ok)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--size', choices=sorted(SCALES), help='desk size to apply')
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--data-dir',
                        help='MiniMax data directory (default: $MINIMAX_DATA_DIR or ~/.minimax)')
    args = parser.parse_args()

    path = preferences_path(args.data_dir)
    if not os.path.exists(path):
        print('preferences not found:', path)
        print('pass --data-dir to point at your MiniMax data directory')
        return 1
    prefs = read_preferences(path)
    saved_scale = prefs.get('scale') if prefs is not None else None
    if type(saved_scale) not in (int, float) or saved_scale not in SCALES.values():
        print('preferences unreadable or invalid scale:', path)
        return 1
    scale = SCALES[args.size] if args.size else saved_scale
    height = desk_height(scale)
    left, top, right, bottom = work_area()
    target_x = right - RIGHT_MARGIN - DESK_WIDTH
    target_y = bottom - BOTTOM_MARGIN - height

    print('preferences   :', path)
    print('saved scale   :', saved_scale, '-> target scale', scale)
    print('saved anchor  :', prefs.get('windowPosition'))
    print('work area     :', (left, top, right, bottom))
    print('target window :', (target_x, target_y, DESK_WIDTH, height))

    windows = find_pet_window()
    if not windows:
        print('no visible MiniMax Pet window found; open the pet first')
        return 0
    for hwnd, rect in windows:
        print('live window   :', (rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top),
              'right edge', rect.right, 'bottom edge', rect.bottom)
        # The host rounds window bounds by a pixel or two; that is not broken.
        broken = (abs(rect.right - rect.left - DESK_WIDTH) > 2
                  or abs(rect.bottom - rect.top - height) > 2
                  or rect.left < left or rect.top < top or rect.right > right or rect.bottom > bottom)
        print('state         :', 'BROKEN geometry' if broken else 'in sync')
        if args.dry_run:
            continue
        if apply_geometry(hwnd, target_x, target_y, DESK_WIDTH, height):
            after = window_rect(hwnd)
            print('repaired to   :', (after.left, after.top, after.right - after.left, after.bottom - after.top))
        else:
            print('repair failed : SetWindowPos was rejected')

    if args.size and not args.dry_run:
        try:
            write_scale(path, scale)
            print('persisted scale:', scale, '->', path)
        except OSError as error:
            print('could not persist scale:', error)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
