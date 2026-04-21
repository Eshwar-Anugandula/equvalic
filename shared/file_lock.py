import time
import logging
from contextlib import contextmanager
from pathlib import Path
from typing import Generator, IO
from filelock import FileLock, Timeout

logger = logging.getLogger(__name__)


class FileLockTimeoutError(Exception):
    pass


@contextmanager
def locked_file_operation(
    file_path: Path,
    timeout: float = 10.0,
    max_retries: int = 3,
    mode: str = "r"
) -> Generator[IO, None, None]:
    lock_path = str(file_path) + ".lock"
    lock = FileLock(lock_path, timeout=timeout)

    for attempt in range(max_retries + 1):
        try:
            with lock.acquire(timeout=timeout):
                with open(file_path, mode, encoding="utf-8") as fh:
                    yield fh
                    return
        except Timeout:
            if attempt < max_retries:
                delay = 1.0 * (2 ** attempt)
                logger.warning(
                    f"File lock timeout on {file_path} "
                    f"(attempt {attempt+1}/{max_retries+1}). "
                    f"Retrying in {delay}s..."
                )
                time.sleep(delay)
            else:
                raise FileLockTimeoutError(
                    f"Could not acquire lock on {file_path} after "
                    f"{max_retries+1} attempts. Lock contention on wave_plan.json."
                )
