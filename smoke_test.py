"""Taibah Publish smoke tests — run: python3 smoke_test.py"""

import io
import os
import tempfile
import zipfile

_tmp = tempfile.mkdtemp(prefix="taibah-publish-test-")
os.environ["TAIBAH_PUBLISH_DB"] = os.path.join(_tmp, "test.db")

from fastapi.testclient import TestClient  # noqa: E402
import api  # noqa: E402

client = TestClient(api.app)
passed = 0
failed = 0


def check(name: str, cond: bool, detail: str = "") -> None:
    global passed, failed
    if cond:
        passed += 1
        print(f"  ok   {name}")
    else:
        failed += 1
        print(f"  FAIL {name} {detail}")


print("\nhealth + meta")
r = client.get("/health")
check("GET /health -> 200", r.status_code == 200 and r.json() == {"status": "ok"})
r = client.get("/api/meta")
meta = r.json()
check("GET /api/meta -> 200", r.status_code == 200)
check("meta carries disclaimer", bool(meta.get("catalog_disclaimer")))
check("weights sum to 1.0", abs(sum(meta["weights"].values()) - 1.0) < 1e-6)

print("\npublisher catalog seed")
pubs = client.get("/api/publishers").json()
check("34 seeded publishers", len(pubs) == 34)
check("idempotent reseed inserts 0", client.post("/api/publishers/seed").json()["inserted"] == 0)
check("GET /api/publishers/{id} -> 200", client.get(f"/api/publishers/{pubs[0]['id']}").status_code == 200)
check("GET missing publisher -> 404", client.get("/api/publishers/99999").status_code == 404)

print("\nmanuscript upload & extraction (TXT + DOCX)")
sample_md = """# Deep Learning Optimization for Smart Grid Telemetry at Taibah University

Abstract
This empirical engineering study evaluates neural transformer architectures on smart sensor benchmarks.
Keywords: neural network, optimization, smart grid, Taibah University

Methodology
We built a simulation prototype in Python with reproducible latency and throughput benchmarks.
Results
Our model achieved 94.2% accuracy across 3,200 test samples.
Data Availability: Code and benchmark datasets are available on GitHub.
References
[1] Smith et al. 10.1109/ACCESS.2025.10001
[2] Al-Harbi et al. 10.1016/j.heliyon.2025.10002
"""
r = client.post(
    "/api/manuscripts/analyze",
    files={"file": ("grid_study.md", sample_md.encode("utf-8"), "text/markdown")},
)
check("MD upload -> 200", r.status_code == 200)
a = r.json()
check("detects english language", a["language"] == "en")
check("detects cs_eng discipline", a["discipline"] == "cs_eng")
check("detects taibah affiliation", a["has_taibah_affiliation"] is True)
check("detects structured abstract", a["has_structured_abstract"] is True)
check("detects data statement", a["has_data_statement"] is True)
check("low reference count detected (<20)", a["reference_count"] < 20)

# Build valid minimal DOCX in memory
buf = io.BytesIO()
with zipfile.ZipFile(buf, "w") as zf:
    zf.writestr(
        "[Content_Types].xml",
        '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>',
    )
    zf.writestr(
        "word/document.xml",
        '<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>أثر التعليم الإلكتروني على تحصيل طلاب جامعة طيبة</w:t></w:r></w:p><w:p><w:r><w:t>ملخص: دراسة ميدانية حول المنهج التربوي واستبانة على عينة من الطلاب.</w:t></w:r></w:p></w:body></w:document>',
    )
r = client.post(
    "/api/manuscripts/analyze",
    files={"file": ("arabic_edu.docx", buf.getvalue(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
)
check("DOCX upload -> 200", r.status_code == 200)
ad = r.json()
check("DOCX detects Arabic language", ad["language"] == "ar")
check("DOCX detects education discipline", ad["discipline"] == "education")
check("DOCX detects Taibah affiliation", ad["has_taibah_affiliation"] is True)

# Reject bad upload
r = client.post("/api/manuscripts/analyze", files={"file": ("bad.exe", b"mz", "application/octet-stream")})
check("Unsupported file -> 400", r.status_code == 400)

print("\nsubmission create -> match ranking + eligibility gates + recommendations")
payload = {
    "researcher_name": "Dr. Abdullah Al-Juhani",
    "department": "College of Medicine",
    "title": "Clinical Outcomes of Diabetes Telemonitoring in Al-Madinah",
    "discipline": "medical",
    "research_type": "clinical",
    "language": "en",
    "target_indexing": "scopus_q1",
    "max_apc_sar": 0,
    "urgency": "standard",
    "word_count": 3800,
    "has_irb": False,
    "has_taibah_affiliation": False,
    "has_structured_abstract": False,
    "has_data_statement": False,
    "has_orcid": False,
    "reference_count": 12,
    "include_live_discovery": False,
}
r = client.post("/api/submissions", json=payload)
check("POST /api/submissions -> 201", r.status_code == 201)
res = r.json()
matches = res["matches"]
recs = res["recommendations"]
check("all 34 publishers ranked", len(matches) == 34)
check("without IRB, medical Q1 journal is ineligible", not any(m["publisher"]["disciplines"] == "medical" and m["eligible"] for m in matches))
rec_codes = {x["code"] for x in recs}
check("recommends Taibah affiliation", "rec_taibah_affiliation" in rec_codes)
check("recommends structured abstract", "rec_structured_abstract" in rec_codes)
check("recommends IRB for medical", "rec_irb_statement" in rec_codes)
check("recommends strengthening references", "rec_strengthen_refs" in rec_codes)
check("recommends ORCID", "rec_add_orcid" in rec_codes)

# Flip IRB + Taibah affiliation on and re-test
payload["has_irb"] = True
payload["has_taibah_affiliation"] = True
r2 = client.post("/api/submissions", json=payload)
m2 = r2.json()["matches"]
check("with IRB=True, top match is eligible & highlighted", m2[0]["eligible"] and m2[0]["highlighted"])
check("with IRB=True, top match is Taibah Medical or Cureus", any(k in m2[0]["publisher"]["name"] for k in ("Medical Sciences", "Cureus", "Saudi Medical")))
check("top score >= 0.85 and bottom <= 0.40 (discriminates)", m2[0]["score"] >= 0.85 and m2[-1]["score"] <= 0.40)

sub_id = r2.json()["submission"]["id"]
check("GET /api/submissions/{id}/matches -> 200", client.get(f"/api/submissions/{sub_id}/matches").status_code == 200)
check("DELETE /api/submissions/{id} -> 200", client.delete(f"/api/submissions/{sub_id}").status_code == 200)
check("GET deleted submission -> 404", client.get(f"/api/submissions/{sub_id}").status_code == 404)

print("\nvalidation & security")
bad_payload = dict(payload, discipline="astrology")
check("invalid discipline -> 400", client.post("/api/submissions", json=bad_payload).status_code == 400)
check("GET / -> 200", client.get("/").status_code == 200)
check("GET /styles.css -> 200", client.get("/styles.css").status_code == 200)
check("GET /app.js -> 200", client.get("/app.js").status_code == 200)
for secret in ["/data.db", "/api.py", "/smoke_test.py", "/spec.json"]:
    check(f"GET {secret} blocked -> 404", client.get(secret).status_code == 404)

print(f"\n{passed} passed, {failed} failed")
if failed:
    raise SystemExit(1)
