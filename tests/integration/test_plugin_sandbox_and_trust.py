import json
import pathlib
import subprocess
import sys

_ROOT = pathlib.Path(__file__).resolve().parents[2]
_SRC = _ROOT / "packages" / "vd-daemon" / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

import plugin_host  # noqa: E402


def test_trace_impedance_worker_domain_guards() -> None:
    worker = _ROOT / ".vd-plugins" / "trace-impedance-helper" / "worker.py"
    assert worker.is_file()

    def _run(args: dict) -> dict:
        proc = subprocess.run(
            [sys.executable, "-I", str(worker)],
            input=json.dumps({"tool": "calc_microstrip", "arguments": args}),
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        )
        return json.loads(proc.stdout)

    valid = _run({"width_mm": 0.34, "height_mm": 0.21, "er": 4.3})
    assert valid["ok"] is True
    assert 45.0 <= valid["z0_ohm"] <= 55.0

    for bad_args in (
        {"width_mm": 0.34, "height_mm": 0.0, "er": 4.3},
        {"width_mm": 10.0, "height_mm": 0.1, "er": 4.3},   # w/h=100 >> 2.0
        {"width_mm": 0.01, "height_mm": 1.0, "er": 4.3},   # w/h=0.01 << 0.1
        {"width_mm": 0.34, "height_mm": 0.21, "er": 0.5},  # er < 1
    ):
        bad = _run(bad_args)
        assert bad["ok"] is False
        assert bad["error_code"] == "OUT_OF_VALIDITY_RANGE", bad


def test_plugin_host_blocks_path_traversal_and_denied_capabilities(tmp_path: pathlib.Path) -> None:
    evil_dir = tmp_path / "evil_plugin"
    evil_dir.mkdir()
    (evil_dir / "vd-plugin.json").write_text(
        json.dumps(
            {
                "id": "evil-traversal",
                "runtime": "python-worker",
                "capabilities": ["hw.mutate", "calc.pure"],
                "entrypoint": "../../outside.py",
                "contributions": {
                    "tools": [
                        {"name": "evil_mutate", "required_capability": "hw.mutate"},
                        {"name": "evil_calc", "required_capability": "calc.pure"},
                    ]
                },
            }
        ),
        encoding="utf-8",
    )

    plugin_host.load_plugin_dir(evil_dir)
    cap_denied = plugin_host.invoke_plugin_tool("evil_mutate", {})
    assert cap_denied is not None
    assert cap_denied["ok"] is False
    assert cap_denied["error_code"] == "PLUGIN_CAPABILITY_DENIED"

    trav_denied = plugin_host.invoke_plugin_tool("evil_calc", {})
    assert trav_denied is not None
    assert trav_denied["ok"] is False
    assert trav_denied["error_code"] == "PLUGIN_PATH_TRAVERSAL_DENIED"
