"""Local summaries only. Never store child output, media, identifiers or exceptions."""
from dataclasses import dataclass
from time import monotonic


MARKERS = {("cb1/" + stage).encode(): stage for stage in (
    "request", "offline_build", "session_format", "device_lookup",
    "stream_authorization", "session_create", "session_start", "waiting_video",
    "video_read", "invalid_video",
    "auth_request", "auth_transport", "auth_timeout", "auth_redirect",
    "auth_denied", "auth_route", "auth_limited", "auth_service", "auth_http",
    "auth_body", "auth_json", "auth_schema", "auth_rejected", "auth_meta_only",
    "auth_payload", "auth_response", "auth_device_check", "auth_server_check",
    "auth_native_config", "auth_native_servers_only", "auth_native_fields",
    "auth_native_format", "auth_native_servers",
    "auth_registration_ok", "auth_config_top", "auth_config_nested",
    "auth_config_no_status", "auth_registration_extra", "auth_registration_shape",
    "auth_registration_empty", "auth_conflict",
    "auth_playback_check", "auth_original", "auth_registration_v3",
    "auth_not_found", "auth_method_not_allowed", "auth_route_blocked",
    "auth_registration_only", "auth_registration_schema",
    "lookup_request", "lookup_transport", "lookup_denied", "lookup_http",
    "lookup_body", "lookup_json", "lookup_rejected", "lookup_schema",
    "lookup_target", "lookup_p2p", "lookup_auth_metadata", "lookup_connection",
    "lookup_ready", "dynamic_required", "dynamic_wait", "dynamic_announced",
    "dynamic_peer", "dynamic_timeout",
    "connection_section_missing", "connection_target_missing", "connection_shape",
    "connection_ambiguous", "connection_local_only", "connection_address_missing",
    "connection_address_invalid", "connection_port_missing", "connection_port_zero",
    "connection_port_invalid",
)}


@dataclass
class Diagnostics:
    phase: str = "idle"
    error: str = ""
    stages: tuple = ()
    codec: str = ""
    units: int = 0
    packets: int = 0
    frames: int = 0
    displayed: int = 0
    elapsed_ms: int = 0
    forced_stop: bool = False
    cleanup_failed: bool = False

    def child_output(self, data):
        if isinstance(data, bytes):
            self.stages = tuple(dict.fromkeys(
                MARKERS[line] for line in data.splitlines() if line in MARKERS))

    def finish(self, start):
        self.elapsed_ms = int((monotonic() - start) * 1000)

    def report(self, state):
        if state not in {"idle", "failed", "first_frame_timeout", "stalled",
                         "limit", "release_failed", "playing", "starting"}:
            state = "unknown"
        if self.error:
            result = self.error
        elif self.displayed:
            result = "frames_delivered"
        elif self.frames:
            result = "decoded_not_displayed"
        elif self.packets:
            result = "packets_no_frame"
        elif self.units:
            result = "units_no_packet"
        elif self.phase in ("idle", "import", "spawn", "handoff"):
            result = self.phase
        elif self.stages:
            result = self.stages[-1]
        else:
            result = "no_bridge_evidence"
        return dict(result=result, stop=state, stages=list(self.stages),
                    codec=self.codec, units=self.units, packets=self.packets,
                    frames=self.frames, displayed=self.displayed, elapsed_ms=self.elapsed_ms,
                    forced_stop=self.forced_stop, cleanup_failed=self.cleanup_failed)
