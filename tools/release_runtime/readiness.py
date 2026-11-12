"""Read configuration, never keys; do not mistake a scheduled capture for delivery."""
import argparse
import json
from pathlib import Path


def check(config):
    blockers = []
    for retailer in config["retailers"]:
        route = config["source_routes"].get(retailer, {})
        if route.get("status") != "QUALIFIED_WEEKLY_DELTA":
            blockers.append({"component": retailer, "reason": route.get("status", "MISSING_ROUTE")})
    machine = config.get("machine_publication", {})
    for field in ("tenant_id", "application_id", "workspace_id", "approved_folder"):
        if not machine.get(field):
            blockers.append({"component": "Microsoft publication", "reason": "MISSING_" + field.upper()})
    if not machine.get("reporting_service_machine_ingest"):
        blockers.append({"component": "ChatGPT reporting", "reason": "MACHINE_INGEST_NOT_CONFIGURED"})
    # Permission fields and passing unit tests are not evidence of live delivery.
    for gate in ("durable_refresh_journal", "sharepoint_publication_live_verified",
                 "model_release_metadata_configured", "powerbi_refresh_live_verified",
                 "reporting_publication_live_verified", "full_pipeline_live_verified"):
        if machine.get(gate) is not True:
            blockers.append({"component": "Publication acceptance", "reason": gate.upper() + "_REQUIRED"})
    if config.get("production_azure_sql_writes") is not False:
        blockers.append({"component": "scope", "reason": "PRODUCTION_SQL_MUST_STAY_UNCHANGED"})
    return {"end_to_end_ready": not blockers, "blockers": blockers,
            "validation_is_not_live_delivery": True}


def main():
    parser = argparse.ArgumentParser();parser.add_argument("--output", required=True)
    parser.add_argument("--require-ready", action="store_true");args = parser.parse_args()
    config = json.loads((Path(__file__).parent / "config/integration.json").read_text())
    result = check(config);Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    Path(args.output).write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result))
    return 2 if args.require_ready and not result["end_to_end_ready"] else 0


if __name__ == "__main__":raise SystemExit(main())
