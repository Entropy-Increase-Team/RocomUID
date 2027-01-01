import json
import httpx
import msgspec
import asyncio
import time
from gsuid_core.logger import logger
from typing import Dict, Any, Union, Literal, Optional
from .models import UserInfo, PetList
from ..rocom_config.rocom_config import RC_CONFIG
import uuid

app_info_list = {
    "qq": ["102802421", 2, 1],
    "qqmini": ["1112470186", 2, 1],
    "wx": ["wx9a5bc2cdcaff1af1", 1, 0],
    "wxmini": ["wx9a5bc2cdcaff1af1", 1, 0]
}

# 远行商人
MERCHANT_ROUND_HOURS = (8, 12, 16, 20)


class TEXTAPI():
    base_url = "text_url"
    def __init__(self, wegame_api_key: str = "", timeout: float = 15.0):
        """
        初始化客户端
        :param authorization: QQ 授权 token (Bearer JWT)
        :param act_id: 活动 ID
        """
        self.wegame_api_key = wegame_api_key
        self.timeout = timeout
        self._client: Optional[httpx.AsyncClient] = None
        self.last_error_message: str = ""
    
    def _clear_last_error(self) -> None:
        self.last_error_message = ""
    
    def _set_last_error(self, message: str) -> None:
        self.last_error_message = message
    
    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(timeout=self.timeout)
        return self._client
    
    def _rocom_headers(self, fw_token: str) -> Dict[str, str]:
        """游戏数据查询接口的请求头 (scope=game:rocom)"""
        headers = {
            "X-Framework-Token": fw_token
        }
        if self.wegame_api_key:
            headers["X-API-Key"] = self.wegame_api_key
        return headers
    
    def _wegame_headers(
        self, fw_token: str = "", user_identifier: str = ""
    ) -> Dict[str, str]:
        """登录/账号管理接口的请求头 (scope=wegame)"""
        headers = {}
        if self.wegame_api_key:
            headers["X-API-Key"] = self.wegame_api_key
        
        if fw_token:
            headers["X-Framework-Token"] = fw_token
        if user_identifier:
            headers["X-User-Identifier"] = self._sanitize_uid(user_identifier)
        return headers
    
    async def _request(
        self,
        method: str,
        path: str,
        headers: Dict[str, str],
        params: Optional[Dict] = None,
        json_data: Optional[Dict] = None,
    ) -> Optional[Dict]:
        try:
            self._clear_last_error()
            client = await self._get_client()

            if method == "GET":
                resp = await client.get(f"{self.base_url}{path}", headers=headers, params=params)
            elif method == "POST":
                resp = await client.post(f"{self.base_url}{path}", headers=headers, json=json_data, params=params)
            elif method == "DELETE":
                resp = await client.delete(f"{self.base_url}{path}", headers=headers)
            else:
                logger.error(f"[Rocom API] 不支持的 HTTP 方法: {method}")
                self._set_last_error(f"不支持的 HTTP 方法: {method}")
                return None
            # print(str(resp.json()))
            if resp.status_code == 202:
                now_time = time.time()
                # print(now_time)
                task_json = resp.json()
                task_id = task_json['data']['task_id']
                while time.time() - now_time <= 300:
                    # print(time.time())
                    task_resp = await client.get(f"{self.base_url}/api/v1/games/rocom/ingame/tasks/{task_id}", headers=headers)
                    #print(str(task_resp.json()))
                    task_json = task_resp.json()
                    if task_json['data'].get('status', '') in ['running', 'queued']:
                        #print(task_json['data'].get('status', ''))
                        logger.info(f"排队中，已等待{int(time.time() - now_time)}S")
                        await asyncio.sleep(3)
                    else:
                        logger.info(f"数据获取成功，等待时间{int(time.time() - now_time)}S")
                        resp = task_resp
                        break
                    
            # print(time.time())
            if resp.status_code != 200:
                body_hint = resp.text[:300] if resp.text else ""
                try:
                    body_json = resp.json()
                    body_hint = body_json.get("message") or body_hint
                except Exception:
                    pass
                logger.warning(f"[Rocom API] {path} HTTP 错误: {resp.status_code} {body_hint}")
                self._set_last_error(f"HTTP {resp.status_code}: {body_hint}".strip(": "))
                return None

            if not resp.text or not resp.text.strip():
                logger.warning(f"[Rocom API] {path} 响应为空")
                self._set_last_error("响应为空")
                return None

            try:
                data = resp.json()
            except Exception as json_err:
                logger.warning(f"[Rocom API] {path} JSON 解析失败: {json_err}, 响应内容: {resp.text[:200]}")
                self._set_last_error("JSON 解析失败")
                return None

            if data.get("code") != 0:
                err_message = data.get("message", "未知")
                logger.warning(f"[Rocom API] {path} 错误: {err_message}")
                self._set_last_error(str(err_message))
                return None
            return data.get("data", {})
        except httpx.TimeoutException:
            logger.error(f"[Rocom API] {method} {path} 请求超时")
            self._set_last_error("请求超时")
            return None
        except httpx.RequestError as e:
            logger.error(f"[Rocom API] {method} {path} 请求失败: {e}")
            self._set_last_error(f"请求失败: {e}")
            return None
        except Exception as e:
            logger.error(f"[Rocom API] {method} {path} 异常: {e}")
            self._set_last_error(f"异常: {e}")
            return None
    
    async def get_home_info(self, uid: str):
        """
        获取游戏信息接口
        """
        params = {"uid": uid, "wait_ms":20000}
        data = await self._request(
            "GET",
            "/api/v1/games/rocom/ingame/home/info",
            self._wegame_headers(),
            params=params,
        )
        #print(f'{data}')
        return data

    async def get_home_pet_data(self, uid: str):
        """
        获取家园精灵数据接口
        """
        params = {"uid": uid, "wait_ms": 20000}
        data = await self._request(
            "GET",
            "/api/v1/games/rocom/ingame/pet/data",
            self._wegame_headers(),
            params=params,
        )
        return data

    async def get_merchant_info_cs(self, shopid):
        params = {"shop_id": shopid, "wait_ms":5000}
        nowtime = time.time() * 1000
        data = await self._request(
            "POST",
            "/api/v1/games/rocom/ingame/merchant/info",
            self._wegame_headers(),
            json_data=params,
        )
        
        print(f'{shopid}:{data}')
        return data

class WegameApi():
    base_url = "https://wegame.shallow.ink"
    
    def __init__(self, wegame_api_key: str = RC_CONFIG.get_config("RC_wegame_key").data, timeout: float = 15.0):
        """
        初始化客户端
        :param authorization: QQ 授权 token (Bearer JWT)
        :param act_id: 活动 ID
        """
        self.wegame_api_key = wegame_api_key
        self.timeout = timeout
        self._client: Optional[httpx.AsyncClient] = None
        self.last_error_message: str = ""
        self.last_merchant_source: str = ""
        self._item_icon_cache: Dict[int, str] = {}
        self._profile_asset_cache: Dict[tuple, tuple] = {}
    
    def _clear_last_error(self) -> None:
        self.last_error_message = ""
    
    def _set_last_error(self, message: str) -> None:
        self.last_error_message = message
    
    async def _get_last_error(self) -> None:
        return self.last_error_message
    
    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(timeout=self.timeout)
        return self._client
    
    def _rocom_headers(self, fw_token: str, user_id: str = "") -> Dict[str, str]:
        """游戏数据查询接口的请求头 (scope=game:rocom)"""
        headers = {
            "X-Framework-Token": fw_token
        }
        if self.wegame_api_key:
            headers["X-API-Key"] = self.wegame_api_key
        if user_id:
            headers["X-User-Identifier"] = self._sanitize_uid(user_id)
        return headers
    
    def _wegame_headers(
        self, fw_token: str = "", user_identifier: str = ""
    ) -> Dict[str, str]:
        """登录/账号管理接口的请求头 (scope=wegame)"""
        headers = {}
        if self.wegame_api_key:
            headers["X-API-Key"] = self.wegame_api_key
        
        if fw_token:
            headers["X-Framework-Token"] = fw_token
        if user_identifier:
            headers["X-User-Identifier"] = self._sanitize_uid(user_identifier)
        return headers
    
    async def _request(
        self,
        method: str,
        path: str,
        headers: Dict[str, str],
        params: Optional[Dict] = None,
        json_data: Optional[Dict] = None,
        full: bool = False,
    ) -> Optional[Dict]:
        try:
            self._clear_last_error()
            client = await self._get_client()

            if method == "GET":
                resp = await client.get(f"{self.base_url}{path}", headers=headers, params=params)
            elif method == "POST":
                resp = await client.post(f"{self.base_url}{path}", headers=headers, json=json_data, params=params)
            elif method == "DELETE":
                resp = await client.delete(f"{self.base_url}{path}", headers=headers)
            else:
                logger.error(f"[Rocom API] 不支持的 HTTP 方法: {method}")
                self._set_last_error(f"不支持的 HTTP 方法: {method}")
                return None
            # print(str(resp.json()))
            if resp.status_code == 202:
                now_time = time.time()
                # print(now_time)
                task_json = resp.json()
                task_id = task_json['data']['task_id']
                while time.time() - now_time <= 300:
                    # print(time.time())
                    task_resp = await client.get(f"{self.base_url}/api/v1/games/rocom/ingame/tasks/{task_id}", headers=headers)
                    #print(str(task_resp.json()))
                    task_json = task_resp.json()
                    if task_json['data'].get('status', '') in ['running', 'queued']:
                        #print(task_json['data'].get('status', ''))
                        logger.info(f"排队中，已等待{int(time.time() - now_time)}S")
                        await asyncio.sleep(3)
                    else:
                        logger.info(f"数据获取成功，等待时间{int(time.time() - now_time)}S")
                        resp = task_resp
                        break
                    
            # print(time.time())
            if resp.status_code != 200:
                body_hint = resp.text[:300] if resp.text else ""
                try:
                    body_json = resp.json()
                    body_hint = body_json.get("message") or body_hint
                except Exception:
                    pass
                logger.warning(f"[Rocom API] {path} HTTP 错误: {resp.status_code} {body_hint}")
                self._set_last_error(f"HTTP {resp.status_code}: {body_hint}".strip(": "))
                return None

            if not resp.text or not resp.text.strip():
                logger.warning(f"[Rocom API] {path} 响应为空")
                self._set_last_error("响应为空")
                return None

            try:
                data = resp.json()
            except Exception as json_err:
                logger.warning(f"[Rocom API] {path} JSON 解析失败: {json_err}, 响应内容: {resp.text[:200]}")
                self._set_last_error("JSON 解析失败")
                return None

            if data.get("code") != 0:
                err_message = data.get("message", "未知")
                logger.warning(f"[Rocom API] {path} 错误: {err_message}")
                self._set_last_error(str(err_message))
                return None
            if full:
                return data
            return data.get("data", {})
        except httpx.TimeoutException:
            logger.error(f"[Rocom API] {method} {path} {params} 请求超时")
            self._set_last_error("请求超时")
            return None
        except httpx.RequestError as e:
            logger.error(f"[Rocom API] {method} {path} 请求失败: {e}")
            self._set_last_error(f"请求失败: {e}")
            return None
        except Exception as e:
            logger.error(f"[Rocom API] {method} {path} 异常: {e}")
            self._set_last_error(f"异常: {e}")
            return None
    
    def _sanitize_uid(self, uid: str) -> str:
        """参考 Go 端的 SanitizeStrictInput 逻辑"""
        import re
        if not uid: return ""
        uid = str(uid).strip()
        # 注意：服务器端 Go 逻辑允许字母、数字以及中日韩字符。
        cleaned = re.sub(r'[^a-zA-Z0-9_\- \u4e00-\u9fa5]', '', uid)
        return cleaned.strip()
    
    # ─── 登录相关 ───
    
    async def wechat_qr_login(
        self, user_identifier: str = ""
    ) -> Optional[Dict]:
        """发起微信扫码登录，返回 frameworkToken + qr_image (URL)"""
        params = {"client_type": "bot", "client_id": "gscore"}
        if user_identifier:
            params["user_identifier"] = self._sanitize_uid(user_identifier)
        return await self._request(
            "GET",
            "/api/v1/login/wegame/wechat/qr",
            self._wegame_headers(user_identifier=user_identifier),
            params=params,
        )
    
    async def wechat_qr_status(
        self, fw_token: str, user_identifier: str = ""
    ) -> Optional[Dict]:
        """轮询微信扫码状态"""
        params = {}
        if user_identifier:
            params["user_identifier"] = self._sanitize_uid(user_identifier)
        return await self._request(
            "GET",
            "/api/v1/login/wegame/wechat/status",
            self._wegame_headers(
                fw_token, user_identifier=user_identifier
            ),
            params=params,
        )
    
    async def get_qq_token(
        self, fw_token: str, user_identifier: str = ""
    ) -> Optional[Dict]:
        """查询 QQ 扫码凭证"""
        user_identifier = self._sanitize_uid(user_identifier)
        params = {}
        if user_identifier:
            params["user_identifier"] = user_identifier
        return await self._request(
            "GET",
            "/api/v1/login/wegame/token",
            self._wegame_headers(fw_token, user_identifier),
            params=params,
        )

    async def get_wechat_token(
        self, fw_token: str, user_identifier: str = ""
    ) -> Optional[Dict]:
        """查询微信扫码凭证"""
        user_identifier = self._sanitize_uid(user_identifier)
        params = {}
        if user_identifier:
            params["user_identifier"] = user_identifier
        return await self._request(
            "GET",
            "/api/v1/login/wegame/wechat/token",
            self._wegame_headers(fw_token, user_identifier),
            params=params,
        )
    
    async def qq_qr_login(self, user_identifier: str = "") -> Optional[Dict]:
        """发起 QQ 扫码登录，返回 frameworkToken + qr_image (base64)"""
        params = {"client_type": "bot", "client_id": "gscore"}
        if user_identifier:
            params["user_identifier"] = self._sanitize_uid(user_identifier)
        return await self._request(
            "GET",
            "/api/v1/login/wegame/qr",
            self._wegame_headers(user_identifier=user_identifier),
            params=params,
        )
    
    async def qq_qr_status(
        self, fw_token: str, user_identifier: str = ""
    ) -> Optional[Dict]:
        """轮询 QQ 扫码状态"""
        params = {}
        if user_identifier:
            params["user_identifier"] = self._sanitize_uid(user_identifier)
        return await self._request(
            "GET",
            "/api/v1/login/wegame/status",
            self._wegame_headers(
                fw_token, user_identifier=user_identifier
            ),
            params=params,
        )
    
    async def create_binding(
        self, fw_token: str, user_identifier: str
    ) -> Optional[Dict]:
        """将匿名创建的 frameworkToken 通过 API Key 绑定给用户，从而获得持久授权"""
        user_identifier = self._sanitize_uid(user_identifier)
        payload = {
            "framework_token": fw_token,
            "user_identifier": user_identifier,
            "client_type": "bot",
            "client_id": "gscore",
        }
        return await self._request(
            "POST",
            "/api/v1/user/bindings",
            # 这里必须带 API Key
            self._wegame_headers(user_identifier=user_identifier),
            json_data=payload,
        )
    
    # ─── 洛克王国游戏数据 ───

    async def get_role(
        self,
        fw_token: str,
        user_id: str = "",
        account_type: int | None = None,
    ) -> Optional[Dict]:
        """角色资料"""
        params = {}
        if account_type:
            params["account_type"] = account_type
        return await self._request(
            "GET",
            "/api/v1/games/rocom/profile/role",
            self._rocom_headers(fw_token, user_id),
            params=params,
        )

    async def get_evaluation(
        self,
        fw_token: str,
        user_id: str = "",
        account_type: int | None = None,
    ) -> Optional[Dict]:
        """AI 维度评价"""
        params = {}
        if account_type:
            params["account_type"] = account_type
        return await self._request(
            "GET",
            "/api/v1/games/rocom/profile/evaluation",
            self._rocom_headers(fw_token, user_id),
            params=params,
        )

    async def get_pet_summary(
        self,
        fw_token: str,
        user_id: str = "",
        account_type: int | None = None,
    ) -> Optional[Dict]:
        """精灵摘要"""
        params = {}
        if account_type:
            params["account_type"] = account_type
        return await self._request(
            "GET",
            "/api/v1/games/rocom/profile/pet-summary",
            self._rocom_headers(fw_token, user_id),
            params=params,
        )

    async def get_collection(
        self,
        fw_token: str,
        user_id: str = "",
        account_type: int | None = None,
    ) -> Optional[Dict]:
        """收藏数据"""
        params = {}
        if account_type:
            params["account_type"] = account_type
        return await self._request(
            "GET",
            "/api/v1/games/rocom/profile/collection",
            self._rocom_headers(fw_token, user_id),
            params=params,
        )

    async def get_battle_overview(
        self,
        fw_token: str,
        user_id: str = "",
        account_type: int | None = None,
    ) -> Optional[Dict]:
        """对战总览"""
        params = {}
        if account_type:
            params["account_type"] = account_type
        return await self._request(
            "GET",
            "/api/v1/games/rocom/profile/battle-overview",
            self._rocom_headers(fw_token, user_id),
            params=params,
        )

    async def get_battle_list(
        self,
        fw_token: str,
        user_id: str = "",
        page_size: int = 4,
        after_time: str = "",
        zone: int | None = None,
    ) -> Optional[Dict]:
        """对战记录列表"""
        params: Dict[str, Any] = {"page_size": page_size}
        if after_time:
            params["after_time"] = after_time
        if zone is not None:
            params["zone"] = zone
        return await self._request(
            "GET",
            "/api/v1/games/rocom/battle/list",
            self._rocom_headers(fw_token, user_id),
            params=params,
        )
    
    async def get_pets(
        self,
        fw_token: str,
        user_id: str = "",
        pet_subset: int = 0,
        page_no: int = 1,
        page_size: int = 10,
        zone: int | None = None,
    ) -> Optional[Dict]:
        """精灵列表"""
        params = {
            "pet_subset": pet_subset,
            "page_no": page_no,
            "page_size": page_size,
        }
        if zone is not None:
            params["zone"] = zone
        return await self._request(
            "GET",
            "/api/v1/games/rocom/battle/pets",
            self._rocom_headers(fw_token, user_id),
            params,
        )
    
    async def get_pet_collection_ranking(
        self,
        rank_type: str = 'glass',
        limit: int = 10,
        uid: str = '',
        resolve_names: bool = True,
    ) -> Optional[Dict]:
        """炫彩/异色排行榜"""
        if rank_type not in ('glass', 'shining'):
            self._set_last_error(f'不支持的排行类型: {rank_type}')
            return None

        try:
            limit_int = int(limit)
        except (TypeError, ValueError):
            limit_int = 10
        params: Dict[str, Any] = {'limit': max(1, min(limit_int, 100))}
        if uid:
            params['uid'] = self._sanitize_uid(uid)
        if resolve_names:
            params['resolve_names'] = 'true'

        return await self._request(
            'GET',
            f'/api/v1/games/rocom/ingame/player/card/pet-stats/rankings/{rank_type}',
            self._wegame_headers(),
            params=params,
        )

    async def get_profile_asset(
        self,
        asset_type: str,
        asset_id: Any,
        ttl: int = 21600,
    ) -> Optional[Dict]:
        """查询单个个人名片信息（avatar / card_skin / label）"""
        try:
            asset_id_str = str(int(asset_id))
        except (TypeError, ValueError):
            return None
        if asset_id_str in ('', '0'):
            return None

        cache_key = (asset_type, asset_id_str)
        now = time.time()
        cached = self._profile_asset_cache.get(cache_key)
        if cached and now - cached[0] < ttl:
            return cached[1]

        data = await self._request(
            'GET',
            f'/api/v1/games/rocom/wiki/profile-assets/{asset_type}/{asset_id_str}',
            self._wegame_headers(),
        )
        if isinstance(data, dict):
            self._profile_asset_cache[cache_key] = (now, data)
            return data
        return None
    
    async def get_home_info(self, uid: str):
        """
        获取游戏信息接口
        """
        params = {"uid": uid, "wait_ms":20000}
        data = await self._request(
            "GET",
            "/api/v1/games/rocom/ingame/home/info",
            self._wegame_headers(),
            params=params,
        )
        #print(f'{data}')
        return data

    async def get_home_pet_data(self, uid: str):
        """
        获取家园精灵数据接口
        """
        params = {"uid": uid, "wait_ms": 20000}
        data = await self._request(
            "GET",
            "/api/v1/games/rocom/ingame/pet/data",
            self._wegame_headers(),
            params=params,
        )
        return data

    async def get_home_scene_info(self, uid: str, wait_ms: int = 20000):
        """家园场景"""
        params = {"uid": uid, "wait_ms": wait_ms}
        data = await self._request(
            "GET",
            "/api/v1/games/rocom/ingame/home/scene-info",
            self._wegame_headers(),
            params=params,
        )
        return data

    async def search_egg(self, height: float, weight: float, page_no: int = 1, page_size: int = 100):
        """
        孵蛋反查接口：按身高(m)、体重(kg)查询可能精灵蛋。
        """
        params = {
            "height": height,
            "weight": weight,
            "page_no": page_no,
            "page_size": page_size,
        }
        return await self._request(
            "GET",
            "/api/v1/games/rocom/egg/search",
            self._wegame_headers(),
            params=params,
        )

    async def get_wiki_pet_by_name(self, name: str) -> Optional[Dict]:
        """按名称查询魔法书精灵，并获取图鉴绘制所需的分段数据。"""
        search_data = await self._request(
            "GET",
            "/api/v1/games/rocom/wiki/pets",
            self._wegame_headers(),
            params={"q": name, "page_no": 1, "page_size": 20},
        )
        if search_data is None:
            return None

        items = search_data.get("items", [])
        if not isinstance(items, list):
            items = []
        exact_item = next(
            (
                item for item in items
                if isinstance(item, dict)
                and name in {
                    str(item.get("name", "")),
                    f'{item.get("name", "")}{item.get("form", "")}',
                    f'{item.get("form", "")}{item.get("name", "")}',
                }
            ),
            None,
        )
        pet_item = exact_item or next(
            (item for item in items if isinstance(item, dict)), None
        )
        if not pet_item or not pet_item.get("pet_id"):
            self._set_last_error("魔法书未找到该精灵")
            return None

        pet_id = int(pet_item["pet_id"])
        paths = {
            "overview": f"/api/v1/games/rocom/wiki/pets/{pet_id}",
            "profile": f"/api/v1/games/rocom/wiki/pets/{pet_id}/profile",
            "family": f"/api/v1/games/rocom/wiki/pets/{pet_id}/family",
            "skills": f"/api/v1/games/rocom/wiki/pets/{pet_id}/skills",
        }
        results = await asyncio.gather(
            *(
                self._request("GET", path, self._wegame_headers())
                for path in paths.values()
            )
        )
        if any(result is None for result in results):
            if not self.last_error_message:
                self._set_last_error("魔法书精灵详情数据不完整")
            return None
        return dict(zip(paths, results))
    
    async def get_merchant_info_cs(self, shopid):
        params = {"shop_id": shopid, "wait_ms":5000}
        nowtime = time.time() * 1000
        data = await self._request(
            "POST",
            "/api/v1/games/rocom/ingame/merchant/info",
            self._wegame_headers(),
            json_data=params,
        )
        
        #print(f'{shopid}:{data}')
        return data

    async def get_item_icon(self, item_id: Any) -> Optional[str]:
        """按物品 ID 查询 Wiki 物品图标 URL"""
        try:
            item_id_int = int(item_id)
        except (TypeError, ValueError):
            return None
        if item_id_int <= 0:
            return None

        cached = self._item_icon_cache.get(item_id_int)
        if cached:
            return cached

        for item_kind in ('bag', 'visual'):
            data = await self._request(
                'GET',
                f'/api/v1/games/rocom/wiki/items/{item_kind}/{item_id_int}',
                self._wegame_headers(),
            )
            if not isinstance(data, dict):
                continue
            icon = data.get('icon') or data.get('big_icon')
            if icon:
                self._item_icon_cache[item_id_int] = str(icon)
                return str(icon)

        logger.warning(f'[Rocom API] 物品图标查询失败: item_id={item_id_int}')
        return None

    def _build_merchant_item_time(
        self,
        item: Dict[str, Any],
        now: float,
    ) -> tuple[str, str]:
        """组装单个商品展示用的开始 / 结束时间。"""
        local_now = time.localtime(now)

        def day_ts(hour: int) -> float:
            return time.mktime(
                (
                    local_now.tm_year,
                    local_now.tm_mon,
                    local_now.tm_mday,
                    hour,
                    0,
                    0,
                    local_now.tm_wday,
                    local_now.tm_yday,
                    local_now.tm_isdst,
                )
            )

        round_hour = MERCHANT_ROUND_HOURS[0]
        for hour in MERCHANT_ROUND_HOURS:
            if local_now.tm_hour >= hour:
                round_hour = hour
        round_start_ts = day_ts(round_hour)

        try:
            next_refresh_time = int(item.get('next_refresh_time') or 0)
        except (TypeError, ValueError):
            next_refresh_time = 0
        try:
            disable_time = int(item.get('disable_time') or 0)
        except (TypeError, ValueError):
            disable_time = 0

        if next_refresh_time > 0:
            start_ts = round_start_ts
            end_ts = next_refresh_time
        else:
            start_ts = day_ts(MERCHANT_ROUND_HOURS[0])
            end_ts = disable_time if disable_time > 0 else round_start_ts + 4 * 3600

        return (
            time.strftime('%m月%d日 %H:%M', time.localtime(start_ts)),
            time.strftime('%H:%M', time.localtime(end_ts)),
        )

    @staticmethod
    def _parse_ingame_price(price: Any) -> int:
        """解析 Ingame 价格结构"""
        if isinstance(price, dict):
            for key in ('real', 'origin'):
                node = price.get(key)
                if isinstance(node, dict):
                    amount = node.get('amount')
                else:
                    amount = node
                if amount is None or amount == '':
                    continue
                try:
                    return int(amount)
                except (TypeError, ValueError):
                    continue
            return 0

        try:
            return int(price)
        except (TypeError, ValueError):
            return 0

    async def _build_ingame_merchant_products(self, raw: Dict[str, Any]) -> list:
        """把 Ingame 商店响应整理成与旧接口一致的 products 列表。"""
        data = raw.get('data') or {}
        if not isinstance(data, dict):
            return []

        goods = data.get('goods')
        if not isinstance(goods, list) or not goods:
            logger.warning('[Rocom API] Ingame 远行商人接口未返回商品数据')
            return []

        mapping = raw.get('goods_mapping')
        if not isinstance(mapping, list):
            mapping = data.get('goods_mapping') or []

        name_by_goods_id: Dict[str, str] = {}
        item_id_by_goods_id: Dict[str, Any] = {}
        for item in mapping:
            if not isinstance(item, dict):
                continue
            goods_id = item.get('goods_id')
            if goods_id is None:
                continue
            name_by_goods_id[str(goods_id)] = str(item.get('goods_name') or '')
            item_id_by_goods_id[str(goods_id)] = item.get('item_id')

        now = time.time()

        # 当前时间已经越过返回的刷新时间戳，这份数据不是本轮
        refresh_times = []
        for item in goods:
            if not isinstance(item, dict):
                continue
            try:
                next_refresh_time = int(item.get('next_refresh_time') or 0)
            except (TypeError, ValueError):
                continue
            if next_refresh_time > 0:
                refresh_times.append(next_refresh_time)
        if refresh_times and min(refresh_times) <= now:
            logger.warning(
                f'[Rocom API] Ingame 远行商人接口返回旧一轮数据 '
                f'now={int(now)}, min(next_refresh_time)={min(refresh_times)}'
            )
            return []

        products = []
        for item in goods:
            if not isinstance(item, dict):
                continue
            goods_key = str(item.get('goods_id'))
            name = (
                name_by_goods_id.get(goods_key)
                or str(item.get('goods_name') or item.get('name') or '').strip()
            )
            item_id = item_id_by_goods_id.get(goods_key)
            if not name:
                name = '未知商品'
                logger.warning(
                    f'[Rocom API] Ingame 远行商人商品名称缺失, 使用未知商品: '
                    f'goods_id={goods_key}, item_id={item_id}'
                )

            image = await self.get_item_icon(item_id)
            if not image:
                logger.warning(
                    f'[Rocom API] Ingame 远行商人商品图标缺失, 使用空白占位: '
                    f'goods_id={goods_key}, item_id={item_id}, name={name}'
                )
                image = ''

            price = self._parse_ingame_price(item.get('price'))
            try:
                buy_limit_num = int(item.get('limit_buy_num') or 0)
            except (TypeError, ValueError):
                buy_limit_num = 0

            starttime, endtime = self._build_merchant_item_time(item, now)

            products.append(
                {
                    'name': name,
                    'goods_name': name,
                    'goods_id': goods_key,
                    'image': image,
                    'iconUrl': image,
                    'starttime': starttime,
                    'endtime': endtime,
                    'price': price,
                    'buy_limit_num': buy_limit_num,
                    'isHot': False,
                    'isEnded': False,
                }
            )

        return products

    async def get_ingame_merchant_info(
        self,
        shop_id: Optional[int] = None,
        wait_ms: int = 5000,
    ) -> list:
        """远行商人商店信息Ingame"""
        payload: Dict[str, Any] = {'wait_ms': int(wait_ms)}
        if shop_id:
            payload['shop_id'] = int(shop_id)

        raw = await self._request(
            'POST',
            '/api/v1/games/rocom/ingame/merchant/info',
            self._wegame_headers(),
            json_data=payload,
            full=True,
        )
        if not isinstance(raw, dict):
            return []
        return await self._build_ingame_merchant_products(raw)

    async def get_merchant_info(self, refresh: bool = False):
        """
        获取游戏信息接口
        """
        params = {"refresh": "true" if refresh else "false"}
        nowtime = time.time() * 1000
        data = await self._request(
            "GET",
            "/api/v1/games/rocom/merchant/info",
            self._wegame_headers(),
            params=params,
        )
        if data is None:
            return []

        activities = data.get("merchantActivities")
        if activities is None:
            activities = data.get("merchant_activities")
        activity = activities[0] if activities else {}

        props = activity.get("get_props", [])
        extra_props = activity.get("get_extra_props", [])
        pets = activity.get("get_pets", [])
        all_items = [
            *((item, "props") for item in props),
            *((item, "extra_props") for item in extra_props),
            *((item, "pets") for item in pets),
        ]
        random_goods = data.get("random_goods", [])

        price_map = {}
        limit_map = {}
        for item in random_goods:
            goods_name = item.get("goods_name")
            if not goods_name:
                continue
            price_map[goods_name] = item.get("price", 0)
            limit_map[goods_name] = item.get("buy_limit_num", 0)

        def is_active(item: Dict[str, Any]) -> bool:
            start_time = item.get("start_time")
            end_time = item.get("end_time")
            if start_time is None or end_time is None:
                return True
            try:
                return int(start_time) <= nowtime < int(end_time)
            except (TypeError, ValueError):
                return True

        def is_hot_item(item: Dict[str, Any]) -> bool:
            start_time = item.get("start_time")
            end_time = item.get("end_time")
            if start_time is None or end_time is None:
                return True
            try:
                duration_hours = (int(end_time) - int(start_time)) / (1000 * 60 * 60)
                start_hour = int(time.strftime("%H", time.localtime(int(start_time) / 1000)))
                end_hour = int(time.strftime("%H", time.localtime(int(end_time) / 1000)))
                return duration_hours >= 24 or (start_hour <= 8 and end_hour >= 23)
            except (TypeError, ValueError):
                return False

        products = []
        for item, merchant_source in all_items:
            if not is_active(item):
                continue

            name = item.get("name", "未知商品")
            if item.get("start_time") is not None:
                start_time = time.strftime("%m月%d日 %H:%M", time.localtime(int(item["start_time"]) / 1000))
            else:
                start_time = time.strftime("%m月%d日", time.localtime(int(nowtime / 1000)))
                start_time = f"{start_time} 08:00"

            if item.get("end_time") is not None:
                end_time = time.strftime("%H:%M", time.localtime(int(item["end_time"]) / 1000))
            else:
                end_time = "23:59"

            buy_limit = limit_map.get(name, 0)
            is_hot = is_hot_item(item)
            if buy_limit:
                remaining_str = f"本日限购{buy_limit}个" if is_hot else f"本轮限购{buy_limit}个"
            else:
                remaining_str = f"{start_time} - {end_time}"

            products.append(
                {
                    "name": name,
                    "goods_name": name,
                    "image": item.get("icon_url", None),
                    "iconUrl": item.get("icon_url", None),
                    "merchant_source": merchant_source,
                    "start_time": item.get("start_time"),
                    "end_time": item.get("end_time"),
                    "starttime": start_time,
                    "endtime": end_time,
                    "price": price_map.get(name, 0),
                    "buy_limit_num": buy_limit,
                    "isHot": is_hot,
                    "isEnded": False,
                    "remainingStr": remaining_str,
                }
            )

        products.sort(key=lambda x: (0 if not x["isHot"] else 1, -(x["price"] or 0)))
        return products

class RocomApi():
    BASE_URL = "https://morefun.game.qq.com/gw2/gateway/v1/"

    def __init__(self, act_id: str = "E80EH8LJ"):
        """
        初始化客户端
        :param authorization: QQ 授权 token (Bearer JWT)
        :param act_id: 活动 ID
        """
        self.act_id = act_id
        self.client = httpx.Client(timeout=10.0)  # 同步客户端

    async def _post(self, req_path: str, req_type: str, authorization: str, payload: Dict[str, Any]) -> httpx.Response:
        """
        内部通用 POST 方法
        """
        data = {
            "data": json.dumps({
                **payload,
                "req_path": req_path,
                "req_type": req_type,
                "act_id": self.act_id,
                "biz_code": "rocom",
                "server_type": 1
            })
        }
        #print(str(data))
        response = self.client.post(
            self.BASE_URL,
            params={"X-Mcube-Act-Id": self.act_id},
            headers = {
                'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36 MicroMessenger/7.0.20.1781 NetType/WIFI MiniProgramEnv/Windows WindowsWechat/WMPF XWEB/14181',
                "Content-Type": "application/x-www-form-urlencoded",
                "Authorization": authorization,
                'xweb_xhr': '1',
                'sec-fetch-site': 'cross-site',
                'sec-fetch-mode': 'cors',
                'sec-fetch-dest': 'empty',
                'referer': 'https://servicewechat.com/wx9a5bc2cdcaff1af1/8/page-frame.html',
                'accept-language': 'zh-CN,zh;q=0.9',
                'priority': 'u=1, i'
            },
            data=data
        )
        response.raise_for_status()
        return response
    
    async def get_rocom_pet_list(
        self,
        token: str,
        baseid: str = '',
        openid: str = '',
        account_type: str = 'qq',
    ):
        """
        获取游戏信息接口
        """
        payload = {
            "account_type": account_type,
            "app_name": app_info_list[account_type][0],
            "area_id": app_info_list[account_type][1],
            "plat_id": app_info_list[account_type][2],
            "openid": openid,
            "req_param":
            {
                "page":1,
                "pageSize":40,
                "searchKeyword":"",
                "manual":False,
                "sort":[
                    {
                        "field":"Count",
                        "order":"desc"
                    }
                ],
                "baseid":int(baseid) if baseid != "" else ""
            }
        }

        result = await self._post("/api/pet/list", 'POST', token, payload)
        data = result.json()
        # if isinstance(data, Dict):
            # data = msgspec.convert(data["data"], type=UserInfo)
        return data
    
    async def get_rocom_pet_list_star(
        self,
        token: str,
        baseid: str = '',
        openid: str = '',
        account_type: str = 'qq',
    ) -> Union[PetList, int]:
        """
        获取游戏信息接口
        """
        payload = {
            "account_type": account_type,
            "app_name": app_info_list[account_type][0],
            "area_id": app_info_list[account_type][1],
            "plat_id": app_info_list[account_type][2],
            "openid": openid,
            "req_param":
            {
                "page":1,
                "pageSize":40,
                "searchKeyword":"",
                "manual":False,
                "sort":[
                    {
                        "field":"Count",
                        "order":"desc"
                    }
                ],
                "mutationFilter":[1,8,9],
                "baseid":""
            }
        }

        result = await self._post("/api/pet/list", 'POST', token, payload)
        data = result.json()
        if isinstance(data["data"], Dict):
            data_9 = []
            data_8 = []
            data_1 = []
            for item in data["data"]["list"]:
                if item["PetMutation"] == 9:
                    data_9.append(item)
                if item["PetMutation"] == 8:
                    data_8.append(item)
                if item["PetMutation"] == 1:
                    data_1.append(item)
            pet_list = []
            if len(data_9) > 0:
                for item9 in data_9:
                    pet_list.append(item9)
            if len(data_1) > 0:
                for item1 in data_1:
                    pet_list.append(item1)
            if len(data_8) > 0:
                for item8 in data_8:
                    pet_list.append(item8)
            data["data"]["list"] = pet_list
            data = msgspec.convert(data["data"], type=PetList)
        else:
            data = 0
        return data
    
    async def get_user_info(
        self,
        token: str,
        openid: str = '',
        account_type: str = 'qq',
    ) -> Union[UserInfo, int]:
        """
        获取游戏信息接口
        """
        payload = {
            "account_type": account_type,
            "app_name": app_info_list[account_type][0],
            "area_id": app_info_list[account_type][1],
            "plat_id": app_info_list[account_type][2],
            "openid": openid,
        }

        result = await self._post("/api/user/gameInfo", 'GET', token, payload)
        data = result.json()
        if isinstance(data["data"], Dict):
            data = msgspec.convert(data["data"], type=UserInfo)
        else:
            data = int(data['code'])
        return data
    
rocom_api = RocomApi()
wegame_api = WegameApi()
text_api = TEXTAPI()
