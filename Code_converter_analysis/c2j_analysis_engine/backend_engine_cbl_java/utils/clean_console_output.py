"""
Clean Console Output Utility
Provides clean, informative terminal output showing LLM and parser usage
"""
import sys
import logging
from datetime import datetime
from typing import Optional, Dict, Any
from colorama import init, Fore, Back, Style
from utils.system_logging import SystemLogger

# Initialize colorama for cross-platform colored output
init(autoreset=True)


class CleanConsoleLogger:
    """Clean console logger with minimal noise and key information"""
    
    def __init__(self, show_timestamps: bool = True):
        self.show_timestamps = show_timestamps
        self.current_stage = None
        self.stage_start_time = None
        
    def _timestamp(self) -> str:
        """Get formatted timestamp"""
        if self.show_timestamps:
            return f"[{datetime.now().strftime('%H:%M:%S')}] "
        return ""

    def _ascii_safe(self, text: str) -> str:
        """
        Make terminal output safe under legacy Windows encodings (e.g. cp1252).
        Non-ASCII chars are escaped (e.g. '✅' -> '\\u2705') to avoid UnicodeEncodeError.
        """
        return text.encode("ascii", errors="backslashreplace").decode("ascii")
    
    def _print(self, message: str, color: str = "", end: str = "\n"):
        """Print with optional color - safe for API context"""
        try:
            safe_message = self._ascii_safe(message)
            print(f"{color}{self._timestamp()}{safe_message}{Style.RESET_ALL}", end=end)
            sys.stdout.flush()
        except (BrokenPipeError, OSError):
            # Silently ignore when stdout is not available (API context)
            pass
    
    def header(self, title: str):
        """Print section header - safe for API context"""
        try:
            width = 80
            print(f"\n{Fore.CYAN}{Style.BRIGHT}{'=' * width}")
            print(f"{title.center(width)}")
            print(f"{'=' * width}{Style.RESET_ALL}\n")
        except (BrokenPipeError, OSError):
            # Silently ignore when stdout is not available (API context)
            pass
    
    def stage_start(self, stage_name: str, stage_number: int, total_stages: int):
        """Print stage start - safe for API context"""
        self.current_stage = stage_name
        self.stage_start_time = datetime.now()
        
        try:
            print(self._ascii_safe(f"\n{Fore.YELLOW}{Style.BRIGHT}{'─' * 80}"))
            print(self._ascii_safe(f"🚀 STAGE {stage_number}/{total_stages}: {stage_name}"))
            print(self._ascii_safe(f"{'─' * 80}{Style.RESET_ALL}"))
        except (BrokenPipeError, OSError):
            # Silently ignore when stdout is not available (API context)
            pass
    
    def stage_end(self, success: bool = True):
        """Print stage end - safe for API context"""
        try:
            if self.stage_start_time:
                duration = (datetime.now() - self.stage_start_time).total_seconds()
                status = f"{Fore.GREEN}✅ COMPLETED" if success else f"{Fore.RED}❌ FAILED"
                print(self._ascii_safe(f"{status} in {duration:.2f}s{Style.RESET_ALL}"))
            self.current_stage = None
            self.stage_start_time = None
        except (BrokenPipeError, OSError):
            # Silently ignore when stdout is not available (API context)
            pass
    
    def llm_call(self, model: str, purpose: str, provider: str = "openai"):
        """Print LLM call information"""
        self._print(
            f"  🤖 LLM: {Fore.MAGENTA}{Style.BRIGHT}{model}{Style.RESET_ALL} "
            f"({provider}) → {purpose}",
            Fore.WHITE
        )
    
    def parser_info(self, parser_name: str, file_name: str):
        """Print parser information"""
        self._print(
            f"  📝 Parser: {Fore.BLUE}{Style.BRIGHT}{parser_name}{Style.RESET_ALL} "
            f"→ {file_name}",
            Fore.WHITE
        )
    
    def file_operation(self, operation: str, file_path: str, status: str = "success"):
        """Print file operation"""
        icon = "📁" if status == "success" else "⚠️"
        color = Fore.GREEN if status == "success" else Fore.YELLOW
        self._print(f"  {icon} {operation.upper()}: {file_path}", color)
    
    def info(self, message: str):
        """Print info message"""
        self._print(f"  ℹ️  {message}", Fore.WHITE)
    
    def success(self, message: str):
        """Print success message"""
        self._print(f"  ✅ {message}", Fore.GREEN)
    
    def warning(self, message: str):
        """Print warning message"""
        self._print(f"  ⚠️  {message}", Fore.YELLOW)
    
    def error(self, message: str):
        """Print error message"""
        self._print(f"  ❌ {message}", Fore.RED)
    
    def validation(self, validator: str, passed: bool, details: Optional[str] = None):
        """Print validation result - safe for API context"""
        try:
            status = f"{Fore.GREEN}✅ PASSED" if passed else f"{Fore.RED}❌ FAILED"
            msg = f"  🔍 {validator}: {status}{Style.RESET_ALL}"
            if details:
                msg += f" - {details}"
            print(self._ascii_safe(msg))
        except (BrokenPipeError, OSError):
            # Silently ignore when stdout is not available (API context)
            pass
    
    def compilation(self, file_path: str, success: bool, error_count: int = 0):
        """Print compilation result"""
        if success:
            self._print(f"  🔨 Compiled: {file_path}", Fore.GREEN)
        else:
            self._print(
                f"  🔨 Compilation failed: {file_path} ({error_count} errors)",
                Fore.RED
            )
    
    def progress(self, current: int, total: int, item_name: str = "items"):
        """Print progress - safe for API context"""
        try:
            percentage = (current / total * 100) if total > 0 else 0
            bar_length = 40
            filled = int(bar_length * current / total) if total > 0 else 0
            bar = "█" * filled + "░" * (bar_length - filled)
            
            self._print(
                f"  [{bar}] {current}/{total} {item_name} ({percentage:.1f}%)",
                Fore.CYAN,
                end="\r"
            )
            
            if current == total:
                print()  # New line when complete
        except (BrokenPipeError, OSError):
            # Silently ignore when stdout is not available (API context)
            pass
    
    def summary_box(self, title: str, stats: Dict[str, Any]):
        """Print summary box - safe for API context"""
        try:
            width = 80
            print(self._ascii_safe(f"\n{Fore.CYAN}{Style.BRIGHT}{'┌' + '─' * (width - 2) + '┐'}"))
            print(self._ascii_safe(f"│ {title.center(width - 4)} │"))
            print(self._ascii_safe(f"{'├' + '─' * (width - 2) + '┤'}{Style.RESET_ALL}"))
            
            for key, value in stats.items():
                # Color code based on key
                if "error" in key.lower() or "fail" in key.lower():
                    color = Fore.RED if value > 0 else Fore.GREEN
                elif "success" in key.lower() or "pass" in key.lower():
                    color = Fore.GREEN
                elif "warning" in key.lower():
                    color = Fore.YELLOW
                else:
                    color = Fore.WHITE
                
                print(self._ascii_safe(f"{Fore.CYAN}│{Style.RESET_ALL} {key:.<40} {color}{value:>35}{Style.RESET_ALL} {Fore.CYAN}│{Style.RESET_ALL}"))
            
            print(self._ascii_safe(f"{Fore.CYAN}{Style.BRIGHT}{'└' + '─' * (width - 2) + '┘'}{Style.RESET_ALL}\n"))
        except (BrokenPipeError, OSError):
            # Silently ignore when stdout is not available (API context)
            pass
    
    def llm_info_box(self, provider: str, model: str, endpoint: str):
        """Print LLM configuration box - safe for API context"""
        try:
            width = 80
            print(self._ascii_safe(f"\n{Fore.MAGENTA}{Style.BRIGHT}{'┌' + '─' * (width - 2) + '┐'}"))
            print(self._ascii_safe(f"│ {'🤖 LLM CONFIGURATION'.center(width - 4)} │"))
            print(self._ascii_safe(f"{'├' + '─' * (width - 2) + '┤'}{Style.RESET_ALL}"))
            print(self._ascii_safe(f"{Fore.MAGENTA}│{Style.RESET_ALL} Provider: {Fore.MAGENTA}{Style.BRIGHT}{provider.upper()}{Style.RESET_ALL}{' ' * (width - 14 - len(provider))} {Fore.MAGENTA}│{Style.RESET_ALL}"))
            print(self._ascii_safe(f"{Fore.MAGENTA}│{Style.RESET_ALL} Model: {Fore.MAGENTA}{Style.BRIGHT}{model}{Style.RESET_ALL}{' ' * (width - 11 - len(model))} {Fore.MAGENTA}│{Style.RESET_ALL}"))
            print(self._ascii_safe(f"{Fore.MAGENTA}│{Style.RESET_ALL} Endpoint: {endpoint[:width-15]}{' ' * max(0, width - 15 - len(endpoint))} {Fore.MAGENTA}│{Style.RESET_ALL}"))
            print(self._ascii_safe(f"{Fore.MAGENTA}{Style.BRIGHT}{'└' + '─' * (width - 2) + '┘'}{Style.RESET_ALL}\n"))
        except (BrokenPipeError, OSError):
            # Silently ignore when stdout is not available (API context)
            pass
    
    def parser_info_box(self, parser_name: str, parser_type: str, features: list):
        """Print parser configuration box - safe for API context"""
        try:
            width = 80
            print(self._ascii_safe(f"\n{Fore.BLUE}{Style.BRIGHT}{'┌' + '─' * (width - 2) + '┐'}"))
            print(self._ascii_safe(f"│ {'📝 PARSER CONFIGURATION'.center(width - 4)} │"))
            print(self._ascii_safe(f"{'├' + '─' * (width - 2) + '┤'}{Style.RESET_ALL}"))
            print(self._ascii_safe(f"{Fore.BLUE}│{Style.RESET_ALL} Parser: {Fore.BLUE}{Style.BRIGHT}{parser_name}{Style.RESET_ALL}{' ' * (width - 12 - len(parser_name))} {Fore.BLUE}│{Style.RESET_ALL}"))
            print(self._ascii_safe(f"{Fore.BLUE}│{Style.RESET_ALL} Type: {parser_type}{' ' * (width - 10 - len(parser_type))} {Fore.BLUE}│{Style.RESET_ALL}"))
            print(self._ascii_safe(f"{Fore.BLUE}│{Style.RESET_ALL} Features:{' ' * (width - 13)} {Fore.BLUE}│{Style.RESET_ALL}"))
            for feature in features:
                print(self._ascii_safe(f"{Fore.BLUE}│{Style.RESET_ALL}   • {feature}{' ' * (width - 7 - len(feature))} {Fore.BLUE}│{Style.RESET_ALL}"))
            print(self._ascii_safe(f"{Fore.BLUE}{Style.BRIGHT}{'└' + '─' * (width - 2) + '┘'}{Style.RESET_ALL}\n"))
        except (BrokenPipeError, OSError):
            # Silently ignore when stdout is not available (API context)
            pass


# Global instance
_console_logger: Optional[CleanConsoleLogger] = None


def get_console_logger() -> CleanConsoleLogger:
    """Get or create the global console logger"""
    global _console_logger
    if _console_logger is None:
        _console_logger = CleanConsoleLogger()
    return _console_logger


def suppress_noisy_loggers():
    """Suppress noisy third-party loggers in console"""
    import logging
    
    # Suppress these loggers from console (they still log to files)
    noisy_loggers = [
        "httpx",
        "httpcore",
        "watchfiles",
        "uvicorn.access",
        "uvicorn.error",
        "fastapi",
        "openai",
        "anthropic"
    ]
    
    for logger_name in noisy_loggers:
        logger = logging.getLogger(logger_name)
        # Remove console handlers but keep file handlers
        logger.handlers = [h for h in logger.handlers if not isinstance(h, logging.StreamHandler)]
        logger.propagate = False


def setup_clean_console():
    """Setup clean console output"""
    suppress_noisy_loggers()
    return get_console_logger()
