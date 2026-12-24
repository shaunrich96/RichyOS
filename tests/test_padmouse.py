import pytest
from richy.padmouse import GAME_COMMS, PadMouse, PadState, games_running, running_comms


class Rec:
    """Records everything the mouse emulator sends to the virtual input device."""
    def __init__(self):
        self.moves, self.scrolls, self.events, self.notes, self.actions = [], [], [], [], []

    def move(self, dx, dy):
        self.moves.append((dx, dy))

    def scroll(self, v, h):
        self.scrolls.append((v, h))

    def button(self, name, down):
        self.events.append(("btn", name, down))

    def key(self, name, down):
        self.events.append(("key", name, down))

    def notify(self, text):
        self.notes.append(text)

    def action(self, name):
        self.actions.append(name)

    def sync(self):
        pass

    @property
    def total(self):
        return (sum(m[0] for m in self.moves), sum(m[1] for m in self.moves))


def run(pm, state, seconds, dt=0.01, t0=0.0):
    t = t0
    for _ in range(round(seconds / dt)):
        t += dt
        pm.update(state, dt, t)
    return t


def S(*buttons, **axes):
    return PadState(buttons=frozenset(buttons), **axes)


def test_idle_pad_sends_nothing():
    r = Rec(); pm = PadMouse(r)
    run(pm, S(), 1)
    assert r.moves == [] and r.events == [] and r.scrolls == []


def test_full_stick_moves_about_900_px_per_second():
    r = Rec(); pm = PadMouse(r)
    run(pm, S(rx=1.0), 1)
    dx, dy = r.total
    assert 890 <= dx <= 910 and dy == 0


def test_inside_deadzone_does_not_drift():
    r = Rec(); pm = PadMouse(r)
    run(pm, S(rx=0.1, ry=-0.1), 2)
    assert r.total == (0, 0)


def test_response_is_a_curve_not_linear():
    r = Rec(); pm = PadMouse(r)
    run(pm, S(rx=0.575), 1)       # (0.575-0.15)/0.85 = 0.5 -> 0.25 of full speed
    assert 215 <= r.total[0] <= 235


def test_left_trigger_slows_and_right_trigger_speeds_up():
    slow, fast = Rec(), Rec()
    run(PadMouse(slow), S(rx=1.0, lt=1.0), 1)
    run(PadMouse(fast), S(rx=1.0, rt=1.0), 1)
    assert 255 <= slow.total[0] <= 285
    assert 2200 <= fast.total[0] <= 2300


def test_subpixel_motion_accumulates():
    r = Rec(); pm = PadMouse(r)
    run(pm, S(ry=0.3), 1)          # ~28 px/s
    assert 25 <= r.total[1] <= 31


def test_shoulders_click_rb_left_lb_right_and_y_is_middle():
    r = Rec(); pm = PadMouse(r)
    t = run(pm, S("rightshoulder"), 0.05)
    t = run(pm, S("leftshoulder"), 0.05, t0=t)
    run(pm, S("y"), 0.05, t0=t)
    run(pm, S(), 0.05, t0=t + 0.05)
    assert r.events == [("btn", "left", True), ("btn", "left", False),
                        ("btn", "right", True), ("btn", "right", False),
                        ("btn", "middle", True), ("btn", "middle", False)]


def test_a_confirms_with_enter_b_goes_back_with_escape_dpad_is_arrows():
    r = Rec(); pm = PadMouse(r)
    t = run(pm, S("a", "b", "up"), 0.05)
    run(pm, S(), 0.05, t0=t)
    downs = {e[1] for e in r.events if e[0] == "key" and e[2]}
    ups = {e[1] for e in r.events if e[0] == "key" and not e[2]}
    assert downs == ups == {"enter", "esc", "up"}
    assert [e for e in r.events if e[0] == "btn"] == []          # A and B never click


def test_x_presses_tab_which_opens_the_search_keyboard_and_nothing_else_clicks():
    r = Rec(); pm = PadMouse(r)
    t = run(pm, S("x"), 0.05)
    run(pm, S(), 0.05, t0=t)
    assert [e for e in r.events if e[0] == "key"] == [("key", "tab", True), ("key", "tab", False)]
    assert [e for e in r.events if e[0] == "btn"] == [] and r.actions == []


def test_a_and_b_do_not_click_and_shoulders_do_not_press_keys():
    r = Rec(); pm = PadMouse(r)
    run(pm, S("rightshoulder", "leftshoulder"), 0.05)
    assert [e for e in r.events if e[0] == "key"] == []


def test_start_opens_search_once_per_press_not_while_held():
    r = Rec(); pm = PadMouse(r)
    t = run(pm, S("start"), 1.0)
    t = run(pm, S(), 0.05, t0=t)
    run(pm, S("start"), 0.05, t0=t)
    assert r.actions == ["search", "search"]
    assert [e for e in r.events if e[0] == "key"] == []          # Start is no longer Enter


def test_start_does_nothing_while_pad_mouse_is_off_or_a_game_runs():
    r = Rec(); pm = PadMouse(r)
    pm.set_enabled(False)
    run(pm, S("start"), 0.1)
    pm.set_enabled(True); pm.set_suspended(True)
    run(pm, S("start"), 0.1)
    assert r.actions == []


def test_guide_tap_toggles_the_xmb_without_toggling_pad_mouse():
    r = Rec(); pm = PadMouse(r)
    t = run(pm, S("guide"), 0.2)
    run(pm, S(), 0.05, t0=t)
    assert r.actions == ["xmb"]
    assert pm.enabled and r.notes == []
    assert [e for e in r.events if e[0] == "key"] == []


def test_back_tap_also_toggles_the_xmb_for_pads_without_a_guide_button():
    r = Rec(); pm = PadMouse(r)
    t = run(pm, S("back"), 0.2)
    run(pm, S(), 0.05, t0=t)
    assert r.actions == ["xmb"] and pm.enabled


def test_guide_hold_toggles_pad_mouse_off_then_on_without_opening_the_xmb():
    r = Rec(); pm = PadMouse(r)
    t = run(pm, S("guide"), 1.7)
    t = run(pm, S(), 0.1, t0=t)
    assert not pm.enabled and len(r.notes) == 1 and r.actions == []
    t = run(pm, S("a"), 0.1, t0=t)
    assert r.events == []                                   # disabled: no keys, no clicks
    t = run(pm, S("guide"), 1.7, t0=t)
    run(pm, S(), 0.1, t0=t)
    assert pm.enabled and len(r.notes) == 2 and r.actions == []


def test_back_hold_also_toggles_pad_mouse():
    r = Rec(); pm = PadMouse(r)
    t = run(pm, S("back"), 1.7)
    run(pm, S(), 0.1, t0=t)
    assert not pm.enabled and r.actions == []


def test_xmb_tap_still_works_when_pad_mouse_is_off_only_via_hold_to_re_enable():
    r = Rec(); pm = PadMouse(r)
    pm.set_enabled(False)
    t = run(pm, S("guide"), 0.2)
    run(pm, S(), 0.05, t0=t)
    assert r.actions == []


def test_disabling_releases_held_buttons():
    r = Rec(); pm = PadMouse(r)
    t = run(pm, S("rightshoulder"), 0.1)
    pm.set_enabled(False)
    assert r.events[-1] == ("btn", "left", False)


def test_suspended_while_a_game_runs_emits_nothing_and_releases():
    r = Rec(); pm = PadMouse(r)
    t = run(pm, S("rightshoulder", rx=1.0), 0.1)
    n = len(r.moves)
    pm.set_suspended(True)
    assert r.events[-1] == ("btn", "left", False)
    run(pm, S("rightshoulder", rx=1.0), 1, t0=t)
    assert len(r.moves) == n
    pm.set_suspended(False)
    run(pm, S(rx=1.0), 0.1, t0=t + 1)
    assert len(r.moves) > n


def test_left_stick_scrolls_with_down_being_negative():
    r = Rec(); pm = PadMouse(r)
    run(pm, S(ly=1.0), 1)
    v = sum(s[0] for s in r.scrolls)
    assert -13 <= v <= -11
    r2 = Rec()
    run(PadMouse(r2), S(lx=1.0), 1)
    assert 11 <= sum(s[1] for s in r2.scrolls) <= 13
    assert r.moves == [] and r2.moves == []                 # the left stick never moves the pointer


def test_right_stick_never_scrolls():
    r = Rec(); pm = PadMouse(r)
    run(pm, S(rx=1.0, ry=1.0), 1)
    assert r.scrolls == []


def test_games_running_matches_known_game_processes():
    assert games_running(["bash", "pcsx2-qt", "kwin_wayland"])
    assert games_running(["richy-player"]) and games_running(["Vita3K"]) and games_running(["vita3k"]) and games_running(["reaper"])
    assert not games_running(["bash", "richy-xmb", "gamescope", "plasmashell"])


def test_running_comms_reads_a_proc_tree(tmp_path):
    for pid, name in ((1, "systemd"), (42, "PPSSPPSDL")):
        d = tmp_path / str(pid)
        d.mkdir()
        (d / "comm").write_text(name + "\n")
    (tmp_path / "self").mkdir()
    assert sorted(running_comms(tmp_path)) == ["PPSSPPSDL", "systemd"]


# ---- daemon pieces (padd.py) -------------------------------------------------------------------
def test_state_from_sdl_merges_controllers_and_maps_names():
    from richy.padd import state_from_sdl
    pads = [
        {"buttons": {"a", "dpad_up", "rightshoulder"}, "axes": {"lx": 0.2, "ly": 0.0, "rx": 0.0, "ry": 0.0, "lt": 0.0, "rt": 0.0}},
        {"buttons": {"guide"}, "axes": {"lx": -0.9, "ly": 0.0, "rx": 0.0, "ry": 0.4, "lt": 0.5, "rt": 0.0}},
    ]
    st = state_from_sdl(pads)
    assert st.buttons == {"a", "up", "guide", "rightshoulder"}
    assert st.lx == -0.9 and st.ry == 0.4 and st.lt == 0.5       # strongest deflection wins


def test_state_from_sdl_with_no_pads_is_idle():
    from richy.padd import state_from_sdl
    assert state_from_sdl([]) == PadState()


def test_uinput_capabilities_cover_every_output():
    from evdev import ecodes as e
    from richy.padd import UInputSink, KEYMAP
    caps = UInputSink.capabilities()
    keys = set(caps[e.EV_KEY])
    for code in (e.BTN_LEFT, e.BTN_RIGHT, e.BTN_MIDDLE, e.KEY_ESC, e.KEY_ENTER, e.KEY_UP, e.KEY_DOWN,
                 e.KEY_LEFT, e.KEY_RIGHT):
        assert code in keys
    assert {e.REL_X, e.REL_Y, e.REL_WHEEL, e.REL_HWHEEL} <= set(caps[e.EV_REL])
    assert KEYMAP["enter"] == e.KEY_ENTER and KEYMAP["esc"] == e.KEY_ESC
    assert e.KEY_TAB in keys and KEYMAP["tab"] == e.KEY_TAB


def test_the_virtual_device_is_not_a_gamepad():
    """If it advertised gamepad buttons or ABS axes, SDL would treat it as a controller and feed itself."""
    from evdev import ecodes as e
    from richy.padd import UInputSink
    caps = UInputSink.capabilities()
    assert e.EV_ABS not in caps and e.BTN_SOUTH not in caps[e.EV_KEY]


def test_gamepads_loader_reads_mapping_files_and_skips_missing(tmp_path):
    from richy.gamepads import load_mappings
    db = tmp_path / "gamecontrollerdb.txt"
    db.write_text("# comment\n03000000c82d00001d30000000000000,Test Pad,a:b0,b:b1,x:b2,y:b3,"
                  "start:b7,back:b6,leftx:a0,lefty:a1,platform:Linux,\n")
    assert load_mappings([db, tmp_path / "missing.txt"]) >= 1
    assert load_mappings([tmp_path / "missing.txt"]) == 0


def test_sdl_pads_start_headless_and_read_idle():
    from richy.padd import SdlPads
    assert SdlPads().read() == PadState()


def test_player_loads_the_controller_database(monkeypatch):
    from richy.player import inputs
    calls = []
    monkeypatch.setattr(inputs, "load_mappings", lambda: calls.append(1) or 0)
    inputs.Inputs().open_controllers()
    assert calls == [1]


# ---- shell actions and seamless detection ------------------------------------------------------
def test_actions_launch_the_search_and_xmb_toggles():
    from richy.padd import ACTIONS
    assert ACTIONS["search"] == ["richy-search", "--toggle"]
    assert ACTIONS["xmb"] == ["richy-xmb", "--toggle"]


def test_run_action_spawns_the_command_and_ignores_unknown_names():
    from richy.padd import run_action
    calls = []
    run_action("search", popen=lambda cmd, **kw: calls.append(cmd))
    run_action("nonsense", popen=lambda cmd, **kw: calls.append(cmd))
    assert calls == [["richy-search", "--toggle"]]


def test_run_action_survives_a_missing_program():
    from richy.padd import run_action

    def boom(cmd, **kw):
        raise FileNotFoundError(cmd[0])
    run_action("xmb", popen=boom)                       # must not raise: the daemon has to keep running


@pytest.fixture
def virtual_pad():
    """A real SDL joystick (SDL's own virtual device) that SDL treats as a standard game controller."""
    import sdl2
    sdl2.SDL_SetHint(b"SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS", b"1")
    sdl2.SDL_Init(sdl2.SDL_INIT_JOYSTICK | sdl2.SDL_INIT_GAMECONTROLLER | sdl2.SDL_INIT_EVENTS)

    class Virtual:
        index = None
        joy = None

        def attach(self):
            self.index = sdl2.SDL_JoystickAttachVirtual(sdl2.SDL_JOYSTICK_TYPE_GAMECONTROLLER, 6, 15, 0)
            assert self.index >= 0
            self.joy = sdl2.SDL_JoystickOpen(self.index)

        def press(self, button, on=True):
            sdl2.SDL_JoystickSetVirtualButton(self.joy, button, 1 if on else 0)

        def axis(self, i, value):
            sdl2.SDL_JoystickSetVirtualAxis(self.joy, i, int(value * 32767))

        def detach(self):
            sdl2.SDL_JoystickClose(self.joy)
            sdl2.SDL_JoystickDetachVirtual(self.index)
    v = Virtual()
    yield v
    if v.index is not None:
        try:
            v.detach()
        except Exception:
            pass


def test_hotplug_is_reported_and_a_virtual_xbox_style_pad_drives_the_mouse(virtual_pad):
    from richy.padd import SdlPads
    pads = SdlPads()
    assert pads.drain_events() == []
    virtual_pad.attach()
    pads.read()
    ev = pads.drain_events()
    assert [e[0] for e in ev] == ["added"] and ev[0][1]
    # SDL's standard order: 0=A 1=B 2=X 3=Y 4=Back 5=Guide 6=Start ... 9=LB 10=RB; axes 0..3 = LX LY RX RY
    virtual_pad.press(6)
    virtual_pad.press(10)
    virtual_pad.axis(2, 1.0)
    st = pads.read()
    assert {"start", "rightshoulder"} <= st.buttons and st.rx > 0.99
    virtual_pad.detach()
    virtual_pad.index = None
    pads.read()
    assert [e[0] for e in pads.drain_events()] == ["removed"]
    assert pads.read() == PadState()


def test_sdl_names_are_layout_neutral_so_cross_and_circle_are_a_and_b(virtual_pad):
    """Cross (PlayStation, bottom) and A (Xbox, bottom) both arrive as SDL 'a'; Circle/B as 'b'."""
    from richy.padd import SdlPads
    pads = SdlPads()
    virtual_pad.attach()
    pads.read()
    virtual_pad.press(0)
    assert pads.read().buttons == {"a"}
    virtual_pad.press(0, False)
    virtual_pad.press(1)
    assert pads.read().buttons == {"b"}


def test_pad_mouse_steps_aside_for_every_standalone_emulator_and_for_chiaki(tmp_path):
    # in a Wii game B would otherwise send Esc, A Enter, Start would open Search and the right stick would move the pointer
    from richy.romlaunch import build_command
    for name in ("gamecube/Game.iso", "wii/Game.wbfs", "psp/Game.iso", "vita/Game.vpk"):
        rom = tmp_path / "ROMs" / name
        rom.parent.mkdir(parents=True, exist_ok=True)
        rom.write_bytes(b"x")
        cmd = build_command(rom)
        assert cmd[0] in GAME_COMMS, (name, cmd[0])
    assert games_running(["xemu"]) and games_running(["chiaki"]) and games_running(["dolphin-emu"])


def test_the_daemon_dies_on_sigterm_instead_of_waiting_for_systemds_stop_timeout():
    # SDL turns SIGTERM into an SDL_QUIT event that the pump discards, so logout/restart hung for 90 seconds
    import signal
    import subprocess
    import sys
    from pathlib import Path
    root = Path(__file__).parent.parent / "pkgs/richy-shell"
    code = ("import sys, time\nsys.path.insert(0, %r)\nfrom richy.padd import SdlPads\n"
            "p = SdlPads()\nprint('ready', flush=True)\n"
            "while True:\n    p.read()\n    time.sleep(0.02)\n" % str(root))
    proc = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True)
    try:
        assert proc.stdout.readline().strip() == "ready"
        proc.send_signal(signal.SIGTERM)
        assert proc.wait(timeout=3) != 0
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()


def test_pad_mouse_steps_aside_for_melonds_under_either_binary_name(tmp_path, monkeypatch):
    from richy import romlaunch
    from richy.romlaunch import build_command
    rom = tmp_path / "ROMs" / "nds" / "Game.nds"
    rom.parent.mkdir(parents=True)
    rom.write_bytes(b"x")
    for which in (lambda n: "/usr/bin/melonDS" if n == "melonDS" else None,
                  lambda n: "/usr/bin/melonds" if n == "melonds" else None):
        monkeypatch.setattr(romlaunch.shutil, "which", which)
        assert build_command(rom)[0] in GAME_COMMS
