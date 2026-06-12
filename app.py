import os
import html
import re
import secrets
from flask import Flask, render_template, request, redirect, url_for, flash, abort, jsonify, session as user_session
import pymysql
from dotenv import load_dotenv
from datetime import datetime
from functools import wraps
from werkzeug.security import generate_password_hash, check_password_hash

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv('SECRET_KEY', 'fallback_insecure_key_change_in_production')

DB_CONFIG = {
    'host': os.getenv('DB_HOST', 'localhost'),
    'user': os.getenv('DB_USER', 'root'),
    'password': os.getenv('DB_PASSWORD', ''),
    'database': os.getenv('DB_NAME', 'survey_system'),
    'charset': 'utf8mb4',
    'cursorclass': pymysql.cursors.DictCursor
}

ADMIN_PASSWORD_HASH = os.getenv('ADMIN_PASSWORD_HASH')
if not ADMIN_PASSWORD_HASH:
    ADMIN_PASSWORD_HASH = generate_password_hash('0000')

ALLOWED_TABLES_FOR_CRUD = {'surveys', 'questions', 'options', 'sessions', 'answers'}
READONLY_TABLES = set()
ALL_TABLES = ALLOWED_TABLES_FOR_CRUD | READONLY_TABLES

TABLE_LABELS = {
    'surveys': 'Опросы',
    'questions': 'Вопросы',
    'options': 'Варианты ответов',
    'sessions': 'Сессии',
    'answers': 'Ответы'
}

FIELD_LABELS = {
    'id': 'ID',
    'title': 'Название',
    'description': 'Описание',
    'created_at': 'Дата создания',
    'survey_id': 'ID опроса',
    'survey_title': 'Название опроса',
    'survey_description': 'Описание опроса',
    'question_text': 'Текст вопроса',
    'question_order': 'Порядок вопроса',
    'question_type': 'Тип вопроса',
    'question_id': 'ID вопроса',
    'option_text': 'Текст варианта',
    'option_order': 'Порядок варианта',
    'option_id': 'ID варианта',
    'token': 'Токен сессии',
    'session_id': 'ID сессии',
    'user_token': 'Токен пользователя',
    'gender': 'Пол',
    'age': 'Возраст',
    'user_gender': 'Пол респондента',
    'user_age': 'Возраст респондента',
    'Men': 'Мужской',
    'Women': 'Женский', 
    'prefer_not_to_say': 'Предпочитаю не отвечать',
    'updated_at': 'Дата обновления',
    'started_at': 'Дата начала',
    'completed_at': 'Дата завершения',
    'submitted_at': 'Дата отправки',
    'status': 'Статус',
    'is_active': 'Активен',
    'is_completed': 'Завершен',
    'is_required': 'Обязательный',
    'value': 'Значение',
    'data': 'Данные',
    'metadata': 'Метаданные',
    'settings': 'Настройки',
    'config': 'Конфигурация',
    'notes': 'Примечания',
    'comments': 'Комментарии',
    'text_answer': 'Текстовый ответ'
}

def get_db_connection():
    return pymysql.connect(**DB_CONFIG)

def get_table_label(table_name):
    return TABLE_LABELS.get(table_name, table_name.capitalize())

def get_field_label(field):
    if field in FIELD_LABELS:
        return FIELD_LABELS[field]
    
    if field.endswith('_id'):
        base_field = field[:-3]
        base_label = get_field_label(base_field)
        return f"ID {base_label.lower()}"
    
    if field.endswith('_at'):
        return 'Дата и время'
    
    return field.replace('_', ' ').capitalize()

def safe_table_name(table_name):
    if table_name not in ALL_TABLES:
        abort(404, description="Таблица не найдена")
    return table_name

def check_table_permissions(table_name, operation):
    if table_name not in ALLOWED_TABLES_FOR_CRUD:
        return False
    
    if table_name == 'answers':
        return operation == 'add'
    
    return operation in ['add', 'edit', 'delete']

def escape_html(value):
    if value is None:
        return ""
    return html.escape(str(value))

def get_current_datetime():
    return datetime.now().strftime('%Y-%m-%d %H:%M:%S')

def process_form_data(table_name, form_data):
    processed_data = {}
    
    for field, value in form_data.items():
        if value is None:
            processed_data[field] = ''
            continue
            
        stripped_value = value.strip()
        cleaned_value = ' '.join(stripped_value.split())
        
        if field == 'created_at' and not cleaned_value:
            processed_data[field] = get_current_datetime()
        elif cleaned_value:
            processed_data[field] = escape_html(cleaned_value)
        else:
            processed_data[field] = ''
    
    return processed_data

def validate_required_fields(table_name, form_data):
    errors = []
    
    required_fields = {
        'surveys': ['title'],
        'questions': ['survey_id', 'question_text', 'question_order', 'question_type'],
        'options': ['question_id', 'option_text', 'option_order'],
        'sessions': ['token', 'gender', 'age'],
        'answers': ['session_id', 'survey_id', 'question_id', 'option_id']  
    }
    
    if table_name in required_fields:
        for field in required_fields[table_name]:
            if not form_data.get(field, '').strip():
                field_label = get_field_label(field)
                errors.append(f'Поле "{field_label}" обязательно для заполнения')
    
    return errors

def validate_field_types(table_name, form_data):
    errors = []
    
    numeric_fields = {
        'id': 'ID',
        'survey_id': 'ID опроса', 
        'question_id': 'ID вопроса',
        'question_order': 'Порядок вопроса',
        'option_order': 'Порядок варианта',
        'age': 'Возраст',
        'option_id': 'ID варианта',
        'session_id': 'ID сессии'
    }
    
    for field, field_label in numeric_fields.items():
        if field in form_data and form_data[field].strip():
            try:
                int(form_data[field])
            except ValueError:
                errors.append(f'Поле "{field_label}" должно содержать целое число')
    
    if table_name == 'sessions' and form_data.get('age'):
        try:
            age = int(form_data['age'])
            if age < 1 or age > 140:
                errors.append('Возраст должен быть в диапазоне от 1 до 140 лет')
        except ValueError:
            pass
    
    date_fields = ['created_at']
    for field in date_fields:
        if field in form_data and form_data[field].strip():
            date_str = form_data[field].strip()
            try:
                if len(date_str) == 10:
                    datetime.strptime(date_str, '%Y-%m-%d')
                else:
                    datetime.strptime(date_str, '%Y-%m-%d %H:%M:%S')
            except ValueError:
                field_label = get_field_label(field)
                errors.append(f'Поле "{field_label}" должно быть в формате ГГГГ-ММ-ДД или ГГГГ-ММ-ДД ЧЧ:ММ:СС')
    
    if table_name == 'questions' and form_data.get('question_type'):
        question_type = form_data['question_type']
        if question_type not in ['single_choice', 'multiple_choice']:
            errors.append('Тип вопроса должен быть "single_choice" или "multiple_choice"')
    
    if table_name == 'sessions' and form_data.get('gender'):
        gender = form_data['gender']
        if gender not in ['Men', 'Women', 'prefer_not_to_say']:
            errors.append('Пол должен быть "Men", "Women" или "prefer_not_to_say"')
    
    return errors

def validate_text_lengths(table_name, form_data):
    errors = []
    
    length_limits = {
        'title': 255,
        'description': 1000, 
        'question_text': 2000,
        'option_text': 1000,
        'token': 255,
        'text_answer': 2000
    }
    
    for field, max_length in length_limits.items():
        if field in form_data and len(form_data[field]) > max_length:
            field_label = get_field_label(field)
            errors.append(f'Поле "{field_label}" слишком длинное (максимум {max_length} символов)')
    
    return errors

def validate_business_rules(table_name, form_data):
    errors = []
    
    if table_name == 'sessions' and form_data.get('token'):
        token = form_data['token']
        if not re.match(r'^[a-zA-Z0-9_\-\.]*$', token):
            errors.append('Токен может содержать только буквы, цифры, дефисы и подчеркивания')
    
    text_fields = ['title', 'description', 'question_text', 'option_text', 'text_answer']
    for field in text_fields:
        if field in form_data and form_data[field]:
            if re.search(r'[<>]', form_data[field]):
                field_label = get_field_label(field)
                errors.append(f'Поле "{field_label}" содержит запрещенные символы (< или >)')
    
    return errors

def validate_foreign_keys(conn, table_name, form_data):
    errors = []
    
    foreign_key_checks = {
        'questions': {'survey_id': 'surveys'},
        'options': {'question_id': 'questions'},
        'answers': {
            'session_id': 'sessions', 
            'survey_id': 'surveys',
            'question_id': 'questions',
            'option_id': 'options'
        }
    }
    
    if table_name in foreign_key_checks:
        with conn.cursor() as cur:
            for field, ref_table in foreign_key_checks[table_name].items():
                if field in form_data and form_data[field].strip():
                    try:
                        field_value = int(form_data[field])
                        cur.execute(f"SELECT id FROM `{ref_table}` WHERE id = %s", (field_value,))
                        if not cur.fetchone():
                            field_label = get_field_label(field)
                            ref_table_label = get_table_label(ref_table)
                            errors.append(f'{field_label} ({field_value}) ссылается на несуществующую запись в таблице "{ref_table_label}"')
                    except ValueError:
                        pass
    
    return errors

def validate_uniqueness(conn, table_name, form_data, record_id=None):
    errors = []
    
    try:
        with conn.cursor() as cursor:
            if 'id' in form_data and form_data['id'].strip():
                try:
                    check_id = int(form_data['id'])
                    cursor.execute(f"SELECT id FROM `{table_name}` WHERE id = %s", (check_id,))
                    existing_record = cursor.fetchone()
                    
                    if existing_record:
                        if record_id is None:
                            errors.append(f"Запись с ID {check_id} уже существует")
                        elif record_id != check_id:
                            errors.append(f"Запись с ID {check_id} уже существует")
                except ValueError:
                    pass
            
            if table_name == 'sessions' and form_data.get('token'):
                token = form_data['token'].strip()
                if token:
                    query = "SELECT id FROM sessions WHERE token = %s"
                    params = [token]
                    if record_id:
                        query += " AND id != %s"
                        params.append(record_id)
                    cursor.execute(query, params)
                    if cursor.fetchone():
                        errors.append("Сессия с таким токеном уже существует")
            
            if table_name == 'questions' and form_data.get('survey_id') and form_data.get('question_order'):
                survey_id = form_data['survey_id'].strip()
                question_order = form_data['question_order'].strip()
                if survey_id and question_order:
                    try:
                        query = "SELECT id FROM questions WHERE survey_id = %s AND question_order = %s"
                        params = [int(survey_id), int(question_order)]
                        if record_id:
                            query += " AND id != %s"
                            params.append(record_id)
                        cursor.execute(query, params)
                        if cursor.fetchone():
                            errors.append("Вопрос с таким порядковым номером уже существует в этом опросе")
                    except ValueError:
                        pass
            
            if table_name == 'options' and form_data.get('question_id') and form_data.get('option_order'):
                question_id = form_data['question_id'].strip()
                option_order = form_data['option_order'].strip()
                if question_id and option_order:
                    try:
                        query = "SELECT id FROM options WHERE question_id = %s AND option_order = %s"
                        params = [int(question_id), int(option_order)]
                        if record_id:
                            query += " AND id != %s"
                            params.append(record_id)
                        cursor.execute(query, params)
                        if cursor.fetchone():
                            errors.append("Вариант с таким порядковым номером уже существует в этом вопросе")
                    except ValueError:
                        pass
            
    except Exception as e:
        flash(f"Ошибка при проверке уникальности: {str(e)}", "error")
    
    return errors

def validate_answer_constraints(conn, form_data, record_id=None):
    """Проверяет ограничения для ответов в зависимости от типа вопроса"""
    errors = []
    
    session_id = form_data.get('session_id', '').strip()
    question_id = form_data.get('question_id', '').strip()
    option_id = form_data.get('option_id', '').strip()
    
    if not session_id or not question_id or not option_id:
        return errors
    
    try:
        session_id = int(session_id)
        question_id = int(question_id)
        option_id = int(option_id)
        
        with conn.cursor() as cur:
            cur.execute("SELECT question_type FROM questions WHERE id = %s", (question_id,))
            question = cur.fetchone()
            
            if not question:
                errors.append("Вопрос не найден")
                return errors
            
            question_type = question['question_type']
            
            if question_type == 'single_choice':
                query = """
                    SELECT a.id, o.option_text 
                    FROM answers a 
                    JOIN options o ON a.option_id = o.id 
                    WHERE a.session_id = %s AND a.question_id = %s
                """
                params = [session_id, question_id]
                
                if record_id:
                    query += " AND a.id != %s"
                    params.append(record_id)
                
                cur.execute(query, params)
                existing_answers = cur.fetchall()
                
                if existing_answers:
                    existing_options = [answer['option_text'] for answer in existing_answers]
                    errors.append(
                        f"На этот вопрос уже есть ответ: '{existing_options[0]}'. "
                        f"Для вопросов с одиночным выбором допускается только один ответ."
                    )
            
            elif question_type == 'multiple_choice':
                query = """
                    SELECT a.id, o.option_text 
                    FROM answers a 
                    JOIN options o ON a.option_id = o.id 
                    WHERE a.session_id = %s AND a.question_id = %s AND a.option_id = %s
                """
                params = [session_id, question_id, option_id]
                
                if record_id:
                    query += " AND a.id != %s"
                    params.append(record_id)
                
                cur.execute(query, params)
                existing_answer = cur.fetchone()
                
                if existing_answer:
                    errors.append(f"Вариант '{existing_answer['option_text']}' уже выбран для данного вопроса.")
    
    except ValueError:
        pass
    except Exception as e:
        errors.append(f"Ошибка при проверке ограничений ответа: {str(e)}")
    
    return errors

def validate_form_data(table_name, form_data, record_id=None):
    errors = []
    
    errors.extend(validate_required_fields(table_name, form_data))
    errors.extend(validate_field_types(table_name, form_data))
    errors.extend(validate_text_lengths(table_name, form_data))
    errors.extend(validate_business_rules(table_name, form_data))
    
    if not errors:
        conn = get_db_connection()
        try:
            errors.extend(validate_foreign_keys(conn, table_name, form_data))
            if not errors:
                errors.extend(validate_uniqueness(conn, table_name, form_data, record_id))
                if table_name == 'answers' and not errors:
                    errors.extend(validate_answer_constraints(conn, form_data, record_id))
        finally:
            conn.close()
    
    return errors

def admin_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not user_session.get('is_admin'):
            return redirect(url_for('admin_login', next=request.url))
        return f(*args, **kwargs)
    return decorated_function

@app.context_processor
def utility_processor():
    return dict(
        get_field_label=get_field_label,
        get_table_label=get_table_label,
        is_admin=user_session.get('is_admin', False)
    )

@app.route('/')
def index():
    tables_with_labels = []
    for table in sorted(ALL_TABLES):
        tables_with_labels.append({
            'name': table,
            'label': get_table_label(table)
        })
    
    return render_template('index.html', tables=tables_with_labels)

@app.route('/about')
def about():
    """Страница 'О авторе'"""
    return render_template('about.html')

@app.route('/admin/login', methods=['GET', 'POST'])
def admin_login():
    if request.method == 'POST':
        password = request.form.get('password')
        if password and check_password_hash(ADMIN_PASSWORD_HASH, password):
            user_session['is_admin'] = True
            user_session.permanent = True
            
            next_page = request.args.get('next')
            if next_page:
                return redirect(next_page)
            return redirect(url_for('index'))
        else:
            flash('Неверный пароль', 'error')
    
    return render_template('admin_login.html')

@app.route('/admin/logout')
def admin_logout():
    user_session.pop('is_admin', None)
    flash('Вы вышли из системы администратора', 'success')
    return redirect(url_for('index'))

@app.route('/table/<table_name>')
@admin_required
def show_table(table_name):
    table_name = safe_table_name(table_name)
    page = request.args.get('page', 1, type=int)
    custom_page = request.args.get('custom_page', type=int)
    search_query = request.args.get('search', '')
    search_field = request.args.get('search_field', '')
    sort_by = request.args.get('sort_by', 'id')
    sort_order = request.args.get('sort_order', 'asc')
    
    if custom_page and custom_page > 0:
        page = custom_page
    
    per_page = 100
    offset = (page - 1) * per_page

    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            # Базовый запрос для подсчета и выборки
            base_query = f"SELECT * FROM `{table_name}`"
            count_query = f"SELECT COUNT(*) as total FROM `{table_name}`"
            
            # Добавляем условия поиска
            where_conditions = []
            params = []
            
            if search_query and search_field:
                if search_field == 'all':
                    # Поиск по всем текстовым полям
                    cur.execute(f"SHOW COLUMNS FROM `{table_name}`")
                    columns = [col['Field'] for col in cur.fetchall()]
                    text_columns = [col for col in columns if any(type_keyword in cur.description for type_keyword in ['char', 'text', 'varchar'])]
                    
                    if text_columns:
                        search_conditions = []
                        for col in text_columns:
                            search_conditions.append(f"`{col}` LIKE %s")
                            params.append(f"%{search_query}%")
                        where_conditions.append(f"({' OR '.join(search_conditions)})")
                else:
                    where_conditions.append(f"`{search_field}` LIKE %s")
                    params.append(f"%{search_query}%")
            
            # Добавляем условия WHERE к запросам
            if where_conditions:
                where_clause = " WHERE " + " AND ".join(where_conditions)
                base_query += where_clause
                count_query += where_clause
            
            # Добавляем сортировку
            if sort_by:
                base_query += f" ORDER BY `{sort_by}` {sort_order.upper()}"
            else:
                base_query += " ORDER BY id"
            
            # Добавляем пагинацию
            base_query += " LIMIT %s OFFSET %s"
            params.extend([per_page, offset])
            
            # Выполняем запрос для подсчета общего количества
            cur.execute(count_query, params[:-2] if where_conditions else [])
            total = cur.fetchone()['total']
            total_pages = (total + per_page - 1) // per_page

            if page > total_pages and total_pages > 0:
                page = total_pages
                offset = (page - 1) * per_page
                params[-2:] = [per_page, offset]

            # Выполняем основной запрос
            cur.execute(base_query, params)
            data = cur.fetchall()
            
            # Получаем информацию о колонках для формы поиска
            cur.execute(f"SHOW COLUMNS FROM `{table_name}`")
            columns_info = cur.fetchall()
            columns = [col['Field'] for col in columns_info]
            
            safe_data = []
            for row in data:
                safe_row = {}
                for key, value in row.items():
                    if key == 'gender' and value in FIELD_LABELS:
                        safe_row[key] = FIELD_LABELS[value]
                    else:
                        safe_row[key] = escape_html(value)
                safe_data.append(safe_row)
                
    except Exception as e:
        flash(f"Ошибка при загрузке данных: {str(e)}", "error")
        safe_data, columns, total_pages, columns_info = [], [], 1, []
    finally:
        conn.close()

    editable = table_name in ALLOWED_TABLES_FOR_CRUD
    
    # Получаем статистику для таблицы
    stats = get_table_statistics(table_name)
    
    return render_template(
        'table_view.html',
        table_name=table_name,
        table_label=get_table_label(table_name),
        data=safe_data,
        columns=columns,
        columns_info=columns_info,
        editable=editable,
        page=page,
        total_pages=total_pages,
        search_query=search_query,
        search_field=search_field,
        sort_by=sort_by,
        sort_order=sort_order,
        stats=stats
    )

def get_table_statistics(table_name):
    """Получает статистическую информацию для таблицы"""
    conn = get_db_connection()
    stats = {}
    
    try:
        with conn.cursor() as cur:
            if table_name == 'surveys':
                # Статистика по опросам
                cur.execute("""
                    SELECT 
                        COUNT(*) as total_surveys,
                        AVG(LENGTH(title)) as avg_title_length,
                        AVG(LENGTH(description)) as avg_desc_length,
                        MIN(created_at) as oldest_survey,
                        MAX(created_at) as newest_survey
                    FROM surveys
                """)
                stats.update(cur.fetchone())
                
                # Самый популярный опрос (по количеству ответов)
                cur.execute("""
                    SELECT s.title, COUNT(a.id) as answer_count
                    FROM surveys s
                    LEFT JOIN answers a ON s.id = a.survey_id
                    GROUP BY s.id, s.title
                    ORDER BY answer_count DESC
                    LIMIT 1
                """)
                popular_survey = cur.fetchone()
                if popular_survey:
                    stats['most_popular_survey'] = popular_survey['title']
                    stats['most_popular_survey_count'] = popular_survey['answer_count']
                
            elif table_name == 'questions':
                # Статистика по вопросам
                cur.execute("""
                    SELECT 
                        COUNT(*) as total_questions,
                        COUNT(DISTINCT survey_id) as surveys_with_questions,
                        AVG(LENGTH(question_text)) as avg_question_length,
                        SUM(CASE WHEN question_type = 'single_choice' THEN 1 ELSE 0 END) as single_choice_count,
                        SUM(CASE WHEN question_type = 'multiple_choice' THEN 1 ELSE 0 END) as multiple_choice_count
                    FROM questions
                """)
                stats.update(cur.fetchone())
                
                # Вопрос с наибольшим количеством ответов
                cur.execute("""
                    SELECT q.question_text, COUNT(a.id) as answer_count
                    FROM questions q
                    LEFT JOIN answers a ON q.id = a.question_id
                    GROUP BY q.id, q.question_text
                    ORDER BY answer_count DESC
                    LIMIT 1
                """)
                popular_question = cur.fetchone()
                if popular_question:
                    stats['most_answered_question'] = popular_question['question_text'][:50] + '...' if len(popular_question['question_text']) > 50 else popular_question['question_text']
                    stats['most_answered_question_count'] = popular_question['answer_count']
                
            elif table_name == 'options':
                # Статистика по вариантам ответов
                cur.execute("""
                    SELECT 
                        COUNT(*) as total_options,
                        COUNT(DISTINCT question_id) as questions_with_options,
                        AVG(LENGTH(option_text)) as avg_option_length
                    FROM options
                """)
                stats.update(cur.fetchone())
                
                # Самый популярный вариант ответа
                cur.execute("""
                    SELECT o.option_text, COUNT(a.id) as selection_count
                    FROM options o
                    LEFT JOIN answers a ON o.id = a.option_id
                    GROUP BY o.id, o.option_text
                    ORDER BY selection_count DESC
                    LIMIT 1
                """)
                popular_option = cur.fetchone()
                if popular_option:
                    stats['most_popular_option'] = popular_option['option_text'][:50] + '...' if len(popular_option['option_text']) > 50 else popular_option['option_text']
                    stats['most_popular_option_count'] = popular_option['selection_count']
                
            elif table_name == 'sessions':
                # Статистика по сессиям
                cur.execute("""
                    SELECT 
                        COUNT(*) as total_sessions,
                        AVG(age) as avg_age,
                        SUM(CASE WHEN gender = 'Men' THEN 1 ELSE 0 END) as male_count,
                        SUM(CASE WHEN gender = 'Women' THEN 1 ELSE 0 END) as female_count,
                        SUM(CASE WHEN gender = 'prefer_not_to_say' THEN 1 ELSE 0 END) as unspecified_gender_count,
                        MIN(created_at) as oldest_session,
                        MAX(created_at) as newest_session
                    FROM sessions
                """)
                stats.update(cur.fetchone())
                
            elif table_name == 'answers':
                # Статистика по ответам
                cur.execute("""
                    SELECT 
                        COUNT(*) as total_answers,
                        COUNT(DISTINCT session_id) as unique_sessions,
                        COUNT(DISTINCT survey_id) as unique_surveys,
                        COUNT(DISTINCT question_id) as unique_questions,
                        MIN(created_at) as oldest_answer,
                        MAX(created_at) as newest_answer
                    FROM answers
                """)
                stats.update(cur.fetchone())
                
                # Распределение ответов по типам вопросов
                cur.execute("""
                    SELECT q.question_type, COUNT(a.id) as answer_count
                    FROM answers a
                    JOIN questions q ON a.question_id = q.id
                    GROUP BY q.question_type
                """)
                type_stats = cur.fetchall()
                stats['answer_type_breakdown'] = type_stats
                
    except Exception as e:
        print(f"Error getting statistics: {e}")
    finally:
        conn.close()
    
    return stats

@app.route('/table/<table_name>/stats')
@admin_required
def table_statistics(table_name):
    """Отдельная страница с расширенной статистикой"""
    table_name = safe_table_name(table_name)
    stats = get_table_statistics(table_name)
    
    return render_template(
        'table_statistics.html',
        table_name=table_name,
        table_label=get_table_label(table_name),
        stats=stats
    )

@app.route('/table/<table_name>/add', methods=['GET', 'POST'])
@admin_required
def add_record(table_name):
    table_name = safe_table_name(table_name)
    if not check_table_permissions(table_name, 'add'):
        flash("Добавление записей в эту таблицу запрещено", "error")
        return redirect(url_for('show_table', table_name=table_name))

    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(f"SHOW COLUMNS FROM `{table_name}`")
            columns = cur.fetchall()
    except Exception as e:
        flash(f"Ошибка при загрузке формы: {str(e)}", "error")
        return redirect(url_for('show_table', table_name=table_name))
    finally:
        conn.close()

    if request.method == 'POST':
        processed_data = process_form_data(table_name, request.form)
        errors = validate_form_data(table_name, processed_data)
        
        if errors:
            for error in errors:
                flash(error, "error")
            return render_template('add_form.html', 
                                table_name=table_name, 
                                columns=columns, 
                                table_label=get_table_label(table_name),
                                form_data=request.form)
        
        conn = get_db_connection()
        try:
            with conn.cursor() as cur:
                fields = []
                values = []
                for col in columns:
                    field = col['Field']
                    if 'auto_increment' in (col.get('Extra') or '').lower():
                        continue
                    if field in processed_data and processed_data[field]:
                        fields.append(field)
                        values.append(processed_data[field])

                if fields:
                    fields_str = ', '.join(f"`{f}`" for f in fields)
                    placeholders = ', '.join(['%s'] * len(values))
                    query = f"INSERT INTO `{table_name}` ({fields_str}) VALUES ({placeholders})"
                    cur.execute(query, values)
                    conn.commit()
                    flash("Запись успешно добавлена", "success")
                else:
                    flash("Нет данных для добавления", "error")
                return redirect(url_for('show_table', table_name=table_name))
        except Exception as e:
            flash(f"Ошибка при добавлении записи: {str(e)}", "error")
            return render_template('add_form.html', 
                                table_name=table_name, 
                                columns=columns, 
                                table_label=get_table_label(table_name),
                                form_data=request.form)
        finally:
            conn.close()
    else:
        return render_template('add_form.html', 
                            table_name=table_name, 
                            columns=columns, 
                            table_label=get_table_label(table_name))

@app.route('/table/<table_name>/edit/<int:record_id>', methods=['GET', 'POST'])
@admin_required
def edit_record(table_name, record_id):
    table_name = safe_table_name(table_name)
    if not check_table_permissions(table_name, 'edit'):
        flash("Редактирование записей в этой таблице запрещено", "error")
        return redirect(url_for('show_table', table_name=table_name))

    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(f"SELECT * FROM `{table_name}` WHERE id = %s", (record_id,))
            record = cur.fetchone()
            if not record:
                flash("Запись не найдена", "error")
                return redirect(url_for('show_table', table_name=table_name))
            
            safe_record = {}
            for k, v in record.items():
                safe_record[k] = escape_html(v)
            
            cur.execute(f"SHOW COLUMNS FROM `{table_name}`")
            columns = cur.fetchall()
    except Exception as e:
        flash(f"Ошибка при загрузке формы: {str(e)}", "error")
        return redirect(url_for('show_table', table_name=table_name))
    finally:
        conn.close()

    if request.method == 'POST':
        processed_data = process_form_data(table_name, request.form)
        errors = validate_form_data(table_name, processed_data, record_id)
        
        if errors:
            for error in errors:
                flash(error, "error")
            return render_template('edit_form.html', 
                                table_name=table_name, 
                                record=processed_data, 
                                columns=columns, 
                                record_id=record_id, 
                                table_label=get_table_label(table_name))
        
        conn = get_db_connection()
        try:
            with conn.cursor() as cur:
                updates = []
                values = []
                for col in columns:
                    field = col['Field']
                    if 'auto_increment' in (col.get('Extra') or '').lower():
                        continue
                    if field in processed_data:
                        updates.append(f"`{field}` = %s")
                        values.append(processed_data[field])

                if updates:
                    values.append(record_id)
                    query = f"UPDATE `{table_name}` SET {', '.join(updates)} WHERE id = %s"
                    cur.execute(query, values)
                    conn.commit()
                    flash("Запись успешно обновлена", "success")
                else:
                    flash("Нет данных для обновления", "error")
                return redirect(url_for('show_table', table_name=table_name))
        except Exception as e:
            flash(f"Ошибка при обновлении записи: {str(e)}", "error")
            return render_template('edit_form.html', 
                                table_name=table_name, 
                                record=processed_data, 
                                columns=columns, 
                                record_id=record_id, 
                                table_label=get_table_label(table_name))
        finally:
            conn.close()
    else:
        return render_template('edit_form.html', 
                            table_name=table_name, 
                            record=safe_record, 
                            columns=columns, 
                            record_id=record_id, 
                            table_label=get_table_label(table_name))

@app.route('/table/<table_name>/delete/<int:record_id>', methods=['POST'])
@admin_required
def delete_record(table_name, record_id):
    table_name = safe_table_name(table_name)
    if not check_table_permissions(table_name, 'delete'):
        flash("Удаление записей из этой таблицы запрещено", "error")
        return redirect(url_for('show_table', table_name=table_name))

    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(f"DELETE FROM `{table_name}` WHERE id = %s", (record_id,))
            conn.commit()
        flash("Запись успешно удалена", "success")
    except Exception as e:
        flash(f"Ошибка при удалении записи: {str(e)}", "error")
    finally:
        conn.close()
    return redirect(url_for('show_table', table_name=table_name))

@app.route('/api/questions/<int:question_id>/options')
def get_question_options(question_id):
    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id, question_text, question_type FROM questions WHERE id = %s", (question_id,))
            question = cur.fetchone()
            
            if not question:
                return jsonify({'error': 'Вопрос не найден'}), 404
            
            cur.execute("""
                SELECT id, option_text, option_order 
                FROM options 
                WHERE question_id = %s 
                ORDER BY option_order
            """, (question_id,))
            options = cur.fetchall()
            
            result = []
            for option in options:
                display_text = option['option_text']
                if len(display_text) > 50:
                    display_text = display_text[:47] + '...'
                
                result.append({
                    'id': option['id'],
                    'text': f"[{option['option_order']}] {display_text}"
                })
            
            return jsonify({
                'question': question['question_text'],
                'question_type': question['question_type'],
                'options': result
            })
            
    except Exception as e:
        return jsonify({'error': str(e)}), 500
    finally:
        conn.close()

@app.route('/api/surveys')
def get_surveys():
    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id, title FROM surveys ORDER BY id")
            surveys = cur.fetchall()
            
            result = []
            for survey in surveys:
                result.append({
                    'id': survey['id'],
                    'title': f"[{survey['id']}] {survey['title'][:50]}" + ('...' if len(survey['title']) > 50 else '')
                })
            
            return jsonify(result)
    except Exception as e:
        app.logger.error(f"Error in get_surveys: {str(e)}")
        return jsonify({'error': 'Internal server error'}), 500
    finally:
        conn.close()

@app.route('/api/questions')
def get_questions():
    survey_id = request.args.get('survey_id', type=int)
    
    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            if survey_id:
                cur.execute("""
                    SELECT q.id, q.question_text, s.title as survey_title, q.question_type
                    FROM questions q 
                    LEFT JOIN surveys s ON q.survey_id = s.id 
                    WHERE q.survey_id = %s
                    ORDER BY q.question_order
                """, (survey_id,))
            else:
                cur.execute("""
                    SELECT q.id, q.question_text, s.title as survey_title, q.question_type
                    FROM questions q 
                    LEFT JOIN surveys s ON q.survey_id = s.id 
                    ORDER BY q.id
                """)
                
            questions = cur.fetchall()
            
            result = []
            for question in questions:
                question_type_label = "один вариант" if question['question_type'] == 'single_choice' else "несколько вариантов"
                display_text = f"[{question['id']}] {question['question_text'][:45]}" + ('...' if len(question['question_text']) > 45 else '')
                display_text += f" ({question_type_label})"
                result.append({
                    'id': question['id'],
                    'text': display_text,
                    'survey': question['survey_title'],
                    'question_type': question['question_type']
                })
            
            return jsonify(result)
    except Exception as e:
        app.logger.error(f"Error in get_questions: {str(e)}")
        return jsonify({'error': 'Internal server error'}), 500
    finally:
        conn.close()

@app.route('/api/surveys/<int:survey_id>/questions')
def get_survey_questions(survey_id):
    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT q.id, q.question_text, q.question_order, q.question_type
                FROM questions q 
                WHERE q.survey_id = %s 
                ORDER BY q.question_order
            """, (survey_id,))
            questions = cur.fetchall()
            
            result = []
            for question in questions:
                question_type_label = "один вариант" if question['question_type'] == 'single_choice' else "несколько вариантов"
                display_text = f"[{question['question_order']}] {question['question_text'][:45]}" + ('...' if len(question['question_text']) > 45 else '')
                display_text += f" ({question_type_label})"
                result.append({
                    'id': question['id'],
                    'text': display_text,
                    'question_type': question['question_type']
                })
            
            return jsonify(result)
    except Exception as e:
        app.logger.error(f"Error in get_survey_questions: {str(e)}")
        return jsonify({'error': 'Internal server error'}), 500
    finally:
        conn.close()

@app.route('/api/sessions')
def get_sessions():
    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id, token, gender, age FROM sessions ORDER BY id")
            sessions = cur.fetchall()
            
            result = []
            for session in sessions:
                gender_label = FIELD_LABELS.get(session['gender'], session['gender'])
                display_text = f"[{session['id']}] {session['token']} ({gender_label}, {session['age']} лет)"
                result.append({
                    'id': session['id'],
                    'text': display_text
                })
            
            return jsonify(result)
    except Exception as e:
        app.logger.error(f"Error in get_sessions: {str(e)}")
        return jsonify({'error': 'Internal server error'}), 500
    finally:
        conn.close()

@app.route('/api/surveys/<int:survey_id>/available_orders')
def get_available_question_orders(survey_id):
    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT question_order FROM questions WHERE survey_id = %s ORDER BY question_order", (survey_id,))
            existing_orders = [row['question_order'] for row in cur.fetchall()]
            
            available_orders = [i for i in range(1, 51) if i not in existing_orders]
            
            if not available_orders:
                next_order = max(existing_orders) + 1 if existing_orders else 1
                available_orders = [next_order]
            
            return jsonify({'available_orders': available_orders})
    except Exception as e:
        app.logger.error(f"Error in get_available_question_orders: {str(e)}")
        return jsonify({'error': 'Internal server error'}), 500
    finally:
        conn.close()

@app.route('/api/questions/<int:question_id>/available_option_orders')
def get_available_option_orders(question_id):
    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT option_order FROM options WHERE question_id = %s ORDER BY option_order", (question_id,))
            existing_orders = [row['option_order'] for row in cur.fetchall()]
            
            available_orders = [i for i in range(1, 21) if i not in existing_orders]
            
            if not available_orders:
                next_order = max(existing_orders) + 1 if existing_orders else 1
                available_orders = [next_order]
            
            return jsonify({'available_orders': available_orders})
    except Exception as e:
        app.logger.error(f"Error in get_available_option_orders: {str(e)}")
        return jsonify({'error': 'Internal server error'}), 500
    finally:
        conn.close()

@app.route('/survey/start', methods=['GET', 'POST'])
def start_survey():
    """Начало опроса - создание сессии пользователя"""
    if request.method == 'POST':
        token = secrets.token_urlsafe(16)
        gender = request.form.get('gender')
        age = request.form.get('age')
        
        if not gender or not age:
            flash("Пожалуйста, заполните все обязательные поля", "error")
            return render_template('survey_start.html')
        
        conn = get_db_connection()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO sessions (token, gender, age) VALUES (%s, %s, %s)",
                    (token, gender, age)
                )
                session_id = cur.lastrowid
                conn.commit()
                
                user_session['survey_session_id'] = session_id
                user_session['survey_token'] = token
                
                return redirect(url_for('show_survey_list'))
                
        except Exception as e:
            flash(f"Ошибка при создании сессии: {str(e)}", "error")
            return render_template('survey_start.html')
        finally:
            conn.close()
    
    return render_template('survey_start.html')

@app.route('/survey/list')
def show_survey_list():
    """Список доступных опросов"""
    if 'survey_session_id' not in user_session:
        return redirect(url_for('start_survey'))
    
    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id, title, description FROM surveys ORDER BY created_at DESC")
            surveys = cur.fetchall()
            
        return render_template('survey_list.html', surveys=surveys)
    except Exception as e:
        flash(f"Ошибка при загрузке опросов: {str(e)}", "error")
        return render_template('survey_list.html', surveys=[])
    finally:
        conn.close()

@app.route('/survey/<int:survey_id>')
def take_survey(survey_id):
    """Страница прохождения опроса"""
    if 'survey_session_id' not in user_session:
        return redirect(url_for('start_survey'))
    
    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id, title, description FROM surveys WHERE id = %s", (survey_id,))
            survey = cur.fetchone()
            
            if not survey:
                flash("Опрос не найден", "error")
                return redirect(url_for('show_survey_list'))
            
            cur.execute("""
                SELECT id, question_text, question_type, question_order
                FROM questions 
                WHERE survey_id = %s 
                ORDER BY question_order
            """, (survey_id,))
            questions = cur.fetchall()
            
            for question in questions:
                cur.execute("""
                    SELECT id, option_text, option_order 
                    FROM options 
                    WHERE question_id = %s 
                    ORDER BY option_order
                """, (question['id'],))
                question['options'] = cur.fetchall()
                
                cur.execute("""
                    SELECT option_id FROM answers 
                    WHERE session_id = %s AND question_id = %s
                """, (user_session['survey_session_id'], question['id']))
                existing_answers = cur.fetchall()
                question['user_answers'] = [answer['option_id'] for answer in existing_answers]
            
            return render_template('survey_take.html', 
                                survey=survey, 
                                questions=questions,
                                session_id=user_session['survey_session_id'])
                                
    except Exception as e:
        flash(f"Ошибка при загрузке опроса: {str(e)}", "error")
        return redirect(url_for('show_survey_list'))
    finally:
        conn.close()

@app.route('/survey/<int:survey_id>/submit', methods=['POST'])
def submit_survey(survey_id):
    """Обработка отправки ответов"""
    if 'survey_session_id' not in user_session:
        return redirect(url_for('start_survey'))
    
    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT id, question_type
                FROM questions 
                WHERE survey_id = %s
            """, (survey_id,))
            questions = {q['id']: q for q in cur.fetchall()}
            
            errors = []
            session_id = user_session['survey_session_id']
            
            for question_id, question_data in questions.items():
                if question_data['question_type'] == 'single_choice':
                    option_id = request.form.get(f'question_{question_id}')
                    
                    if option_id:
                        cur.execute("DELETE FROM answers WHERE session_id = %s AND question_id = %s", 
                                  (session_id, question_id))
                        
                        cur.execute(
                            "INSERT INTO answers (session_id, survey_id, question_id, option_id) VALUES (%s, %s, %s, %s)",
                            (session_id, survey_id, question_id, option_id)
                        )
                        
                elif question_data['question_type'] == 'multiple_choice':
                    option_ids = request.form.getlist(f'question_{question_id}')
                    
                    if option_ids:
                        cur.execute("DELETE FROM answers WHERE session_id = %s AND question_id = %s", 
                                  (session_id, question_id))
                        
                        for option_id in option_ids:
                            cur.execute(
                                "INSERT INTO answers (session_id, survey_id, question_id, option_id) VALUES (%s, %s, %s, %s)",
                                (session_id, survey_id, question_id, option_id)
                            )
            
            conn.commit()
            flash("Ответы успешно сохранены!", "success")
            return redirect(url_for('show_survey_list'))
            
    except Exception as e:
        conn.rollback()
        flash(f"Ошибка при сохранении ответов: {str(e)}", "error")
        return redirect(url_for('take_survey', survey_id=survey_id))
    finally:
        conn.close()

@app.route('/survey/completed')
def survey_completed():
    """Страница завершения опроса"""
    if 'survey_session_id' not in user_session:
        return redirect(url_for('start_survey'))
    
    user_session.pop('survey_session_id', None)
    user_session.pop('survey_token', None)
    
    return render_template('survey_completed.html')

if __name__ == '__main__':
    app.run(debug=(os.getenv('FLASK_ENV') == 'development'))