import os, asyncio, sqlite3, json, logging
from datetime import datetime, date, timedelta
from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart
from aiogram.types import Message, ReplyKeyboardMarkup, KeyboardButton
from dotenv import load_dotenv
load_dotenv()
logging.basicConfig(level=logging.INFO)
print("Программа запущена", flush=True)
DB='team.db'
PEOPLE=['Александр','Анна','Дмитрий','Екатерина']

def connect():
    c=sqlite3.connect(DB); c.row_factory=sqlite3.Row; return c

def init():
    with connect() as c:
        c.executescript('''CREATE TABLE IF NOT EXISTS tasks(id INTEGER PRIMARY KEY, title TEXT, person TEXT, due TEXT, expected TEXT, status TEXT DEFAULT 'Назначена', result TEXT DEFAULT '', revisions INTEGER DEFAULT 0, closed TEXT, problem TEXT DEFAULT '');
        CREATE TABLE IF NOT EXISTS sessions(uid INTEGER PRIMARY KEY, person TEXT, step TEXT, draft TEXT);
        CREATE TABLE IF NOT EXISTS history(id INTEGER PRIMARY KEY, task INTEGER, actor TEXT, action TEXT, at TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS reminders(task INTEGER, day TEXT, PRIMARY KEY(task,day));''')

def save(uid,person,step='',draft=None):
    with connect() as c: c.execute('INSERT OR REPLACE INTO sessions VALUES(?,?,?,?)',(uid,person,step,json.dumps(draft or {},ensure_ascii=False)))

def session(uid):
    with connect() as c: r=c.execute('SELECT * FROM sessions WHERE uid=?',(uid,)).fetchone()
    return (r['person'],r['step'],json.loads(r['draft'])) if r else ('Александр','',{})

def keyboard(*items):
    return ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text=x)] for x in items],resize_keyboard=True)

def menu(p):
    return keyboard('Создать задачу','Все задачи','Команда','Статистика','Экспорт') if p==PEOPLE[0] else keyboard('Мои задачи','Статистика')

def tasks(p):
    with connect() as c: return c.execute('SELECT * FROM tasks WHERE (?=? OR person=?) ORDER BY id',(p,PEOPLE[0],p)).fetchall()

def load_count(p):
    return sum(r['status']!='Выполнена' for r in tasks(p))

def preview(d):
    return f"Предварительный просмотр\n{d['title']}\nИсполнитель: {d['person']}\nСрок: {d['due']}\nРезультат: {d['expected']}\nАктивных задач: {load_count(d['person'])}"

dp=Dispatcher()
@dp.message(F.chat.type=='private')
async def handle(m:Message):
    uid=m.from_user.id; owner=os.getenv('OWNER_ID','')
    if not owner or str(uid)!=owner:
        await m.answer(f'Ваш Telegram ID: {uid}. Доступ только владельцу демонстрации.'); return
    p,s,d=session(uid); t=(m.text or '').strip()
    async def say(text,k=None): await m.answer(text,reply_markup=k)
    if t in ['/start','/cancel','Отменить']:
        save(uid,p); await say(f'TeamAssist — {p}\n/role — сменить роль',menu(p)); return
    if t=='/role':
        save(uid,p,'role'); await say('Выберите демонстрационного участника',keyboard(*PEOPLE)); return
    if s=='role' and t in PEOPLE:
        save(uid,t); await say(f'Вы вошли как {t}',menu(t)); return
    if s=='title' and t:
        d['title']=t[:200]; save(uid,p,'person',d); await say('Выберите исполнителя',keyboard(*PEOPLE[1:])); return
    if s=='person' and t in PEOPLE[1:]:
        d['person']=t; save(uid,p,'due',d); await say('Введите срок ГГГГ-ММ-ДД'); return
    if s=='due':
        try:
            if date.fromisoformat(t)<date.today(): raise ValueError()
        except ValueError: await say('Введите корректную будущую или сегодняшнюю дату'); return
        d['due']=t; save(uid,p,'expected',d); await say('Опишите ожидаемый результат'); return
    if s=='expected' and t:
        d['expected']=t[:1000]; save(uid,p,'confirm',d); await say(preview(d),keyboard('Подтвердить','Сменить исполнителя','Отменить')); return
    if s=='confirm':
        if t=='Сменить исполнителя': save(uid,p,'person',d); await say('Выберите другого сотрудника',keyboard(*PEOPLE[1:])); return
        if t=='Подтвердить' and p==PEOPLE[0]:
            with connect() as c:
                c.execute('BEGIN IMMEDIATE')
                n=c.execute("SELECT count(*) FROM tasks WHERE person=? AND status!='Выполнена'",(d['person'],)).fetchone()[0]
                if n>=4: await say('Перегрузка: выберите другого исполнителя или отмените назначение.',keyboard('Сменить исполнителя','Отменить')); return
                i=c.execute('INSERT INTO tasks(title,person,due,expected) VALUES(?,?,?,?)',(d['title'],d['person'],d['due'],d['expected'])).lastrowid
                c.execute('INSERT INTO history(task,actor,action) VALUES(?,?,?)',(i,p,'Создание'))
                c.execute('UPDATE sessions SET step=?,draft=? WHERE uid=?',('', '{}',uid))
            await say(f'Задача №{i} создана',menu(p)); return
    if s in ('result','problem') and t:
        with connect() as c:
            r=c.execute('SELECT * FROM tasks WHERE id=?',(d['id'],)).fetchone()
            if r and r['person']==p and r['status']=='В работе':
                if s=='result': c.execute("UPDATE tasks SET result=?,status='На проверке' WHERE id=?",(t[:1000],r['id']))
                else: c.execute('UPDATE tasks SET problem=? WHERE id=?',(t[:1000],r['id']))
                c.execute('INSERT INTO history(task,actor,action) VALUES(?,?,?)',(r['id'],p,s))
        save(uid,p); await say('Информация сохранена. Руководитель увидит её в списке задач.',menu(p)); return
    if t=='Создать задачу' and p==PEOPLE[0]: save(uid,p,'title'); await say('Введите название задачи'); return
    if t=='Команда' and p==PEOPLE[0]: await say('\n'.join(f'{x}: {load_count(x)} активных задач' for x in PEOPLE[1:])); return
    if t in ('Все задачи','Мои задачи'):
        rows=tasks(p)
        for r in rows:
            await say(f"№{r['id']} {r['title']}\n{r['person']} | {r['status']} | {r['due']}\nОжидается: {r['expected']}\nРезультат: {r['result']}\nПроблема: {r['problem']}",keyboard(*([f"Принять {r['id']}"] if p!=PEOPLE[0] and r['status']=='Назначена' else [f"Результат {r['id']}",f"Проблема {r['id']}"] if p!=PEOPLE[0] and r['status']=='В работе' else [f"Одобрить {r['id']}",f"Доработка {r['id']}"] if p==PEOPLE[0] and r['status']=='На проверке' else []),' /start'.strip()))
        if not rows: await say('Задач пока нет',menu(p))
        return
    if t=='Статистика':
        rows=tasks(p); done=[r for r in rows if r['status']=='Выполнена']; timely=sum(r['closed']<=r['due'] for r in done); late=sum(r['due']<date.today().isoformat() and r['status']!='Выполнена' for r in rows)
        await say(f'Всего: {len(rows)}\nВыполнено: {len(done)}\nПросрочено: {late}\nВ срок: {round(100*timely/len(done),1) if done else "нет данных"}\nБез доработки: {sum(r["revisions"]==0 for r in done)}',menu(p)); return
    if t=='Экспорт' and p==PEOPLE[0]:
        import csv
        from aiogram.types import FSInputFile
        with open('report.csv','w',encoding='utf-8-sig',newline='') as f:
            w=csv.writer(f,delimiter=';'); w.writerow(['ID','Задача','Исполнитель','Срок','Статус']); w.writerows([r[k] for k in ('id','title','person','due','status')] for r in tasks(p))
        await m.answer_document(FSInputFile('report.csv')); return
    parts=t.split()
    if len(parts)==2 and parts[1].isdigit():
        action,i=parts[0],int(parts[1]); changed=False
        with connect() as c:
            c.execute('BEGIN IMMEDIATE'); r=c.execute('SELECT * FROM tasks WHERE id=?',(i,)).fetchone()
            if r and p==r['person'] and r['status']=='В работе' and action in ('Результат','Проблема'):
                save_needed=True
            else:
                save_needed=False
                target=None
                if r and p==r['person'] and action=='Принять' and r['status']=='Назначена': target='В работе'
                if r and p==PEOPLE[0] and r['status']=='На проверке': target={'Одобрить':'Выполнена','Доработка':'В работе'}.get(action)
                if target:
                    c.execute('UPDATE tasks SET status=?, revisions=revisions+?,closed=? WHERE id=?',(target,int(action=='Доработка'),date.today().isoformat() if target=='Выполнена' else None,i)); c.execute('INSERT INTO history(task,actor,action) VALUES(?,?,?)',(i,p,action)); changed=True
        if save_needed: save(uid,p,'result' if action=='Результат' else 'problem',{'id':i}); await say('Введите описание'); return
        if changed: await say('Статус обновлён',menu(p)); return
    await say('Выберите действие или /start для возврата в меню.')

async def reminders(bot):
    while True:
        owner=os.getenv('OWNER_ID',''); today=date.today().isoformat()
        if owner:
            with connect() as c: rows=c.execute("SELECT * FROM tasks WHERE status!='Выполнена' AND due<=? AND id NOT IN (SELECT task FROM reminders WHERE day=?)",((date.today()+timedelta(days=1)).isoformat(),today)).fetchall()
            for r in rows:
                try:
                    await bot.send_message(int(owner),f"Напоминание для {r['person']}: №{r['id']} {r['title']}, срок {r['due']}")
                    with connect() as c: c.execute('INSERT OR IGNORE INTO reminders VALUES(?,?)',(r['id'],today))
                except Exception: logging.warning('Не удалось отправить напоминание')
        await asyncio.sleep(60)

async def main():
    init()
    print("База данных подключена", flush=True)

    bot = Bot(os.environ['BOT_TOKEN'])

    try:
        print("Подключаемся к Telegram...", flush=True)

        info = await bot.get_me()
        print(f"Бот @{info.username} подключён!", flush=True)

        job = asyncio.create_task(reminders(bot))

        try:
            await dp.start_polling(bot, handle_as_tasks=False)
        finally:
            job.cancel()
            await asyncio.gather(job, return_exceptions=True)

    finally:
        await bot.session.close()


if __name__ == '__main__':
    asyncio.run(main())
