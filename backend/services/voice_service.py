"""
语音服务
"""

import logging
import queue
import threading
import time
import base64
import os
import tempfile

logger = logging.getLogger(__name__)

try:
    import pyttsx3
    PYTTSX3_AVAILABLE = True
except ImportError:
    PYTTSX3_AVAILABLE = False


class VoiceService:
    """语音服务"""
    
    PRESET_MESSAGES = {
        'fire': '注意！检测到火情，请立即检查！',
        'smoke': '注意！检测到烟雾，请立即检查！',
        'water_leak': '注意！检测到水浸，请立即检查！',
        'intrusion': '警告！检测到非法入侵！',
        'temp_high': '温度过高告警，请检查设备！',
        'sensor_alarm': '传感器告警，请及时处理！',
        'welcome': '欢迎使用设备机房智能监控系统。',
        'test': '语音测试正常。'
    }
    
    def __init__(self, enabled: bool = True, volume: float = 0.8):
        self.enabled = enabled
        self.volume = volume
        self._queue = queue.Queue()
        self._playing = False
        self._player_thread = None
        self._tts_engine = None
        
        if enabled:
            self._init_tts()

    def configure(self, enabled=None, volume=None):
        if volume is not None:
            self.set_volume(volume)

        if enabled is None or bool(enabled) == self.enabled:
            return

        self.enabled = bool(enabled)
        if self.enabled and self._tts_engine is None:
            self._init_tts()
    
    def _init_tts(self):
        """初始化TTS引擎"""
        if PYTTSX3_AVAILABLE:
            try:
                self._tts_engine = pyttsx3.init()
                self._tts_engine.setProperty('volume', self.volume)
                voices = self._tts_engine.getProperty('voices')
                for voice in voices:
                    if 'chinese' in voice.name.lower() or 'zh' in voice.id.lower():
                        self._tts_engine.setProperty('voice', voice.id)
                        break
            except Exception as e:
                logger.exception("TTS init error: %s", e)
                self._tts_engine = None
    
    def start(self):
        """启动语音服务"""
        if self.enabled and not self._player_thread:
            self._playing = True
            self._player_thread = threading.Thread(target=self._play_loop, daemon=True)
            self._player_thread.start()
    
    def stop(self):
        """停止语音服务"""
        self._playing = False
        if self._player_thread:
            self._player_thread.join(timeout=2)
    
    def _play_loop(self):
        """播放循环"""
        while self._playing:
            try:
                task = self._queue.get(timeout=1)
                self._execute_task(task)
            except queue.Empty:
                continue
    
    def _execute_task(self, task: dict):
        """执行播放任务"""
        text = task.get('text', '')
        preset_key = task.get('preset', '')
        
        if preset_key and preset_key in self.PRESET_MESSAGES:
            text = self.PRESET_MESSAGES[preset_key]
        
        if not text:
            return
        
        if self._tts_engine:
            try:
                self._tts_engine.say(text)
                self._tts_engine.runAndWait()
            except Exception as e:
                logger.exception("TTS play error: %s", e)
    
    def speak(self, text: str):
        """播放文本"""
        if self.enabled:
            self._queue.put({'text': text, 'preset': None})
    
    def speak_preset(self, preset_key: str):
        """播放预置消息"""
        if self.enabled and preset_key in self.PRESET_MESSAGES:
            self._queue.put({'text': '', 'preset': preset_key})
    
    def speak_alarm(self, alarm_type: str):
        """播放报警语音"""
        type_key = alarm_type.lower()
        if type_key in ['fire', 'smoke', 'water_leak', 'intrusion', 'temp_high']:
            self.speak_preset(type_key)
        else:
            self.speak_preset('sensor_alarm')
    
    def set_volume(self, volume: float):
        """设置音量"""
        self.volume = max(0.0, min(1.0, volume))
        if self._tts_engine:
            self._tts_engine.setProperty('volume', self.volume)
    
    def test(self):
        """测试语音"""
        self.speak('语音服务测试正常。')
