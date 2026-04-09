import zipfile
from io import BytesIO


def test_diagnostics_download_endpoint_returns_zip(client):
    response = client.get("/api/system/diagnostics/download")
    assert response.status_code == 200
    assert response.headers["content-type"] in {"application/zip", "application/x-zip-compressed"}

    archive = zipfile.ZipFile(BytesIO(response.content))
    names = set(archive.namelist())
    assert "manifest.json" in names
    assert "health.json" in names
