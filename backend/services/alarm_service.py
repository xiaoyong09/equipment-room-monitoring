"""
报警服务
"""

import logging
import queue
import threading
import time
from typing import List, Optional, Callable, Dict
from datetime import datetime, timedelta

from ..models.alarm import Alarm, AlarmStatus, AlarmType
from .database import DatabaseService

logger = logging.getLogger(__name__)


class AlarmService:
    """报警服务"""
    
    def __init__(self, db: DatabaseService):
        self.db = db
        self._queue = queue.Queue()
        self._processing = False
        self._process_thread: Optional[threading.Thread] = None
        self._active_alarms: Dict[str, Alarm] = {}
        self._subscribers: Dict[str, List[Callable]] = {}
        self._cooldown_cache: Dict[str, float] = {}  # 报警冷却缓存
    
    def start(self):
        """启动报警服务"""
        if not self._processing:
            self._processing = True
            self._process_thread = threading.Thread(target=self._process_loop, daemon=True)
            self._process_thread.start()
    
    def stop(self):
        """停止报警服务"""
        self._processing = False
        if self._process_thread:
            self._process_thread.join(timeout=2)
    
    def subscribe(self, event_type: str, callback: Callable):
        """订阅报警事件"""
        if event_type not in self._subscribers:
            self._subscribers[event_type] = []
        self._subscribers[event_type].append(callback)
    
    def _notify(self, alarm: Alarm, event_type: str):
        """通知订阅者"""
        for callback in self._subscribers.get(event_type, []):
            try:
                callback(alarm)
            except Exception as e:
                logger.exception("Notify error: %s", e)
    
    def _process_loop(self):
        """报警处理循环"""
        while self._processing:
            try:
                alarm = self._queue.get(timeout=1)
                self._handle_alarm(alarm)
            except queue.Empty:
                continue
    
    def _handle_alarm(self, alarm: Alarm):
        """处理报警"""
        # 保存到数据库
        self.db.save_alarm(alarm)
        self._active_alarms[alarm.id] = alarm
        
        # 通知订阅者
        self._notify(alarm, 'created')
    
    def create_alarm(self, alarm: Alarm, cooldown: int = 60) -> bool:
        """
        创建报警（带冷却时间）
        
        Args:
            alarm: 报警对象
            cooldown: 冷却时间（秒），同一来源的同类报警在冷却期内不会重复创建
        
        Returns:
            是否成功创建（未在冷却期内）
        """
        # 检查冷却时间
        roi_id = ""
        if isinstance(alarm.data, dict):
            roi_payload = alarm.data.get("roi")
            if isinstance(roi_payload, dict):
                roi_id = str(roi_payload.get("roi_id", "")).strip()

        cache_key = f"{alarm.source_type}:{alarm.source_id}:{alarm.alarm_type.value}:{roi_id}"
        current_time = time.time()
        
        if cache_key in self._cooldown_cache:
            last_time = self._cooldown_cache[cache_key]
            if current_time - last_time < cooldown:
                return False  # 还在冷却期内
        
        # 创建报警
        self._queue.put(alarm)
        self._cooldown_cache[cache_key] = current_time
        
        return True
    
    def resolve_alarm(self, alarm_id: str, handler: str = "", note: str = "") -> bool:
        """解决报警"""
        alarm = self._active_alarms.get(alarm_id)
        if not alarm:
            alarm = self.db.get_alarm(alarm_id)
        
        if not alarm:
            return False
        
        alarm.resolve(note)
        if handler:
            alarm.handler = handler
        
        self.db.save_alarm(alarm)
        self._active_alarms.pop(alarm_id, None)
        self._notify(alarm, 'resolved')
        
        return True

    def assign_alarm(self, alarm_id: str, assignee: str, assigned_by: str = "", due_minutes: int = 30) -> bool:
        alarm = self.db.get_alarm(alarm_id)
        if not alarm:
            return False

        workflow = self._get_workflow(alarm)
        workflow["assigned_to"] = assignee
        workflow["assigned_by"] = assigned_by
        workflow["assigned_at"] = datetime.now().isoformat()
        due_base = alarm.occurred_at if isinstance(alarm.occurred_at, datetime) else datetime.now()
        workflow["due_at"] = (due_base + timedelta(minutes=max(1, int(due_minutes or 1)))).isoformat()
        alarm.data["workflow"] = workflow
        if assignee:
            alarm.handler = assignee
        self.db.save_alarm(alarm)
        self._notify(alarm, 'updated')
        return True

    def apply_note_template(self, alarm_id: str, template_key: str, note: str) -> bool:
        alarm = self.db.get_alarm(alarm_id)
        if not alarm:
            return False

        workflow = self._get_workflow(alarm)
        workflow["note_template_key"] = template_key
        workflow["last_note_at"] = datetime.now().isoformat()
        alarm.data["workflow"] = workflow
        alarm.handle_note = note
        self.db.save_alarm(alarm)
        self._notify(alarm, 'updated')
        return True
    
    def start_handle(self, alarm_id: str, handler: str = "") -> bool:
        """开始处理"""
        alarm = self.db.get_alarm(alarm_id)
        if not alarm:
            return False
        
        alarm.start_handle(handler)
        workflow = self._get_workflow(alarm)
        workflow["acknowledged_by"] = handler
        workflow["acknowledged_at"] = datetime.now().isoformat()
        alarm.data["workflow"] = workflow
        self.db.save_alarm(alarm)
        self._notify(alarm, 'updated')
        
        return True
    
    def close_alarm(self, alarm_id: str) -> bool:
        """关闭报警"""
        alarm = self.db.get_alarm(alarm_id)
        if not alarm:
            return False
        
        alarm.close()
        self.db.save_alarm(alarm)
        self._active_alarms.pop(alarm_id, None)
        self._notify(alarm, 'closed')
        
        return True
    
    def ignore_alarm(self, alarm_id: str) -> bool:
        """忽略报警"""
        alarm = self.db.get_alarm(alarm_id)
        if not alarm:
            return False
        
        alarm.ignore()
        self.db.save_alarm(alarm)
        self._active_alarms.pop(alarm_id, None)
        
        return True
    
    def get_active_alarms(self) -> List[Alarm]:
        """获取活跃报警"""
        return list(self._active_alarms.values())
    
    def get_pending_alarms(self) -> List[Alarm]:
        """获取待处理报警"""
        return self.db.get_pending_alarms()
    
    def get_alarm(self, alarm_id: str) -> Optional[Alarm]:
        """获取报警"""
        return self.db.get_alarm(alarm_id)
    
    def get_alarms(self, status: Optional[AlarmStatus] = None, limit: int = 100,
                   offset: int = 0, room: Optional[str] = None,
                   source_type: Optional[str] = None) -> List[Alarm]:
        """获取报警列表"""
        return self.db.get_alarms(
            status=status,
            limit=limit,
            offset=offset,
            room=room,
            source_type=source_type,
        )
    
    def get_alarm_count(self, status: Optional[AlarmStatus] = None, room: Optional[str] = None,
                        source_type: Optional[str] = None) -> int:
        """获取报警总数"""
        return self.db.count_alarms(status=status, room=room, source_type=source_type)

    @staticmethod
    def _get_workflow(alarm: Alarm) -> Dict:
        workflow = alarm.data.get("workflow")
        if isinstance(workflow, dict):
            return dict(workflow)
        return {}

    @staticmethod
    def _serialize_alarm_with_workflow(alarm: Alarm) -> Dict:
        payload = alarm.to_dict()
        workflow = alarm.data.get("workflow") if isinstance(alarm.data, dict) else {}
        workflow = dict(workflow or {})
        due_at = workflow.get("due_at")
        if due_at:
            try:
                workflow["is_overdue"] = datetime.fromisoformat(due_at) < datetime.now()
            except ValueError:
                workflow["is_overdue"] = False
        else:
            workflow["is_overdue"] = False
        payload["workflow"] = workflow
        return payload

    def get_alarms_with_workflow(
        self,
        status: Optional[AlarmStatus] = None,
        limit: int = 100,
        offset: int = 0,
        room: Optional[str] = None,
        source_type: Optional[str] = None,
    ) -> List[Dict]:
        alarms = self.get_alarms(status=status, limit=limit, offset=offset, room=room, source_type=source_type)
        return [self._serialize_alarm_with_workflow(alarm) for alarm in alarms]

    def get_stats(self, days: int = 30) -> Dict:
        """获取报警统计"""
        return self.db.get_alarm_stats(days)
