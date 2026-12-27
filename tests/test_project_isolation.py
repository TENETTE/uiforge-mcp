"""Several projects and several sessions at once: nothing leaks between projects, nothing is lost inside one."""
import http.client
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from uiforge_mcp import server as s
from uiforge_mcp import store as store_mod
from uiforge_mcp.store import Store, default_workspace

SRC = Path(__file__).resolve().parents[1] / "src"


@pytest.fixture()
def home(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.delenv("UIFORGE_MCP_DIR", raising=False)
    s.set_store(None)
    s._project_stores.clear()
    yield home
    s.set_store(None)
    s._project_stores.clear()


def _workspace_in(folder: Path, monkeypatch) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    monkeypatch.chdir(folder)
    return default_workspace()


def _call(tool, /, **args):
    """Call a tool the way the MCP SDK does for a server that has no project folder."""
    out = s._with_project_arg(s._ALL_TOOLS[tool]["wrapper"])(**args)
    return json.loads(out) if isinstance(out, str) else out


def test_every_project_gets_its_own_workspace(home, tmp_path, monkeypatch):
    game, site = tmp_path / "a" / "ui", tmp_path / "b" / "ui"
    ws_game, ws_site = _workspace_in(game, monkeypatch), _workspace_in(site, monkeypatch)
    assert ws_game != ws_site and ws_game.parent == ws_site.parent == home / "UIForge" / "workspaces"
    (game / ".git").mkdir()
    assert _workspace_in(game / "src" / "deep", monkeypatch) == ws_game  # subfolder of the same repository


def test_linked_worktree_shares_the_main_checkout_workspace(home, tmp_path, monkeypatch):
    main, tree = tmp_path / "repo", tmp_path / "repo-wt"
    (main / ".git" / "worktrees" / "wt").mkdir(parents=True)
    tree.mkdir()
    (tree / ".git").write_text(f"gitdir: {(main / '.git' / 'worktrees' / 'wt').as_posix()}\n", encoding="utf-8")
    assert _workspace_in(tree, monkeypatch) == _workspace_in(main, monkeypatch)


def test_folders_that_are_no_project_use_the_shared_workspace(home, monkeypatch):
    shared = home / "UIForge"
    assert _workspace_in(home, monkeypatch) == shared
    monkeypatch.chdir(Path(home.anchor))
    assert default_workspace() == shared
    if os.name == "nt":
        monkeypatch.chdir(Path(os.environ["SystemRoot"]) / "System32")
        assert default_workspace() == shared


def test_project_argument_separates_projects_inside_one_server(home, tmp_path, monkeypatch):
    monkeypatch.chdir(home)
    assert s._needs_project_arg()

    def build(project, color):
        _call("set_theme", project=project, colors={"primary": color}, materials={"skin": {"fill": color}})
        _call("create_canvas", project=project, name="logo", width=32, height=32)
        _call("add_rect", project=project, canvas="logo", id="r", x=0, y=0, width=32, height=32,
              style={"material": "skin"})
        _call("create_animation", project=project, canvas="logo", name="spin", duration=0.2)
        _call("set_keyframes", project=project, canvas="logo", animation="spin", target="r", property="opacity",
              keyframes=[[0, 1], [0.2, 0.5]])
        _call("preview_animation", project=project, canvas="logo", animation="spin", frames=4)
        path = tmp_path / f"{project}.png"
        _call("export_png", project=project, canvas="logo", path=str(path))
        from PIL import Image
        return Image.open(path).convert("RGB").getpixel((16, 16))

    with ThreadPoolExecutor(2) as pool:
        red, blue = pool.map(build, ("Oyun", "Site"), ("#ff0000", "#0000ff"))
    assert red == (255, 0, 0) and blue == (0, 0, 255)
    assert _call("list_canvases")["canvases"] == []  # the default workspace stayed untouched
    params = {"project"} & set(s.inspect.signature(s._with_project_arg(s.list_canvases)).parameters)
    assert params == {"project"}


def test_live_previews_of_two_projects_run_side_by_side(home, monkeypatch):
    monkeypatch.chdir(home)
    try:
        a = _call("live_preview", project="a", action="start")
        b = _call("live_preview", project="b", action="start")
        assert a["url"] != b["url"]
        assert _call("live_preview", project="a", action="stop") == {"running": False}
        assert _call("live_preview", project="b", action="status")["running"] is True
    finally:
        _call("live_preview", project="a", action="stop")
        _call("live_preview", project="b", action="stop")


def test_canvas_can_be_brought_in_from_the_shared_workspace(home, tmp_path, monkeypatch):
    old = Store(home / "UIForge")
    old.theme["colors"] = {"primary": "#00ff00", "old": "#111111"}
    old.save_theme()
    old.create_canvas("icon", 16, 16)
    hud = old.create_canvas("hud", 64, 64)
    old.add_element(hud, "instance", {"source": "icon", "x": 0, "y": 0})

    _workspace_in(tmp_path / "game", monkeypatch)
    listing = s.list_canvases()
    assert listing["canvases"] == [] and listing["shared_canvases"] == ["hud", "icon"]
    with pytest.raises(ValueError, match="shared:hud"):
        s.get_canvas("hud")
    s.set_theme(colors={"primary": "#ff0000"})
    s.duplicate_canvas("shared:hud", "hud")
    assert set(s.store().canvases) == {"hud", "icon"}
    assert s.store().theme["colors"] == {"primary": "#ff0000", "old": "#111111"}
    assert set(Store(home / "UIForge").canvases) == {"hud", "icon"}  # originals untouched


def test_undo_never_erases_another_sessions_edit(tmp_path):
    a, b = Store(tmp_path), Store(tmp_path)
    with a.transaction():
        a.add_element(a.create_canvas("hud", 64, 64), "rect", {"id": "mine", "x": 0, "y": 0, "width": 8, "height": 8})
    with b.transaction():
        b.add_element(b.get("hud"), "rect", {"id": "theirs", "x": 9, "y": 0, "width": 8, "height": 8})
    with a.transaction():
        a.undo(a.get("hud"))
        assert [e["id"] for e in a.get("hud")["elements"]] == ["mine", "theirs"]


def test_versions_saved_by_another_session_are_not_overwritten(tmp_path):
    a, b = Store(tmp_path), Store(tmp_path)
    a.create_canvas("hud", 64, 64)
    a.list_versions(a.get("hud"))
    b.sync_from_disk()
    assert b.save_version(b.get("hud"), None, "from b")["name"] == "v1"
    assert a.save_version(a.get("hud"), None, "from a")["name"] == "v2"


def test_busy_workspace_times_out_with_a_clear_message(tmp_path):
    with store_mod._file_lock(tmp_path / ".lock"):
        with pytest.raises(TimeoutError, match="another UIForge session"):
            with store_mod._file_lock(tmp_path / ".lock", timeout=0.05):
                pass


def test_two_server_processes_editing_one_canvas_lose_nothing(home, tmp_path):
    project = tmp_path / "game"
    project.mkdir()
    code = ("import sys; from uiforge_mcp import server as s\n"
            "w = s._ALL_TOOLS['add_rect']['wrapper']\n"
            "for i in range(15): w(canvas='hud', id=f'{sys.argv[1]}{i}', x=i, y=0, width=1, height=1)\n")
    env = dict(os.environ, PYTHONPATH=str(SRC), UIFORGE_MCP_GPU="cpu")
    make = "from uiforge_mcp import server as s; s.create_canvas('hud', 64, 64)"
    subprocess.run([sys.executable, "-c", make], cwd=project, env=env, check=True, timeout=60)
    procs = [subprocess.Popen([sys.executable, "-c", code, tag], cwd=project, env=env) for tag in "ab"]
    assert [p.wait(60) for p in procs] == [0, 0]
    saved = next((home / "UIForge" / "workspaces").glob("game-*/projects/hud.json"))
    assert len(json.loads(saved.read_text(encoding="utf-8"))["elements"]) == 30


def test_studios_of_two_projects_never_share_a_port(tmp_path):
    from uiforge_mcp.studio_ui import StudioServer
    a = StudioServer(lambda: Store(tmp_path / "a"), port=0)
    a.start()
    b = StudioServer(lambda: Store(tmp_path / "b"), port=a.port)
    try:
        b.start()
        assert a.port != b.port
    finally:
        a.stop()
        b.stop()


@pytest.mark.parametrize("headers,status", [
    ({}, 200),
    ({"Origin": "http://{host}"}, 200),
    ({"Origin": "https://evil.example"}, 403),
    ({"Origin": "null"}, 403),
    ({"Host": "evil.example"}, 403),
])
def test_studio_refuses_requests_from_other_websites(tmp_path, monkeypatch, headers, status):
    from uiforge_mcp.studio_ui import StudioServer
    st = Store(tmp_path)
    s.set_store(st)
    studio = StudioServer(lambda: st, port=0)
    studio.start()
    try:
        host = f"127.0.0.1:{studio.port}"
        conn = http.client.HTTPConnection(host, timeout=10)
        conn.request("POST", "/api/op", json.dumps({"op": "list_canvases"}),
                     {k: v.format(host=host) for k, v in headers.items()})
        assert conn.getresponse().status == status
    finally:
        studio.stop()
        s.set_store(None)


def test_export_animation_reports_progress_over_mcp(tmp_path):
    import anyio
    mcpserver = pytest.importorskip("mcp.server.mcpserver")
    sent = []

    class Ctx(mcpserver.Context):
        def __init__(self):
            pass

        async def report_progress(self, progress, total=None, message=None):
            sent.append(progress)

    s.set_store(Store(tmp_path))
    try:
        s.create_canvas("c", 32, 32)
        s.add_rect("c", 0, 0, 8, 8, id="r")
        s.create_animation("c", "m", 0.2)
        s.set_keyframes("c", "m", "r", "dx", [[0, 0], [0.2, 9]])
        tool = s._with_progress(s._ALL_TOOLS["export_animation"]["wrapper"])
        anyio.run(lambda: anyio.to_thread.run_sync(lambda: tool("c", "m", format="gif", ctx=Ctx())))
        assert sent == [0.05, 0.75]
    finally:
        s.set_store(None)
