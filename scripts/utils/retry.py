"""重试与错误处理工具"""
import time
import functools
import logging
from typing import TypeVar, Callable

T = TypeVar("T")
logger = logging.getLogger(__name__)


def retry_with_backoff(
    max_retries: int = 3,
    base_delay: float = 10.0,
    max_delay: float = 120.0,
    exceptions: tuple = (Exception,),
) -> Callable:
    """指数退避重试装饰器"""
    def decorator(func: Callable[..., T]) -> Callable[..., T]:
        @functools.wraps(func)
        def wrapper(*args, **kwargs) -> T:
            last_exception = None
            for attempt in range(max_retries + 1):
                try:
                    return func(*args, **kwargs)
                except exceptions as e:
                    last_exception = e
                    if attempt < max_retries:
                        delay = min(base_delay * (2 ** attempt), max_delay)
                        logger.warning(
                            f"[重试 {attempt + 1}/{max_retries}] {func.__name__} 失败: {e}. "
                            f"{delay}秒后重试..."
                        )
                        time.sleep(delay)
                    else:
                        logger.error(f"{func.__name__} 在 {max_retries} 次重试后仍然失败: {e}")
            raise last_exception
        return wrapper
    return decorator
