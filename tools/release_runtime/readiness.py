"""Read configuration, never keys; do not mistake a scheduled capture for delivery."""
import argparse
import json
from pathlib import Path


def check(config, *, paid_collection_paused=False):
    blockers, deferred = [], []
    if paid_collection_paused:
        blockers.append({"component": "Paid collection", "reason": "PAUSED_BY_USER"})
    for retailer in config["retailers"]:
        route = config["source_routes"].get(retailer, {})
        if route.get("status") == "PAUSED_BY_USER":
            deferred.append(retailer)
            continue
        if route.get("status") != "QUALIFIED_WEEKLY_DELTA":
            blockers.append({"component": retailer, "reason": route.get("status", "MISSING_ROUTE")})
    machine = config.get("machine_publication", {})
    mode = machine.get("mode", "service_principal")
    if mode not in ("owner_scheduled_refresh", "service_principal"):
        blockers.append({"component": "Microsoft publication", "reason": "UNSUPPORTED_PUBLICATION_MODE"})
    fields = (("semantic_model_id", "approved_folder", "owner_account", "owner_source_connection_id")
              if mode == "owner_scheduled_refresh" else
              ("tenant_id", "application_id", "workspace_id", "approved_folder"))
    for field in fields:
        if not machine.get(field):
            blockers.append({"component": "Microsoft publication", "reason": "MISSING_" + field.upper()})
    if not machine.get("reporting_service_machine_ingest"):
        blockers.append({"component": "ChatGPT reporting", "reason": "MACHINE_INGEST_NOT_CONFIGURED"})
    # Permission fields and passing unit tests are not evidence of live delivery.
    mode_gates = (("owner_source_bound_live_verified", "owner_refresh_schedule_live_verified")
                  if mode == "owner_scheduled_refresh" else ("durable_refresh_journal",))
    for gate in (*mode_gates, "sharepoint_publication_live_verified",
                 "model_release_metadata_configured", "powerbi_refresh_live_verified",
                 "reporting_publication_live_verified", "full_pipeline_live_verified"):
        if machine.get(gate) is not True:
            blockers.append({"component": "Publication acceptance", "reason": gate.upper() + "_REQUIRED"})
    if config.get("production_azure_sql_writes") is not False:
        blockers.append({"component": "scope", "reason": "PRODUCTION_SQL_MUST_STAY_UNCHANGED"})
    return {"end_to_end_ready": not blockers, "blockers": blockers,
            "publication_mode": mode, "deferred_retailers": deferred,
            "active_collection_retailers": [r for r in config["retailers"] if r not in deferred],
            "full_dashboard_retailer_scope_ready": not blockers and not deferred,
            "validation_is_not_live_delivery": True}


def main():
    parser = argparse.ArgumentParser();parser.add_argument("--output", required=True)
    parser.add_argument("--require-ready", action="store_true");args = parser.parse_args()
    config = json.loads((Path(__file__).parent / "config/integration.json").read_text())
    policy_path = Path(__file__).parents[1] / 'provider_runtime/config/execution-policy.json'
    try:
        policy = json.loads(policy_path.read_text())
    except (OSError, ValueError):
        policy = {}
    # Missing or malformed policy cannot authorize a paid pipeline.
    paused = not isinstance(policy, dict) or policy.get('schema_version') != 1 or policy.get('paid_collection_paused') is not False
    result = check(config, paid_collection_paused=paused);Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    Path(args.output).write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result))
    return 2 if args.require_ready and not result["end_to_end_ready"] else 0


if __name__ == "__main__":raise SystemExit(main())
