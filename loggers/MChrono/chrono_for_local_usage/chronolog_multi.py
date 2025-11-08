# auto_logger.py (обновленная версия с диагностикой)
from loguru import logger
import time
import inspect
import contextvars
from functools import wraps
from collections import defaultdict
from threading import Lock
from datetime import datetime
import os
import zipfile


# === 1. Создание папки logs ===
LOG_DIR = "logs"
ARCHIVE_DIR = os.path.join(LOG_DIR, "archives")
os.makedirs(LOG_DIR, exist_ok=True)
os.makedirs(ARCHIVE_DIR, exist_ok=True)


# === 2. Архивирование старых логов ===
def archive_old_logs():
    """Архивирует существующие логи перед началом новой сессии."""
    timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    archive_name = os.path.join(ARCHIVE_DIR, f"logs_{timestamp}.zip")
    
    files_to_archive = []
    info_log = os.path.join(LOG_DIR, "app_info.log")
    error_log = os.path.join(LOG_DIR, "app_error.log")
    
    if os.path.exists(info_log) and os.path.getsize(info_log) > 0:
        files_to_archive.append(("app_info.log", info_log))
    
    if os.path.exists(error_log) and os.path.getsize(error_log) > 0:
        files_to_archive.append(("app_error.log", error_log))
    
    if files_to_archive:
        with zipfile.ZipFile(archive_name, 'w', zipfile.ZIP_DEFLATED) as zipf:
            for arcname, filepath in files_to_archive:
                zipf.write(filepath, arcname=arcname)
        
        for _, filepath in files_to_archive:
            try:
                os.remove(filepath)
            except Exception as e:
                print(f"Warning: Could not remove {filepath}: {e}")
        
        print(f"✅ Previous logs archived to: {archive_name}")


archive_old_logs()


# === 3. Настройка loguru ===
logger.remove()

logger.add(
    os.path.join(LOG_DIR, "app_info.log"),
    format="{time:YYYY-MM-DD HH:mm:ss} | {level} | {name}:{function}:{line} | {message}",
    level="INFO",
    filter=lambda record: record["level"].name != "ERROR",
    rotation="100 MB",
    compression="zip",
    enqueue=True,
    backtrace=True,
    diagnose=True
)

logger.add(
    os.path.join(LOG_DIR, "app_error.log"),
    format="{time:YYYY-MM-DD HH:mm:ss} | {level} | {name}:{function}:{line} | {message}",
    level="ERROR",
    rotation="50 MB",
    compression="zip",
    enqueue=True,
    backtrace=True,
    diagnose=True
)


def get_global_logger():
    """Возвращает глобальный logger (Loguru)."""
    return logger


# === 4. Глобальные словари + блокировка ===
execution_times = defaultdict(list)
class_times = defaultdict(list)
module_times = defaultdict(list)
call_graph = defaultdict(list)
stats_lock = Lock()

# Счетчик обернутых функций (для диагностики)
_wrapped_functions = set()
_wrapped_classes = set()


# === 5. ContextVar ===
trace_id_var = contextvars.ContextVar("trace_id", default=None)
_call_stack_var = contextvars.ContextVar("call_stack", default=[])


def log_execution_time(func):
    """Декоратор для логирования времени выполнения функций."""
    @wraps(func)
    def wrapper(*args, **kwargs):
        call_stack = _call_stack_var.get().copy()
        start = time.perf_counter()
        call_stack.append({"start": start, "inner_elapsed": 0.0})
        _call_stack_var.set(call_stack)
        
        try:
            result = func(*args, **kwargs)
            return result
        except Exception as e:
            logger.exception(f"Exception in {func.__module__}.{func.__qualname__}: {e}")
            raise
        finally:
            end = time.perf_counter()
            call_stack = _call_stack_var.get().copy()
            
            if not call_stack:
                return
                
            call_info = call_stack.pop()
            
            total_elapsed = end - call_info["start"]
            pure_elapsed = total_elapsed - call_info["inner_elapsed"]
            
            if call_stack:
                call_stack[-1]["inner_elapsed"] += total_elapsed
            
            _call_stack_var.set(call_stack)
            
            func_key = f"{func.__module__}.{func.__qualname__}"
            
            # Защищенная запись статистики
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
            
            indent = "    " * len(call_stack)
            arrow = "└── " if call_stack else ""
            logger.info(f"{indent}{arrow}{func_key} executed in {pure_elapsed:.4f} sec (total: {total_elapsed:.4f} sec)")
    
    return wrapper


def setup_logger_for_module(module_or_class):
    """
    Оборачивает все функции и методы в модуле/классе декоратором логирования.
    
    Args:
        module_or_class: Модуль или класс для оборачивания
    """
    wrapped_count = 0
    
    def wrap_class(cls):
        """Оборачивает методы класса и вложенные классы рекурсивно."""
        nonlocal wrapped_count
        class_full_name = f"{cls.__module__}.{cls.__qualname__}"
        
        if class_full_name in _wrapped_classes:
            logger.debug(f"⚠️  Class {class_full_name} already wrapped, skipping")
            return
        
        _wrapped_classes.add(class_full_name)
        logger.debug(f"🔧 Wrapping class: {class_full_name}")
        
        for name, obj in inspect.getmembers(cls):
            if name.startswith("__") and name.endswith("__"):
                continue
            
            if inspect.isfunction(obj) or inspect.ismethod(obj):
                func_full_name = f"{cls.__module__}.{cls.__qualname__}.{name}"
                
                if func_full_name not in _wrapped_functions:
                    wrapped = log_execution_time(obj)
                    wrapped.__wrapped__ = True
                    setattr(cls, name, wrapped)
                    _wrapped_functions.add(func_full_name)
                    wrapped_count += 1
                    logger.debug(f"  ✓ Wrapped method: {name}")
            
            elif inspect.isclass(obj):
                # Рекурсивно оборачиваем вложенные классы
                if obj.__module__ == cls.__module__:
                    wrap_class(obj)
    
    # Если передан класс
    if inspect.isclass(module_or_class):
        wrap_class(module_or_class)
        logger.info(f"✅ Wrapped {wrapped_count} methods in class {module_or_class.__name__}")
        return
    
    # Если передан модуль
    module = module_or_class
    module_name = getattr(module, '__name__', str(module))
    logger.debug(f"🔧 Wrapping module: {module_name}")
    
    for name, obj in inspect.getmembers(module):
        # Пропускаем объекты не из этого модуля
        obj_module = getattr(obj, '__module__', None)
        if obj_module != module_name:
            continue
        
        if inspect.isfunction(obj):
            func_full_name = f"{module_name}.{name}"
            
            if func_full_name not in _wrapped_functions:
                wrapped = log_execution_time(obj)
                wrapped.__wrapped__ = True
                setattr(module, name, wrapped)
                _wrapped_functions.add(func_full_name)
                wrapped_count += 1
                logger.debug(f"  ✓ Wrapped function: {name}")
        
        elif inspect.isclass(obj):
            wrap_class(obj)
    
    logger.info(f"✅ Wrapped {wrapped_count} functions/methods in module {module_name}")


# === 6. Печать статистики ===
def print_module_stats():
    if not module_times:
        logger.warning("⚠️  No module statistics collected")
        return
    
    logger.info("=== Module Execution Summary ===")
    sorted_modules = sorted(module_times.items(), key=lambda x: sum(x[1]), reverse=True)
    for module, times in sorted_modules:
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
    if not execution_times:
        logger.warning("⚠️  No function statistics collected")
        return
    
    logger.info("=== Function Execution Summary ===")
    sorted_funcs = sorted(execution_times.items(), key=lambda x: sum(x[1]), reverse=True)
    for func, times in sorted_funcs[:50]:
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
    if not class_times:
        logger.warning("⚠️  No class statistics collected")
        return
    
    logger.info("=== Class Execution Summary ===")
    sorted_classes = sorted(class_times.items(), key=lambda x: sum(x[1]), reverse=True)
    for cls, times in sorted_classes:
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
    """Выводит дерево вызовов по trace_id."""
    if not call_graph:
        return
    
    logger.info("=== Call Graphs ===")
    for trace_id, calls in list(call_graph.items())[:10]:
        total_time = sum(t for _, t in calls)
        logger.info(f"Trace {trace_id}: {len(calls)} calls, total {total_time:.4f} sec")
        for func_key, elapsed in calls[:10]:
            logger.info(f"   ↳ {func_key} ({elapsed:.4f} sec)")


def print_all_stats():
    """Выводит все виды статистики в логах"""
    logger.info("=== FINAL EXECUTION STATS ===")
    logger.info(f"📊 Total wrapped functions: {len(_wrapped_functions)}")
    logger.info(f"📊 Total wrapped classes: {len(_wrapped_classes)}")
    logger.info(f"📊 Total function calls tracked: {sum(len(v) for v in execution_times.values())}")
    
    print_module_stats()
    print_function_stats()
    print_class_stats()
    print_call_graph()
    logger.info("=== END OF STATS ===")


# === 7. Диагностика ===
def print_wrapped_info():
    """Выводит информацию об обернутых функциях и классах."""
    logger.info("=== WRAPPED FUNCTIONS & CLASSES ===")
    logger.info(f"Total wrapped functions: {len(_wrapped_functions)}")
    for func_name in sorted(_wrapped_functions):
        logger.info(f"  • {func_name}")
    
    logger.info(f"Total wrapped classes: {len(_wrapped_classes)}")
    for class_name in sorted(_wrapped_classes):
        logger.info(f"  • {class_name}")


def cleanup_old_archives(keep_last=10):
    """Удаляет старые архивы, оставляя только последние N."""
    archives = []
    for filename in os.listdir(ARCHIVE_DIR):
        if filename.startswith("logs_") and filename.endswith(".zip"):
            filepath = os.path.join(ARCHIVE_DIR, filename)
            archives.append((filepath, os.path.getmtime(filepath)))
    
    archives.sort(key=lambda x: x[1], reverse=True)
    
    for filepath, _ in archives[keep_last:]:
        try:
            os.remove(filepath)
            print(f"🗑️  Removed old archive: {os.path.basename(filepath)}")
        except Exception as e:
            print(f"Warning: Could not remove {filepath}: {e}")


cleanup_old_archives(keep_last=10)
