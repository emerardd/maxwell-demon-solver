"""Play a stored plan in the running game by sending key presses (Windows).

The plan is replayed through the rules first, so every key press knows what it causes in the
game: a plain move, extra piston steps (each one more short animation), solving the level, or
entering and quitting levels. Waits follow from that instead of one fixed interval per key.

Safety: keys are only sent while the game's window is in front. If it loses focus the player
pauses until it is back; holding F8 stops it. Nothing reads the game itself, so whether the
level was solved is for the person watching to say.
"""
import json, os, time
from typing import NamedTuple
from . import sim, solver, store, world

GAME_EXE = "maxwell's_demon.exe"
KEY = {'L': 'A', 'D': 'S', 'R': 'D', 'U': 'W'}
TOUR_VERSION = 3  # direct navigation first, then other levels as stepping stones
# milliseconds, measured on one machine; override in timing.json at the repository root
TIMING = {
    'press': 80,      # key held down
    'move': 170,      # after a move
    'piston': 150,    # per extra piston step after a move
    'win': 1400,      # after the move that solves the level
    'enter': 650,     # after entering a level
    'quit': 400,      # after quitting a level
    'reset': 300,     # after resetting the current level (R)
    'before_quit': 60,  # extra after the move before a quit (quitting is refused earlier)
}


def timing():
    t = dict(TIMING)
    path = os.path.join(store.ROOT, 'timing.json')
    if os.path.exists(path):
        with open(path, encoding='utf-8') as f:
            t.update(json.load(f))
    return t


def actions(levels, lid, plan, ctx=None):
    """[(key, kind, extra)] for a plan: key 'W'/'A'/'S'/'D'/'E'/'Q' (and 'R' in tours); kind
    'move', 'win', 'enter', 'quit' (or 'reset'); extra the number of extra piston steps after a
    move. Raises ValueError when the
    plan does not replay."""
    w = world.World(levels)
    kw = store.solve_kwargs(ctx or {})
    h = w.start(kw.get('scope') or lid, kw.get('solved', frozenset()), kw.get('t_out', sim.NEUTRAL))
    return replay(w, h, plan, lambda h: not h.path or w.finished(h, lid))[0]


def replay(w, h, plan, done):
    """Play plan from world state h until done(state) holds after a move (done None: to the
    end of the plan). Returns (actions as in actions(), the state reached)."""
    out = []
    for step in store.unflatten(plan) if isinstance(plan, str) else plan:
        if isinstance(step, str):
            for letter in step:
                m = w.current(h)
                h = w.step(h, sim.DIR_NAMES.index(letter))
                if h is None:
                    raise ValueError(f'the plan does not replay: move {len(out) + 1} is impossible')
                finished = done is not None and done(h)
                out.append((KEY[letter], 'win' if finished else 'move', m.last_extra))
                if finished:
                    return out, h
        elif step[0] == 'enter':
            h = w.enter(h, sim.DIR_NAMES.index(step[1]))
            out.append(('E', 'enter', 0))
        else:
            h = w.quit(h)
            out.append(('Q', 'quit', 0))
        if h is None:
            raise ValueError('the plan does not replay')
    if done is None:
        return out, h
    raise ValueError('the plan does not solve the level')


def walk_to(w, h, bi):
    """Plain walking on the current level (nothing pushed, never burnt) to a cell from which
    the demon enters body bi with E and nothing else: [moves + ('enter', d)], or None.
    Temperatures may still settle on the way (a map's start is not always in equilibrium);
    the caller replays the walk through the rules."""
    from collections import deque
    m = w.current(h)
    seen, queue = {h.top.demon: ''}, deque([h.top])
    while queue:
        s = queue.popleft()
        for d, (dx, dy) in enumerate(sim.DIRS):
            cell = (s.demon[0] + dx, s.demon[1] + dy)
            if m.front_body(s, cell, d) == bi and w._entry(h._replace(top=s), d) is not None:
                return ([seen[s.demon]] if seen[s.demon] else []) + [('enter', sim.DIR_NAMES[d])]
        for i in range(4):
            n = m.step(s, i)
            if n is None or n.pos != s.pos or n.demon_temp == sim.HOT or n.demon in seen:
                continue
            seen[n.demon] = seen[s.demon] + sim.DIR_NAMES[i]
            queue.append(n)
    return None


class RouteResult(NamedTuple):
    plan: object
    status: str
    states: int
    detail: str = ''


def search_route(sv, h, lid, only_target=False):
    """Search from h into lid. Keep exhausted, timeout and state-limit results distinct.

    Other levels may be entered and left: exiting resets the map but can change the demon's
    position and destroy a wall cell. only_target is for diagnosing that restriction.
    The caller controls unambiguous entries on sv.world; it is never relaxed here.
    """
    w = sv.world
    m = w.current(h)
    bi = m.real_block.get(lid)
    if bi is None:
        return RouteResult(None, 'missing_block', 0, 'its real block is not on this map')

    def arrived(x):
        return len(x.path) == len(h.path) + 1 and x.path[-1].lid == lid

    def near(x):
        if len(x.path) != len(h.path) or x.path[-1].lid != h.path[-1].lid:
            return 1
        p = x.top.pos[bi] or m.initial_pos[bi]
        return abs(x.top.demon[0] - p[0]) + abs(x.top.demon[1] - p[1])

    previous = w.enter_only
    w.enter_only = lid if only_target else None
    try:
        result = sv.solve(h.path[0].lid, h.solved, start=h, goal=arrived, heuristic=near)
        return RouteResult(result[0] if result else None,
                           'found' if result else 'exhausted', len(sv.last_search[0]))
    except TimeoutError as e:
        return RouteResult(None, 'timeout', len(sv.last_search[0]), str(e))
    except RuntimeError as e:
        status = 'state_limit' if str(e).startswith('state limit reached') else 'error'
        return RouteResult(None, status, len(sv.last_search[0]), str(e))
    finally:
        w.enter_only = previous


def check_tour(levels, hub, solved, segments):
    """Replay cached key actions without sending keys; reject stale routes and timings.

    Each segment must enter its target and finish by solving it back onto the hub.
    This validates the simulation only, never a game verification mark.
    """
    w = world.World(levels)
    w.unambiguous = True
    h = w.start(hub, solved)
    for lid, acts in segments:
        entered = False
        for index, (key, kind, extra) in enumerate(acts, 1):
            actual_extra = 0
            if key in KEY.values():
                m = w.current(h)
                letter = next(d for d, k in KEY.items() if k == key)
                nxt = w.step(h, sim.DIR_NAMES.index(letter))
                actual_extra = m.last_extra
                actual_kind = 'win' if nxt is not None and len(h.path) == 2 and \
                    h.path[-1].lid == lid and len(nxt.path) == 1 else 'move'
            elif key == 'E':
                choices = [n for d in range(4) if (n := w.enter(h, d)) is not None]
                if len(choices) != 1:
                    raise ValueError(f'{lid} key {index}: entry is not unique')
                nxt, actual_kind = choices[0], 'enter'
                entered |= len(nxt.path) == 2 and nxt.path[-1].lid == lid
            elif key == 'Q':
                nxt, actual_kind = w.quit(h), 'quit'
            elif key == 'R' and len(h.path) == 1:
                nxt, actual_kind = w.start(hub, h.solved), 'reset'
            else:
                raise ValueError(f'{lid} key {index}: unsupported key {key!r}')
            if (nxt is None or (nxt.path and nxt.top.demon_temp == sim.HOT)
                    or (kind, extra) != (actual_kind, actual_extra)):
                raise ValueError(f'{lid} key {index}: action no longer replays')
            h = nxt
        if (not entered or not acts or acts[-1][1] != 'win' or len(h.path) != 1
                or h.path[-1].lid != hub):
            raise ValueError(f'{lid}: segment did not solve the target and return to the map')
    return h


def tour(levels, hub, todo, plans, solved, budget=20, log=None):
    """Visit the levels of todo from the start of level hub (a world map): get to each one's
    block (a search, as world maps are puzzles too, and they reset whenever a level is left),
    enter it, play its plan; solving brings the demon back out next to the block. Only
    unambiguous entries are used (world.World.unambiguous). plans: {lid: plan}; solved: the
    levels taken as solved (the game's save); budget: seconds per search. Returns
    [(lid, actions)] for the levels played, and [(lid, reason)] for the rest."""
    sv = solver.Solver(levels, time_budget=budget, h_weight=3)  # any way there will do
    w = sv.world
    w.unambiguous = True
    h = w.start(hub, solved)
    m = w.current(h)
    out, skipped = [], []
    left = []
    for lid in todo:
        if m.real_block.get(lid) is None:
            skipped.append((lid, 'its block is not on this map'))
        else:
            left.append(lid)

    failures = {}

    def route(lid, search, h):
        """Moves from h into lid: a plain walk, or with search a solver plan. None if none."""
        if not search:
            return walk_to(w, h, m.real_block[lid])
        # Opening every other level immediately can swamp the search with irrelevant inner
        # layouts (w1-4). Keep the small direct search first; use transit levels as a fallback
        # when it fails (w3-2). Each attempt has the caller's per-search budget.
        for only_target in (True, False):
            result = search_route(sv, h, lid, only_target=only_target)
            if result.plan is not None:
                return result.plan
            reason = f'{result.status} ({result.states} states)'
            if result.detail:
                reason += ': ' + result.detail
            mode = 'direct' if only_target else 'transit'
            failures.setdefault(lid, []).append(f'{mode}: {reason}')
        return None

    def visit(lid, moves, h, reset):
        """(actions, state after coming back out) of walking in from h and playing lid's
        plan; reset: press R first (h is then the map's start)."""
        acts, inside = replay(w, h, moves, None)
        played, after = replay(w, inside, plans[lid], lambda x: len(x.path) < len(inside.path))
        return [('R', 'reset', 0)] * reset + acts + played, after

    # Greedy order: the next level is one a plain walk away from where the last one came out,
    # or else from the map's start after resetting it (R: the demon can get shut in, w2);
    # preferring the one that leaves most of the others a plain walk away (the map resets on
    # every exit, so that only depends on where the demon comes out), in the game's order on
    # ties. Only when no level is a walk away, one the search can get to, likewise.
    fresh = h
    while left:
        starts = [(h, False)] + ([(fresh, True)] if h.top != fresh.top else [])
        best = None
        for frm, reset in starts:
            for lid in list(left):
                moves = route(lid, False, frm)
                if not moves:
                    continue
                try:
                    acts, after = visit(lid, moves, frm, reset)
                except (ValueError, world.Unenterable) as e:
                    skipped.append((lid, str(e)))
                    left.remove(lid)
                    continue
                reach = sum(1 for o in left if o != lid and route(o, False, after))
                if best is None or reach > best[0]:
                    best = (reach, lid, acts, after)
            if best:
                break
        # If walking failed from both positions, try the known map start first. A trapped
        # exit position can otherwise consume a full search for every target before R is tried.
        for frm, reset in reversed(starts) if best is None else ():
            found = next(((lid, r) for lid in left if (r := route(lid, True, frm))), None)
            if found:
                try:
                    acts, after = visit(*found, frm, reset)
                    best = (0, found[0], acts, after)
                    break
                except (ValueError, world.Unenterable) as e:
                    skipped.append((found[0], str(e)))
                    left.remove(found[0])
        if best is None:
            skipped += [(lid, '; '.join(failures.get(lid, ['no route attempted']))) for lid in left]
            break
        _, lid, acts, after = best
        left.remove(lid)
        if log:
            log(f'[{len(out) + 1}/{len(todo)}] {lid}')
        out.append((lid, acts))
        h = after
    return out, skipped


def schedule(acts, t=None):
    """[(key, milliseconds to wait after pressing it)]."""
    t = t or timing()
    out = []
    for i, (key, kind, extra) in enumerate(acts):
        wait = t[kind] + extra * t['piston']
        if i + 1 < len(acts) and acts[i + 1][1] == 'quit':
            wait += t['before_quit']
        out.append((key, wait))
    return out


def tas_text(acts):
    """The keys in the syntax of WYXkk/Maxwell-s-TAS-demon: wasd/e/q, p per piston step, '-'
    for the win animation, upper case for the longer wait before quitting."""
    out = []
    for i, (key, kind, extra) in enumerate(acts):
        k = key.lower()
        if i + 1 < len(acts) and acts[i + 1][1] == 'quit':
            k = k.upper()
        out.append(k + 'p' * extra + ('-' if kind == 'win' else '') + ('\n' if kind in ('enter', 'quit') else ''))
    return out


class Player:
    """Sends key presses to the game window (Windows only)."""
    STOP = 0x77  # F8

    def __init__(self):
        import ctypes
        from ctypes import wintypes
        self.user32, self.kernel32 = ctypes.WinDLL('user32'), ctypes.WinDLL('kernel32')
        self.ctypes, self.wintypes = ctypes, wintypes

        class KEYBDINPUT(ctypes.Structure):
            _fields_ = [('wVk', wintypes.WORD), ('wScan', wintypes.WORD), ('dwFlags', wintypes.DWORD),
                        ('time', wintypes.DWORD), ('dwExtraInfo', ctypes.c_size_t)]

        class INPUT(ctypes.Structure):
            class _U(ctypes.Union):
                _fields_ = [('ki', KEYBDINPUT), ('pad', ctypes.c_byte * 32)]
            _anonymous_ = ('u',)
            _fields_ = [('type', wintypes.DWORD), ('u', _U)]
        self.INPUT, self.KEYBDINPUT = INPUT, KEYBDINPUT

    def game_in_front(self):
        hwnd = self.user32.GetForegroundWindow()
        if not hwnd:
            return False
        pid = self.wintypes.DWORD()
        self.user32.GetWindowThreadProcessId(hwnd, self.ctypes.byref(pid))
        proc = self.kernel32.OpenProcess(0x1000, False, pid.value)  # query limited information
        if not proc:
            return False
        try:
            buf = self.ctypes.create_unicode_buffer(1024)
            size = self.wintypes.DWORD(len(buf))
            if not self.kernel32.QueryFullProcessImageNameW(proc, 0, buf, self.ctypes.byref(size)):
                return False
            return os.path.basename(buf.value).lower() == GAME_EXE
        finally:
            self.kernel32.CloseHandle(proc)

    def stop_held(self):
        return bool(self.user32.GetAsyncKeyState(self.STOP) & 0x8000)

    def _key(self, vk, up):
        inp = self.INPUT(type=1)  # keyboard
        inp.ki = self.KEYBDINPUT(wVk=vk, wScan=0, dwFlags=2 if up else 0, time=0, dwExtraInfo=0)
        self.user32.SendInput(1, self.ctypes.byref(inp), self.ctypes.sizeof(self.INPUT))

    def press(self, key, hold_ms):
        self._key(ord(key), False)
        time.sleep(hold_ms / 1000)
        self._key(ord(key), True)

    def wait_for_game(self, log, timeout=60):
        """Wait until the game window is in front. False on timeout or F8."""
        end = time.time() + timeout
        while not self.game_in_front():
            if self.stop_held() or time.time() > end:
                return False
            time.sleep(0.1)
        return True

    def play(self, sched, log=print, t=None):
        """Press the keys of sched. Returns the number of keys sent (less than all when
        stopped with F8)."""
        t = t or timing()
        for i, (key, wait) in enumerate(sched):
            if self.stop_held():
                log(f'F8：在第 {i + 1}/{len(sched)} 键前停止')
                return i
            if not self.game_in_front():
                log('游戏窗口不在前台，暂停；切回游戏后继续（按住 F8 放弃）')
                if not self.wait_for_game(log, timeout=600):
                    log(f'放弃，已发送 {i}/{len(sched)} 键')
                    return i
                time.sleep(0.5)
            self.press(key, t['press'])
            time.sleep(max(0, wait - t['press']) / 1000)
            if (i + 1) % 10 == 0 or i + 1 == len(sched):
                log(f'[{i + 1}/{len(sched)}]')
        return len(sched)
