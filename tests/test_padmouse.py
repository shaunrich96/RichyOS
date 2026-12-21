import pytest
from enrich.padmouse import PadMouse, PadState, games_running, running_comms


class Rec:
    """Records everything the mouse emulator sends to the virtual input device."""
    def __init__(self):
        self.moves, self.scrolls, self.events, self.notes = [], [], [], []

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
    run(pm, S(lx=1.0), 1)
    dx, dy = r.total
    assert 890 <= dx <= 910 and dy == 0


def test_inside_deadzone_does_not_drift():
    r = Rec(); pm = PadMouse(r)
    run(pm, S(lx=0.1, ly=-0.1), 2)
    assert r.total == (0, 0)


def test_response_is_a_curve_not_linear():
    r = Rec(); pm = PadMouse(r)
    run(pm, S(lx=0.575), 1)       # (0.575-0.15)/0.85 = 0.5 -> 0.25 of full speed
    assert 215 <= r.total[0] <= 235


def test_left_trigger_slows_and_right_trigger_speeds_up():
    slow, fast = Rec(), Rec()
    run(PadMouse(slow), S(lx=1.0, lt=1.0), 1)
    run(PadMouse(fast), S(lx=1.0, rt=1.0), 1)
    assert 255 <= slow.total[0] <= 285
    assert 2200 <= fast.total[0] <= 2300


def test_subpixel_motion_accumulates():
    r = Rec(); pm = PadMouse(r)
    run(pm, S(ly=0.3), 1)          # ~28 px/s
    assert 25 <= r.total[1] <= 31


def test_face_buttons_click():
    r = Rec(); pm = PadMouse(r)
    t = run(pm, S("a"), 0.05)
    t = run(pm, S("x"), 0.05, t0=t)
    run(pm, S("y"), 0.05, t0=t)
    run(pm, S(), 0.05, t0=t + 0.05)
    assert r.events == [("btn", "left", True), ("btn", "left", False),
                        ("btn", "right", True), ("btn", "right", False),
                        ("btn", "middle", True), ("btn", "middle", False)]


def test_b_is_escape_start_is_enter_dpad_is_arrows():
    r = Rec(); pm = PadMouse(r)
    t = run(pm, S("b", "start", "up"), 0.05)
    run(pm, S(), 0.05, t0=t)
    downs = {e[1] for e in r.events if e[0] == "key" and e[2]}
    ups = {e[1] for e in r.events if e[0] == "key" and not e[2]}
    assert downs == ups == {"esc", "enter", "up"}


def test_guide_tap_sends_meta_space_without_toggling():
    r = Rec(); pm = PadMouse(r)
    t = run(pm, S("guide"), 0.2)
    run(pm, S(), 0.05, t0=t)
    keys = [(e[1], e[2]) for e in r.events if e[0] == "key"]
    assert keys == [("meta", True), ("space", True), ("space", False), ("meta", False)]
    assert pm.enabled and r.notes == []


def test_guide_hold_toggles_pad_mouse_off_then_on_without_meta_space():
    r = Rec(); pm = PadMouse(r)
    t = run(pm, S("guide"), 1.7)
    t = run(pm, S(), 0.1, t0=t)
    assert not pm.enabled and len(r.notes) == 1
    assert [e for e in r.events if e[0] == "key"] == []
    t = run(pm, S("a"), 0.1, t0=t)
    assert r.events == []                                   # disabled: no clicks
    t = run(pm, S("guide"), 1.7, t0=t)
    run(pm, S(), 0.1, t0=t)
    assert pm.enabled and len(r.notes) == 2


def test_start_plus_back_hold_also_toggles():
    r = Rec(); pm = PadMouse(r)
    run(pm, S("start", "back"), 1.7)
    assert not pm.enabled


def test_disabling_releases_held_buttons():
    r = Rec(); pm = PadMouse(r)
    t = run(pm, S("a"), 0.1)
    pm.set_enabled(False)
    assert r.events[-1] == ("btn", "left", False)


def test_suspended_while_a_game_runs_emits_nothing_and_releases():
    r = Rec(); pm = PadMouse(r)
    t = run(pm, S("a", lx=1.0), 0.1)
    n = len(r.moves)
    pm.set_suspended(True)
    assert r.events[-1] == ("btn", "left", False)
    run(pm, S("a", lx=1.0), 1, t0=t)
    assert len(r.moves) == n
    pm.set_suspended(False)
    run(pm, S(lx=1.0), 0.1, t0=t + 1)
    assert len(r.moves) > n


def test_right_stick_scrolls_with_down_being_negative():
    r = Rec(); pm = PadMouse(r)
    run(pm, S(ry=1.0), 1)
    v = sum(s[0] for s in r.scrolls)
    assert -13 <= v <= -11
    r2 = Rec()
    run(PadMouse(r2), S(rx=1.0), 1)
    assert 11 <= sum(s[1] for s in r2.scrolls) <= 13


def test_games_running_matches_known_game_processes():
    assert games_running(["bash", "pcsx2-qt", "kwin_wayland"])
    assert games_running(["enrich-player"]) and games_running(["Vita3K"]) and games_running(["reaper"])
    assert not games_running(["bash", "enrich-xmb", "gamescope", "plasmashell"])


def test_running_comms_reads_a_proc_tree(tmp_path):
    for pid, name in ((1, "systemd"), (42, "PPSSPPSDL")):
        d = tmp_path / str(pid)
        d.mkdir()
        (d / "comm").write_text(name + "\n")
    (tmp_path / "self").mkdir()
    assert sorted(running_comms(tmp_path)) == ["PPSSPPSDL", "systemd"]


# ---- daemon pieces (padd.py) -------------------------------------------------------------------
def test_state_from_sdl_merges_controllers_and_maps_names():
    from enrich.padd import state_from_sdl
    pads = [
        {"buttons": {"a", "dpad_up"}, "axes": {"lx": 0.2, "ly": 0.0, "rx": 0.0, "ry": 0.0, "lt": 0.0, "rt": 0.0}},
        {"buttons": {"guide"}, "axes": {"lx": -0.9, "ly": 0.0, "rx": 0.0, "ry": 0.4, "lt": 0.5, "rt": 0.0}},
    ]
    st = state_from_sdl(pads)
    assert st.buttons == {"a", "up", "guide"}
    assert st.lx == -0.9 and st.ry == 0.4 and st.lt == 0.5       # strongest deflection wins


def test_state_from_sdl_with_no_pads_is_idle():
    from enrich.padd import state_from_sdl
    assert state_from_sdl([]) == PadState()


def test_uinput_capabilities_cover_every_output():
    from evdev import ecodes as e
    from enrich.padd import UInputSink, KEYMAP
    caps = UInputSink.capabilities()
    keys = set(caps[e.EV_KEY])
    for code in (e.BTN_LEFT, e.BTN_RIGHT, e.BTN_MIDDLE, e.KEY_ESC, e.KEY_ENTER, e.KEY_UP, e.KEY_DOWN,
                 e.KEY_LEFT, e.KEY_RIGHT, e.KEY_LEFTMETA, e.KEY_SPACE):
        assert code in keys
    assert {e.REL_X, e.REL_Y, e.REL_WHEEL, e.REL_HWHEEL} <= set(caps[e.EV_REL])
    assert KEYMAP["meta"] == e.KEY_LEFTMETA and KEYMAP["esc"] == e.KEY_ESC


def test_the_virtual_device_is_not_a_gamepad():
    """If it advertised gamepad buttons or ABS axes, SDL would treat it as a controller and feed itself."""
    from evdev import ecodes as e
    from enrich.padd import UInputSink
    caps = UInputSink.capabilities()
    assert e.EV_ABS not in caps and e.BTN_SOUTH not in caps[e.EV_KEY]


def test_gamepads_loader_reads_mapping_files_and_skips_missing(tmp_path):
    from enrich.gamepads import load_mappings
    db = tmp_path / "gamecontrollerdb.txt"
    db.write_text("# comment\n03000000c82d00001d30000000000000,Test Pad,a:b0,b:b1,x:b2,y:b3,"
                  "start:b7,back:b6,leftx:a0,lefty:a1,platform:Linux,\n")
    assert load_mappings([db, tmp_path / "missing.txt"]) >= 1
    assert load_mappings([tmp_path / "missing.txt"]) == 0


def test_sdl_pads_start_headless_and_read_idle():
    from enrich.padd import SdlPads
    assert SdlPads().read() == PadState()


def test_player_loads_the_controller_database(monkeypatch):
    from enrich.player import inputs
    calls = []
    monkeypatch.setattr(inputs, "load_mappings", lambda: calls.append(1) or 0)
    inputs.Inputs().open_controllers()
    assert calls == [1]
