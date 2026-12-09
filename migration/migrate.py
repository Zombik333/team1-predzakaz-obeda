# Пробная миграция справочников столовой в тестовую базу (этап 5, раздел 5.2).
# Шаги: 1) извлечь 2) очистить 3) преобразовать 4) загрузить 5) сверить.
# Запуск: python3 migrate.py <psql-параметры>, например: python3 migrate.py "-h /tmp/pg -p 5433 -U postgres -d test"
import csv, json, re, subprocess, sys
from openpyxl import load_workbook
PSQL = sys.argv[1]
rep = {'источник': {}, 'отклонено': [], 'на ручную проверку': [], 'примеры': []}

# 1. Извлечь
tet = list(csv.DictReader(open('source/tetrad_cen.csv', encoding='utf-8'), delimiter=';'))
ws = load_workbook('source/ceny_osen_2026.xlsx').active
xl = [dict(zip(['блюдо', 'вес', 'цена'], [str(c or '') for c in r])) for r in ws.iter_rows(min_row=2, values_only=True)]
stf = list(csv.DictReader(open('source/sotrudniki.csv', encoding='utf-8'), delimiter=';'))
bel = list(csv.DictReader(open('source/zvonki.csv', encoding='utf-8'), delimiter=';'))
rep['источник'] = {'тетрадь цен': len(tet), 'файл Excel': len(xl), 'сотрудники': len(stf), 'звонки': len(bel)}

# 2. Очистить: правила О-1…О-6
SYN = {'плов (порция)': 'плов', 'самса мясная': 'самса с мясом', 'салат свежий': 'салат «свежий»', 'чай зеленый': 'чай зелёный',
       'чай зел.': 'чай зелёный', 'манты (4 шт)': 'манты', 'котлета+пюре': 'котлета с пюре'}
def name(s):            # О-1: пробелы, регистр, кавычки, словарь синонимов
    k = re.sub(r'\s+', ' ', s.replace('"', '').replace('«', '').replace('»', '')).strip().lower()
    k = SYN.get(k, k)
    if k == 'салат «свежий»': return 'Салат «Свежий»'
    return k[:1].upper() + k[1:] if k else ''
def price(s):           # О-2: «24.000», «24т», «24000 сум» -> 24000; 0 и пусто -> отказ
    t = s.lower().replace(' ', '').replace('сум', '')
    if t.endswith('т'): t = t[:-1] + '000'
    t = t.replace('.', '')
    return int(t) if t.isdigit() and 0 < int(t) <= 100000 else None
def grams(s):           # О-3: «250гр», «0,25 кг», «0,25 л», «150» -> 250 (г или мл)
    t = s.lower().replace(' ', '').replace(',', '.')
    m = re.match(r'^([\d.]+)(кг|л)$', t)
    if m: return int(round(float(m.group(1)) * 1000))
    m = re.match(r'^(\d+)(гр|г|мл)?$', t)
    return int(m.group(1)) if m else None
def phone(s):           # О-4: любой формат -> +998XXXXXXXXX
    d = re.sub(r'\D', '', s)
    if d.startswith('8') and len(d) == 10: d = d[1:]
    if len(d) == 9: d = '998' + d
    return '+' + d if len(d) == 12 and d.startswith('998') else None
def hm(s):              # О-5: «11.50», «11-50», «11:50» -> 11:50
    m = re.match(r'^(\d{1,2})\D(\d{2})$', s.strip())
    return f'{int(m.group(1)):02d}:{m.group(2)}' if m else None

dishes = {}
for src, rows in (('тетрадь', tet), ('Excel', xl)):
    for r in rows:
        if not any(r.values()): rep['отклонено'].append([src, 'пустая строка']); continue
        n, g, p = name(r['блюдо']), grams(r['вес']), price(r['цена'])
        if p is None: rep['отклонено'].append([src, f"{r['блюдо']}: цена «{r['цена']}»"]); continue
        if g is None: rep['на ручную проверку'].append([src, f"{r['блюдо']}: вес «{r['вес']}»"]); continue
        key = (n, g)   # О-6: дубль = то же название и тот же вес
        if key in dishes:
            if p != dishes[key]['p'] and src == 'Excel': dishes[key]['p'] = p   # новая цена из файла руководителя
            dishes[key]['n_src'] += 1
        else: dishes[key] = {'n': n, 'g': g, 'p': p, 'n_src': 1}
        if (r['блюдо'].strip() != n or r['цена'] != str(p) or r['вес'] != f'{g} г'):
            rep['примеры'].append([src, r['блюдо'], r['вес'], r['цена'], n, g, p])

staff = {}
for r in stf:
    ph = phone(r['телефон'])
    role = {'руководитель': 'администратор', 'раздатчица': 'сотрудник', 'кассир': 'сотрудник'}.get(r['должность'])
    if role is None: rep['отклонено'].append(['сотрудники', f"{r['ФИО']}: должность «{r['должность']}» не работает с панелью"]); continue
    if ph is None: rep['на ручную проверку'].append(['сотрудники', f"{r['ФИО']}: телефон «{r['телефон']}»"]); continue
    if ph in staff: rep['отклонено'].append(['сотрудники', f"{r['ФИО']}: дубль по телефону {ph}"]); continue
    staff[ph] = (r['ФИО'], role)

wins = {}
for r in bel:
    a = hm(r['начало'])
    if a in wins: rep['отклонено'].append(['звонки', f"{r['перемена']}: дубль по времени {a}"]); continue
    wins[a] = 'Большая перемена' if 'большая' in r['перемена'].lower() else 'Малая перемена'

# 3. Преобразовать и 4. Загрузить (одна транзакция)
q = lambda s: "'" + s.replace("'", "''") + "'"
sql = ['BEGIN;']
for d in dishes.values(): sql.append(f"INSERT INTO dishes(name, portion_g) VALUES ({q(d['n'])}, {d['g']});")
for ph, (fio, role) in staff.items(): sql.append(f"INSERT INTO staff(name, phone, role, password_hash) VALUES ({q(fio)}, {q(ph)}, {q(role)}, '!сброс');")
days = ['2027-04-26', '2027-04-27', '2027-04-28', '2027-04-29', '2027-04-30', '2027-05-01']
for day in days:
    for a, nm in sorted(wins.items()):
        h, m = map(int, a.split(':')); t = h * 60 + m - 15
        sql.append(f"INSERT INTO pickup_windows(window_date, break_name, starts_at, accept_until) VALUES ('{day}', {q(nm)}, '{a}', '{t // 60:02d}:{t % 60:02d}');")
sql.append('COMMIT;')
open('load.sql', 'w', encoding='utf-8').write('\n'.join(sql) + '\n')
subprocess.run(f'psql {PSQL} -q -v ON_ERROR_STOP=1 -f load.sql', shell=True, check=True)

# 5. Сверить: количество записей в базе = количество после очистки
def cnt(sql): return int(subprocess.run(f'psql {PSQL} -t -A -c "{sql}"', shell=True, capture_output=True, text=True, check=True).stdout.strip())
db = {'dishes': cnt('SELECT count(*) FROM dishes'), 'staff': cnt('SELECT count(*) FROM staff'), 'pickup_windows': cnt('SELECT count(*) FROM pickup_windows')}
exp = {'dishes': len(dishes), 'staff': len(staff), 'pickup_windows': len(wins) * len(days)}
rep['после очистки'] = exp; rep['в базе'] = db; rep['сверка'] = 'совпадает' if db == exp else 'РАСХОЖДЕНИЕ'
rep['контроль'] = {'телефоны не по формату +998XXXXXXXXX': cnt("SELECT count(*) FROM staff WHERE phone !~ '^[+]998[0-9]{9}$'"),
                   'дубли блюд (название + вес)': cnt('SELECT count(*) FROM (SELECT name, portion_g FROM dishes GROUP BY 1, 2 HAVING count(*) > 1) x'),
                   'окна, где приём закрыт не за 15 минут': cnt("SELECT count(*) FROM pickup_windows WHERE starts_at - accept_until <> interval '15 minutes'")}
rep['блюда'] = sorted([[d['n'], d['g'], d['p'], d['n_src']] for d in dishes.values()])
json.dump(rep, open('report.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
print(json.dumps({k: rep[k] for k in ['источник', 'после очистки', 'в базе', 'сверка', 'контроль']}, ensure_ascii=False))
print('отклонено', len(rep['отклонено']), 'ручная проверка', len(rep['на ручную проверку']))
