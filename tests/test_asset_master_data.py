from backend.models.asset import AssetRecord, AssetRoom, AssetSite
from backend.services.database import DatabaseService


def test_asset_master_data_roundtrip_in_database(tmp_path):
    db = DatabaseService(str(tmp_path / "monitor.db"))
    site = AssetSite(id="site-a", name="Site A", code="A")
    room = AssetRoom(id="room-a", site_id="site-a", name="A01", floor_name="1F", room_type="power")
    asset = AssetRecord(
        id="asset-a",
        name="UPS A",
        asset_type="ups",
        site_id="site-a",
        room_id="room-a",
        device_ref_type="sensor",
        device_ref_id="sensor-a",
        metadata={"vendor": "demo"},
    )

    assert db.save_asset_site(site) is True
    assert db.save_asset_room(room) is True
    assert db.save_asset_record(asset) is True

    assert db.get_asset_site("site-a").name == "Site A"
    assert db.get_asset_room("room-a").floor_name == "1F"
    assert db.get_asset_record("asset-a").metadata["vendor"] == "demo"
    assert len(db.list_asset_sites()) == 1
    assert len(db.list_asset_rooms(site_id="site-a")) == 1
    assert len(db.list_asset_records(site_id="site-a", room_id="room-a")) == 1


def test_asset_master_data_api_updates_inventory_with_device_counts(client):
    site_response = client.post(
        "/api/system/asset-sites",
        json={"id": "site-a", "name": "Site A", "code": "A"},
    )
    assert site_response.status_code == 200

    room_response = client.post(
        "/api/system/asset-rooms",
        json={"id": "room-a", "site_id": "site-a", "name": "A01", "floor_name": "1F"},
    )
    assert room_response.status_code == 200

    asset_response = client.post(
        "/api/system/asset-records",
        json={
            "id": "asset-a",
            "name": "UPS A",
            "asset_type": "ups",
            "site_id": "site-a",
            "room_id": "room-a",
            "metadata": {"rated_kva": 20},
        },
    )
    assert asset_response.status_code == 200

    camera_response = client.post(
        "/api/cameras",
        json={"name": "camera-a", "ip": "192.0.2.10", "room": "A01", "floor": "1F"},
    )
    assert camera_response.status_code == 200

    inventory = client.get("/api/system/assets")
    assert inventory.status_code == 200
    body = inventory.json()

    assert body["summary"]["master_data"] is True
    assert body["summary"]["site_count"] == 1
    assert body["summary"]["asset_count"] == 1
    site = body["sites"][0]
    assert site["site_name"] == "Site A"
    room = site["rooms"][0]
    assert room["room_name"] == "A01"
    assert room["asset_count"] == 1
    assert room["camera_count"] == 1
    assert room["assets"][0]["metadata"]["rated_kva"] == 20


def test_asset_master_data_delete_cascades_site_children(client):
    client.post("/api/system/asset-sites", json={"id": "site-delete", "name": "Site Delete"})
    client.post("/api/system/asset-rooms", json={"id": "room-delete", "site_id": "site-delete", "name": "D01"})
    client.post(
        "/api/system/asset-records",
        json={"id": "asset-delete", "name": "Device", "site_id": "site-delete", "room_id": "room-delete", "asset_type": "device"},
    )

    delete_response = client.delete("/api/system/asset-sites/site-delete")
    assert delete_response.status_code == 200

    assert client.get("/api/system/asset-sites").json()["items"] == []
    assert client.get("/api/system/asset-rooms").json()["items"] == []
    assert client.get("/api/system/asset-records").json()["items"] == []
