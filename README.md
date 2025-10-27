# ⚙️ Chronolog — умный авто-логгер и профилировщик для Python

**Chronolog** — это интеллектуальная система логирования, профилирования и диагностики для Python-проектов.  
Он автоматически отслеживает работу всех модулей, функций и классов, измеряет время выполнения,  
архивирует старые логи и формирует детальные отчёты с метриками **avg / min / max / total**.

---

## 🚀 Возможности Chronolog

- 🔁 **Автоматическое логирование** всех функций и методов  
- ⏱️ **Измерение времени выполнения** с точностью до микросекунд  
- 📊 **Аналитика производительности** — среднее, минимальное и максимальное время  
- 📦 **Архивирование логов** каждой сессии в ZIP  
- 🧩 **Поддержка модулей и классов любого уровня вложенности**  
- 🧠 **Диагностика и отчёты** по модулям, функциям и классам  
- 🕸 **Call Graphs (дерево вызовов)** по `trace_id`  
- 🗑️ **Автоматическая очистка старых архивов**  
- 💡 Основан на `loguru` — мощный и быстрый движок логирования  

---

## 📂 Структура логов

logs/
│
├── app_info.log # Логи уровня INFO
├── app_error.log # Ошибки и исключения
└── archives/ # Архив старых логов (.zip)

yaml
Copy code

Перед каждым запуском Chronolog архивирует предыдущие логи, создавая аккуратную историю выполнения проекта.  

---

## ⚙️ Пример использования

```python
import my_project_module
from chronolog import (
    setup_logger_for_module,
    print_all_stats,
    print_wrapped_info,
    get_global_logger
)

logger = get_global_logger()

# Оборачиваем модуль для отслеживания всех функций и классов
setup_logger_for_module(my_project_module)

# Запускаем основную логику
my_project_module.main()

# После завершения — печатаем статистику
print_all_stats()
print_wrapped_info()
🧩 Пример модуля для анализа (my_project_module.py)
python
Copy code
import time

def fetch_data():
    time.sleep(0.3)

def process_data():
    time.sleep(0.4)

class Analyzer:
    def run(self):
        time.sleep(0.2)
        self.subtask()
    
    def subtask(self):
        time.sleep(0.1)

def main():
    fetch_data()
    process_data()
    a = Analyzer()
    a.run()

```

---
📊 Пример вывода Chronolog
```yaml
Copy code
✅ Previous logs archived to: logs/archives/logs_2025-10-27_21-03-00.zip
INFO | my_project_module.fetch_data executed in 0.3019 sec
INFO | my_project_module.process_data executed in 0.4015 sec
INFO | my_project_module.Analyzer.run executed in 0.3016 sec
INFO | my_project_module.Analyzer.subtask executed in 0.1011 sec

=== FINAL EXECUTION STATS ===
📊 Total wrapped functions: 5
📊 Total wrapped classes: 1
📊 Total tracked calls: 4

=== Module Execution Summary ===
📦 my_project_module: 4 calls | total 1.1059 sec | avg 0.2765 sec | min 0.1011 sec | max 0.4015 sec

=== Function Execution Summary ===
🔹 my_project_module.process_data: 1 calls | total 0.4015 sec
🔹 my_project_module.Analyzer.run: 1 calls | total 0.3016 sec
🔹 my_project_module.fetch_data: 1 calls | total 0.3019 sec
🔹 my_project_module.Analyzer.subtask: 1 calls | total 0.1011 sec
```

---
🧠 Диагностика и аналитика
```python
Copy code
print_wrapped_info()   # показывает все обернутые функции и классы
print_all_stats()      # выводит статистику по времени и количеству вызовов
Chronolog может анализировать дерево вызовов (Call Graph) и визуализировать связи между функциями.
```
🧰 Основные функции
Функция	Назначение
setup_logger_for_module(module_or_class)	Автоматическая обёртка всех функций и методов
print_all_stats()	Печатает общую статистику выполнения
print_wrapped_info()	Диагностика обернутых объектов
cleanup_old_archives(keep_last=10)	Удаляет старые архивы логов
get_global_logger()	Возвращает экземпляр loguru.logger

🧾 Установка
bash
Copy code
pip install loguru
или добавьте chronolog.py в ваш проект и подключите:
```
python
Copy code
from chronolog import setup_logger_for_module
```
📄 Лицензия
MIT License © 2025
Автор: ChronoLab / Ваше имя

🌟 Почему Chronolog?
“Chronolog” объединяет время (chrono) и логирование (log) —
создавая инструмент, который не просто пишет логи, а рассказывает историю выполнения вашего кода во времени.

💬 Обратная связь
Идеи и предложения приветствуются!
Создайте Issue или Pull Request на GitHub
и помогите сделать Chronolog ещё умнее 🧠.

---
