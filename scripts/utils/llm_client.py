"""
通用 LLM 客户端
支持任何 OpenAI 兼容的 API（硅基流动、OpenRouter、本地部署等）

Provider 配置通过 config/llm_config.yaml 的 profiles 字段管理。
激活方式：
  - 配置文件中的 active 字段
  - 环境变量 LLM_PROFILE（优先级更高）

每次调用自动记录完整的 prompt 和 response 到日志文件。
"""
import os
import json
import time
import re
import logging
from pathlib import Path
from typing import Optional
from datetime import datetime

import yaml
import httpx

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent


def _load_dotenv():
    """从项目根目录的 .env 文件加载环境变量（不覆盖已有的）"""
    env_path = PROJECT_ROOT / ".env"
    if not env_path.exists():
        return
    with open(env_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            key, value = key.strip(), value.strip()
            if key and key not in os.environ:
                os.environ[key] = value


def _load_profile(config: dict) -> dict:
    """
    从配置中解析当前激活的 profile。

    优先级：环境变量 LLM_PROFILE > config["active"] > 第一个 profile。
    """
    profiles = config.get("profiles", {})
    if not profiles:
        raise ValueError(
            "llm_config.yaml 缺少 profiles 字段。"
            "请参考配置文件模板添加至少一个 provider profile。"
        )

    active = (
        os.environ.get("LLM_PROFILE")
        or config.get("active")
        or next(iter(profiles))
    )

    if active not in profiles:
        available = ", ".join(profiles.keys())
        raise ValueError(
            f"LLM profile '{active}' 不存在。"
            f"可用 profile: {available}"
        )

    return profiles[active], active


class LLMClient:
    """OpenAI 兼容的 LLM 客户端，支持多 Provider profile，自动记录每次调用。

    使用示例：
        client = LLMClient()                          # 使用默认 profile
        client = LLMClient(profile="gold_gemini")      # 指定 profile
        # 或: export LLM_PROFILE=gold_gemini
    """

    def __init__(
        self,
        config_path: Optional[str] = None,
        log_dir: Optional[str] = None,
        profile: Optional[str] = None,
    ):
        _load_dotenv()

        if config_path is None:
            config_path = str(PROJECT_ROOT / "config" / "llm_config.yaml")
        with open(config_path, "r", encoding="utf-8") as f:
            self.config = yaml.safe_load(f)

        # profile 参数优先级最高，其次环境变量，再次配置文件
        if profile:
            os.environ.setdefault("LLM_PROFILE", profile)

        p, self.active_profile = _load_profile(self.config)

        self.base_url = p["base_url"].rstrip("/")
        api_key_env = p["api_key_env"]
        self.api_key = os.environ.get(api_key_env)
        if not self.api_key:
            raise ValueError(
                f"Profile '{self.active_profile}': "
                f"未设置环境变量 {api_key_env}（可在 .env 文件中配置）"
            )

        self.model = p["model"]
        self.max_tokens = p.get("max_tokens", 2048)
        self.temperature = p.get("temperature", 0.0)
        self.timeout = p.get("timeout", 60)
        self.max_retries = p.get("max_retries", 3)
        self.retry_base_delay = p.get("retry_base_delay", 5)
        self.retry_max_delay = p.get("retry_max_delay", 60)

        # Provider-specific 扩展：直透到 request body 和 HTTP headers
        self.extra_body = p.get("extra_body") or {}
        self.extra_headers = p.get("extra_headers") or {}

        logger.info(f"LLMClient 初始化: profile={self.active_profile}, model={self.model}")

        # 调用日志目录
        self.log_dir = Path(log_dir) if log_dir else PROJECT_ROOT / "output"
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self._call_count = 0

    def chat(
        self,
        messages: list[dict],
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
    ) -> str:
        """发送 chat completion 请求，返回 assistant 的回复文本"""
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature if temperature is not None else self.temperature,
            "max_tokens": max_tokens or self.max_tokens,
            **self.extra_body,
        }

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            **self.extra_headers,
        }

        last_error = None
        for attempt in range(self.max_retries + 1):
            try:
                start_time = time.time()
                with httpx.Client(timeout=self.timeout) as client:
                    resp = client.post(
                        f"{self.base_url}/chat/completions",
                        headers=headers,
                        json=payload,
                    )
                    resp.raise_for_status()
                    data = resp.json()
                    content = data["choices"][0]["message"]["content"]
                    latency_ms = (time.time() - start_time) * 1000

                    self._log_call(messages, content, latency_ms)
                    return content

            except Exception as e:
                last_error = e
                if attempt < self.max_retries:
                    delay = min(
                        self.retry_base_delay * (2 ** attempt),
                        self.retry_max_delay,
                    )
                    logger.warning(
                        f"[重试 {attempt + 1}/{self.max_retries}] LLM 调用失败: {e}. "
                        f"{delay}秒后重试..."
                    )
                    time.sleep(delay)
                else:
                    logger.error(f"LLM 调用在 {self.max_retries} 次重试后仍然失败: {e}")
                    self._log_call(messages, None, 0, error=str(e))

        raise last_error

    def judge(self, prompt: str, system_prompt: Optional[str] = None) -> tuple[str, dict]:
        """单轮评估调用

        Returns:
            (response_text, call_info) — call_info 包含 prompt, response, latency_ms
        """
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        start_time = time.time()
        response = self.chat(messages)
        latency_ms = (time.time() - start_time) * 1000

        call_info = {
            "prompt": prompt,
            "system_prompt": system_prompt,
            "response": response,
            "latency_ms": round(latency_ms, 1),
        }
        return response, call_info

    def judge_json(self, prompt: str, system_prompt: Optional[str] = None) -> tuple[dict, dict]:
        """单轮评估调用，解析返回的 JSON

        Returns:
            (parsed_json, call_info) — call_info 包含 prompt, response, latency_ms
        """
        raw, call_info = self.judge(prompt, system_prompt)
        parsed = parse_json_response(raw)
        return parsed, call_info

    def _log_call(self, messages: list[dict], response: Optional[str], latency_ms: float, error: str = None):
        """记录单次 LLM 调用到日志文件"""
        self._call_count += 1
        log_entry = {
            "call_id": self._call_count,
            "timestamp": datetime.now().isoformat(),
            "profile": self.active_profile,
            "model": self.model,
            "messages": messages,
            "response": response,
            "latency_ms": round(latency_ms, 1),
            "error": error,
        }

        log_file = self.log_dir / "llm_calls.jsonl"
        try:
            with open(log_file, "a", encoding="utf-8") as f:
                f.write(json.dumps(log_entry, ensure_ascii=False) + "\n")
        except Exception as e:
            logger.warning(f"写入 LLM 调用日志失败: {e}")


def parse_json_response(text: str) -> dict:
    """从 LLM 回复中提取 JSON"""
    # 直接解析
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    # 代码块
    match = re.search(r'```(?:json)?\s*\n?(.*?)\n?```', text, re.DOTALL)
    if match:
        try:
            return json.loads(match.group(1))
        except json.JSONDecodeError:
            pass

    # 嵌入式 JSON 对象
    match = re.search(r'\{[^{}]*\}', text, re.DOTALL)
    if match:
        try:
            return json.loads(match.group())
        except json.JSONDecodeError:
            pass

    raise ValueError(f"无法从 LLM 回复中解析 JSON: {text[:200]}")
