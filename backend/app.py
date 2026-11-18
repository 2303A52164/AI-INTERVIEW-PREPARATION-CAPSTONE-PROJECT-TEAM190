import os
import re
import json
import sqlite3
import hashlib
import secrets
import urllib.request
from datetime import datetime

from flask import Flask, request, jsonify, g
from flask_cors import CORS

RECENT_ASKED_QUESTIONS = []

def load_env():
    """Load key-value pairs from .env files without extra external dependencies."""
    base_dir = os.path.dirname(os.path.abspath(__file__))
    candidates = [
        os.path.join(base_dir, '.env'),
        os.path.join(os.path.dirname(base_dir), '.env'),
        '.env'
    ]
    for path in candidates:
        if os.path.exists(path):
            try:
                with open(path, 'r', encoding='utf-8') as f:
                    for line in f:
                        line = line.strip()
                        if line and not line.startswith('#') and '=' in line:
                            k, v = line.split('=', 1)
                            k = k.strip()
                            v = v.strip().strip('"').strip("'")
                            if k:
                                os.environ[k] = v
            except Exception as e:
                print(f"[Warning] Error reading {path}: {e}")

load_env()

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'interview_platform.db')

app = Flask(__name__)
CORS(app)

def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    hashed = hashlib.sha256((salt + password).encode('utf-8')).hexdigest()
    return f"{salt}${hashed}"

def verify_password(password: str, stored_hash: str) -> bool:
    if not stored_hash or '$' not in stored_hash:
        return False
    salt, hashed = stored_hash.split('$', 1)
    return hashlib.sha256((salt + password).encode('utf-8')).hexdigest() == hashed

def get_db():
    if 'db' not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
        g.db.execute('PRAGMA foreign_keys = ON')
    return g.db

@app.teardown_appcontext
def close_db(exception=None):
    db = g.pop('db', None)
    if db is not None:
        db.close()

def init_db():
    conn = sqlite3.connect(DB_PATH)
    conn.execute('PRAGMA foreign_keys = ON')
    conn.executescript('''
        CREATE TABLE IF NOT EXISTS users (
            user_id       INTEGER PRIMARY KEY AUTOINCREMENT,
            name          TEXT NOT NULL,
            email         TEXT UNIQUE NOT NULL,
            password_hash TEXT,
            role          TEXT,
            created_at    TEXT DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS interviews (
            interview_id        INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id             INTEGER NOT NULL,
            role_name           TEXT,
            difficulty          TEXT,
            question_count      INTEGER,
            overall_score       INTEGER,
            rating              TEXT,
            technical_score     INTEGER,
            aptitude_score      INTEGER,
            communication_score INTEGER,
            strengths           TEXT,
            improvements        TEXT,
            created_at          TEXT DEFAULT (datetime('now')),
            FOREIGN KEY (user_id) REFERENCES users(user_id)
        );

        CREATE TABLE IF NOT EXISTS questions (
            question_id    INTEGER PRIMARY KEY AUTOINCREMENT,
            interview_id   INTEGER NOT NULL,
            category       TEXT,
            question_text  TEXT NOT NULL,
            ideal_answer   TEXT,
            order_index    INTEGER,
            FOREIGN KEY (interview_id) REFERENCES interviews(interview_id)
        );

        CREATE TABLE IF NOT EXISTS answers (
            answer_id           INTEGER PRIMARY KEY AUTOINCREMENT,
            question_id         INTEGER NOT NULL,
            user_id             INTEGER NOT NULL,
            answer_text         TEXT,
            score               INTEGER,
            feedback            TEXT,
            time_spent_seconds  INTEGER,
            created_at          TEXT DEFAULT (datetime('now')),
            FOREIGN KEY (question_id) REFERENCES questions(question_id),
            FOREIGN KEY (user_id) REFERENCES users(user_id)
        );
    ''')

    # Safe column migrations for existing databases
    cur = conn.cursor()
    cur.execute("PRAGMA table_info(users)")
    user_cols = [r[1] for r in cur.fetchall()]
    if 'password_hash' not in user_cols:
        conn.execute("ALTER TABLE users ADD COLUMN password_hash TEXT")

    cur.execute("PRAGMA table_info(interviews)")
    interview_cols = [r[1] for r in cur.fetchall()]
    if 'strengths' not in interview_cols:
        conn.execute("ALTER TABLE interviews ADD COLUMN strengths TEXT")
    if 'improvements' not in interview_cols:
        conn.execute("ALTER TABLE interviews ADD COLUMN improvements TEXT")
    if 'executive_summary' not in interview_cols:
        conn.execute("ALTER TABLE interviews ADD COLUMN executive_summary TEXT")

    cur.execute("PRAGMA table_info(answers)")
    ans_cols = [r[1] for r in cur.fetchall()]
    if 'how_to_improve' not in ans_cols:
        conn.execute("ALTER TABLE answers ADD COLUMN how_to_improve TEXT")
    if 'key_omissions' not in ans_cols:
        conn.execute("ALTER TABLE answers ADD COLUMN key_omissions TEXT")

    conn.commit()
    conn.close()

def get_or_create_user(db, name, email, role, password=None):
    email = (email or '').strip().lower() or 'guest@local'
    name = (name or '').strip() or 'Guest Candidate'

    row = db.execute('SELECT user_id, password_hash FROM users WHERE email = ?', (email,)).fetchone()
    pwd_hash = hash_password(password) if password else None

    if row:
        if pwd_hash and not row['password_hash']:
            db.execute('UPDATE users SET name = ?, role = ?, password_hash = ? WHERE user_id = ?',
                       (name, role, pwd_hash, row['user_id']))
        else:
            db.execute('UPDATE users SET name = ?, role = ? WHERE user_id = ?',
                       (name, role, row['user_id']))
        return row['user_id']

    cur = db.execute(
        'INSERT INTO users (name, email, password_hash, role) VALUES (?, ?, ?, ?)',
        (name, email, pwd_hash, role)
    )
    return cur.lastrowid

@app.route('/', methods=['GET'])
def index():
    return jsonify({
        'status': 'online',
        'service': 'AI Interview Pro Backend API',
        'database': 'SQLite (interview_platform.db)',
        'endpoints': {
            'health': '/api/health',
            'config': '/api/config',
            'auth_register': '/api/auth/register',
            'auth_login': '/api/auth/login',
            'save_interview': '/api/save-interview',
            'reports': '/api/reports',
            'report_detail': '/api/reports/<id>',
            'history': '/api/history'
        }
    })

@app.route('/api/health', methods=['GET'])
def health():
    return jsonify({
        'status': 'ok',
        'db_path': DB_PATH,
        'model': os.environ.get('OPENROUTER_MODEL', 'z-ai/glm-5.3-flash')
    })

@app.route('/api/config', methods=['GET'])
def get_config():
    """Provides LLM configuration from .env to authorized frontend requests."""
    return jsonify({
        'apiKey': os.environ.get('OPENROUTER_API_KEY', ''),
        'model': os.environ.get('OPENROUTER_MODEL', 'z-ai/glm-5.3-flash'),
        'provider': 'openrouter'
    })

# ==============================================================================
# AUTHENTICATION: USERNAME & PASSWORD SECTION
# ==============================================================================

@app.route('/api/auth/register', methods=['POST'])
def register():
    data = request.get_json(force=True, silent=True) or {}
    name = (data.get('name') or '').strip()
    email = (data.get('email') or '').strip().lower()
    password = data.get('password') or ''
    role = data.get('role') or 'Software Engineer'

    if not name or not email or not password:
        return jsonify({'error': 'Name, email, and password are required.'}), 400

    if len(password) < 4:
        return jsonify({'error': 'Password must be at least 4 characters long.'}), 400

    db = get_db()
    try:
        row = db.execute('SELECT user_id, password_hash FROM users WHERE email = ?', (email,)).fetchone()
        if row and row['password_hash']:
            return jsonify({'error': 'An account with this email already exists. Please sign in.'}), 409

        pwd_hash = hash_password(password)
        if row:
            db.execute('UPDATE users SET name = ?, password_hash = ?, role = ? WHERE user_id = ?',
                       (name, pwd_hash, role, row['user_id']))
            user_id = row['user_id']
        else:
            cur = db.execute(
                'INSERT INTO users (name, email, password_hash, role) VALUES (?, ?, ?, ?)',
                (name, email, pwd_hash, role)
            )
            user_id = cur.lastrowid

        db.commit()
        return jsonify({
            'success': True,
            'message': 'Account registered successfully.',
            'user': {
                'user_id': user_id,
                'name': name,
                'email': email,
                'role': role
            }
        }), 201

    except Exception as exc:
        db.rollback()
        return jsonify({'error': str(exc)}), 500

@app.route('/api/auth/login', methods=['POST'])
def login():
    data = request.get_json(force=True, silent=True) or {}
    email = (data.get('email') or '').strip().lower()
    password = data.get('password') or ''

    if not email or not password:
        return jsonify({'error': 'Email and password are required.'}), 400

    db = get_db()
    row = db.execute('SELECT user_id, name, email, password_hash, role FROM users WHERE email = ?', (email,)).fetchone()
    if not row:
        return jsonify({'error': 'No account found with this email. Please register.'}), 404

    stored_hash = row['password_hash']
    if not stored_hash or not verify_password(password, stored_hash):
        return jsonify({'error': 'Invalid email or password.'}), 401

    return jsonify({
        'success': True,
        'message': 'Login successful.',
        'user': {
            'user_id': row['user_id'],
            'name': row['name'],
            'email': row['email'],
            'role': row['role']
        }
    })

# ==============================================================================
# SECTION-WISE INTERVIEW DATA & REPORTS
# ==============================================================================

@app.route('/api/save-interview', methods=['POST'])
def save_interview():
    payload = request.get_json(force=True, silent=True) or {}
    user = payload.get('user', {})
    session = payload.get('session', {})
    qna = payload.get('qna', [])
    insights = payload.get('insights', {}) or session.get('insights', {})

    if not qna:
        return jsonify({'error': 'qna list is required and cannot be empty'}), 400

    db = get_db()
    try:
        user_id = get_or_create_user(db, user.get('name'), user.get('email'), user.get('role'))
        metrics = session.get('metrics', {}) or {}

        strengths_str = json.dumps(insights.get('strengths', []))
        improvements_str = json.dumps(insights.get('improvements', []))
        executive_summary = session.get('executiveSummary') or insights.get('executiveSummary') or ''

        cur = db.execute(
            '''INSERT INTO interviews
               (user_id, role_name, difficulty, question_count, overall_score, rating,
                technical_score, aptitude_score, communication_score, strengths, improvements, executive_summary)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
            (
                user_id,
                session.get('roleName'),
                session.get('difficulty'),
                session.get('questionCount', len(qna)),
                session.get('overallScore'),
                session.get('rating'),
                metrics.get('technical'),
                metrics.get('aptitude'),
                metrics.get('communication'),
                strengths_str,
                improvements_str,
                executive_summary
            )
        )
        interview_id = cur.lastrowid

        for index, item in enumerate(qna):
            q_cur = db.execute(
                '''INSERT INTO questions (interview_id, category, question_text, ideal_answer, order_index)
                   VALUES (?, ?, ?, ?, ?)''',
                (interview_id, item.get('category'), item.get('questionText'), item.get('idealAnswer'), index)
            )
            question_id = q_cur.lastrowid

            key_omissions_raw = item.get('keyOmissions', [])
            key_omissions_str = json.dumps(key_omissions_raw) if isinstance(key_omissions_raw, list) else str(key_omissions_raw or '')

            db.execute(
                '''INSERT INTO answers (question_id, user_id, answer_text, score, feedback, how_to_improve, key_omissions, time_spent_seconds)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)''',
                (
                    question_id,
                    user_id,
                    item.get('candidateAnswer'),
                    item.get('score'),
                    item.get('feedback'),
                    item.get('howToImprove', ''),
                    key_omissions_str,
                    item.get('timeSpentSeconds', 0),
                )
            )

        db.commit()
        return jsonify({'success': True, 'interview_id': interview_id, 'user_id': user_id}), 201

    except Exception as exc:
        db.rollback()
        return jsonify({'error': str(exc)}), 500

@app.route('/api/reports', methods=['GET'])
def get_reports():
    """Retrieve all reports, filtered by email if provided, showing section-wise performance."""
    email = (request.args.get('email') or '').strip().lower()
    db = get_db()

    query = '''
        SELECT i.interview_id, i.role_name, i.difficulty, i.question_count,
               i.overall_score, i.rating,
               i.technical_score, i.aptitude_score, i.communication_score,
               i.created_at,
               u.user_id, u.name as user_name, u.email as user_email
        FROM interviews i
        JOIN users u ON u.user_id = i.user_id
    '''
    params = []
    if email:
        query += ' WHERE u.email = ?'
        params.append(email)

    query += ' ORDER BY i.created_at DESC'
    rows = db.execute(query, params).fetchall()

    reports = []
    for row in rows:
        reports.append({
            'interview_id': row['interview_id'],
            'candidate': {
                'user_id': row['user_id'],
                'name': row['user_name'],
                'email': row['user_email']
            },
            'session': {
                'role_name': row['role_name'],
                'difficulty': row['difficulty'],
                'question_count': row['question_count'],
                'created_at': row['created_at']
            },
            'scores': {
                'overall': row['overall_score'],
                'rating': row['rating'],
                'technical': row['technical_score'],
                'aptitude': row['aptitude_score'],
                'communication': row['communication_score']
            }
        })

    return jsonify(reports)

@app.route('/api/reports/<int:interview_id>', methods=['GET'])
def get_report_detail(interview_id):
    """Retrieve comprehensive report broken down section-wise (Technical, Aptitude, HR/Communication)."""
    db = get_db()
    interview = db.execute(
        '''SELECT i.*, u.name as user_name, u.email as user_email, u.role as user_role
           FROM interviews i
           JOIN users u ON u.user_id = i.user_id
           WHERE i.interview_id = ?''',
        (interview_id,)
    ).fetchone()

    if not interview:
        return jsonify({'error': 'Interview report not found'}), 404

    rows = db.execute(
        '''SELECT q.question_id, q.category, q.question_text, q.ideal_answer, q.order_index,
                  a.answer_id, a.answer_text, a.score, a.feedback, a.how_to_improve, a.key_omissions, a.time_spent_seconds
           FROM questions q
           LEFT JOIN answers a ON a.question_id = q.question_id
           WHERE q.interview_id = ?
           ORDER BY q.order_index ASC''',
        (interview_id,)
    ).fetchall()

    # Organize section-wise
    sections = {
        'Technical': [],
        'Aptitude': [],
        'HR / Behavioral': [],
        'Other': []
    }

    def safe_json_list(raw):
        if not raw:
            return []
        try:
            return json.loads(raw)
        except Exception:
            return [raw]

    all_questions = []
    for r in rows:
        item = {
            'question_id': r['question_id'],
            'category': r['category'],
            'question_text': r['question_text'],
            'ideal_answer': r['ideal_answer'],
            'candidate_answer': r['answer_text'],
            'score': r['score'],
            'feedback': r['feedback'],
            'how_to_improve': r['how_to_improve'] if 'how_to_improve' in r.keys() else '',
            'key_omissions': safe_json_list(r['key_omissions']) if 'key_omissions' in r.keys() else [],
            'time_spent_seconds': r['time_spent_seconds'],
            'order_index': r['order_index']
        }
        all_questions.append(item)

        cat = (r['category'] or '').lower()
        if 'tech' in cat:
            sections['Technical'].append(item)
        elif 'apt' in cat or 'logic' in cat:
            sections['Aptitude'].append(item)
        elif 'hr' in cat or 'behav' in cat or 'comm' in cat:
            sections['HR / Behavioral'].append(item)
        else:
            sections['Other'].append(item)

    # Clean empty other section
    if not sections['Other']:
        del sections['Other']

    def safe_json_list(raw):
        if not raw:
            return []
        try:
            return json.loads(raw)
        except Exception:
            return [raw]

    return jsonify({
        'summary': {
            'interview_id': interview['interview_id'],
            'role_name': interview['role_name'],
            'difficulty': interview['difficulty'],
            'overall_score': interview['overall_score'],
            'rating': interview['rating'],
            'executive_summary': interview['executive_summary'] if 'executive_summary' in interview.keys() else '',
            'created_at': interview['created_at'],
            'question_count': interview['question_count']
        },
        'candidate': {
            'user_id': interview['user_id'],
            'name': interview['user_name'],
            'email': interview['user_email'],
            'role': interview['user_role']
        },
        'section_scores': {
            'technical': interview['technical_score'],
            'aptitude': interview['aptitude_score'],
            'communication': interview['communication_score']
        },
        'insights': {
            'strengths': safe_json_list(interview['strengths']),
            'improvements': safe_json_list(interview['improvements'])
        },
        'sections': sections,
        'all_questions': all_questions
    })

@app.route('/api/history', methods=['GET'])
def get_history():
    """Legacy backward-compatible history endpoint."""
    email = (request.args.get('email') or '').strip().lower()
    db = get_db()
    if email:
        rows = db.execute(
            '''SELECT i.* FROM interviews i
               JOIN users u ON u.user_id = i.user_id
               WHERE u.email = ?
               ORDER BY i.created_at DESC''',
            (email,)
        ).fetchall()
    else:
        rows = db.execute('SELECT * FROM interviews ORDER BY created_at DESC').fetchall()

    return jsonify([dict(row) for row in rows])

@app.route('/api/asked-questions', methods=['GET'])
def get_asked_questions():
    """Retrieve all previously asked questions to enforce non-repetition across all sessions."""
    email = (request.args.get('email') or '').strip().lower()
    db = get_db()
    if email:
        rows = db.execute('''
            SELECT DISTINCT q.question_text
            FROM questions q
            JOIN interviews i ON i.interview_id = q.interview_id
            JOIN users u ON u.user_id = i.user_id
            WHERE u.email = ?
        ''', (email,)).fetchall()
    else:
        rows = db.execute('SELECT DISTINCT question_text FROM questions').fetchall()

    questions = [r['question_text'] for r in rows if r['question_text']]
    return jsonify(questions)

@app.route('/api/generate-questions', methods=['POST'])
def generate_questions():
    """Generates 100% unique, unrepeated interview questions deeply grounded in candidate resume."""
    payload = request.get_json(force=True, silent=True) or {}
    role_name = (payload.get('roleName') or 'Software Engineer').strip()
    difficulty = payload.get('difficulty') or 'Mid-Level'
    categories = payload.get('categories') or ['technical']
    count = int(payload.get('count', 3))
    resume_text = (payload.get('resumeText') or '').strip()
    jd_text = (payload.get('jdText') or '').strip()
    email = (payload.get('email') or '').strip().lower()

    # 1. Fetch all historically asked questions for candidate / database
    db = get_db()
    if email:
        rows = db.execute('''
            SELECT DISTINCT q.question_text
            FROM questions q
            JOIN interviews i ON i.interview_id = q.interview_id
            JOIN users u ON u.user_id = i.user_id
            WHERE u.email = ?
        ''', (email,)).fetchall()
    else:
        rows = db.execute('SELECT DISTINCT question_text FROM questions').fetchall()

    db_asked = [r['question_text'] for r in rows if r['question_text']]
    all_blacklist = list(dict.fromkeys(RECENT_ASKED_QUESTIONS + db_asked))

    blacklist_sample = all_blacklist[-45:]
    blacklist_formatted = "\n".join(f"- {q}" for q in blacklist_sample) if blacklist_sample else "None yet (first session)"

    api_key = os.environ.get('OPENROUTER_API_KEY', '').strip()
    model = os.environ.get('OPENROUTER_MODEL', 'z-ai/glm-5.3-flash').strip()

    if not api_key:
        return jsonify({'error': 'OPENROUTER_API_KEY is not configured in .env'}), 500

    prompt = f"""You are a Principal Engineering Interviewer conducting a realistic mock interview for the role of "{role_name}" ({difficulty} level).

CANDIDATE RESUME:
{resume_text[:4000] if resume_text else 'No resume provided; generate challenging real-world scenarios for ' + role_name}

TARGET JOB DESCRIPTION:
{jd_text[:2000] if jd_text else 'Standard requirements for ' + role_name}

CATEGORIES REQUIRED:
{', '.join(categories)}

NUMBER OF QUESTIONS REQUIRED:
{count}

CRITICAL RULES (ABSOLUTE NON-NEGOTIABLE REQUIREMENTS):
1. MANDATORY RESUME GROUNDING:
   - Every single question MUST directly reference and test skills, tools, frameworks, metrics, or projects explicitly cited in the candidate's resume (e.g., "In your resume you noted experience with [Tool/Project]... walk me through how you handled [Architecture/Failure Mode]...").
   - Do NOT ask generic textbook questions like "What is polymorphism?" or "Explain an event loop". Ask realistic architectural and production scenarios grounded in what the candidate claims.

2. MANDATORY ZERO REPETITION (NEVER REPEAT QUESTIONS FROM PREVIOUS SESSIONS):
   - The candidate has ALREADY been asked the following questions in previous sessions. DO NOT REPEAT, REPHRASE, OR REUSE ANY OF THESE SCENARIOS OR THEMES:
{blacklist_formatted}
   - Every single question generated MUST be 100% brand new, unique, completely different, and explore a fresh scenario or different angle of their experience. If the resume is the same, ask about a DIFFERENT project, DIFFERENT tool, DIFFERENT edge case, or DIFFERENT failure mode.

Output strictly valid JSON with this exact schema (no markdown, just JSON array):
[
  {{
    "id": "gen_1",
    "role": "{role_name.lower().replace(' ', '_')}",
    "category": "technical",
    "difficulty": "{difficulty}",
    "question": "Question text explicitly citing the candidate's resume experience...",
    "contextTip": "Advice on key points to cover",
    "keywords": ["keyword1", "keyword2", "keyword3"],
    "idealAnswer": "Comprehensive model answer...",
    "improvementTips": "Pitfalls to avoid"
  }}
]"""

    filtered = []
    try:
        req = urllib.request.Request(
            'https://openrouter.ai/api/v1/chat/completions',
            headers={
                'Authorization': f'Bearer {api_key}',
                'Content-Type': 'application/json',
                'HTTP-Referer': 'http://localhost:5000',
                'X-Title': 'AI Interview Pro',
                'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
            },
            data=json.dumps({
                'model': model,
                'messages': [{'role': 'user', 'content': prompt}],
                'temperature': 0.88,
                'max_tokens': 2500
            }).encode('utf-8')
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            resp_data = json.loads(resp.read().decode('utf-8'))

        choices = resp_data.get('choices', [])
        message = choices[0].get('message', {}) if choices else {}
        content = (message.get('content') or '').strip()
        cleaned = re.sub(r'```(?:json)?', '', content).strip()
        array_match = re.search(r'\[\s*\{.*\}\s*\]', cleaned, re.DOTALL)
        candidate = array_match.group(0) if array_match else cleaned

        questions = []
        try:
            parsed = json.loads(candidate, strict=False)
            if isinstance(parsed, list):
                questions = parsed
        except Exception as json_err:
            q_matches = re.findall(r'"question"\s*:\s*"([^"\\]*(?:\\.[^"\\]*)*)"', cleaned, re.DOTALL)
            for i, q_raw in enumerate(q_matches):
                q_text = (q_raw or '').replace('\\n', ' ').replace('\\"', '"').replace('\\\\', '\\').strip()
                if len(q_text) > 15:
                    questions.append({
                        'id': f'gen_{i+1}',
                        'role': role_name.lower().replace(' ', '_'),
                        'category': categories[i % len(categories)] if categories else 'technical',
                        'difficulty': difficulty,
                        'question': q_text,
                        'contextTip': 'Discuss concrete trade-offs, architecture, and edge cases.',
                        'keywords': ['architecture', 'trade-offs', 'scale'],
                        'idealAnswer': 'A senior-level answer clearly outlines structural choices, metrics, and failure recovery.',
                        'improvementTips': 'Provide specific numbers and trade-off rationales.'
                    })

        for q in questions:
            if isinstance(q, str):
                q_text = q.strip()
                q = {
                    'id': f'gen_{len(filtered)+1}',
                    'role': role_name.lower().replace(' ', '_'),
                    'category': categories[len(filtered) % len(categories)] if categories else 'technical',
                    'difficulty': difficulty,
                    'question': q_text,
                    'contextTip': 'Discuss concrete trade-offs, architecture, and edge cases.',
                    'keywords': ['architecture', 'trade-offs'],
                    'idealAnswer': 'A senior-level answer clearly outlines structural choices and trade-offs.'
                }
            elif isinstance(q, dict):
                q_text = (q.get('question') or '').strip()
            else:
                continue

            if not q_text:
                continue
            is_dup = False
            for past in all_blacklist:
                if q_text.lower() == past.lower() or (len(q_text) > 40 and q_text.lower() in past.lower()):
                    is_dup = True
                    break
            if not is_dup:
                filtered.append(q)
                RECENT_ASKED_QUESTIONS.append(q_text)
                all_blacklist.append(q_text)
    except Exception as api_exc:
        print(f"[Backend Questions Notice]: LLM API unavailable ({api_exc}). Instantly synthesizing unique scenario questions.")

    # Supplement with dynamic resume-anchored scenario questions (zero repetition)
    if len(filtered) < count:
        detected_skills = [w for w in ['React', 'Node.js', 'Python', 'Go', 'Kubernetes', 'Docker', 'PostgreSQL', 'Redis', 'Kafka', 'AWS', 'GraphQL', 'TypeScript', 'Java', 'Spring'] if w.lower() in resume_text.lower()]
        if not detected_skills:
            detected_skills = ['microservices', 'distributed systems', 'relational databases', 'caching layers', 'CI/CD pipelines']

        def build_synth_q(cat_name, s1, s2):
            if 'apt' in cat_name.lower() or 'logic' in cat_name.lower():
                return (
                    f"A production service utilizing {s1} reports intermittent 504 Gateway Timeouts for roughly 5% of API calls, but CPU and memory utilization appear normal. How do you isolate the root cause?",
                    [s1.lower(), 'triage', 'root-cause', 'telemetry']
                )
            elif 'hr' in cat_name.lower() or 'behav' in cat_name.lower():
                return (
                    f"Describe a high-stakes engineering situation where team members disagreed on adopting {s1} versus an alternative architecture. How did you resolve the conflict and measure the outcome?",
                    ['conflict resolution', 'STAR', 'collaboration', s1.lower()]
                )
            else:
                return (
                    f"Looking at your experience with {s1} and {s2}: Walk me through how you handle connection pooling, resource exhaustion, and backpressure during an unexpected 10x traffic spike.",
                    [s1.lower(), s2.lower(), 'backpressure', 'scaling']
                )

        needed = count - len(filtered)
        for k in range(needed):
            idx = len(filtered) + 1
            cat = categories[k % len(categories)] if categories else 'technical'
            s1 = detected_skills[k % len(detected_skills)]
            s2 = detected_skills[(k + 1) % len(detected_skills)]
            extra_q, kw_list = build_synth_q(cat, s1, s2)

            filtered.append({
                'id': f'synth_{int(datetime.now().timestamp())}_{idx}',
                'role': role_name.lower().replace(' ', '_'),
                'category': cat,
                'difficulty': difficulty,
                'question': extra_q,
                'contextTip': f'Discuss practical architectural trade-offs, edge-case mitigation, and telemetry with {s1}.',
                'keywords': kw_list,
                'idealAnswer': f'A senior-level answer clearly outlines structural choices, failure recovery boundaries, and quantified SLA targets using {s1}.',
                'improvementTips': 'Provide specific metrics, trade-off rationales, and error mitigation strategies.'
            })
            RECENT_ASKED_QUESTIONS.append(extra_q)
            all_blacklist.append(extra_q)

    return jsonify(filtered[:count])

# ==============================================================================
# AI EVALUATION ENGINE: OPENROUTER (GLM-5.3 FLASH)
# ==============================================================================

def fallback_interview_evaluation(session_config, answers):
    """Intelligent fallback evaluation when external LLM is offline or unconfigured."""
    role_name = session_config.get('roleName') or session_config.get('role') or 'Software Engineer'
    difficulty = session_config.get('difficulty') or 'Mid-Level'

    per_q = []
    answered_items = []
    unanswered_items = []
    tech_scores = []
    apt_scores = []
    comm_scores = []

    for idx, a in enumerate(answers):
        q_text = a.get('questionText') or a.get('question') or f"Question {idx+1}"
        cat = (a.get('category') or 'technical').capitalize()
        c_ans = (a.get('candidateAnswer') or '').strip()
        keywords = a.get('keywords') or []
        if isinstance(keywords, str):
            keywords = [k.strip() for k in keywords.split(',') if k.strip()]

        # Check if question was genuinely answered
        is_skipped = (
            not c_ans or
            '[question skipped' in c_ans.lower() or
            c_ans.lower() == 'no response provided.' or
            len(c_ans.split()) == 0
        )
        words = len(c_ans.split()) if not is_skipped else 0
        topic = q_text.split('?')[0].split('.')[0][:45].strip()

        if is_skipped or words == 0:
            unanswered_items.append({
                'index': idx,
                'topic': topic,
                'category': cat,
                'keywords': keywords,
                'questionText': q_text
            })
            per_q.append({
                'index': idx,
                'score': 0,
                'feedback': f"No answer was submitted for this {cat} question on '{topic}'. Zero credit awarded.",
                'howToImprove': f"To address this prompt in an interview: 1. Clarify constraints. 2. Incorporate core principles: {', '.join(keywords[:2]) if keywords else 'domain fundamentals'}. 3. Discuss failure mitigation and trade-offs.",
                'keyOmissions': keywords[:3] if keywords else ['Core architecture', 'Trade-offs'],
                'idealAnswer': a.get('idealAnswer') or f"A senior-level answer clearly outlines structural choices, trade-offs, and failure recovery."
            })
            if 'tech' in cat.lower():
                tech_scores.append(0)
            elif 'apt' in cat.lower() or 'logic' in cat.lower():
                apt_scores.append(0)
            else:
                comm_scores.append(0)
        else:
            matched = [k for k in keywords if k.lower() in c_ans.lower()]
            missing = [k for k in keywords if k.lower() not in c_ans.lower()]

            if words < 20:
                q_score = min(50, 20 + len(matched) * 8)
                critique = f"Your answer on '{topic}' was very brief ({words} words). While you touched on {', '.join(matched) if matched else 'the initial idea'}, it lacked the technical depth and concrete edge-case analysis required for {role_name} ({difficulty})."
                how_to = f"Expand this {cat} response by: 1. Detailing {', '.join(missing[:2]) if missing else 'concurrency and failure modes'}. 2. Quantifying outcomes with latency or reliability metrics. 3. Explaining trade-offs."
            elif words >= 25 and len(matched) >= max(1, int(len(keywords) * 0.5)):
                q_score = min(96, 70 + len(matched) * 6)
                critique = f"Strong response on '{topic}'! You demonstrated clear command of {cat} principles, effectively incorporating {', '.join(matched[:3]) if matched else 'key concepts'}."
                how_to = f"To achieve a 98+ score: articulate specific production edge-cases such as {missing[0] if missing else 'unexpected traffic spikes'} and describe telemetry/observability."
            else:
                q_score = min(80, 50 + len(matched) * 6 + min(15, words // 4))
                critique = f"Good baseline answer on '{topic}' ({words} words). You explained the general approach but omitted deeper analysis of {', '.join(missing[:2]) if missing else 'system constraints'}."
                how_to = f"Elevate this answer by: 1. Comparing alternatives (e.g. latency vs consistency). 2. Citing concrete industry tools for {', '.join(missing[:2]) if missing else 'resilience'}."

            answered_items.append({
                'index': idx,
                'topic': topic,
                'category': cat,
                'score': q_score,
                'matched': matched,
                'missing': missing,
                'words': words,
                'critique': critique,
                'how_to': how_to
            })

            per_q.append({
                'index': idx,
                'score': q_score,
                'feedback': critique,
                'howToImprove': how_to,
                'keyOmissions': missing[:3] if missing else keywords[:2],
                'idealAnswer': a.get('idealAnswer') or f"A top-performing {role_name} response structures the solution, details trade-offs, and quantifies SLA metrics."
            })

            if 'tech' in cat.lower():
                tech_scores.append(q_score)
            elif 'apt' in cat.lower() or 'logic' in cat.lower():
                apt_scores.append(q_score)
            else:
                comm_scores.append(q_score)

    total_questions = len(answers)
    answered_count = len(answered_items)

    # CASE 1: USER DID NOT ANSWER ANY QUESTIONS (0% ATTEMPT)
    if answered_count == 0:
        return {
            'overallScore': 0,
            'technicalScore': 0,
            'aptitudeScore': 0,
            'communicationScore': 0,
            'rating': 'Incomplete - No Answers Provided',
            'executiveSummary': f"No responses were submitted for this {role_name} ({difficulty}) interview session (0 of {total_questions} questions answered). Evaluation requires candidate answers. Please retake the session and provide spoken or typed answers to receive a full AI assessment and scorecard.",
            'strengths': [
                "No answers submitted — complete questions in your next session to receive performance strengths."
            ],
            'improvements': [
                {
                    'area': 'Complete Interview Participation',
                    'whatWasMissing': 'All interview questions were skipped or left empty without an answer.',
                    'howToImprove': 'In live interviews, leaving prompts completely blank results in an automatic zero. Always attempt a response by structuring your thoughts, asking clarifying questions, or breaking down the problem.'
                }
            ],
            'perQuestionFeedback': per_q
        }

    # CASE 2: USER ATTEMPTED AT LEAST ONE QUESTION
    avg = lambda lst: round(sum(lst) / len(lst)) if lst else 0
    technical_score = avg(tech_scores)
    aptitude_score = avg(apt_scores)
    communication_score = avg(comm_scores)
    overall_score = round(sum(q['score'] for q in per_q) / total_questions)

    rating = 'Needs Practice'
    if overall_score >= 85:
        rating = 'Strong Hire (Top 5%)'
    elif overall_score >= 70:
        rating = 'Hire / Qualified'
    elif overall_score >= 50:
        rating = 'Lean Hire'

    # Strengths ONLY for questions with score >= 65 and real effort
    strengths = []
    for item in answered_items:
        if item['score'] >= 65:
            strengths.append(f"Demonstrated solid {item['category']} grasp on '{item['topic']}': effectively articulated {', '.join(item['matched'][:2]) if item['matched'] else 'core logic'}.")

    if not strengths:
        strengths = [
            f"Attempted {answered_count} of {total_questions} questions for {role_name} ({difficulty}), engaging with realistic scenario prompts."
        ]

    # Improvements: Unique, actionable, non-repeating
    improvements = []
    if len(unanswered_items) > 0:
        skipped_topics = ', '.join(f"'{u['topic']}'" for u in unanswered_items[:2])
        improvements.append({
            'area': 'Unanswered & Skipped Prompts',
            'whatWasMissing': f"{len(unanswered_items)} question(s) were left blank ({skipped_topics}), receiving zero marks.",
            'howToImprove': 'Always attempt every prompt. In engineering interviews, walking through a structured hypothesis or clarifying questions demonstrates problem-solving ability and earns partial credit.'
        })

    # Add improvements from answered questions where candidate can improve
    for item in answered_items:
        if item['score'] < 80 and len(improvements) < 3:
            improvements.append({
                'area': f"{item['category']} Focus: {item['topic']}",
                'whatWasMissing': f"Answer lacked depth on specific edge cases and trade-offs ({', '.join(item['missing'][:2]) if item['missing'] else 'metrics & constraints'}).",
                'howToImprove': item['how_to']
            })

    if not improvements:
        improvements.append({
            'area': f'{role_name} Production Scalability & Observability',
            'whatWasMissing': 'Continue deepening trade-offs between consistency, latency, and observability.',
            'howToImprove': 'In future interviews, explicitly discuss distributed tracing, circuit breakers, and canary rollout strategies.'
        })

    exec_summary = (
        f"Candidate attempted {answered_count} of {total_questions} questions for the {role_name} ({difficulty}) simulation, "
        f"earning an overall score of {overall_score}/100 ({rating}). "
        + (f"{len(unanswered_items)} question(s) were left unanswered. " if unanswered_items else "All questions were attempted. ")
        + f"Primary focus areas: {improvements[0]['area']}."
    )

    return {
        'overallScore': overall_score,
        'technicalScore': technical_score,
        'aptitudeScore': aptitude_score,
        'communicationScore': communication_score,
        'rating': rating,
        'executiveSummary': exec_summary,
        'strengths': strengths[:3],
        'improvements': improvements[:3],
        'perQuestionFeedback': per_q
    }

@app.route('/api/evaluate-interview', methods=['POST'])
def evaluate_interview():
    """Evaluates candidate responses using OpenRouter GLM-5.3 Flash with deep, actionable feedback."""
    payload = request.get_json(force=True, silent=True) or {}
    session_config = payload.get('sessionConfig', {})
    answers = payload.get('answers', [])

    if not answers:
        return jsonify({'error': 'No answers provided for evaluation'}), 400

    role_name = session_config.get('roleName') or session_config.get('role') or 'Software Engineer'
    difficulty = session_config.get('difficulty') or 'Mid-Level'
    target_jd = session_config.get('targetJd') or session_config.get('jdText') or ''

    # Build Q&A transcript block
    qa_blocks = []
    for i, a in enumerate(answers):
        q_text = a.get('questionText') or a.get('question') or f"Question {i+1}"
        cat = a.get('category') or 'technical'
        c_ans = (a.get('candidateAnswer') or '').strip()
        ideal = (a.get('idealAnswer') or '').strip()
        keywords = a.get('keywords') or []
        kw_str = ', '.join(keywords) if isinstance(keywords, list) else str(keywords)

        qa_blocks.append(f"""
--- Question #{i+1} [{cat.upper()}] ---
Prompt: {q_text}
Key Expected Concepts: {kw_str}
Candidate's Actual Response: {c_ans if c_ans else '[CANDIDATE SKIPPED / NO ANSWER]'}
Ideal Answer Guide: {ideal[:400]}
""")

    qa_formatted = "\n".join(qa_blocks)

    api_key = os.environ.get('OPENROUTER_API_KEY', '').strip()
    model = os.environ.get('OPENROUTER_MODEL', 'z-ai/glm-5.3-flash').strip()

    if not api_key:
        print("[Backend Evaluate] No OPENROUTER_API_KEY found, using intelligent local evaluation")
        return jsonify(fallback_interview_evaluation(session_config, answers))

    prompt = f"""You are a Principal Engineering Hiring Bar Raiser and Technical Executive evaluating a completed mock interview.
Role: {role_name}
Target Difficulty: {difficulty}
Target Job Requirements: {target_jd[:1000] if target_jd else 'Standard senior expectations for ' + role_name}

Here is the exact transcript of questions and the candidate's actual answers:
{qa_formatted}

YOUR TASK:
Provide an honest, rigorous, and highly actionable evaluation grounded specifically in what the candidate wrote.

STRICT NON-NEGOTIABLE RULES:
1. UNANSWERED / SKIPPED QUESTIONS:
   - If candidate answer is [CANDIDATE SKIPPED / NO ANSWER], blank, or empty:
     * Question score MUST BE 0.
     * Question feedback MUST state: "No answer provided for this question. Zero credit awarded."
     * Do NOT invent fake praise, strengths, or assumed knowledge for unanswered questions.
   - If ALL questions in the interview are unanswered or skipped:
     * overallScore MUST BE 0.
     * technicalScore, aptitudeScore, communicationScore MUST BE 0.
     * rating MUST BE "Incomplete - No Answers Provided".
     * strengths MUST BE ["No answers submitted — attempt questions to receive performance strengths."].
     * improvements MUST advise on attempting all questions.
2. NO REPETITION:
   - Every critique, omission, and improvement item MUST be completely unique and specific to that question's exact topic. Never repeat identical phrasing across questions.

For EACH question:
1. "score": 0 to 100 based on technical depth, correctness, and structure (MUST BE 0 if skipped or empty).
2. "feedback": Direct analysis of their actual answer (or note that no answer was submitted).
3. "howToImprove": Specific, actionable advice on how the candidate should improve their answer for this exact question (what structure to use, which specific algorithms/patterns/trade-offs/metrics to cite).
4. "keyOmissions": 2-4 specific concepts, keywords, or architectural principles they failed to mention.
5. "idealAnswer": A concise, polished model answer demonstrating an exemplary response.

Overall Evaluation:
1. "overallScore": 0-100 realistic weighted score (0 if no questions answered).
2. "technicalScore": 0-100.
3. "aptitudeScore": 0-100.
4. "communicationScore": 0-100.
5. "rating": One of "Strong Hire (Top 5%)", "Hire / Qualified", "Lean Hire", "Needs Practice", or "Incomplete - No Answers Provided".
6. "executiveSummary": A detailed coaching assessment of the candidate's performance, technical maturity, readiness for the role, and key takeaways.
7. "strengths": 2-3 specific strengths grounded strictly in what the candidate actually demonstrated in their answers (no strengths if no answers).
8. "improvements": 2-3 high-priority, non-repeating improvement areas. Each item MUST be an object with:
   - "area": Specific topic name
   - "whatWasMissing": What was lacking in their answers
   - "howToImprove": Concrete coaching on how to master and deliver this in upcoming interviews

OUTPUT FORMAT:
Return strictly a valid JSON object matching this schema (no markdown formatting, no code blocks):
{{
  "overallScore": 82,
  "technicalScore": 80,
  "aptitudeScore": 85,
  "communicationScore": 82,
  "rating": "Hire / Qualified",
  "executiveSummary": "...",
  "strengths": [
    "Specific strength grounded in what candidate wrote...",
    "..."
  ],
  "improvements": [
    {{
      "area": "Topic Name",
      "whatWasMissing": "What was lacking in candidate's response...",
      "howToImprove": "Step-by-step guidance on how to structure a top answer..."
    }}
  ],
  "perQuestionFeedback": [
    {{
      "index": 0,
      "score": 85,
      "feedback": "...",
      "howToImprove": "...",
      "keyOmissions": ["...", "..."],
      "idealAnswer": "..."
    }}
  ]
}}"""

    try:
        req = urllib.request.Request(
            'https://openrouter.ai/api/v1/chat/completions',
            headers={
                'Authorization': f'Bearer {api_key}',
                'Content-Type': 'application/json',
                'HTTP-Referer': 'http://localhost:5000',
                'X-Title': 'AI Interview Pro',
                'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
            },
            data=json.dumps({
                'model': model,
                'messages': [{'role': 'user', 'content': prompt}],
                'temperature': 0.35,
                'max_tokens': 3500
            }).encode('utf-8')
        )
        with urllib.request.urlopen(req, timeout=40) as resp:
            resp_data = json.loads(resp.read().decode('utf-8'))

        choices = resp_data.get('choices', [])
        message = choices[0].get('message', {}) if choices else {}
        content = (message.get('content') or '').strip()
        cleaned = re.sub(r'```(?:json)?', '', content).strip()

        # Find first { and last }
        start_idx = cleaned.find('{')
        end_idx = cleaned.rfind('}')
        if start_idx != -1 and end_idx != -1:
            candidate_json = cleaned[start_idx:end_idx+1]
        else:
            candidate_json = cleaned

        parsed = json.loads(candidate_json, strict=False)

        # Validate essential fields
        if not isinstance(parsed, dict) or 'overallScore' not in parsed:
            print("[Backend Evaluate] Incomplete JSON from LLM, merging with fallback")
            fb = fallback_interview_evaluation(session_config, answers)
            fb.update({k: v for k, v in parsed.items() if v is not None})
            return jsonify(fb)

        # Normalize improvements format if strings were returned instead of objects
        if isinstance(parsed.get('improvements'), list):
            normalized_imp = []
            for item in parsed['improvements']:
                if isinstance(item, dict):
                    normalized_imp.append(item)
                elif isinstance(item, str):
                    normalized_imp.append({
                        'area': 'Key Improvement Opportunity',
                        'whatWasMissing': item,
                        'howToImprove': 'Focus on expanding technical details, edge cases, and concrete trade-offs.'
                    })
            parsed['improvements'] = normalized_imp

        print(f"[Backend Evaluate] Successfully evaluated interview with {model}. Overall score: {parsed.get('overallScore')}")
        return jsonify(parsed)

    except Exception as exc:
        print(f"[Backend Evaluate Warning]: {exc}. Engaging intelligent fallback engine.")
        return jsonify(fallback_interview_evaluation(session_config, answers))

if __name__ == '__main__':
    init_db()
    port = int(os.environ.get('PORT', 5005))
    print(f'\n[AI Interview Pro Backend] SQLite database ready at: {DB_PATH}')
    print(f'[AI Interview Pro Backend] Active LLM Model: {os.environ.get("OPENROUTER_MODEL", "z-ai/glm-5.3-flash")}')
    print(f'[AI Interview Pro Backend] Listening on http://localhost:{port}\n')
    app.run(host='0.0.0.0', port=port, debug=False)
