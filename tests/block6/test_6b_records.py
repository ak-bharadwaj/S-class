"""PR 6b-5 test: verify Block 6 records under records_b6/ and empty tracked registry."""
from __future__ import annotations

import json
import pathlib

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
RECORDS_B6_DIR = REPO_ROOT / "product" / "qualification" / "records_b6"
REGISTRY_PATH = REPO_ROOT / "product" / "qualification" / "qualified_adapters.json"
FACTS_MANIFEST = REPO_ROOT / "product" / "qualification" / "facts" / "manifest.json"


def test_records_verify_schema_and_qualified_adapters_remains_empty() -> None:
    from sclass.qualification.record_generator import verify_qualification_record

    assert json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))["adapters"] == {}
    manifest = json.loads(FACTS_MANIFEST.read_text(encoding="utf-8"))
    for row in manifest["engines"]:
        rec_path = RECORDS_B6_DIR / f"{row['engine']}.json"
        assert rec_path.is_file(), f"missing {rec_path}"
        rec = json.loads(rec_path.read_text(encoding="utf-8"))
        ok, detail = verify_qualification_record(rec)
        assert ok is True, f"{row['engine']}: {detail}"
        assert rec["reviewer_reference"] == "UNVERIFIED"
