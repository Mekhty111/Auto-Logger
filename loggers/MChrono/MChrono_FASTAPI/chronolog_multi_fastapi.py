import time
import json
import os
from functools import wraps
from pathlib import Path
import pandas as pd
from datetime import datetime
import pytz
import threading


def clear_timing_logs():
    """Удаляет старые JSONL файлы перед новым запуском"""
    log_dir = "logss"
    log_path = Path(log_dir)
    if log_path.exists():
        for f in log_path.glob("*.jsonl"):
            f.unlink()
        print(f"Очищены старые логи в {log_dir}")


def log_timing():
    """Декоратор для логирования времени выполнения"""
    
    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            log_dir = "logss"
            Path(log_dir).mkdir(exist_ok=True)
            
            pid = os.getpid()
            tid = threading.get_ident()
            
            # Определяем полное имя функции
            if args and hasattr(args[0], '__class__'):
                try:
                    class_name = args[0].__class__.__name__
                    full_func_name = f"{class_name}.{func.__name__}"
                except:
                    full_func_name = func.__name__
            else:
                full_func_name = func.__name__
            
            log_file = f"{log_dir}/{pid}.jsonl"
            
            # Измеряем время
            start_wall = time.perf_counter()
            start_timestamp = time.time()
            result = func(*args, **kwargs)
            elapsed_wall = time.perf_counter() - start_wall
            end_timestamp = time.time()
            
            log_entry = {
                "type": "function",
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


def log_class_total_timing(exclude_methods=None):
    """
    Декоратор класса - логирует суммарное время выполнения методов
    
    Args:
        exclude_methods: список имен методов, которые нужно исключить из обертки
                        (полезно для методов, используемых в multiprocessing)
    """
    if exclude_methods is None:
        exclude_methods = []
    
    def decorator(cls):
        class_name = cls.__name__
        original_init = cls.__init__
        
        @wraps(original_init)
        def new_init(self, *args, **kwargs):
            self._total_cpu_time = 0
            self._class_name = class_name
            self._instance_id = id(self)
            self._start_wall_timestamp = time.time()
            original_init(self, *args, **kwargs)
        
        cls.__init__ = new_init
        
        # Оборачиваем только обычные методы
        for attr_name, attr_value in cls.__dict__.items():
            # Пропускаем:
            # 1. Приватные и магические методы
            # 2. Методы в exclude_methods
            # 3. staticmethod и classmethod
            # 4. Некалируемые объекты
            if (attr_name.startswith('_') or 
                attr_name in exclude_methods or
                isinstance(attr_value, (staticmethod, classmethod)) or
                not callable(attr_value)):
                continue
            
            try:
                wrapped = create_class_total_wrapper(attr_value, attr_name)
                setattr(cls, attr_name, wrapped)
            except (AttributeError, TypeError):
                continue
        
        def __del__(self):
            """Автоматически сохраняет при уничтожении объекта"""
            if hasattr(self, '_total_cpu_time') and self._total_cpu_time > 0:
                log_dir = "logss"
                Path(log_dir).mkdir(exist_ok=True)
                
                pid = os.getpid()
                tid = threading.get_ident()
                full_name = f"{self._class_name}.TOTAL"
                
                log_file = f"{log_dir}/{pid}.jsonl"
                
                end_wall_timestamp = time.time()
                wall_clock_time = end_wall_timestamp - self._start_wall_timestamp
                
                log_entry = {
                    "type": "class_total",
                    "function": full_name,
                    "pid": pid,
                    "tid": tid,
                    "instance_id": self._instance_id,
                    "cpu_time": self._total_cpu_time,
                    "wall_clock_time": wall_clock_time,
                    "start_timestamp": self._start_wall_timestamp,
                    "end_timestamp": end_wall_timestamp,
                }
                
                with open(log_file, 'a', encoding='utf-8') as f:
                    f.write(json.dumps(log_entry, ensure_ascii=False) + '\n')
        
        cls.__del__ = __del__
        
        return cls
    
    return decorator


def create_class_total_wrapper(func, method_name):
    """Создает wrapper который накапливает время"""
    @wraps(func)
    def wrapper(self, *args, **kwargs):
        start = time.perf_counter()
        result = func(self, *args, **kwargs)
        elapsed = time.perf_counter() - start
        
        if hasattr(self, '_total_cpu_time'):
            self._total_cpu_time += elapsed
        
        return result
    
    return wrapper


def aggregate_timing_stats(output_file=None):
    """Объединяет логи и вычисляет статистику с учетом параллелизма"""
    log_dir = "logss"
    
    log_path = Path(log_dir)
    all_data = []
    jsonl_files = list(log_path.glob("*.jsonl"))
    
    print(f"Найдено {len(jsonl_files)} файлов (по одному на процесс)")
    
    for log_file in jsonl_files:
        with open(log_file, 'r', encoding='utf-8') as f:
            for line in f:
                if line.strip():
                    all_data.append(json.loads(line))
    
    if not all_data:
        print("Нет данных для анализа")
        return None
    
    df = pd.DataFrame(all_data)
    
    # Разделяем по типу записи
    normal_functions = df[df['type'] == 'function']
    total_classes = df[df['type'] == 'class_total']
    
    # Статистика для обычных функций
    if not normal_functions.empty:
        stats_normal = normal_functions.groupby('function').agg(
            count=('elapsed_time', 'count'),
            mean=('elapsed_time', 'mean'),
            min_time=('elapsed_time', 'min'),
            max_time=('elapsed_time', 'max'),
            total_time=('elapsed_time', 'sum'),
            std=('elapsed_time', 'std'),
            first_call=('start_timestamp', 'min'),
            last_call=('end_timestamp', 'max')
        ).reset_index()
        
        stats_normal['wall_clock_span'] = stats_normal['last_call'] - stats_normal['first_call']
        stats_normal = stats_normal.drop(columns=['first_call', 'last_call'])
        
        stats_normal['type'] = 'function'
        
        stats_normal = stats_normal.rename(columns={
            'count': 'calls_count',
            'total_time': 'total_cpu_time'
        })
    else:
        stats_normal = pd.DataFrame()
    
    # Статистика для TOTAL классов
    if not total_classes.empty:
        stats_total = total_classes.groupby('function').agg(
            instances=('instance_id', 'nunique'),
            mean_cpu_time=('cpu_time', 'mean'),
            total_cpu_time=('cpu_time', 'sum'),
            mean_wall_time=('wall_clock_time', 'mean'),
            first_start=('start_timestamp', 'min'),
            last_end=('end_timestamp', 'max')
        ).reset_index()
        
        stats_total['actual_wall_clock'] = stats_total['last_end'] - stats_total['first_start']
        stats_total['parallelism_factor'] = (
            stats_total['total_cpu_time'] / stats_total['actual_wall_clock']
        )
        stats_total = stats_total.drop(columns=['first_start', 'last_end'])
        
        stats_total['type'] = 'class'
        
        stats_total = stats_total.rename(columns={
            'instances': 'calls_count'
        })
    else:
        stats_total = pd.DataFrame()
    
    # Объединяем в одну таблицу
    if not stats_normal.empty and not stats_total.empty:
        combined_stats = pd.concat([stats_normal, stats_total], 
                                   axis=0, 
                                   ignore_index=True, 
                                   sort=False)
    elif not stats_normal.empty:
        combined_stats = stats_normal
    elif not stats_total.empty:
        combined_stats = stats_total
    else:
        print("Нет данных для анализа")
        return None
    
    # Упорядочиваем колонки
    column_order = [
        'type',
        'function', 
        'calls_count',
        'mean',
        'min_time',
        'max_time',
        'total_cpu_time',
        'std',
        'wall_clock_span',
        'mean_cpu_time',
        'mean_wall_time',
        'actual_wall_clock',
        'parallelism_factor'
    ]
    
    existing_cols = [col for col in column_order if col in combined_stats.columns]
    combined_stats = combined_stats[existing_cols]
    
    # Округляем
    numeric_cols = combined_stats.select_dtypes(include=['float64', 'float32']).columns
    combined_stats[numeric_cols] = combined_stats[numeric_cols].round(4)
    
    # Сортируем
    combined_stats = combined_stats.sort_values(
        by=['type', 'total_cpu_time'], 
        ascending=[False, False]
    ).reset_index(drop=True)
    
    # Вывод
    print(f"\n{'='*80}")
    print("ОБЪЕДИНЕННАЯ СТАТИСТИКА (Функции + Классы с параллелизмом)")
    print(f"{'='*80}\n")
    print(combined_stats.to_string(index=False))
    
    print(f"\n{'='*80}")
    print("ЛЕГЕНДА:")
    print(f"{'='*80}")
    print("type:")
    print("  • function - обычные функции")
    print("  • class - классы с методами (параллельное выполнение)")
    print("\nДля классов:")
    print("  • parallelism_factor:")
    print("      - ~1.0 = последовательное")
    print("      - >1.0 = параллельное (напр., 3.5 = ~4 экземпляра одновременно)")
    print(f"{'='*80}\n")
    
    # Сохраняем
    baku_timezone = pytz.timezone('Asia/Baku')
    formatted_datetime = datetime.utcnow().replace(
        tzinfo=pytz.utc
    ).astimezone(baku_timezone).strftime('%Y-%m-%d %H-%M-%S')
    
    excel_path = f'{log_dir}/logs_{formatted_datetime}.xlsx'
    combined_stats.to_excel(excel_path, sheet_name='All_Stats', index=False)
    
    print(f"✓ Статистика сохранена в {excel_path}")
    
    # Удаляем временные файлы
    for log_file in jsonl_files:
        log_file.unlink()
    
    print(f"✓ Удалено {len(jsonl_files)} временных файлов")
    
    return combined_stats
