"""
通用 LLM 客户端
支持任何 OpenAI 兼容的 API（硅基流动、OpenAI、本地部署等）
每次调用自动记录完整的 prompt 和 response 到日志文件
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


class LLMClient:
    """OpenAI 兼容的 LLM 客户端，自动记录每次调用"""

    def __init__(self, config_path: Optional[str] = None, log_dir: Optional[str] = None):
        _load_dotenv()

        if config_path is None:
            config_path = str(PROJECT_ROOT / "config" / "llm_config.yaml")
        with open(config_path, "r", encoding="utf-8") as f:
            self.config = yaml.safe_load(f)

        self.base_url = self.config["provider"]["base_url"].rstrip("/")
        api_key_env = self.config["provider"]["api_key_env"]
        self.api_key = os.environ.get(api_key_env)
        if not self.api_key:
            raise ValueError(f"未设置环境变量 {api_key_env}（也可在项目根目录 .env 文件中配置）")

        self.model = self.config["model"]["name"]
        self.max_tokens = self.config["model"].get("max_tokens", 2048)
        self.temperature = self.config["model"].get("temperature", 0.0)
        self.timeout = self.config["request"].get("timeout_seconds", 60)
        self.max_retries = self.config["request"].get("max_retries", 3)
        self.retry_base_delay = self.config["request"].get("retry_base_delay", 5)
        self.retry_max_delay = self.config["request"].get("retry_max_delay", 60)
        self.extra_params = self.config.get("extra_params", {})

        # 调用日志目录
        if log_dir:
            self.log_dir = Path(log_dir)
        else:
            self.log_dir = PROJECT_ROOT / "output"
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
            **self.extra_params,
        }

        last_error = None
        for attempt in range(self.max_retries + 1):
            try:
                start_time = time.time()
                with httpx.Client(timeout=self.timeout) as client:
                    resp = client.post(
                        f"{self.base_url}/chat/completions",
                        headers={
                            "Authorization": f"Bearer {self.api_key}",
                            "Content-Type": "application/json",
                        },
                        json=payload,
                    )
                    resp.raise_for_status()
                    data = resp.json()
                    content = data["choices"][0]["message"]["content"]
                    latency_ms = (time.time() - start_time) * 1000

                    # 记录调用日志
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
