import time
import json
import os
from functools import wraps
from pathlib import Path
import pandas as pd
from datetime import datetime
import pytz
import threading
import types
import inspect
import weakref
import atexit
import shutil
from pathlib import Path

_class_instances = weakref.WeakSet()


def clear_timing_logs():
    """Removes old JSONL log files before a new run"""
    log_dir = Path("Logs")
    try:
        if log_dir.exists():
            shutil.rmtree(log_dir)
    except Exception:
        pass


def log_timing():
    """Decorator for logging function execution time (multiprocessing-safe)"""

    def decorator(func):
        try:
            file_path = inspect.getfile(func)
            file_name = os.path.splitext(os.path.basename(file_path))[0]
        except (TypeError, OSError):
            file_name = "Unknown"

        @wraps(func)
        def wrapper(*args, **kwargs):
            log_dir = "Logs"
            Path(log_dir).mkdir(exist_ok=True)

            pid = os.getpid()
            tid = threading.get_ident()

            if args and hasattr(args[0], '__class__'):
                try:
                    class_name = args[0].__class__.__name__
                    full_func_name = f"{class_name}.{func.__name__}"
                except:
                    full_func_name = func.__name__
            else:
                full_func_name = func.__name__

            log_file = f"{log_dir}/{pid}.jsonl"

            start_wall = time.perf_counter()
            start_timestamp = time.time()
            result = func(*args, **kwargs)
            elapsed_wall = time.perf_counter() - start_wall
            end_timestamp = time.time()

            log_entry = {
                "type": "function",
                "file": file_name,
                "function": full_func_name,
                "pid": pid,
                "tid": tid,
                "elapsed_time": elapsed_wall,
                "start_timestamp": start_timestamp,
                "end_timestamp": end_timestamp,
            }

            with open(log_file, 'a', encoding='utf-8') as f:
                f.write(json.dumps(log_entry, ensure_ascii=False) + '\n')

            return result

        return wrapper

    return decorator


class ClassTotalWrapper:
    """Wrapper class for class methods to accumulate execution time"""

    def __init__(self, func, method_name):
        self.func = func
        self.method_name = method_name
        wraps(func)(self)

    def __call__(self, *args, **kwargs):
        if args:
            instance = args[0]
            start = time.perf_counter()
            result = self.func(*args, **kwargs)
            elapsed = time.perf_counter() - start

            if hasattr(instance, '_method_times'):
                instance._method_times.append(elapsed)

            return result
        else:
            return self.func(*args, **kwargs)

    def __get__(self, obj, objtype=None):
        if obj is None:
            return self
        return types.MethodType(self, obj)


def log_class_total_timing():
    """Class decorator that logs total execution time of all methods"""

    def decorator(cls):
        class_name = cls.__name__

        try:
            file_path = inspect.getfile(cls)
            file_name = os.path.splitext(os.path.basename(file_path))[0]
        except (TypeError, OSError):
            file_name = "Unknown"

        original_init = cls.__init__

        @wraps(original_init)
        def new_init(self, *args, **kwargs):
            self._method_times = []
            self._class_name = class_name
            self._file_name = file_name
            self._instance_id = id(self)

            try:
                _class_instances.add(self)
            except:
                pass

            original_init(self, *args, **kwargs)

        cls.__init__ = new_init

        for attr_name in dir(cls):
            if attr_name.startswith('_'):
                continue

            try:
                original_descriptor = cls.__dict__.get(attr_name)

                if isinstance(original_descriptor, (staticmethod, classmethod)):
                    continue

                if isinstance(original_descriptor, property):
                    continue

                attr_value = getattr(cls, attr_name)

                if callable(attr_value):
                    wrapped = ClassTotalWrapper(attr_value, attr_name)
                    setattr(cls, attr_name, wrapped)
            except (AttributeError, TypeError):
                continue

        def save_timing_log(self):
            """Explicitly saves accumulated timing logs"""
            if not hasattr(self, '_method_times') or not self._method_times:
                return

            log_dir = "Logs"
            Path(log_dir).mkdir(exist_ok=True)

            pid = os.getpid()
            tid = threading.get_ident()

            log_file = f"{log_dir}/{pid}.jsonl"

            log_entry = {
                "type": "class_total",
                "file": self._file_name,
                "class": self._class_name,
                "pid": pid,
                "tid": tid,
                "method_times": self._method_times.copy(),
            }

            try:
                with open(log_file, 'a', encoding='utf-8') as f:
                    f.write(json.dumps(log_entry, ensure_ascii=False) + '\n')
            except:
                pass

        cls.save_timing_log = save_timing_log

        def __del__(self):
            try:
                if hasattr(self, '_method_times') and self._method_times:
                    self.save_timing_log()
            except:
                pass

        cls.__del__ = __del__
        return cls

    return decorator


def save_all_timing_logs():
    """Explicitly saves timing logs of all registered class instances"""
    instances_list = list(_class_instances)

    saved_count = 0
    for instance in instances_list:
        if hasattr(instance, 'save_timing_log') and hasattr(instance, '_method_times'):
            if instance._method_times:
                try:
                    instance.save_timing_log()
                    saved_count += 1
                except:
                    pass

    return saved_count


atexit.register(save_all_timing_logs)


def aggregate_timing_stats(output_file=None):
    """Aggregates logs and computes statistics for both classes and functions"""

    save_all_timing_logs()
    time.sleep(0.3)

    log_dir = "Logs"
    log_path = Path(log_dir)
    jsonl_files = list(log_path.glob("*.jsonl"))

    all_data = []
    for log_file in jsonl_files:
        try:
            with open(log_file, 'r', encoding='utf-8') as f:
                for line in f:
                    if line.strip():
                        try:
                            all_data.append(json.loads(line))
                        except json.JSONDecodeError:
                            pass
        except:
            pass

    if not all_data:
        return None

    df = pd.DataFrame(all_data)

    # CLASS STATS
    total_classes = df[df['type'] == 'class_total'].copy()
    class_stats = []

    if not total_classes.empty:
        total_classes['class_name'] = total_classes['file'] + '.' + total_classes['class']

        for class_name in total_classes['class_name'].unique():
            class_data = total_classes[total_classes['class_name'] == class_name]

            all_times = []
            for times_list in class_data['method_times']:
                if isinstance(times_list, list):
                    all_times.extend(times_list)
                elif isinstance(times_list, (int, float)):
                    all_times.append(times_list)

            if not all_times:
                continue

            mean_time = sum(all_times) / len(all_times)
            min_time = min(all_times)
            max_time = max(all_times)

            if len(all_times) > 1:
                variance = sum((x - mean_time) ** 2 for x in all_times) / (len(all_times) - 1)
                std_time = variance ** 0.5
            else:
                std_time = 0.0

            class_stats.append({
                'name': class_name,
                'count': len(all_times),
                'mean': mean_time,
                'min_time': min_time,
                'max_time': max_time,
                'std': std_time
            })

    # FUNCTION STATS
    total_functions = df[df['type'] == 'function'].copy()
    function_stats = []

    if not total_functions.empty:
        total_functions['function_name'] = total_functions['file'] + '.' + total_functions['function']

        for func_name in total_functions['function_name'].unique():
            func_data = total_functions[total_functions['function_name'] == func_name]
            times = func_data['elapsed_time'].tolist()

            if not times:
                continue

            mean_time = sum(times) / len(times)
            min_time = min(times)
            max_time = max(times)

            if len(times) > 1:
                variance = sum((x - mean_time) ** 2 for x in times) / (len(times) - 1)
                std_time = variance ** 0.5
            else:
                std_time = 0.0

            function_stats.append({
                'name': func_name,
                'count': len(times),
                'mean': mean_time,
                'min_time': min_time,
                'max_time': max_time,
                'std': std_time
            })

    # SAVE STATS DATAFRAME
    baku_timezone = pytz.timezone('Asia/Baku')
    formatted_datetime = datetime.utcnow().replace(tzinfo=pytz.utc).astimezone(baku_timezone).replace(microsecond=0)

    stats_functions = pd.DataFrame(function_stats)
    stats_functions = pd.concat([stats_functions, pd.DataFrame(class_stats)], axis=0, ignore_index=True)

    numeric_cols = ['mean', 'min_time', 'max_time', 'std']
    stats_functions[numeric_cols] = stats_functions[numeric_cols].round(2)
    stats_functions['datetime'] = formatted_datetime
    stats_functions['datetime'] = stats_functions['datetime'].dt.tz_localize(None)
    stats_functions = stats_functions.sort_values(by='mean', ascending=False).reset_index(drop=True)

    log_dir = Path("Logs")
    try:
        if log_dir.exists():
            shutil.rmtree(log_dir)
    except Exception:
        pass

    return stats_functions
