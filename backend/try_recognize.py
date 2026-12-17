"""Проверка распознавания на реальном фото сметы (нужен GEMINI_API_KEY в окружении).

    GEMINI_API_KEY=... python try_recognize.py photo.jpg
Печатает прочитанные строки и сколько из них модель сочла неуверенными.
Сверьте с оригиналом и посчитайте долю верных строк: это метрика качества для питча.
"""
import sys
from pathlib import Path
from recognizer import RecognitionError, recognize

if len(sys.argv) != 2:
    sys.exit(__doc__)
try:
    res = recognize([Path(sys.argv[1]).read_bytes()])
except RecognitionError as e:
    sys.exit(f"Ошибка: {e}")
for i, l in enumerate(res["lines"], 1):
    print(f"{i:>2}. {'?' if l['uncertain'] else ' '} {l['description'][:45]:45} {l['unit'] or '-':8} {l['quantity']} x {l['unit_price']} = {l['line_total']}")
print("Итог в смете:", res["declared_total_kgs"], "| неуверенных строк:", res["uncertain_count"])
