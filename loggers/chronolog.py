from loguru import logger
import time
import inspect
import contextvars
from functools import wraps
from collections import defaultdict
from threading import Lock

# --- 1. Loguru setup with enqueue=True (essential for multi-thread/process logging) ---
logger.remove()
logger.add(
    "app.log",
    format="{time:YYYY-MM-DD HH:mm:ss} | {level} | {name}:{function}:{line} | {message}",
    level="INFO",
    rotation="150 MB",  # Rotate log file at 150 MB
    compression="zip",  # Compress old logs
    enqueue=True        # Enable safe logging when using multiprocessing
)

def get_global_logger():
    """Return the global Loguru logger instance."""
    return logger

# --- 2. Global dictionaries and thread lock for statistics ---
# These structures collect timing statistics for function/class/module execution.
execution_times = defaultdict(list)  # {function_key: [time1, time2, ...]}
class_times = defaultdict(list)      # {class_key: [time1, ...]}
module_times = defaultdict(list)     # {module_name: [time1, ...]}
call_graph = defaultdict(list)       # {trace_id: [(func_key, elapsed), ...]}
stats_lock = Lock()                  # Lock protects statistics from race conditions in multithreaded environments

# --- 3. ContextVar for per-thread/per-task context tracking ---
trace_id_var = contextvars.ContextVar("trace_id", default=None)
_call_stack_var = contextvars.ContextVar("call_stack", default=[])

def log_execution_time(func):
    """
    Decorator: Measures the execution time of a function/method, records timing
    statistics in global dictionaries, and logs call details using Loguru.
    Suitable for both regular and nested calls.
    """
    @wraps(func)
    def wrapper(*args, **kwargs):
        call_stack = _call_stack_var.get().copy()
        start = time.perf_counter()
        call_stack.append({"start": start, "inner_elapsed": 0.0})
        _call_stack_var.set(call_stack)
        try:
            result = func(*args, **kwargs)
            return result
        finally:
            end = time.perf_counter()
            call_stack = _call_stack_var.get().copy()
            call_info = call_stack.pop()
            total_elapsed = end - call_info["start"]
            pure_elapsed = total_elapsed - call_info["inner_elapsed"]  # Exclude inner calls from outer timer
            if call_stack:
                call_stack[-1]["inner_elapsed"] += total_elapsed       # Update parent call's inner time
            _call_stack_var.set(call_stack)
            func_key = f"{func.__module__}.{func.__qualname__}"       # Fully qualified function name
            # Thread-safe update of statistics
            with stats_lock:
                execution_times[func_key].append(pure_elapsed)
                module_times[func.__module__].append(pure_elapsed)
                qualname_parts = func.__qualname__.split(".")
                if len(qualname_parts) > 1:
                    class_key = f"{func.__module__}.{qualname_parts[0]}"
                    class_times[class_key].append(pure_elapsed)
                trace_id = trace_id_var.get()
                if trace_id:
                    call_graph[trace_id].append((func_key, pure_elapsed))
            indent = "    " * len(call_stack)      # Indentation for nested calls in log output
            arrow = "└── " if call_stack else ""   # Show arrow for child functions
            logger.info(f"{indent}{arrow}{func_key} executed in {pure_elapsed:.4f} sec (total: {total_elapsed:.4f} sec)")
    return wrapper

def setup_logger_for_module(module):
    """
    Wrap all functions and methods in a given module with the execution time logging decorator.
    Supports recursive wrapping of nested classes and their methods.
    """
    def wrap_class(cls):
        """Recursively wrap all methods (and nested classes) of a class for logging."""
        for name, obj in inspect.getmembers(cls):
            if name.startswith("__") and name.endswith("__"):
                continue  # Skip special dunder methods
            if inspect.isfunction(obj):
                setattr(cls, name, log_execution_time(obj))
            elif inspect.isclass(obj) and obj.__module__ == cls.__module__:
                wrap_class(obj)   # Recursively wrap nested classes

    for name, obj in inspect.getmembers(module):
        if inspect.isfunction(obj):
            setattr(module, name, log_execution_time(obj))
        elif inspect.isclass(obj):
            wrap_class(obj)

# --- 4. Print statistics functions ---
def print_module_stats():
    """
    Print summary statistics of module execution durations.
    Shows total calls, aggregate time, average, minimum, and maximum execution times for each module.
    """
    logger.info("=== Module Execution Summary ===")
    for module, times in module_times.items():
        total_calls = len(times)
        total_time = sum(times)
        total_min = total_time / 60
        avg_time = total_time / total_calls if total_calls else 0
        min_time = min(times) if times else 0
        max_time = max(times) if times else 0
        logger.info(
            f"📦 {module}: {total_calls} calls | total {total_time:.4f} sec "
            f"({total_min:.2f} min) | avg {avg_time:.4f} sec | "
            f"min {min_time:.4f} sec | max {max_time:.4f} sec"
        )

def print_function_stats():
    """
    Print summary statistics for function execution times.
    Displays total calls, aggregate time, average, min, and max for each function.
    """
    logger.info("=== Function Execution Summary ===")
    for func, times in execution_times.items():
        total_calls = len(times)
        total_time = sum(times)
        total_min = total_time / 60
        avg_time = total_time / total_calls if total_calls else 0
        min_time = min(times) if times else 0
        max_time = max(times) if times else 0
        logger.info(
            f"🔹 {func}: {total_calls} calls | total {total_time:.4f} sec "
            f"({total_min:.2f} min) | avg {avg_time:.4f} sec | "
            f"min {min_time:.4f} sec | max {max_time:.4f} sec"
        )

def print_class_stats():
    """
    Print summary statistics for class execution times.
    Formats per-class statistics: total calls, aggregate time, average, min, max durations.
    """
    logger.info("=== Class Execution Summary ===")
    for cls, times in class_times.items():
        total_calls = len(times)
        total_time = sum(times)
        total_min = total_time / 60
        avg_time = total_time / total_calls if total_calls else 0
        min_time = min(times) if times else 0
        max_time = max(times) if times else 0
        logger.info(
            f"🏷 {cls}: {total_calls} calls | total {total_time:.4f} sec "
            f"({total_min:.2f} min) | avg {avg_time:.4f} sec | "
            f"min {min_time:.4f} sec | max {max_time:.4f} sec"
        )

def print_call_graph():
    """
    Print the call graph for each trace_id (session/context).
    Shows all recorded calls and execution times for every logical task or workflow.
    """
    logger.info("=== Call Graphs ===")
    for trace_id, calls in call_graph.items():
        total_time = sum(t for _, t in calls)
        logger.info(f"Trace {trace_id}: {len(calls)} calls, total {total_time:.4f} sec")
        for func_key, elapsed in calls:
            logger.info(f"   ↳ {func_key} ({elapsed:.4f} sec)")

def print_all_stats():
    """
    Print all types of statistics, summarizing results in the log output.
    Useful after processing completes or for periodic reporting.
    """
    logger.info("=== FINAL EXECUTION STATS ===")
    print_module_stats()
    print_function_stats()
    print_class_stats()
    print_call_graph()
    logger.info("=== END OF STATS ===")
