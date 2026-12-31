//! Per-window/event coalescing `emit_to` throttler capped at 30 FPS (33_333 us).
//! Ensures high-frequency drag/telemetry streams never starve the WebView IPC
//! while trailing `flush_due` guarantees the final payload is never lost.

use std::collections::BTreeMap;

/// Exact microsecond frame interval for 30 FPS (1_000_000 / 30 = 33_333 us).
pub const DEFAULT_30_FPS_INTERVAL_US: u64 = 33_333;

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum EmitDecision<T> {
    EmitNow {
        window_label: String,
        event: String,
        payload: T,
    },
    Coalesced,
}

#[derive(Debug, Clone)]
struct ChannelSlot<T> {
    last_emit_us: u64,
    pending: Option<T>,
}

#[derive(Debug, Clone)]
pub struct EmitThrottle<T> {
    min_interval_us: u64,
    slots: BTreeMap<(String, String), ChannelSlot<T>>,
    coalesced_drops: u64,
    emitted_count: u64,
}

impl<T> EmitThrottle<T> {
    /// Creates a throttler for `max_fps` (`1..=240`). Returns `None` for invalid FPS.
    pub fn with_max_fps(max_fps: u32) -> Option<Self> {
        if max_fps == 0 || max_fps > 240 {
            return None;
        }
        Some(Self {
            min_interval_us: 1_000_000_u64 / (max_fps as u64),
            slots: BTreeMap::new(),
            coalesced_drops: 0,
            emitted_count: 0,
        })
    }

    pub fn fps_30() -> Self {
        Self {
            min_interval_us: DEFAULT_30_FPS_INTERVAL_US,
            slots: BTreeMap::new(),
            coalesced_drops: 0,
            emitted_count: 0,
        }
    }

    pub fn min_interval_us(&self) -> u64 {
        self.min_interval_us
    }

    pub fn emitted_count(&self) -> u64 {
        self.emitted_count
    }

    pub fn coalesced_drops(&self) -> u64 {
        self.coalesced_drops
    }

    /// Submits an event for `(window_label, event)` at monotonic timestamp `now_us`.
    /// Empty window or event names are rejected with `None`.
    pub fn submit(
        &mut self,
        window_label: &str,
        event: &str,
        payload: T,
        now_us: u64,
    ) -> Option<EmitDecision<T>> {
        let win = window_label.trim();
        let ev = event.trim();
        if win.is_empty() || ev.is_empty() {
            return None;
        }
        let key = (win.to_string(), ev.to_string());
        match self.slots.get_mut(&key) {
            None => {
                self.slots.insert(
                    key,
                    ChannelSlot {
                        last_emit_us: now_us,
                        pending: None,
                    },
                );
                self.emitted_count += 1;
                Some(EmitDecision::EmitNow {
                    window_label: win.to_string(),
                    event: ev.to_string(),
                    payload,
                })
            }
            Some(slot) => {
                let elapsed = now_us.saturating_sub(slot.last_emit_us);
                if elapsed >= self.min_interval_us {
                    slot.last_emit_us = now_us;
                    slot.pending = None;
                    self.emitted_count += 1;
                    Some(EmitDecision::EmitNow {
                        window_label: win.to_string(),
                        event: ev.to_string(),
                        payload,
                    })
                } else {
                    if slot.pending.is_some() {
                        self.coalesced_drops += 1;
                    }
                    slot.pending = Some(payload);
                    Some(EmitDecision::Coalesced)
                }
            }
        }
    }

    /// Emits all pending coalesced trailing payloads whose frame interval has elapsed.
    pub fn flush_due(&mut self, now_us: u64) -> Vec<(String, String, T)> {
        let mut due = Vec::new();
        for ((win, ev), slot) in &mut self.slots {
            if now_us.saturating_sub(slot.last_emit_us) >= self.min_interval_us
                && let Some(payload) = slot.pending.take()
            {
                slot.last_emit_us = now_us;
                self.emitted_count += 1;
                due.push((win.clone(), ev.clone(), payload));
            }
        }
        due
    }
}
