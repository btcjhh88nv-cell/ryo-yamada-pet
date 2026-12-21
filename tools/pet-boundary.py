"""Keep the MiniMax Pet inside the desktop bounds and locked to the cursor.

Two problems this solves:

  1. The official plugin only rejects a move that leaves every display, so the
     transparent frameless window can hang half off the screen.
  2. While dragging, the host keeps growing the window (measured: 4441x4285 ->
     4509x4362 over one drag). The pet sits at the bottom-centre of the window,
     so a growing window drags the pet away from the cursor.

Rules:
  * While the left button is held over the window the size is pinned to the size
    captured when the button went down, and the position is never touched - the
    plugin owns it, and that is what keeps the pet under the cursor.
  * When idle, the pet sprite cell is clamped inside the work area of its monitor,
    and a window that drifted to a wrong size is rebuilt around the pet.

Usage:
  python pet-boundary.py            # run the watcher
  python pet-boundary.py --once     # single check
  python pet-boundary.py --interval 0.15
  python pet-boundary.py --data-dir <path>   # non-default MiniMax data directory
"""

import argparse
import ctypes
import json
import math
import os
import time
from ctypes import wintypes

WINDOW_TITLE = 'MiniMax Pet'
DESK_WIDTH = 280
CELL_WIDTH, CELL_HEIGHT = 192, 208
DESK_EXTRA = 332
MIN_DESK_HEIGHT = 380
DESK_PADDING = 4
SCALES = (0.5, 0.75, 1.0)
SIZE_SETTLE_SECONDS = 0.8
DRAG_POLL_SECONDS = 0.02

BASE = os.path.dirname(os.path.abspath(__file__))
LOG_PATH = os.path.join(BASE, 'pet-boundary.log')
MAX_LOG_BYTES = 512 * 1024


def preferences_path(data_dir=None):
    """Path of the plugin preferences file inside a MiniMax data directory."""
    base = data_dir or os.environ.get('MINIMAX_DATA_DIR') or os.path.join(os.path.expanduser('~'), '.minimax')
    return os.path.join(base, 'v2', 'plugin-data', 'liveboards', 'minimax-pet', 'preferences.json')


PREFS_PATH = preferences_path()

user32 = ctypes.windll.user32


class POINT(ctypes.Structure):
    _fields_ = [('x', ctypes.c_long), ('y', ctypes.c_long)]


class RECT(ctypes.Structure):
    _fields_ = [('left', ctypes.c_long), ('top', ctypes.c_long),
                ('right', ctypes.c_long), ('bottom', ctypes.c_long)]


class MONITORINFO(ctypes.Structure):
    _fields_ = [('cbSize', wintypes.DWORD), ('rcMonitor', RECT), ('rcWork', RECT),
                ('dwFlags', wintypes.DWORD)]

_scale_cache = None
_scale_stamp = None
_state = {}


def desk_height(scale):
    return max(MIN_DESK_HEIGHT, math.ceil(CELL_HEIGHT * scale) + DESK_EXTRA)


def near(value, target, tolerance=2):
    """The host rounds window bounds by a pixel or two; ignore that noise."""
    return abs(value - target) <= tolerance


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
            found.append(hwnd)
        return True

    user32.EnumWindows(callback, 0)
    return found


def window_rect(hwnd):
    rect = RECT()
    if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        return None
    return (rect.left, rect.top, rect.right, rect.bottom)


def work_area(hwnd):
    monitor = user32.MonitorFromWindow(hwnd, 2)  # MONITOR_DEFAULTTONEAREST
    info = MONITORINFO()
    info.cbSize = ctypes.sizeof(info)
    if not user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
        return None
    work = info.rcWork
    return (work.left, work.top, work.right, work.bottom)


def cursor_position():
    point = POINT()
    user32.GetCursorPos(ctypes.byref(point))
    return (point.x, point.y)


def left_button_down():
    return bool(user32.GetAsyncKeyState(0x01) & 0x8000)


def pet_cell(rect, scale):
    """The sprite cell: bottom-centred inside the actual window."""
    left, top, right, bottom = rect
    width = right - left
    height = bottom - top
    sprite_w = min(CELL_WIDTH * scale, width)
    sprite_h = min(CELL_HEIGHT * scale, height)
    sprite_left = left + (width - sprite_w) / 2
    sprite_bottom = bottom - DESK_PADDING
    if sprite_bottom < top + sprite_h:
        sprite_bottom = top + sprite_h
    return (sprite_left, sprite_bottom - sprite_h, sprite_left + sprite_w, sprite_bottom)


def place_window(hwnd, x, y, width, height):
    SWP_NOZORDER = 0x0004
    SWP_NOACTIVATE = 0x0010
    SWP_SHOWWINDOW = 0x0040
    return bool(user32.SetWindowPos(wintypes.HWND(hwnd), None, int(x), int(y),
                                 int(width), int(height),
                                 SWP_NOZORDER | SWP_NOACTIVATE | SWP_SHOWWINDOW))


def read_scale():
    """Current desk size, or None when no valid scale is available."""
    global _scale_cache, _scale_stamp
    try:
        stat = os.stat(PREFS_PATH)
        stamp = (PREFS_PATH, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)
        if _scale_stamp == stamp:
            return _scale_cache
        with open(PREFS_PATH, encoding='utf-8') as handle:
            body = json.load(handle)
    except (OSError, ValueError):
        _scale_cache = _scale_stamp = None
        return None

    prefs = body.get('preferences') if isinstance(body, dict) else None
    value = prefs.get('scale') if isinstance(prefs, dict) else None
    _scale_cache = value if type(value) in (int, float) and value in SCALES else None
    _scale_stamp = stamp
    return _scale_cache


def log(message):
    try:
        if os.path.exists(LOG_PATH) and os.path.getsize(LOG_PATH) > MAX_LOG_BYTES:
            os.replace(LOG_PATH, LOG_PATH + '.1')
        with open(LOG_PATH, 'a', encoding='utf-8') as handle:
            handle.write(time.strftime('%Y-%m-%d %H:%M:%S ') + message + chr(10))
    except OSError:
        pass


def enforce(hwnd):
    rect = window_rect(hwnd)
    if rect is None:
        return None
    left, top, right, bottom = rect
    width, height = right - left, bottom - top
    scale = read_scale()
    state = _state.setdefault(hwnd, {})
    if scale is None:
        # A wrong --data-dir must never guess a size and reshape the window.
        if not state.get('warned'):
            state['warned'] = True
            log('preferences unreadable at %s; standing by' % PREFS_PATH)
        return None
    now = time.monotonic()

    cursor = cursor_position()
    inside = left <= cursor[0] <= right and top <= cursor[1] <= bottom
    holding = left_button_down() and inside

    if holding:
        if not state.get('drag'):
            state['drag'] = True
            state['drag_size'] = (width, height)
            log('drag started at %s size %dx%d' % (rect, width, height))
        target = state['drag_size']
        if not (near(width, target[0]) and near(height, target[1])):
            # Pin the size, never the position: the plugin owns the position while dragging.
            if place_window(hwnd, left, top, target[0], target[1]):
                return ('pinned', rect, (left, top, target[0], target[1]))
        return None

    if state.get('drag'):
        state['drag'] = False
        state['settled_at'] = now
        log('drag released at %s size %dx%d' % (rect, width, height))

    work = work_area(hwnd)
    if work is None:
        return None

    target_width, target_height = DESK_WIDTH, desk_height(scale)
    if not (near(width, target_width) and near(height, target_height)):
        if now - state.get('settled_at', 0) < SIZE_SETTLE_SECONDS:
            return None
        cell = pet_cell(rect, scale)
        anchor_cx = (cell[0] + cell[2]) / 2
        anchor_bottom = cell[3]
        # The sprite is centred in the window, so its centre sits at left + width / 2.
        new_left = anchor_cx - target_width / 2
        new_bottom = anchor_bottom + DESK_PADDING
        new_top = new_bottom - target_height
        if place_window(hwnd, new_left, new_top, target_width, target_height):
            state['settled_at'] = now
            return ('resized', rect, (int(new_left), int(new_top), target_width, target_height))
        return None

    cell = pet_cell(rect, scale)
    dx = dy = 0
    if cell[0] < work[0]:
        dx = work[0] - cell[0]
    elif cell[2] > work[2]:
        dx = work[2] - cell[2]
    if cell[1] < work[1]:
        dy = work[1] - cell[1]
    elif cell[3] > work[3]:
        dy = work[3] - cell[3]
    if not dx and not dy:
        return None
    if place_window(hwnd, int(round(left + dx)), int(round(top + dy)), width, height):
        return ('clamped', rect, (int(round(left + dx)), int(round(top + dy)), width, height))
    return None


def check():
    results = []
    for hwnd in find_pet_window():
        outcome = enforce(hwnd)
        if outcome:
            results.append(outcome)
    return results


def claim_single_instance():
    kernel32 = ctypes.windll.kernel32
    kernel32.CreateMutexW.restype = wintypes.HANDLE
    handle = kernel32.CreateMutexW(None, False, 'Local\\MiniMaxPetBoundary')
    if not handle:
        return True
    return kernel32.GetLastError() != 183  # ERROR_ALREADY_EXISTS


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--once', action='store_true')
    parser.add_argument('--interval', type=float, default=0.15)
    parser.add_argument('--data-dir',
                        help='MiniMax data directory (default: $MINIMAX_DATA_DIR or ~/.minimax)')
    args = parser.parse_args()

    global PREFS_PATH
    PREFS_PATH = preferences_path(args.data_dir)

    if args.once:
        results = check()
        if read_scale() is None:
            print('standing by: preferences unreadable at', PREFS_PATH)
        elif not results:
            print('inside bounds')
        for action, before, after in results:
            print(action, before, '->', after)
        return 0

    if not claim_single_instance():
        print('watcher already running')
        return 0
    log('watcher started (interval %s, drag-aware size pin)' % args.interval)
    try:
        while True:
            results = check()
            for action, before, after in results:
                log('%s %s -> %s' % (action, before, after))
            dragging = any(state.get('drag') for state in _state.values())
            time.sleep(DRAG_POLL_SECONDS if dragging else max(0.05, args.interval))
    except KeyboardInterrupt:
        log('watcher stopped')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
