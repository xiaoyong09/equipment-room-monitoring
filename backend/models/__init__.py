"""
数据模型
"""

from .camera import Camera, CameraType
from .sensor import Sensor, SensorType, SensorData
from .alarm import Alarm, AlarmType, AlarmLevel
from .config import SystemConfig

__all__ = ['Camera', 'CameraType', 'Sensor', 'SensorType', 'SensorData', 'Alarm', 'AlarmType', 'AlarmLevel', 'SystemConfig']
