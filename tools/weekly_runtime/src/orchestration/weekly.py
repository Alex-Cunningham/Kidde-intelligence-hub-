"""Restartable, fail-closed weekly orchestration over existing source workflows."""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import tempfile
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from src.processing.weekly_contract import WeeklySourceProcessingContract


SCHEMA_VERSION = "1.0.0"
PROCESSOR_BINDING_VERSION = "1.1.0"
SOURCE_STAGES = (
    "target_preparation", "browser_collection", "evidence_import",
    "review_transformation", "identity_resolution", "review_preflight",
    "review_persistence", "live_id_v2_rebuild", "v2_preflight",
    "v2_persistence", "postflight_idempotency",
)
GLOBAL_STAGES = ("serving_validation", "power_bi_readiness", "run_summary")
WRITE_STAGES = {"review_persistence", "v2_persistence"}
HUMAN_STAGES = {"browser_collection"}
RETRYABLE_EXCEPTIONS = {"transient_network", "service_timeout", "rate_limited"}
NO_RETRY_EXCEPTIONS = {
    "captcha", "access_challenge", "authentication_required", "access_denied",
    "hash_mismatch", "identity_conflict", "natural_key_conflict", "schema_drift",
    "lineage_failure", "orphan_record", "approval_required", "scope_violation",
}


class WeeklyOrchestrationError(RuntimeError):
    pass


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def canonical_sha256(payload: Any) -> str:
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class WeeklyOrchestrator:
    def __init__(self, root: Path):
        self.root = root.resolve()

    def start(self, spec_path: Path, run_root: Path | None = None) -> Path:
        spec = json.loads(spec_path.read_text(encoding="utf-8"))
        self._validate_spec(spec)
        run_id = str(spec["run_id"])
        directory = (run_root or self.root / "data/weekly_runs" / run_id).resolve()
        state_path = directory / "state.json"
        if state_path.exists():
            existing = self.load(state_path)
            if existing["spec_sha256"] != canonical_sha256(spec):
                raise WeeklyOrchestrationError("run_id already exists with a different immutable spec")
            return state_path
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "browser_tasks").mkdir(exist_ok=True)
        locked_spec_path = directory / "run_spec.json"
        self._atomic_json(locked_spec_path, spec)
        state: dict[str, Any] = {
            "schema_version": SCHEMA_VERSION,
            "run_id": run_id,
            "week_of": spec["week_of"],
            "created_at": utc_now(), "updated_at": utc_now(),
            "status": "active", "spec_path": str(locked_spec_path),
            "spec_sha256": canonical_sha256(spec), "writes_enabled": False,
            "sources": {}, "global_stages": {}, "exceptions": [], "events": [],
            "freshness": {"maximum_age_days": int(spec.get("maximum_freshness_days", 9))},
            "retry_policy": {
                "automatic_retries": False,
                "maximum_attempts": int(spec.get("retry_policy", {}).get("maximum_attempts", 3)),
                "backoff_seconds": spec.get("retry_policy", {}).get("backoff_seconds", [60, 300, 900]),
                "retryable_only": sorted(RETRYABLE_EXCEPTIONS),
            },
        }
        for source_spec in spec["sources"]:
            source_key = source_spec["source_key"]
            manifest = self._resolve(source_spec["target_manifest"])
            manifest_payload = json.loads(manifest.read_text(encoding="utf-8"))
            targets = manifest_payload.get("targets", [])
            if not isinstance(targets, list) or not targets:
                raise WeeklyOrchestrationError(f"{source_key}: target manifest has no targets")
            target_ids = [str(row[source_spec["target_id_field"]]) for row in targets]
            if len(target_ids) != len(set(target_ids)):
                raise WeeklyOrchestrationError(f"{source_key}: duplicate target identities")
            maximum = source_spec["limits"]
            if len(targets) > int(maximum["max_targets"]):
                raise WeeklyOrchestrationError(f"{source_key}: target count exceeds authorization")
            stages = {}
            for stage in SOURCE_STAGES:
                mode = "browser" if stage in HUMAN_STAGES else (
                    "approval_gated" if stage in WRITE_STAGES else "automatic"
                )
                stages[stage] = {
                    "mode": mode, "status": "pending", "attempts": 0,
                    "command": source_spec.get("commands", {}).get(stage),
                    "artifacts": [], "metrics": {}, "started_at": None,
                    "completed_at": None, "authorization_sha256": None,
                }
            stages["target_preparation"].update({
                "status": "completed", "completed_at": utc_now(),
                "artifacts": [{"path": str(manifest), "sha256": sha256_file(manifest)}],
                "metrics": {"targets": len(targets)},
            })
            stages["browser_collection"]["status"] = "waiting_human"
            source_state = {
                "source_key": source_key, "display_name": source_spec["display_name"],
                "browser_required": bool(source_spec.get("browser_required", True)),
                "target_manifest": str(manifest), "target_manifest_sha256": sha256_file(manifest),
                "target_count": len(targets), "target_ids": target_ids,
                "capture_root": source_spec["capture_root"], "limits": maximum,
                "collection_policy": source_spec.get("collection_policy", {}),
                "stages": stages, "metrics": {}, "exceptions": [],
            }
            state["sources"][source_key] = source_state
            prompt = self._browser_prompt(state, source_spec, source_state)
            prompt_path = directory / "browser_tasks" / f"{source_key}.md"
            prompt_path.write_text(prompt, encoding="utf-8")
            stages["browser_collection"]["artifacts"] = [
                {"path": str(prompt_path), "sha256": sha256_file(prompt_path)}
            ]
        for stage in GLOBAL_STAGES:
            state["global_stages"][stage] = {
                "mode": "automatic", "status": "pending", "attempts": 0,
                "command": spec.get("global_commands", {}).get(stage), "artifacts": [],
                "metrics": {}, "started_at": None, "completed_at": None,
            }
        self._event(state, "run_started", details={"sources": sorted(state["sources"])})
        self._save(state_path, state)
        self.write_summary(state_path)
        return state_path

    def load(self, state_path: Path) -> dict[str, Any]:
        state = json.loads(state_path.read_text(encoding="utf-8"))
        if state.get("schema_version") != SCHEMA_VERSION:
            raise WeeklyOrchestrationError("unsupported weekly run-state schema")
        return state

    def bind_processors(self, state_path: Path) -> dict[str, Any]:
        state_path = state_path.resolve()
        state = self.load(state_path)
        already_bound = True
        for source in state["sources"].values():
            binding = source.get("processing_contract") or {}
            contract_path = Path(str(binding.get("path") or ""))
            prompt_path = Path(source["stages"]["browser_collection"]["artifacts"][0]["path"])
            if (binding.get("binding_version") != PROCESSOR_BINDING_VERSION
                    or not contract_path.is_file() or binding.get("sha256") != sha256_file(contract_path)
                    or not prompt_path.is_file()
                    or source["stages"]["browser_collection"]["artifacts"][0].get("sha256") != sha256_file(prompt_path)
                    or "## Required weekly handoff contract" not in prompt_path.read_text(encoding="utf-8")):
                already_bound = False
                break
        if already_bound:
            return state
        adapter = {
            "walmart_us": ("Walmart", "walmart-review-source", "2.0.0", None, "walmart-weekly-capture-v1"),
            "home_depot_us": ("Home Depot US", "home-depot-us-reviews", "1.0.0", "home_depot_us:synthetic:v1", "home-depot-weekly-capture-v1"),
            "lowes_us": ("Lowe's", "lowes-reviews", "1.0.0", "lowes_us:synthetic:v1", "lowes-weekly-capture-v1"),
        }
        outputs = state_path.parent / "outputs"
        contracts = state_path.parent / "processing_contracts"
        contracts.mkdir(exist_ok=True); outputs.mkdir(exist_ok=True)
        for source_key, source in state["sources"].items():
            if source_key not in adapter:
                raise WeeklyOrchestrationError(f"no approved weekly processor for {source_key}")
            manifest_path = Path(source["target_manifest"])
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            content_sha = str(manifest.get("content_sha256") or "")
            baselines = [row.get("resume", {}).get("baseline_sha256") for row in manifest["targets"]]
            baseline_count = sum(int(row.get("resume", {}).get("known_review_count", 0)) for row in manifest["targets"])
            baseline_sha = canonical_sha256({"target_baselines": baselines})
            source_name, adapter_key, parser_version, namespace, evidence_schema = adapter[source_key]
            source_output = outputs / source_key
            capture = Path(source["capture_root"])
            contract = WeeklySourceProcessingContract(
                schema_version="1.0.0", run_id=state["run_id"], source_key=source_key,
                source_name=source_name,
                batch_key=f"{source_key}-{state['run_id']}",
                batch_name=f"{source['display_name']} Weekly {state['run_id']}",
                target_manifest_path=str(manifest_path), target_manifest_sha256=source["target_manifest_sha256"],
                target_manifest_content_sha256=content_sha, capture_root=str(capture),
                collection_report_path=str(capture / "collection_report.json"),
                checkpoint_path=str(capture / "data/checkpoints" / f"{source_key}_{state['run_id']}.json"),
                raw_evidence_root=str(capture / "data/raw" / source_key / state["run_id"]),
                governed_evidence_root=str(state_path.parent / "evidence" / source_key),
                governed_batch_path=str(source_output / "governed_review_batch.json"),
                transformation_report_path=str(source_output / "transformation_report.json"),
                intelligence_output_path=str(source_output / "intelligence.json"),
                persistence_preflight_path=str(source_output / "review_persistence_preflight.json"),
                review_authorization_path=str(source_output / "review_authorization.json"),
                v2_authorization_path=str(source_output / "v2_authorization.json"),
                power_bi_handoff_path=str(state_path.parent / "power_bi_handoff.json"),
                adapter_key=adapter_key, parser_version=parser_version,
                evidence_schema_version=evidence_schema, synthetic_review_namespace=namespace,
                target_count=source["target_count"],
                max_pages_per_target=int(source["limits"]["max_pages_per_target"]),
                max_pages=int(source["limits"]["max_pages"]),
                max_raw_reviews=int(source["limits"]["max_raw_reviews"]),
                previous_review_identity_count=baseline_count,
                previous_review_baseline_sha256=baseline_sha,
            )
            contract_payload = contract.to_dict()
            contract_payload["contract_sha256"] = canonical_sha256(contract_payload)
            contract_path = contracts / f"{source_key}.json"
            self._atomic_json(contract_path, contract_payload)
            source["processing_contract"] = {
                "path": str(contract_path), "sha256": sha256_file(contract_path),
                "contract_sha256": contract_payload["contract_sha256"],
                "binding_version": PROCESSOR_BINDING_VERSION,
            }
            source["stages"]["evidence_import"]["command"] = [
                "python", "scripts/process_weekly_source.py", "--contract", str(contract_path)
            ]
            source["stages"]["review_preflight"]["command"] = [
                "python", "scripts/preflight_weekly_source.py", "--contract", str(contract_path)
            ]
            source["stages"]["review_persistence"]["command"] = [
                "python", "scripts/ingest_review_evidence.py", "--file",
                contract.governed_batch_path, "--listing-manifest", contract.target_manifest_path, "--write-db",
            ]
            source["stages"]["v2_persistence"]["command"] = [
                "python", "scripts/persist_weekly_v2.py", "--manifest",
                str(source_output / "v2_persistence_manifest.json"), "--authorization-lock",
                contract.v2_authorization_path, "--persist-v2",
            ]
            prompt_path = Path(source["stages"]["browser_collection"]["artifacts"][0]["path"])
            prompt = prompt_path.read_text(encoding="utf-8")
            binding = f"""
## Required weekly handoff contract

Processing contract: `{contract_path}`  
Contract file SHA-256: `{sha256_file(contract_path)}`  
Governed contract SHA-256: `{contract_payload['contract_sha256']}`  
Evidence schema: `{evidence_schema}`  
Batch key: `{contract.batch_key}`  
Collection report: `{contract.collection_report_path}`  
Checkpoint: `{contract.checkpoint_path}`  
Raw evidence root: `{contract.raw_evidence_root}`

The collection report and checkpoint must reproduce the run ID, source key, batch key, manifest file/content hashes, exact target ownership, evidence paths/hashes, page counts, raw-row counts, audit-only evidence classification, and restart totals. Set `validation_passed: true` only after every active evidence file is hash-verified and completed checkpoint pages are reused with zero refetches.
"""
            marker = "## Required weekly handoff contract"
            prompt = prompt.split(marker)[0].rstrip() + "\n\n" + binding.lstrip()
            prompt_path.write_text(prompt, encoding="utf-8")
            source["stages"]["browser_collection"]["artifacts"][0]["sha256"] = sha256_file(prompt_path)
        self._event(state, "weekly_processors_bound", details={"sources": sorted(state["sources"])})
        self._save(state_path, state); self.write_summary(state_path)
        return state

    def record_browser(self, state_path: Path, source_key: str, report_path: Path,
                       checkpoint_path: Path) -> dict[str, Any]:
        state = self.load(state_path)
        source = self._source(state, source_key)
        report = json.loads(report_path.read_text(encoding="utf-8"))
        checkpoint = json.loads(checkpoint_path.read_text(encoding="utf-8"))
        stage = source["stages"]["browser_collection"]
        if stage["status"] == "completed":
            known = {row["sha256"] for row in stage["artifacts"]}
            if sha256_file(report_path) in known and sha256_file(checkpoint_path) in known:
                return state
            raise WeeklyOrchestrationError(f"{source_key}: completed browser evidence cannot be replaced")
        metrics = self._browser_metrics(report)
        limits = source["limits"]
        if metrics["targets_attempted"] > source["target_count"]:
            return self._block(state_path, state, source, "scope_violation", "browser attempted unauthorized targets")
        if metrics["pages_captured"] > int(limits["max_pages"]):
            return self._block(state_path, state, source, "scope_violation", "browser exceeded page limit")
        if metrics["raw_reviews"] > int(limits["max_raw_reviews"]):
            return self._block(state_path, state, source, "scope_violation", "browser exceeded review limit")
        classification = self.classify_failure(str(report.get("stop_reason") or report.get("error") or ""))
        if classification in NO_RETRY_EXCEPTIONS:
            return self._block(state_path, state, source, classification, "browser stopped on a non-retryable condition")
        stage["attempts"] += 1
        stage["metrics"] = metrics
        stage["artifacts"] = [
            {"path": str(report_path.resolve()), "sha256": sha256_file(report_path)},
            {"path": str(checkpoint_path.resolve()), "sha256": sha256_file(checkpoint_path)},
        ]
        source["metrics"].update(metrics)
        if metrics["targets_completed"] == source["target_count"]:
            binding = source.get("processing_contract")
            if binding:
                from src.processing.weekly_source import load_contract, validate_weekly_capture
                contract = load_contract(Path(binding["path"]))
                expected_report = contract.report_path.resolve()
                expected_checkpoint = contract.checkpoint.resolve()
                if report_path.resolve() != expected_report or checkpoint_path.resolve() != expected_checkpoint:
                    raise WeeklyOrchestrationError(
                        f"{source_key}: browser artifacts do not match the bound Work handoff paths"
                    )
                verified = validate_weekly_capture(contract)
                stage["metrics"].update(verified)
            stage["status"] = "completed"; stage["completed_at"] = utc_now()
            source["stages"]["evidence_import"]["status"] = "ready"
            self._event(state, "browser_completed", source_key, metrics)
        else:
            stage["status"] = "waiting_human"
            if classification in RETRYABLE_EXCEPTIONS:
                self._add_exception(
                    state, source, classification, "browser_collection",
                    "resume deliberately from the last persisted checkpoint",
                )
            self._event(state, "browser_partial_checkpoint", source_key, metrics)
        self._save(state_path, state); self.write_summary(state_path)
        return state

    def process_source(self, state_path: Path, source_key: str) -> dict[str, Any]:
        """Run the bound offline processor and register its three deterministic stages."""
        state = self.load(state_path); source = self._source(state, source_key)
        if source["stages"]["browser_collection"]["status"] != "completed":
            raise WeeklyOrchestrationError(f"{source_key}: browser collection is not complete")
        if source.get("partial_resume"):
            if source["partial_resume"].get("status") != "SOURCE_COMPLETE":
                raise WeeklyOrchestrationError(f"{source_key}: partial targets are still outstanding")
            from src.processing.weekly_source import load_contract
            from src.weekly_agents.governance import review_source
            qa_contract = load_contract(Path(source["processing_contract"]["path"]))
            qa = review_source(qa_contract, governed_variant_rejection=True)
            if qa["decision_code"] != "GO":
                raise WeeklyOrchestrationError(f"{source_key}: full-source QA is not GO")
        binding = source.get("processing_contract")
        if not binding:
            raise WeeklyOrchestrationError(f"{source_key}: processor contract is not bound")
        if sha256_file(Path(binding["path"])) != binding["sha256"]:
            raise WeeklyOrchestrationError(f"{source_key}: processing contract file changed")
        from src.processing.weekly_source import load_contract, process_weekly_source
        contract = load_contract(Path(binding["path"]))
        try:
            result = process_weekly_source(Path(binding["path"]))
        except (OSError, ValueError, RuntimeError) as exc:
            raise WeeklyOrchestrationError(f"{source_key}: weekly processing failed closed: {exc}") from exc
        artifacts = [
            {"path": path, "sha256": digest}
            for path, digest in sorted(result["output_hashes"].items())
        ]
        metrics = self._result_metrics(result)
        for stage_name in ("evidence_import", "review_transformation", "identity_resolution"):
            stage = source["stages"][stage_name]
            if stage["status"] == "completed":
                known = {(row["path"], row["sha256"]) for row in stage["artifacts"]}
                if known == {(row["path"], row["sha256"]) for row in artifacts}:
                    continue
                raise WeeklyOrchestrationError(f"{source_key}: immutable {stage_name} outputs changed")
            stage.update({"status": "completed", "completed_at": utc_now(), "attempts": stage["attempts"] + 1,
                          "artifacts": artifacts, "metrics": metrics})
        source["metrics"].update(metrics)
        source["weekly_outputs"] = {
            "governed_batch": {"path": contract.governed_batch_path,
                               "sha256": sha256_file(Path(contract.governed_batch_path))},
            "transformation_report": {"path": contract.transformation_report_path,
                                      "sha256": sha256_file(Path(contract.transformation_report_path))},
            "intelligence": {"path": contract.intelligence_output_path,
                             "sha256": sha256_file(Path(contract.intelligence_output_path))},
        }
        source["stages"]["review_preflight"]["status"] = "ready"
        self._event(state, "weekly_source_processed", source_key, metrics)
        self._save(state_path, state); self.write_summary(state_path)
        return state

    def register_review_preflight(self, state_path: Path, source_key: str,
                                  result_path: Path) -> dict[str, Any]:
        """Register a SELECT-only preflight and generate its immutable approval payload."""
        state = self.load(state_path); source = self._source(state, source_key)
        self._assert_dependencies(state, source_key, "review_preflight")
        result = json.loads(result_path.read_text(encoding="utf-8"))
        if not result.get("validation_passed") or int(result.get("conflicts", 0)):
            raise WeeklyOrchestrationError(f"{source_key}: review persistence preflight is not GO")
        contract_path = Path(source["processing_contract"]["path"])
        from src.processing.weekly_source import load_contract
        contract = load_contract(contract_path)
        required = ("creates", "reuses", "conflicts", "eligible_reviews")
        if any(name not in result for name in required):
            raise WeeklyOrchestrationError("preflight lacks normalized create/reuse/conflict/eligible counts")
        batch_path = Path(contract.governed_batch_path)
        authorization = {
            "schema_version": "1.0.0", "authorization_type": "weekly_review_persistence",
            "run_id": state["run_id"], "source_key": source_key, "approved": False,
            "governed_batch_path": str(batch_path), "governed_batch_file_sha256": sha256_file(batch_path),
            "governed_batch_content_sha256": json.loads(batch_path.read_text())["metadata"].get("batch_content_sha256")
                or result.get("batch_content_sha256"),
            "allowed_scope": {name: result[name] for name in required},
            "preflight_path": str(result_path.resolve()), "preflight_sha256": sha256_file(result_path),
            "exact_command": ["ALLOW_AZURE_SQL_WRITES=true", "python",
                "scripts/ingest_review_evidence.py", "--file", str(batch_path),
                "--listing-manifest", contract.target_manifest_path, "--write-db"],
            "forbidden": ["canonical product/SKU changes", "Power BI changes", "other sources"],
        }
        authorization["authorization_lock_sha256"] = canonical_sha256(authorization)
        lock_path = Path(contract.review_authorization_path)
        self._atomic_json(lock_path, authorization)
        stage = source["stages"]["review_preflight"]
        stage.update({"status": "completed", "completed_at": utc_now(),
                      "artifacts": [{"path": str(result_path.resolve()), "sha256": sha256_file(result_path)},
                                    {"path": str(lock_path), "sha256": sha256_file(lock_path)}],
                      "metrics": self._result_metrics(result)})
        source["stages"]["review_persistence"]["status"] = "waiting_approval"
        source["review_authorization"] = {"path": str(lock_path), "sha256": sha256_file(lock_path)}
        self._save(state_path, state); self.write_summary(state_path)
        return state

    def preflight_source(self, state_path: Path, source_key: str) -> dict[str, Any]:
        """Invoke the bound SELECT-only review preflight and register its scope lock."""
        state = self.load(state_path); source = self._source(state, source_key)
        self._assert_dependencies(state, source_key, "review_preflight")
        command = source["stages"]["review_preflight"].get("command")
        if not isinstance(command, list) or not command:
            raise WeeklyOrchestrationError(f"{source_key}: no SELECT-only preflight is bound")
        self._validate_command(command, "review_preflight")
        completed = subprocess.run(command, cwd=self.root, text=True, capture_output=True, check=False)
        log = state_path.parent / "outputs" / source_key / "review_preflight.log"
        log.parent.mkdir(parents=True, exist_ok=True); log.write_text(completed.stdout + completed.stderr)
        if completed.returncode:
            raise WeeklyOrchestrationError(f"{source_key}: SELECT-only preflight failed; see {log}")
        from src.processing.weekly_source import load_contract
        contract = load_contract(Path(source["processing_contract"]["path"]))
        return self.register_review_preflight(state_path, source_key, Path(contract.persistence_preflight_path))

    def register_v2_preflight(self, state_path: Path, source_key: str,
                              result_path: Path) -> dict[str, Any]:
        """Register the live-ID V2 SELECT-only plan and emit an unapproved lock."""
        state = self.load(state_path); source = self._source(state, source_key)
        self._assert_dependencies(state, source_key, "v2_preflight")
        result = json.loads(result_path.read_text(encoding="utf-8"))
        if not result.get("validation_passed") or int(result.get("conflicts", 0)):
            raise WeeklyOrchestrationError(f"{source_key}: V2 persistence preflight is not GO")
        for name in ("creates", "reuses", "conflicts", "eligible_reviews", "canonical_intelligence_sha256",
                     "persistence_manifest_path"):
            if name not in result:
                raise WeeklyOrchestrationError(f"V2 preflight lacks {name}")
        contract = source["processing_contract"]
        from src.processing.weekly_source import load_contract
        processing = load_contract(Path(contract["path"]))
        manifest_path = Path(result["persistence_manifest_path"])
        if not manifest_path.is_file():
            raise WeeklyOrchestrationError("V2 persistence manifest is missing")
        lock = {"schema_version": "1.0.0", "authorization_type": "weekly_v2_persistence",
                "run_id": state["run_id"], "source_key": source_key, "approved": False,
                "canonical_intelligence_sha256": result["canonical_intelligence_sha256"],
                "eligible_reviews": int(result["eligible_reviews"]),
                "allowed_scope": {"creates": int(result["creates"]), "reuses": int(result["reuses"]),
                                  "conflicts": int(result["conflicts"]),
                                  "entity_counts": result.get("entity_counts", {})},
                "preflight_path": str(result_path.resolve()), "preflight_sha256": sha256_file(result_path),
                "persistence_manifest_path": str(manifest_path.resolve()),
                "persistence_manifest_sha256": sha256_file(manifest_path),
                "exact_command": ["ALLOW_AZURE_SQL_WRITES=true", "python",
                    "scripts/persist_weekly_v2.py", "--manifest", str(manifest_path.resolve()),
                    "--authorization-lock", processing.v2_authorization_path, "--persist-v2"],
                "forbidden": ["review/evidence changes", "catalog identity changes", "Power BI changes", "other sources"]}
        lock["authorization_lock_sha256"] = canonical_sha256(lock)
        lock_path = Path(processing.v2_authorization_path); self._atomic_json(lock_path, lock)
        stage = source["stages"]["v2_preflight"]
        stage.update({"status": "completed", "completed_at": utc_now(),
                      "artifacts": [{"path": str(result_path.resolve()), "sha256": sha256_file(result_path)},
                                    {"path": str(lock_path), "sha256": sha256_file(lock_path)}],
                      "metrics": self._result_metrics(result)})
        source["stages"]["v2_persistence"]["status"] = "waiting_approval"
        source["v2_authorization"] = {"path": str(lock_path), "sha256": sha256_file(lock_path)}
        self._save(state_path, state); self.write_summary(state_path)
        return state

    def write_power_bi_handoff(self, state_path: Path) -> Path:
        state = self.load(state_path)
        completed = []
        for key, source in state["sources"].items():
            if source["stages"]["postflight_idempotency"]["status"] == "completed":
                completed.append({"source_key": key, "review_creates": source["metrics"].get("creates", 0),
                                  "review_reuses": source["metrics"].get("reuses", 0),
                                  "eligible_new_reviews": source["metrics"].get("eligible_reviews", 0),
                                  "latest_analysis_run_id": source["metrics"].get("analysis_run_id")})
        serving = state["global_stages"]["serving_validation"]
        payload = {"schema_version": "1.0.0", "run_id": state["run_id"],
                   "generated_at": utc_now(), "completed_sources": completed,
                   "freshness": state["freshness"], "serving_validation": serving,
                   "exceptions": [row for row in state["exceptions"] if row["resolved_at"] is None],
                   "refresh_authorized": state["status"] == "refresh_ready"}
        path = state_path.parent / "power_bi_handoff.json"
        self._atomic_json(path, payload)
        markdown = state_path.parent / "power_bi_handoff.md"
        markdown.write_text(
            f"# Power BI handoff — {state['run_id']}\n\nRefresh authorized: "
            f"{'YES' if payload['refresh_authorized'] else 'NO'}\n\nCompleted sources: {len(completed)}/{len(state['sources'])}\n",
            encoding="utf-8",
        )
        return path

    def run_stage(self, state_path: Path, source_key: str | None, stage_name: str,
                  *, execute: bool = False, authorization_lock: Path | None = None) -> dict[str, Any]:
        state = self.load(state_path)
        source = self._source(state, source_key) if source_key else None
        stages = source["stages"] if source else state["global_stages"]
        if stage_name not in stages:
            raise WeeklyOrchestrationError(f"unknown stage: {stage_name}")
        stage = stages[stage_name]
        if stage["status"] == "completed":
            return state
        self._assert_dependencies(state, source_key, stage_name)
        if not execute:
            stage["status"] = "ready"
            self._save(state_path, state); self.write_summary(state_path)
            return state
        command = stage.get("command")
        if not isinstance(command, list) or not command:
            raise WeeklyOrchestrationError(f"{stage_name}: no exact command configured")
        self._validate_command(command, stage_name)
        if stage_name in WRITE_STAGES:
            self._validate_authorization(stage, authorization_lock)
        stage["status"] = "running"; stage["started_at"] = utc_now(); stage["attempts"] += 1
        self._save(state_path, state)
        completed = subprocess.run(command, cwd=self.root, text=True, capture_output=True, check=False)
        output_path = state_path.parent / f"{source_key or 'global'}-{stage_name}-attempt-{stage['attempts']}.log"
        output_path.write_text(completed.stdout + completed.stderr, encoding="utf-8")
        stage["artifacts"].append({"path": str(output_path), "sha256": sha256_file(output_path)})
        if completed.returncode == 0:
            stage["status"] = "completed"; stage["completed_at"] = utc_now()
            self._ready_next(source, state, stage_name)
            self._event(state, "stage_completed", source_key, {"stage": stage_name})
        else:
            classification = self.classify_failure(completed.stdout + completed.stderr)
            stage["status"] = "failed"
            self._add_exception(state, source, classification, stage_name, completed.returncode)
            self._event(state, "stage_failed", source_key, {"stage": stage_name, "classification": classification})
        self._save(state_path, state); self.write_summary(state_path)
        return state

    def authorize_stage(self, state_path: Path, source_key: str, stage_name: str,
                        authorization_lock: Path) -> dict[str, Any]:
        if stage_name not in WRITE_STAGES:
            raise WeeklyOrchestrationError("only persistence stages accept authorization locks")
        state = self.load(state_path); source = self._source(state, source_key)
        self._assert_dependencies(state, source_key, stage_name)
        stage = source["stages"][stage_name]
        stage["authorization_sha256"] = sha256_file(authorization_lock)
        stage["status"] = "ready"
        stage["artifacts"].append({"path": str(authorization_lock.resolve()), "sha256": stage["authorization_sha256"]})
        self._event(state, "stage_authorized", source_key, {"stage": stage_name})
        self._save(state_path, state); self.write_summary(state_path)
        return state

    def record_result(self, state_path: Path, source_key: str | None, stage_name: str,
                      result_path: Path) -> dict[str, Any]:
        state = self.load(state_path); source = self._source(state, source_key) if source_key else None
        stages = source["stages"] if source else state["global_stages"]
        self._assert_dependencies(state, source_key, stage_name)
        result = json.loads(result_path.read_text(encoding="utf-8"))
        stage = stages[stage_name]
        passed = self._result_passed(state, source, stage_name, result)
        stage["artifacts"].append({"path": str(result_path.resolve()), "sha256": sha256_file(result_path)})
        stage["metrics"] = self._result_metrics(result)
        if source is not None:
            source["metrics"].update(stage["metrics"])
        if passed:
            stage["status"] = "completed"; stage["completed_at"] = utc_now()
            self._ready_next(source, state, stage_name)
        else:
            stage["status"] = "failed"
            classification = self.classify_failure(json.dumps(result))
            self._add_exception(state, source, classification, stage_name, result.get("error"))
        self._save(state_path, state); self.write_summary(state_path)
        return state

    def retry_stage(self, state_path: Path, source_key: str, stage_name: str) -> dict[str, Any]:
        state = self.load(state_path); source = self._source(state, source_key)
        stage = source["stages"].get(stage_name)
        if not stage or stage["status"] not in {"failed", "waiting_human"}:
            raise WeeklyOrchestrationError("only a failed or interrupted stage can be resumed")
        candidates = [item for item in state["exceptions"]
                      if item["source_key"] == source_key and item["stage"] == stage_name
                      and item["resolved_at"] is None]
        if not candidates:
            raise WeeklyOrchestrationError("no retryable exception is recorded for this stage")
        exception = candidates[-1]
        if not exception["retryable"]:
            raise WeeklyOrchestrationError("this exception requires human correction and cannot be retried")
        if int(stage["attempts"]) >= int(state["retry_policy"]["maximum_attempts"]):
            raise WeeklyOrchestrationError("retry-attempt limit reached")
        exception["resolved_at"] = utc_now()
        stage["status"] = "waiting_human" if stage_name == "browser_collection" else "ready"
        self._event(state, "stage_retry_approved", source_key, {
            "stage": stage_name, "prior_exception": exception["exception_id"],
            "automatic": False,
        })
        self._save(state_path, state); self.write_summary(state_path)
        return state

    def write_summary(self, state_path: Path) -> Path:
        state = self.load(state_path)
        rows = [
            f"# Kidde Intelligence Hub weekly run {state['run_id']}", "",
            f"Week of: {state['week_of']}", f"Status: {self._run_status(state)}", "",
            "| Source | Current stage | Browser targets | Raw | Governed | Eligible | Exceptions |",
            "|---|---|---:|---:|---:|---:|---:|",
        ]
        for source in state["sources"].values():
            current = next((name for name, stage in source["stages"].items() if stage["status"] not in {"completed", "skipped"}), "complete")
            metrics = source["metrics"]
            rows.append(
                f"| {source['display_name']} | {current} | {metrics.get('targets_completed', 0)}/{source['target_count']} "
                f"| {metrics.get('raw_reviews', 0)} | {metrics.get('governed_reviews', 0)} "
                f"| {metrics.get('eligible_reviews', 0)} | {len(source['exceptions'])} |"
            )
        rows.extend(["", "## Exceptions", ""])
        if not state["exceptions"]:
            rows.append("None.")
        else:
            for item in state["exceptions"]:
                rows.append(f"- {item['source_key'] or 'global'} / {item['stage']}: {item['classification']} — {item['detail']}")
        rows.extend(["", "## Power BI refresh readiness", ""])
        readiness = state["global_stages"]["power_bi_readiness"]["status"]
        rows.append("READY" if readiness == "completed" else "NOT READY")
        summary = state_path.parent / "summary.md"
        summary.write_text("\n".join(rows) + "\n", encoding="utf-8")
        return summary

    @staticmethod
    def classify_failure(text: str) -> str:
        value = text.lower()
        if "captcha" in value: return "captcha"
        if "human verification" in value or "access challenge" in value: return "access_challenge"
        if "authentication" in value or "sign in" in value: return "authentication_required"
        if "403" in value or "access denied" in value: return "access_denied"
        if "429" in value or "rate limit" in value: return "rate_limited"
        if "timeout" in value or "temporarily unavailable" in value: return "service_timeout"
        if "hash" in value: return "hash_mismatch"
        if "natural key" in value or "duplicate key" in value: return "natural_key_conflict"
        if "identity" in value or "mapping conflict" in value: return "identity_conflict"
        if "orphan" in value: return "orphan_record"
        if "lineage" in value: return "lineage_failure"
        return "deterministic_failure"

    def _validate_spec(self, spec: dict[str, Any]) -> None:
        required = {"run_id", "week_of", "sources"}
        if required - set(spec): raise WeeklyOrchestrationError("weekly spec is missing required fields")
        date.fromisoformat(str(spec["week_of"]))
        if not spec["sources"]: raise WeeklyOrchestrationError("weekly run requires at least one source")
        keys = [row.get("source_key") for row in spec["sources"]]
        if len(keys) != len(set(keys)): raise WeeklyOrchestrationError("duplicate source keys")
        for row in spec["sources"]:
            for field in ("source_key", "display_name", "target_manifest", "target_id_field", "capture_root", "limits"):
                if field not in row: raise WeeklyOrchestrationError(f"source missing {field}")
            for limit in ("max_targets", "max_pages", "max_raw_reviews", "max_pages_per_target"):
                if int(row["limits"].get(limit, 0)) <= 0: raise WeeklyOrchestrationError(f"invalid {limit}")

    def _resolve(self, value: str) -> Path:
        path = Path(value)
        return (path if path.is_absolute() else self.root / path).resolve()

    @staticmethod
    def _source(state: dict[str, Any], source_key: str | None) -> dict[str, Any]:
        if not source_key or source_key not in state["sources"]:
            raise WeeklyOrchestrationError(f"unknown source: {source_key}")
        return state["sources"][source_key]

    def _browser_prompt(self, state, source_spec, source_state) -> str:
        limits = source_state["limits"]
        policy = source_state.get("collection_policy", {})
        prior_checkpoints = policy.get("prior_checkpoints", [])
        prior_text = "\n".join(f"- `{path}`" for path in prior_checkpoints) or "- None; use only the manifest review-identity baseline."
        return f"""# {source_state['display_name']} — weekly browser collection

Run ID: `{state['run_id']}`  
Locked manifest: `{source_state['target_manifest']}`  
Manifest SHA-256: `{source_state['target_manifest_sha256']}`  
Capture root: `{source_state['capture_root']}`

Collect only the {source_state['target_count']} locked targets. Hard limits:

- {limits['max_targets']} targets maximum
- {limits['max_pages_per_target']} pages per target maximum
- {limits['max_pages']} pages globally
- {limits['max_raw_reviews']} raw review observations globally

Use the existing {source_state['display_name']} browser adapter and immutable evidence/checkpoint architecture. Persist raw evidence before advancing the checkpoint; SHA-256 verify every file; resume completed pages with zero refetches. Preserve destination listing, reviewed variant, and syndication origin independently.

This is a weekly delta refresh, not a historical backfill. Always capture a fresh page 1 and current aggregate/listing observation for each target. Compare parsed native IDs or governed synthetic identities/fingerprints to the baseline embedded in the locked manifest. Stop that target when a page is wholly known or after {policy.get('consecutive_known_stop', 3)} consecutive known review identities. Request page 2 only when page 1 contains new reviews and has not reached the known-review boundary. Never request historical pages merely to reproduce prior evidence.

Prior checkpoint/high-water-mark references are context only; they must not cause the fresh page-1 observation to be skipped:

{prior_text}

Stop on CAPTCHA, human verification, authentication, access denial, rate limits, changed pagination, or identity divergence. Do not bypass controls. Do not expand the target set, infer identities, write Azure, modify Power BI, transform reviews, or run intelligence.

Return the collection report path and checkpoint path. Partial completion is acceptable: preserve the checkpoint and report the exact blocked target/reason.
"""

    @staticmethod
    def _browser_metrics(report: dict[str, Any]) -> dict[str, int]:
        nested = report.get("totals", {}) if isinstance(report.get("totals"), dict) else {}
        def first(*names, default=0):
            for name in names:
                if name in report and report[name] is not None: return int(report[name])
                if name in nested and nested[name] is not None: return int(nested[name])
            return default
        return {
            "targets_attempted": first("targets_attempted", "attempted"),
            "targets_completed": first("targets_completed", "completed"),
            "targets_blocked": first("targets_blocked", "blocked", "skipped"),
            "pages_captured": first("pages_captured", "evidence_files"),
            "pages_reused": first("pages_reused", "pages_reused_hash_verified"),
            "raw_reviews": first("raw_review_observations", "raw_review_rows", "raw_reviews"),
        }

    @staticmethod
    def _result_metrics(result: dict[str, Any]) -> dict[str, Any]:
        keys = (
            "raw_reviews", "governed_reviews", "eligible_reviews", "duplicates", "exact_mappings",
            "ambiguous_mappings", "rejected_cross_variant_mappings", "creates", "reuses",
            "conflicts", "freshness_days", "validation_passed", "committed",
        )
        return {key: result[key] for key in keys if key in result}

    @staticmethod
    def _result_passed(state, source, stage_name, result):
        if stage_name in WRITE_STAGES:
            stage = source["stages"][stage_name]
            if not stage.get("authorization_sha256"):
                raise WeeklyOrchestrationError(
                    "persistence result cannot be accepted without a recorded authorization lock"
                )
            return bool(result.get("committed")) and int(result.get("conflicts", 0)) == 0
        if stage_name == "serving_validation":
            grains = result.get("duplicate_grains", {})
            return (
                bool(result.get("v1_validation_passed"))
                and bool(result.get("v2_validation_passed"))
                and len(grains) == 17 and not any(int(value) for value in grains.values())
            )
        if stage_name == "power_bi_readiness":
            maximum = int(state["freshness"]["maximum_age_days"])
            unresolved = [item for item in state["exceptions"] if item["resolved_at"] is None]
            sources_complete = all(
                row["stages"]["postflight_idempotency"]["status"] == "completed"
                for row in state["sources"].values()
            )
            return (
                sources_complete and not unresolved
                and state["global_stages"]["serving_validation"]["status"] == "completed"
                and int(result.get("freshness_days", maximum + 1)) <= maximum
                and bool(result.get("refresh_inputs_immutable"))
            )
        return bool(result.get("validation_passed", result.get("committed", False)))

    def _assert_dependencies(self, state, source_key, stage_name):
        sequence = SOURCE_STAGES if source_key else GLOBAL_STAGES
        position = sequence.index(stage_name)
        if source_key:
            stages = state["sources"][source_key]["stages"]
            prior = sequence[:position]
        else:
            stages = state["global_stages"]
            prior = sequence[:position]
            if stage_name == "serving_validation":
                incomplete = [key for key, source in state["sources"].items()
                              if source["stages"]["postflight_idempotency"]["status"] != "completed"]
                if incomplete: raise WeeklyOrchestrationError(f"source postflights incomplete: {incomplete}")
        incomplete = [name for name in prior if stages[name]["status"] not in {"completed", "skipped"}]
        if incomplete: raise WeeklyOrchestrationError(f"{stage_name}: incomplete dependencies {incomplete}")

    @staticmethod
    def _validate_command(command, stage_name):
        if command[0] not in {".venv/bin/python", "python3"}:
            raise WeeklyOrchestrationError("stage commands must use the repository Python entrypoint")
        tokens = set(command)
        write_tokens = {"--write-db", "--persist-v2"}
        if stage_name not in WRITE_STAGES and tokens & write_tokens:
            raise WeeklyOrchestrationError("write flag is forbidden outside persistence stages")
        if stage_name in WRITE_STAGES and not tokens & write_tokens:
            raise WeeklyOrchestrationError("persistence stage lacks its explicit write flag")

    @staticmethod
    def _validate_authorization(stage, authorization_lock):
        if not os.getenv("ALLOW_AZURE_SQL_WRITES", "").lower() == "true":
            raise WeeklyOrchestrationError("ALLOW_AZURE_SQL_WRITES=true is required")
        if authorization_lock is None or not authorization_lock.is_file():
            raise WeeklyOrchestrationError("an immutable authorization lock is required")
        actual = sha256_file(authorization_lock)
        if not stage.get("authorization_sha256") or actual != stage["authorization_sha256"]:
            raise WeeklyOrchestrationError("authorization lock hash does not match the recorded approval")

    @staticmethod
    def _ready_next(source, state, stage_name):
        sequence = SOURCE_STAGES if source else GLOBAL_STAGES
        index = sequence.index(stage_name)
        if index + 1 < len(sequence):
            stages = source["stages"] if source else state["global_stages"]
            next_stage = stages[sequence[index + 1]]
            if next_stage["status"] == "pending":
                next_stage["status"] = (
                    "waiting_approval" if next_stage.get("mode") == "approval_gated" else "ready"
                )

    def _block(self, state_path, state, source, classification, detail):
        source["stages"]["browser_collection"]["status"] = "blocked"
        self._add_exception(state, source, classification, "browser_collection", detail)
        self._save(state_path, state); self.write_summary(state_path)
        return state

    @staticmethod
    def _add_exception(state, source, classification, stage, detail):
        item = {
            "exception_id": f"exc-{len(state['exceptions']) + 1:04d}",
            "source_key": source["source_key"] if source else None,
            "stage": stage, "classification": classification,
            "retryable": classification in RETRYABLE_EXCEPTIONS,
            "detail": str(detail), "created_at": utc_now(), "resolved_at": None,
        }
        state["exceptions"].append(item)
        if source is not None: source["exceptions"].append(item["exception_id"])

    @staticmethod
    def _event(state, event, source_key=None, details=None):
        state["events"].append({"at": utc_now(), "event": event, "source_key": source_key, "details": details or {}})

    @staticmethod
    def _run_status(state):
        if any(item["resolved_at"] is None and not item["retryable"] for item in state["exceptions"]): return "blocked"
        if state["global_stages"]["power_bi_readiness"]["status"] == "completed": return "refresh_ready"
        return "active"

    def _save(self, path, state):
        state["updated_at"] = utc_now(); state["status"] = self._run_status(state)
        self._atomic_json(path, state)

    @staticmethod
    def _atomic_json(path, payload):
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False, encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2); handle.write("\n"); temp = Path(handle.name)
        os.replace(temp, path)


def plan_weekly_review_overlap(observations: list[dict[str, Any]],
                               baseline: list[dict[str, Any]]) -> dict[str, Any]:
    """Plan source-natural-key reuse/create/conflict while retaining destinations."""
    known_external = {
        str(row["external_review_id"]): row for row in baseline if row.get("external_review_id")
    }
    known_fingerprint = {
        str(row["review_fingerprint_sha256"]): row for row in baseline
    }
    planned_external: dict[str, dict[str, Any]] = {}
    planned_fingerprint: dict[str, dict[str, Any]] = {}
    entities: list[dict[str, Any]] = []
    conflicts: list[str] = []
    creates = reuses = 0
    reused_destinations: list[dict[str, Any]] = []
    for index, observation in enumerate(observations):
        external = str(observation.get("external_review_id") or "")
        fingerprint = str(observation["review_fingerprint_sha256"])
        material = str(observation["material_payload_sha256"])
        matches = [row for row in (
            known_external.get(external) if external else None,
            known_fingerprint.get(fingerprint),
            planned_external.get(external) if external else None,
            planned_fingerprint.get(fingerprint),
        ) if row is not None]
        identities = {
            str(row.get("review_id") or row.get("weekly_identity")) for row in matches
        }
        materials = {
            str(row.get("material_payload_sha256") or material) for row in matches
        }
        materials.add(material)
        if len(identities) > 1 or len(materials) > 1:
            conflicts.append(f"observation[{index}]: external ID/fingerprint/material divergence")
            continue
        if matches:
            entity = matches[0]
            reuses += 1
            destination = observation.get("destination_observation")
            if destination is not None:
                reused_destinations.append({
                    "external_review_id": external or None,
                    "review_fingerprint_sha256": fingerprint,
                    "destination_observation": destination,
                })
        else:
            entity = {
                "weekly_identity": f"new:{len(entities) + 1}",
                "external_review_id": external or None,
                "review_fingerprint_sha256": fingerprint,
                "material_payload_sha256": material,
                "destination_observations": [],
            }
            entities.append(entity)
            creates += 1
        destination = observation.get("destination_observation")
        if destination is not None:
            destinations = entity.setdefault("destination_observations", [])
            if destination not in destinations:
                destinations.append(destination)
        if external:
            planned_external[external] = entity
        planned_fingerprint[fingerprint] = entity
    return {
        "create": creates,
        "reuse_observations": reuses,
        "conflicts": conflicts,
        "new_review_entities": entities,
        "reused_destination_observations": reused_destinations,
        "old_review_reuses": reuses,
        "genuinely_new_reviews": creates,
        "synthetic_identity_reuses": sum(
            1 for row in reused_destinations
            if str(row.get("external_review_id") or "").startswith("synthetic:")
        ),
        "destination_observations_preserved": sum(
            len(row["destination_observations"]) for row in entities
        ),
    }
