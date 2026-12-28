"""Block 6 PR 6e-3: no-fabrication scan passes on clean bundle and catches 1-byte tampering."""
from __future__ import annotations

import json
import pathlib
import sys

from sclass.lifecycle.collectors.digests import digest_bytes
from sclass.lifecycle.collectors.raw import RawArtifactStore
from tools.b6_no_fabrication_scan import scan_bundle


def _make_clean_bundle(tmp_path: pathlib.Path) -> tuple[pathlib.Path, pathlib.Path, str]:
    ev_dir = tmp_path / "evidence"
    store = RawArtifactStore(ev_dir)
    dig = store.store_bytes(b"real pytest output\n")
    raw_map = {"pytest_stdout": dig}
    raw_dig = digest_bytes(json.dumps(raw_map, sort_keys=True).encode("utf-8"))
    state_dig = digest_bytes(b"canonical-event-stream-state")
    bundle = {
        "workspace_id": "ws-t0",
        "authority_mode": "REHEARSAL",
        "event_store_digest": state_dig,
        "replay_digest": state_dig,
        "raw_artifacts": raw_map,
        "raw_artifacts_digest": raw_dig,
    }
    bpath = tmp_path / "bundle.json"
    bpath.write_text(json.dumps(bundle, sort_keys=True), encoding="utf-8")
    return bpath, ev_dir, dig


def test_scan_passes_on_t0_rehearsal(tmp_path: pathlib.Path) -> None:
    bpath, ev_dir, _ = _make_clean_bundle(tmp_path)
    ok, errors = scan_bundle(bpath, ev_dir)
    assert ok is True and errors == []


def test_scan_fails_on_flipped_raw_artifact_byte(tmp_path: pathlib.Path) -> None:
    bpath, ev_dir, dig = _make_clean_bundle(tmp_path)
    fp = ev_dir / dig.split(":", 1)[1]
    data = bytearray(fp.read_bytes())
    data[0] ^= 0x01
    fp.write_bytes(bytes(data))
    ok, errors = scan_bundle(bpath, ev_dir)
    assert ok is False
    assert any("hash mismatch" in e for e in errors)


def test_scan_fails_on_flipped_event_payload_byte(tmp_path: pathlib.Path) -> None:
    bpath, ev_dir, _ = _make_clean_bundle(tmp_path)
    bundle = json.loads(bpath.read_text(encoding="utf-8"))
    # Flip one hex digit in event_store_digest simulating tampered event payload
    orig = bundle["event_store_digest"]
    bundle["event_store_digest"] = orig[:-1] + ("0" if orig[-1] != "0" else "1")
    bpath.write_text(json.dumps(bundle, sort_keys=True), encoding="utf-8")
    ok, errors = scan_bundle(bpath, ev_dir)
    assert ok is False
    assert any("replay_digest != event_store_digest" in e for e in errors)


def test_scan_fails_on_missing_event_store_digest_with_nonzero_events(tmp_path: pathlib.Path) -> None:
    bpath, ev_dir, _ = _make_clean_bundle(tmp_path)
    bundle = json.loads(bpath.read_text(encoding="utf-8"))
    del bundle["event_store_digest"]
    bundle["event_count"] = 12
    bpath.write_text(json.dumps(bundle, sort_keys=True), encoding="utf-8")
    ok, errors = scan_bundle(bpath, ev_dir)
    assert ok is False
    assert any("missing event_store_digest" in e for e in errors)
