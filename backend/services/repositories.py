"""Small repository facades over the SQLite-backed DatabaseService."""


class CameraRepository:
    def __init__(self, db):
        self._db = db

    def get(self, camera_id):
        return self._db.get_camera(camera_id)

    def get_all(self, room=None, enabled_only=True):
        return self._db.get_all_cameras(room=room, enabled_only=enabled_only)

    def save(self, camera):
        return self._db.save_camera(camera)

    def update_status(self, camera_id, status):
        return self._db.update_camera_status(camera_id, status)

    def delete(self, camera_id):
        return self._db.delete_camera(camera_id)


class SensorRepository:
    def __init__(self, db):
        self._db = db

    def get(self, sensor_id):
        return self._db.get_sensor(sensor_id)

    def get_all(self, room=None, gateway_id=None):
        return self._db.get_all_sensors(room=room, gateway_id=gateway_id)

    def save(self, sensor):
        return self._db.save_sensor(sensor)


class AudioSourceRepository:
    def __init__(self, db):
        self._db = db

    def get(self, source_id):
        return self._db.get_audio_source(source_id)

    def get_all(self, room=None, enabled_only=False):
        return self._db.get_all_audio_sources(room=room, enabled_only=enabled_only)

    def save(self, source):
        return self._db.save_audio_source(source)

    def delete(self, source_id):
        return self._db.delete_audio_source(source_id)


class AlarmRepository:
    def __init__(self, db):
        self._db = db

    def get(self, alarm_id):
        return self._db.get_alarm(alarm_id)

    def get_all(self, status=None, limit=100, offset=0, room=None, source_type=None):
        return self._db.get_alarms(
            status=status,
            limit=limit,
            offset=offset,
            room=room,
            source_type=source_type,
        )

    def save(self, alarm):
        return self._db.save_alarm(alarm)
