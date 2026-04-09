"""
流媒体适配器 - 海康/萤石设备接入
"""

import logging
import requests
import hashlib
import time
from typing import Optional, Tuple
from abc import ABC, abstractmethod

logger = logging.getLogger(__name__)


class StreamAdapter(ABC):
    """流适配器基类"""
    
    @abstractmethod
    def get_rtsp_url(self, **kwargs) -> str:
        """获取RTSP地址"""
        pass
    
    @abstractmethod
    def get_live_url(self, **kwargs) -> str:
        """获取直播地址"""
        pass


class HikvisionAdapter(StreamAdapter):
    """
    海康威视设备适配器
    
    支持协议：
    - RTSP直接拉流
    - GB/T 28181协议接入
    """
    
    @staticmethod
    def get_rtsp_url(
        ip: str,
        user: str,
        password: str,
        channel: int = 1,
        stream_type: str = "main"
    ) -> str:
        """
        生成海康威视RTSP地址
        
        Args:
            ip: 摄像机IP地址
            user: 用户名
            password: 密码
            channel: 通道号，默认1
            stream_type: 码流类型，main(主码流) 或 sub(子码流)
        
        Returns:
            RTSP地址字符串
        """
        stream_path = "main" if stream_type == "main" else "sub"
        
        # 海康威视RTSP URL格式
        # rtsp://[user]:[password]@[ip]:[port]/[codec]/ch[channel]/[stream_type]/av_stream
        rtsp_url = f"rtsp://{user}:{password}@{ip}:554/h264/ch{channel}/{stream_path}/av_stream"
        
        return rtsp_url
    
    @staticmethod
    def get_sub_stream_url(ip: str, user: str, password: str, channel: int = 1) -> str:
        """获取子码流地址（推荐用于AI分析）"""
        return HikvisionAdapter.get_rtsp_url(ip, user, password, channel, "sub")
    
    @staticmethod
    def get_main_stream_url(ip: str, user: str, password: str, channel: int = 1) -> str:
        """获取主码流地址（用于录像存储）"""
        return HikvisionAdapter.get_rtsp_url(ip, user, password, channel, "main")
    
    @staticmethod
    def parse_rtsp_url(rtsp_url: str) -> dict:
        """
        解析RTSP地址
        
        Returns:
            dict包含 ip, user, password, channel, stream_type
        """
        # 简化实现
        result = {
            'ip': '',
            'user': 'admin',
            'password': '',
            'channel': 1,
            'stream_type': 'main'
        }
        
        # 解析格式: rtsp://user:pass@ip:port/...
        if 'rtsp://' in rtsp_url:
            rest = rtsp_url.replace('rtsp://', '')
            if '@' in rest:
                auth_part, rest = rest.split('@', 1)
                if ':' in auth_part:
                    result['user'], result['password'] = auth_part.split(':', 1)
            
            if '@' in rest:
                _, rest = rest.split('@', 1)
            
            if '/' in rest:
                ip_part = rest.split('/')[0]
                if ':' in ip_part:
                    result['ip'] = ip_part.split(':')[0]
                else:
                    result['ip'] = ip_part
        
        return result
    
    @staticmethod
    def test_connection(ip: str, user: str = "admin", password: str = "admin123") -> Tuple[bool, str]:
        """
        测试设备连接
        
        Returns:
            Tuple[is_success, message]
        """
        # 尝试通过HTTP API测试
        try:
            url = f"http://{ip}/ISAPI/System/deviceInfo"
            response = requests.get(url, auth=(user, password), timeout=5)
            if response.status_code == 200:
                return True, "连接成功"
            else:
                return False, f"HTTP错误: {response.status_code}"
        except requests.exceptions.ConnectTimeout:
            return False, "连接超时"
        except requests.exceptions.ConnectionError:
            return False, "无法连接到设备"
        except Exception as e:
            return False, f"错误: {str(e)}"


class EzvizAdapter(StreamAdapter):
    """
    萤石云设备适配器
    
    支持方式：
    - 局域网RTSP直连（推荐，零延迟零费用）
    - 萤石开放平台API
    """
    
    def __init__(self, app_key: str = "", app_secret: str = ""):
        self.app_key = app_key
        self.app_secret = app_secret
        self.base_url = "https://open.ys7.com/api/lapp"
        self._access_token = None
        self._token_expires = 0
    
    def _get_access_token(self) -> Optional[str]:
        """获取访问令牌"""
        if self._access_token and time.time() < self._token_expires:
            return self._access_token
        
        try:
            # 调用萤石API获取token
            # 实际使用时需要替换为真实app_key和app_secret
            url = f"{self.base_url}/token/get"
            data = {
                "appKey": self.app_key,
                "appSecret": self.app_secret
            }
            response = requests.post(url, data=data, timeout=10)
            result = response.json()
            
            if result.get('code') == '200':
                self._access_token = result['data']['accessToken']
                # 令牌有效期30天
                self._token_expires = time.time() + 30 * 24 * 3600
                return self._access_token
        except Exception as e:
            logger.exception("Failed to fetch Ezviz access token")
        
        return None
    
    def get_live_url(self, device_serial: str, channel_no: int = 1) -> Optional[str]:
        """通过API获取直播地址"""
        token = self._get_access_token()
        if not token:
            return None
        
        try:
            url = f"{self.base_url}/v2/live/address/get"
            params = {
                "accessToken": token,
                "deviceSerial": device_serial,
                "channelNo": channel_no,
                "quality": "HD"  # HD高清, SD标清, FLUENT流畅
            }
            response = requests.post(url, data=params, timeout=10)
            result = response.json()
            
            if result.get('code') == '200':
                return result['data']['url']
        except Exception as e:
            logger.exception("Failed to fetch Ezviz live stream URL")
        
        return None
    
    def get_rtsp_url(self, ip: str, user: str = "admin", password: str = "admin123", 
                     channel: int = 1) -> str:
        """
        获取局域网RTSP地址（推荐）
        
        注意：萤石设备默认可能关闭RTSP，需通过EZVIZ Studio或萤石客户端开启
        """
        # 萤石局域网RTSP格式
        return f"rtsp://{user}:{password}@{ip}:554/h264/ch{channel}/main/av_stream"
    
    @staticmethod
    def get_local_rtsp_url(ip: str, user: str = "admin", password: str = "admin123") -> str:
        """获取本地RTSP地址"""
        return f"rtsp://{user}:{password}@{ip}:554/live"


class DahuaAdapter(StreamAdapter):
    """
    大华设备适配器
    """
    
    @staticmethod
    def get_rtsp_url(ip: str, user: str, password: str, channel: int = 1, 
                     stream_type: str = "main") -> str:
        """
        生成大华RTSP地址
        
        Args:
            ip: 摄像机IP
            user: 用户名
            password: 密码
            channel: 通道号
            stream_type: main主码流, sub子码流
        """
        subtype = "0" if stream_type == "main" else "1"
        return f"rtsp://{user}:{password}@{ip}:554/cam/realmonitor?channel={channel}&subtype={subtype}"
    
    @staticmethod
    def get_sub_stream_url(ip: str, user: str, password: str, channel: int = 1) -> str:
        """获取子码流"""
        return DahuaAdapter.get_rtsp_url(ip, user, password, channel, "sub")


class UniviewAdapter(StreamAdapter):
    """
    宇视设备适配器
    """
    
    @staticmethod
    def get_rtsp_url(ip: str, user: str, password: str, channel: int = 1) -> str:
        """生成宇视RTSP地址"""
        return f"rtsp://{user}:{password}@{ip}:554/media/video1"
    
    @staticmethod
    def get_sub_stream_url(ip: str, user: str, password: str, channel: int = 1) -> str:
        """获取子码流"""
        return f"rtsp://{user}:{password}@{ip}:554/media/video2"


class StreamFactory:
    """
    流媒体工厂
    
    根据设备类型自动选择合适的适配器
    """
    
    ADAPTERS = {
        'hikvision': HikvisionAdapter,
        'ezviz': EzvizAdapter,
        'dahua': DahuaAdapter,
        'uniview': UniviewAdapter
    }
    
    @classmethod
    def get_adapter(cls, device_type: str) -> StreamAdapter:
        """获取适配器"""
        adapter_class = cls.ADAPTERS.get(device_type.lower())
        if not adapter_class:
            raise ValueError(f"不支持的设备类型: {device_type}")
        return adapter_class()
    
    @classmethod
    def create_stream_url(cls, device_type: str, **kwargs) -> str:
        """
        创建流地址
        
        Args:
            device_type: 设备类型 (hikvision, ezviz, dahua, uniview)
            **kwargs: 设备参数
        """
        device_type = str(device_type).lower()
        
        if device_type == 'hikvision':
            return HikvisionAdapter.get_rtsp_url(
                kwargs.get('ip'),
                kwargs.get('user'),
                kwargs.get('password'),
                kwargs.get('channel', 1),
                kwargs.get('stream_type', 'sub')
            )
        elif device_type == 'ezviz':
            adapter = cls.get_adapter(device_type)
            if 'local' in kwargs and kwargs['local']:
                return EzvizAdapter.get_local_rtsp_url(
                    kwargs.get('ip'),
                    kwargs.get('user'),
                    kwargs.get('password')
                )
            return adapter.get_rtsp_url(
                kwargs.get('ip'),
                kwargs.get('user'),
                kwargs.get('password')
            )
        elif device_type == 'dahua':
            return DahuaAdapter.get_rtsp_url(
                kwargs.get('ip'),
                kwargs.get('user'),
                kwargs.get('password'),
                kwargs.get('channel', 1),
                kwargs.get('stream_type', 'sub')
            )
        elif device_type == 'uniview':
            return UniviewAdapter.get_rtsp_url(
                kwargs.get('ip'),
                kwargs.get('user'),
                kwargs.get('password'),
                kwargs.get('channel', 1)
            )
        
        raise ValueError(f"无法创建流地址: {device_type}")
    
    @classmethod
    def detect_device_type(cls, rtsp_url: str) -> Optional[str]:
        """根据RTSP地址自动检测设备类型"""
        if 'hikvision' in rtsp_url.lower() or 'Streaming' in rtsp_url:
            return 'hikvision'
        elif 'ezviz' in rtsp_url.lower() or 'ys7' in rtsp_url.lower():
            return 'ezviz'
        elif 'cam/realmonitor' in rtsp_url:
            return 'dahua'
        elif 'media/video' in rtsp_url:
            return 'uniview'
        return None
