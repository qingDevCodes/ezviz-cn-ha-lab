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
    "auth_native_extension_pair", "auth_native_extension_2_1", "auth_native_config", "auth_native_servers_only", "auth_native_fields",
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
    "wake_disabled", "wake_query", "wake_query_ok", "wake_timeout", "wake_transport",
    "wake_denied", "wake_limited", "wake_http", "wake_rejected", "wake_unreachable",
    "wake_schema", "wake_blocked", "dynamic_send_failed", "dynamic_send_partial",
    "dynamic_sent", "dynamic_server_rx", "dynamic_device_rx", "dynamic_filtered",
    "dynamic_decode_failed", "dynamic_setup_reply", "dynamic_address_mismatch",
    "dynamic_session_client_id",  # legacy bridge only
    "dynamic_setup_body_tag",
    "dynamic_body_standalone",
    "dynamic_body_mixed",
    "dynamic_body_duplicate",
    "dynamic_body_wrong_width",
    "dynamic_body_matches_request",
    "dynamic_body_zero",
    "dynamic_body_offline_hint",
    "dynamic_body_unavailable_hint",
    "dynamic_body_reject_hint",
    "dynamic_body_unclassified",
    "dynamic_body_independent_reply",
    "dynamic_body_same_server_repeat",
    "dynamic_body_same_server_control",
    "dynamic_body_same_server_candidate",
    "dynamic_body_no_followup",
    "dynamic_body_candidate_after_match",
    "dynamic_body_device_callback",
    "dynamic_body_ambiguous_match",
    "dynamic_session_key",
    "dynamic_session_info",
    "dynamic_session_device_alt",
    "dynamic_session_stream",
    "dynamic_session_device",
    "dynamic_session_empty_field",
    "dynamic_session_four_byte_field",
    "dynamic_session_unexpected_width",
    "dynamic_session_opaque_present",
    "dynamic_session_duplicate_tag",
    "dynamic_session_only",
    "dynamic_session_mixed",
    "dynamic_session_same_server_repeat",
    "dynamic_session_same_server_setup",
    "dynamic_session_same_server_candidate",
    "dynamic_session_same_server_relay",
    "dynamic_session_same_server_other",
    "dynamic_session_different_server",
    "dynamic_session_no_same_server_followup",
    "dynamic_session_then_device_callback",
    "dynamic_setup_no_attrs",
    "dynamic_setup_terminator",
    "dynamic_setup_end_only",
    "dynamic_setup_other_attrs",
    "dynamic_setup_container_absent",
    "dynamic_setup_multiple_containers",
    "dynamic_setup_top_endpoint",
    "dynamic_setup_malformed",
    "dynamic_setup_endpoint_absent",
    "dynamic_setup_endpoint_invalid",
    "dynamic_setup_ambiguous",
    "dynamic_setup_endpoint_cstring",
    "dynamic_setup_offline_hint",
    "dynamic_setup_unavailable_hint",
    "dynamic_setup_reject_hint",
    "dynamic_setup_data_field",
    "dynamic_setup_session_field",
    "dynamic_setup_stream_field",
    "dynamic_setup_unknown_field",
    "dynamic_setup_multiple_fields",
    "dynamic_setup_empty", "dynamic_endpoint_field", "dynamic_read_failed", "dynamic_peer_mismatch",
    "dynamic_no_accepted_rx", "dynamic_no_candidate", "dynamic_peer_invalid",
    "dynamic_cancelled", "dynamic_media_wait", "dynamic_media_timeout",
    "connection_section_missing", "connection_target_missing", "connection_shape",
    "connection_ambiguous", "connection_local_only", "connection_address_missing",
    "connection_address_invalid", "connection_port_missing", "connection_port_zero",
    "connection_port_invalid",
)}


# Only exact, precomputed lines are retained, even if the child emits arbitrary text.
_CONFIG = "meta data secret serverInfos resultCode resultDes code message status success error result config p2p p2pConfig serverInfo servers version timestamp other"
_META = "code message moreInfo status success error timestamp version other"
_SECRET = "data version saltIndex other"
SHAPES = {
    f"cb1/shape/{scope}/{name}/{kind}".encode(): (scope, name, kind)
    for scope, names in (("root", _CONFIG), ("data", _CONFIG), ("meta", _META),
                         ("data.meta", _META), ("secret", _SECRET), ("data.secret", _SECRET))
    for name in names.split()
    for kind in ("object", "array", "string", "number", "boolean", "null")
}
BRANCHES = {f"cb1/shape/branch/{b}".encode(): b
            for b in ("native_root", "native_meta", "wrapper", "inner")}


_COUNTS = {str(i).encode(): i for i in range(65)}
_COUNTS[b"65plus"] = "65+"
_ROOT_REASONS = {r.encode(): r for r in (
    "extra_count", "missing_meta", "missing_secret", "missing_servers",
    "name_format", "name_reserved", "not_null")}


def _root_detail(lines):
    # Return only complete and unambiguous sets of predeclared labels.
    def one(prefix, choices):
        values = {line[len(prefix):] for line in lines if line.startswith(prefix)}
        return choices.get(values.pop()) if len(values) == 1 else None

    root = one(b"cb1/shape/count/root/", _COUNTS)
    secret = one(b"cb1/shape/count/secret/", {**_COUNTS, b"unknown": "unknown"})
    reason = one(b"cb1/shape/reject/", _ROOT_REASONS)
    if root and secret is not None and reason and ((root not in (1, 2)) == (reason == "extra_count")):
        return root, secret, reason
    return ()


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

    registration_fields: tuple = ()
    registration_branch: str = ""
    root_detail: tuple = ()

    def child_output(self, data):
        self.root_detail = ()
        self.registration_fields = ()
        self.registration_branch = ""
        if isinstance(data, bytes):
            self.stages = tuple(dict.fromkeys(
                MARKERS[line] for line in data.splitlines() if line in MARKERS))
            if self.stages[-1:] == ("auth_registration_extra",):
                lines = data.splitlines()
                branches = {BRANCHES[line] for line in lines if line in BRANCHES}
                if len(branches) == 1:
                    self.registration_branch = branches.pop()
                    if self.registration_branch == "native_root":
                        self.root_detail = _root_detail(lines)
                    self.registration_fields = tuple(sorted({SHAPES[line] for line in lines
                                                             if line in SHAPES}))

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
        report = dict(result=result, stop=state, stages=list(self.stages),
                    codec=self.codec, units=self.units, packets=self.packets,
                    frames=self.frames, displayed=self.displayed, elapsed_ms=self.elapsed_ms,
                    forced_stop=self.forced_stop, cleanup_failed=self.cleanup_failed)
        if self.registration_branch:
            report["registration_branch"] = self.registration_branch
            report["registration_fields"] = [
                dict(scope=s, name=n, type=t) for s, n, t in self.registration_fields]
        if self.root_detail:
            root, secret, reason = self.root_detail
            report["registration_extra_counts"] = {"root": root, "secret": secret}
            report["registration_rejection"] = reason
        return report
