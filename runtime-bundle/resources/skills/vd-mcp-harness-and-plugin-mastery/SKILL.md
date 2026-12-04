---
name: vd-mcp-harness-and-plugin-mastery
title: Vajra-Dhīr Live MCP v2, Reverse-RPC UI & 2-Tier Plugin Mastery
description: Operate Vajra-Dhīr's 12 canonical HW verbs, 4 live UI Reverse-RPC verbs, Deferred Tool Search, Wasmtime 51 Code Mode, and 2-tier capability-gated MCP App plugins seamlessly.
license: Apache-2.0
tags: [mcp, plugins, reverse-rpc, ui-control, wasmtime, defer-loading, acp]
version: 1.0.0
---

# Live MCP v2, Reverse-RPC UI & Plugin Mastery

## 1. Canonical 12 + 4 Verb Contract
- **Hardware Domain (12):** `hw_discover`, `hw_inspect`, `hw_patch`, `hw_lock`, `hw_compile`, `hw_verify`, `hw_simulate`, `hw_layout`, `hw_signoff`, `hw_firmware`, `hw_export`, `hw_diff`.
- **Live GUI Bridge (`/ws/ui-control`, 4):** `ui_get_state`, `ui_navigate`, `ui_capture_viewport`, `ui_execute_command` — keep GUI panes synchronized bidirectionally on every patch.
- **Deferred Tool Search:** Use `hw_discover` to discover capability-gated plugin tools (`defer_loading: true`) on demand without bloating context.

## 2. Fail-Closed Plugin Confinement
- Plugins run strictly with `granted = requested intersect policy_granted` (never `net.external` in `NDA_AIRGAPPED`); UI panels render isolated via SEP-1865 `ui://<plugin>/<panel>` (`text/html;profile=mcp-app`) in sandboxed iframes.
