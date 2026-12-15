# Portable read-only reporting

These are the existing sealed-snapshot reporting engine and stdio MCP transport, copied without the original Mac's configuration or data. They do not read live SQL, scrape, import accepted data or refresh Power BI.

Use a private virtual environment and the pinned requirements in requirements.txt. Supply an approved SQLite snapshot and its adjacent manifest explicitly; no database is included. Keep both in restricted team storage. Do not substitute a capture queue or old snapshot just because it opens.

Run `python report_engine.py report --snapshot PATH --request CONDITIONS_JSON --output NEW_DIRECTORY`. The output directory must be new. Copy example-request.json to a private working file and specify actual dates/filters. Open the PDF, reconcile report.json, and retain manifest.json and evidence-index.csv alongside it. Listing-level benchmarks remain separate from dated review metrics.

The `seal` command creates a separate reporting mirror from an exact SHA-verified accepted source. It is an explicit provisioning operation, not automatic installation or permission to certify arbitrary data. Verify the source's approved parent, date coverage and hold treatment first.

Optional `report_mcp.py` is a local stdio server, not a hosted cloud plugin. Configure its executable, snapshot and output root through the client's supported MCP setup and your own private environment. Never commit paths containing data, credentials or bearer tokens. A new client must discover its tools and successfully perform reporting_status and a preview before claiming it is connected.
