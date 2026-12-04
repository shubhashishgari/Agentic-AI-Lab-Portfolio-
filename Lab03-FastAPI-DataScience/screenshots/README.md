# Screenshots

Captured from the running service (`uvicorn main:app --reload` on http://127.0.0.1:8000). Each Swagger UI screenshot shows the request that was sent, the live server response and its status code.

| File name | What it shows |
|---|---|
| `01_server_running.png` | Terminal showing `Uvicorn running on http://127.0.0.1:8000` |
| `02_swagger_overview.png` | `/docs` page with all three tag groups expanded |
| `03_home_endpoint.png` | `GET /` executed in Swagger, showing the welcome response |
| `04_dataset_summary.png` | `GET /dataset/summary` response |
| `05_records_filter.png` | `GET /dataset/records` with `machine_id=M3` and `out_of_spec_only=true` |
| `06_capability_valid.png` | `POST /analyze/capability` with the example body, 200 response |
| `07_capability_invalid.png` | Same endpoint with `usl` smaller than `lsl`, 422 response |
| `08_control_chart.png` | `POST /analyze/control-chart` with a spike (e.g. 25.20) added, showing a Rule 1 signal |
| `09_outliers.png` | `POST /analyze/outliers` with `method=iqr`, showing 25.15 flagged |
| `10_zero_variation_400.png` | `POST /analyze/capability` with twelve values of 25.0, 400 response |
| `11_machine_report_M2.png` | `GET /machines/M2/report` showing "Not capable" and the off-centre note |
| `12_machine_not_found.png` | `GET /machines/M9/report`, 404 response |
| `13_redoc.png` | `/redoc` page |
| `14_openapi_json.png` | `/openapi.json` in the browser |
| `15_pytest.png` | Terminal output of `pytest -v` with all tests passing |
