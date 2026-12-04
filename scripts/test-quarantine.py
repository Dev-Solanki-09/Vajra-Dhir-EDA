# scripts/test-quarantine.py
import tomllib
import os
import sys

def test_quarantine():
    with open("Cargo.toml", "rb") as f:
        cargo = tomllib.load(f)
    members = cargo.get("workspace", {}).get("members", [])
    
    # Milestone 2/3 packages must be isolated or gated
    docker_path = os.path.join("docker", "docker-compose.workers.yml")
    assert os.path.exists(docker_path), f"docker-compose.workers.yml must be located in docker/ directory (found: {os.path.exists(docker_path)})"
    
    with open(docker_path, "r", encoding="utf-8") as f:
        content = f.read()
    assert "runtime: runsc" in content, "docker-compose.workers.yml must enforce gVisor (runtime: runsc)"
    assert "pack-2a-pcb-physics" in content, "Worker pack must match contract enum (pack-2a-pcb-physics)"
    assert "pack-2b-virtual-hil" in content, "Worker pack must match contract enum (pack-2b-virtual-hil)"
    assert "pack-2c-silicon-ic" in content, "Worker pack must match contract enum (pack-2c-silicon-ic)"

    sys.path.insert(0, os.path.abspath(os.path.join("packages", "vd-daemon", "src")))
    from process_sandbox import Ring2IsolationError, verify_ring2_isolation

    # Windows/macOS must fail closed when requiring gVisor or when no container runtime exists
    for bad_case in (
        dict(host_os="windows", has_container_runtime=False, has_gvisor_runsc=False, require_gvisor=False),
        dict(host_os="darwin", has_container_runtime=True, has_gvisor_runsc=False, require_gvisor=True),
        dict(host_os="linux", network_mode="bridge", has_container_runtime=True, has_gvisor_runsc=True),
    ):
        try:
            verify_ring2_isolation(**bad_case)
            raise AssertionError(f"Expected Ring2IsolationError for {bad_case}")
        except Ring2IsolationError:
            pass

    ok_win = verify_ring2_isolation(host_os="windows", has_container_runtime=True, has_gvisor_runsc=False, require_gvisor=False)
    assert ok_win["backend"] == "vm_backed_oci_none"
    assert ok_win["gvisor_runsc"] is False

    print("PASS: Quarantine, container location, and fail-closed Ring-2 isolation verified.")

if __name__ == "__main__":
    test_quarantine()
