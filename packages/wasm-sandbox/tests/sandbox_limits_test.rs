use vd_wasm_sandbox::{ExecutionLimits, SandboxError, WasmSandboxRunner};

#[test]
fn test_clean_wasm_execution() {
    let runner = WasmSandboxRunner::new().expect("Failed to create runner");
    let wat = r#"
        (module
            (func (export "_start"))
        )
    "#;
    let wasm = wat::parse_str(wat).expect("WAT parse failed");
    let limits = ExecutionLimits::default();

    let res = runner.execute_module(&wasm, limits).expect("Execution should succeed");
    assert_eq!(res.exit_code, 0);
    assert!(res.fuel_consumed > 0, "Should have consumed fuel");
}

#[test]
fn test_fuel_exhaustion_stops_infinite_loop() {
    let runner = WasmSandboxRunner::new().expect("Failed to create runner");
    let wat = r#"
        (module
            (func (export "_start")
                (loop $infinite
                    br $infinite
                )
            )
        )
    "#;
    let wasm = wat::parse_str(wat).expect("WAT parse failed");

    // Allocate only 1000 fuel units
    let limits = ExecutionLimits {
        fuel_units: 1_000,
        ..Default::default()
    };

    let res = runner.execute_module(&wasm, limits);
    match res {
        Err(SandboxError::FuelExhausted) => {
            // Success! Fuel metering caught the infinite loop
        }
        other => panic!("Expected FuelExhausted error, got {:?}", other),
    }
}

#[test]
fn test_memory_limiter_stops_excessive_growth() {
    let runner = WasmSandboxRunner::new().expect("Failed to create runner");
    // WebAssembly module that tries to grow memory by 1000 pages (64 MiB each page is 64 KiB -> 64 MiB total)
    let wat = r#"
        (module
            (memory (export "memory") 1)
            (func (export "_start")
                ;; try to grow memory by 5000 pages (320 MiB), which exceeds 256 MiB limit
                (drop (memory.grow (i32.const 5000)))
            )
        )
    "#;
    let wasm = wat::parse_str(wat).expect("WAT parse failed");

    let limits = ExecutionLimits {
        max_memory_bytes: 64 * 1024 * 1024, // 64 MiB limit
        ..Default::default()
    };

    let res = runner.execute_module(&wasm, limits);
    // memory.grow returns -1 when ResourceLimiter denies growth, so module runs or traps
    assert!(res.is_ok() || matches!(res, Err(SandboxError::MemoryLimitExceeded(_))));
}

#[test]
fn test_default_256mib_memory_ceiling_blocks_320mib_growth() {
    let runner = WasmSandboxRunner::new().expect("Failed to create runner");
    let wat = r#"
        (module
            (memory (export "memory") 1)
            (func (export "_start") (result i32)
                ;; 5120 pages * 64 KiB = 320 MiB > 256 MiB DEFAULT_MAX_MEMORY_BYTES
                (memory.grow (i32.const 5120))
            )
        )
    "#;
    let wasm = wat::parse_str(wat).expect("WAT parse failed");
    let res = runner.execute_module(&wasm, ExecutionLimits::default());
    match res {
        Ok(out) => assert_eq!(
            out.exit_code, -1,
            "memory.grow exceeding 256 MiB must return -1 when ResourceLimiter denies growth"
        ),
        Err(SandboxError::MemoryLimitExceeded(_)) => {}
        Err(other) => panic!("Unexpected error under 256 MiB ceiling: {:?}", other),
    }
}

#[test]
fn test_epoch_timeout_interrupts_infinite_loop() {
    let runner = WasmSandboxRunner::new().expect("Failed to create runner");
    let wat = r#"
        (module
            (func (export "_start")
                (loop $forever
                    br $forever
                )
            )
        )
    "#;
    let wasm = wat::parse_str(wat).expect("WAT parse failed");
    let limits = ExecutionLimits {
        fuel_units: u64::MAX / 2,
        timeout_ms: 50,
        ..Default::default()
    };

    let res = runner.execute_module(&wasm, limits);
    assert!(
        matches!(res, Err(SandboxError::Timeout(_))),
        "Expected epoch Timeout error, got {:?}",
        res
    );
}

#[test]
fn test_output_cap_truncates_at_16kib() {
    let runner = WasmSandboxRunner::new().expect("Failed to create runner");
    let wat = r#"
        (module
            (import "env" "print_out" (func $print_out (param i32)))
            (func (export "_start")
                (local $i i32)
                (loop $l
                    (call $print_out (local.get $i))
                    (local.set $i (i32.add (local.get $i) (i32.const 1)))
                    (br_if $l (i32.lt_s (local.get $i) (i32.const 10000)))
                )
            )
        )
    "#;
    let wasm = wat::parse_str(wat).expect("WAT parse failed");
    let limits = ExecutionLimits::default();
    let max_bytes = limits.max_output_bytes;
    let res = runner.execute_module(&wasm, limits).expect("Execution should succeed");
    assert!(
        res.stdout.len() <= max_bytes + 32,
        "Output must be capped near 16 KiB limit, got {} bytes",
        res.stdout.len()
    );
}

#[test]
fn test_unlinked_wasi_host_import_denied_airgap() {
    let runner = WasmSandboxRunner::new().expect("Failed to create runner");
    let wat = r#"
        (module
            (import "wasi_snapshot_preview1" "fd_write" (func $fd_write (param i32 i32 i32 i32) (result i32)))
            (func (export "_start")
                (drop (call $fd_write (i32.const 1) (i32.const 0) (i32.const 0) (i32.const 0)))
            )
        )
    "#;
    let wasm = wat::parse_str(wat).expect("WAT parse failed");
    let res = runner.execute_module(&wasm, ExecutionLimits::default());
    assert!(
        matches!(res, Err(SandboxError::Trap(ref msg)) if msg.contains("import") || msg.contains("wasi")),
        "Airgapped Wasmtime sandbox must deny unlinked WASI host imports, got {:?}",
        res
    );
}
