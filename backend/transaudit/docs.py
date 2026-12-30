"""Offline HTML view of FastAPI's generated OpenAPI contract."""

from html import escape
from json import dumps


def documentation(schema: dict) -> str:
    def block(data: dict) -> str:
        return "<pre>" + escape(dumps(data, indent=2, ensure_ascii=False)) + "</pre>"

    html = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>API | AI Translation Quality Auditor</title>
<style>
body{font:16px/1.6 system-ui;max-width:980px;padding:24px;margin:auto;color:#202947}
a,b{color:#4741bd}summary{padding:14px;cursor:pointer;overflow-wrap:anywhere}
details{border:1px solid #e0e5ed;border-radius:9px;margin:12px 0}
pre{overflow:auto;padding:16px;background:#f5f7fa}span{float:right;color:#50607c}
</style><a href="/">Workspace</a> · <a href="/openapi.json">Download OpenAPI JSON</a>
<h1>AI Translation Quality Auditor</h1>
<p>Expand an endpoint to see its FastAPI request and response contract.
Requests use the same origin. Upload a UTF-8 CSV or XLSX file as multipart form data.
For a run, include a JSON string in the mapping field.</p>
<pre>{"source":"source_ar","reference":"reference_en","id":"id","models":["model_a","model_b"]}</pre>
<h2>Endpoints</h2>"""
    for path, methods in schema["paths"].items():
        for method, description in methods.items():
            html += f'<details><summary><span>{escape(description["summary"])}</span><b>{method.upper()}</b> {escape(path)}</summary>{block(description)}</details>'
    html += "<h2>Request schemas</h2>"
    for name, details in schema["components"]["schemas"].items():
        html += f"<details><summary>{escape(name)}</summary>{block(details)}</details>"
    return html + "</html>"
