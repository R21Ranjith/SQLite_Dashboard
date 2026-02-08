from flask import Flask, render_template, request, redirect, url_for, flash, session
import sqlite3
import pandas as pd
import os
from datetime import datetime
import json

app = Flask(__name__)
app.secret_key = 'your-secret-key-change-this'
app.config['UPLOAD_FOLDER'] = 'uploads'
app.config['MAX_CONTENT_LENGTH'] = 50 * 1024 * 1024  # 50MB max

os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

def get_db_connection(db_path):
    """Create database connection"""
    try:
        conn = sqlite3.connect(db_path)
        conn.row_factory = sqlite3.Row
        return conn
    except Exception as e:
        print(f"Database connection error: {e}")
        return None

def get_tables(db_path):
    """Get list of all tables in database"""
    conn = get_db_connection(db_path)
    if not conn:
        return []    
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name;")
        tables = [row[0] for row in cursor.fetchall()]
        conn.close()
        return tables
    except Exception as e:
        print(f"Error fetching tables: {e}")
        return []

def get_table_info(db_path, table_name):
    """Get column information for a table"""
    conn = get_db_connection(db_path)
    if not conn:
        return []
    
    try:
        cursor = conn.cursor()
        cursor.execute(f"PRAGMA table_info({table_name});")
        columns = cursor.fetchall()
        conn.close()
        return columns
    except Exception as e:
        print(f"Error fetching table info: {e}")
        return []

def get_table_data(db_path, table_name, limit=1000):
    """Get data from a table"""
    try:
        conn = get_db_connection(db_path)
        if not conn:
            return None
        
        query = f"SELECT * FROM {table_name} LIMIT {limit}"
        df = pd.read_sql_query(query, conn)
        conn.close()
        return df
    except Exception as e:
        print(f"Error fetching table data: {e}")
        return None

@app.route('/')
def index():
    """Home page - database selector"""
    uploaded_dbs = []
    if os.path.exists(app.config['UPLOAD_FOLDER']):
        uploaded_dbs = [f for f in os.listdir(app.config['UPLOAD_FOLDER']) if f.endswith('.db')]
    
    current_db = session.get('current_db', '')
    tables = []
    
    if current_db:
        db_path = os.path.join(app.config['UPLOAD_FOLDER'], current_db)
        if os.path.exists(db_path):
            tables = get_tables(db_path)
    
    return render_template('index.html', databases=uploaded_dbs, current_db=current_db, tables=tables)

@app.route('/upload', methods=['POST'])
def upload_database():
    """Handle database file upload"""
    if 'database' not in request.files:
        flash('No file selected', 'danger')
        return redirect(url_for('index'))
    
    file = request.files['database']
    if file.filename == '':
        flash('No file selected', 'danger')
        return redirect(url_for('index'))
    
    if file and file.filename.endswith('.db'):
        filename = file.filename
        filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
        file.save(filepath)
        session['current_db'] = filename
        flash(f'Database "{filename}" uploaded successfully!', 'success')
    else:
        flash('Please upload a valid .db file', 'danger')
    
    return redirect(url_for('index'))

@app.route('/select_db/<db_name>')
def select_db(db_name):
    """Select a database to work with"""
    session['current_db'] = db_name
    flash(f'Selected database: {db_name}', 'success')
    return redirect(url_for('index'))

@app.route('/dashboard')
def dashboard():
    """Main dashboard for visualizing table data"""
    current_db = session.get('current_db', '')
    if not current_db:
        flash('Please select or upload a database first', 'warning')
        return redirect(url_for('index'))
    
    db_path = os.path.join(app.config['UPLOAD_FOLDER'], current_db)
    if not os.path.exists(db_path):
        flash('Database file not found', 'danger')
        return redirect(url_for('index'))
    
    # Get selected table
    table_name = request.args.get('table', '')
    tables = get_tables(db_path)
    
    if not table_name and tables:
        table_name = tables[0]
    
    if not table_name:
        flash('No tables found in database', 'warning')
        return redirect(url_for('index'))
    
    # Get table data
    df = get_table_data(db_path, table_name)
    if df is None:
        flash(f'Error loading table: {table_name}', 'danger')
        return redirect(url_for('index'))
    
    # Get filters from URL
    filters = {}
    for col in df.columns:
        filter_val = request.args.get(f'filter_{col}', '').strip()
        if filter_val:
            filters[col] = filter_val
    
    # Apply filters
    filtered_df = df.copy()
    for col, val in filters.items():
        if col in filtered_df.columns:
            filtered_df = filtered_df[filtered_df[col].astype(str).str.contains(val, case=False, na=False)]
    
    # Basic stats
    total_rows = len(filtered_df)
    total_columns = len(filtered_df.columns)
    null_count = filtered_df.isnull().sum().sum()
    
    # Identify column types
    numeric_cols = filtered_df.select_dtypes(include=['int64', 'float64']).columns.tolist()
    categorical_cols = filtered_df.select_dtypes(include=['object']).columns.tolist()
    date_cols = [col for col in filtered_df.columns if 'date' in col.lower() or 'time' in col.lower()]
    
    # Chart data - Top values for categorical columns
    chart_data = {}
    for col in categorical_cols[:5]:  # Top 5 categorical columns
        value_counts = filtered_df[col].value_counts().head(10)
        chart_data[col] = {
            'labels': value_counts.index.tolist(),
            'values': value_counts.values.tolist()
        }
    
    # Numeric summaries
    numeric_summaries = {}
    for col in numeric_cols[:5]:  # Top 5 numeric columns
        numeric_summaries[col] = {
            'min': float(filtered_df[col].min()) if not filtered_df[col].empty else 0,
            'max': float(filtered_df[col].max()) if not filtered_df[col].empty else 0,
            'mean': float(filtered_df[col].mean()) if not filtered_df[col].empty else 0,
            'sum': float(filtered_df[col].sum()) if not filtered_df[col].empty else 0
        }
    
    # Get unique values for filter dropdowns
    unique_values = {}
    for col in filtered_df.columns[:10]:  # First 10 columns for filters
        unique_vals = df[col].dropna().unique()
        if len(unique_vals) <= 100:  # Only show dropdown if reasonable number
            unique_values[col] = sorted([str(v) for v in unique_vals])[:50]
    
    # Preview table (first 100 rows)
    preview_html = filtered_df.head(100).to_html(
        classes='data-table',
        table_id='dataTable',
        index=False,
        escape=False
    )
    
    # Column info
    column_info = []
    for col in filtered_df.columns:
        column_info.append({
            'name': col,
            'type': str(filtered_df[col].dtype),
            'non_null': int(filtered_df[col].count()),
            'null': int(filtered_df[col].isnull().sum()),
            'unique': int(filtered_df[col].nunique())
        })
    
    context = {
        'current_db': current_db,
        'tables': tables,
        'selected_table': table_name,
        'total_rows': total_rows,
        'total_columns': total_columns,
        'null_count': null_count,
        'numeric_cols': numeric_cols,
        'categorical_cols': categorical_cols,
        'chart_data': chart_data,
        'chart_data_json': json.dumps(chart_data),
        'numeric_summaries': numeric_summaries,
        'preview_html': preview_html,
        'column_info': column_info,
        'unique_values': unique_values,
        'current_filters': filters
    }
    
    return render_template('dashboard.html', **context)

@app.route('/query', methods=['POST'])
def custom_query():
    """Execute custom SQL query"""
    current_db = session.get('current_db', '')
    if not current_db:
        return {'error': 'No database selected'}, 400
    
    db_path = os.path.join(app.config['UPLOAD_FOLDER'], current_db)
    query = request.form.get('query', '').strip()
    
    if not query:
        return {'error': 'No query provided'}, 400
    
    try:
        conn = get_db_connection(db_path)
        df = pd.read_sql_query(query, conn)
        conn.close()
        
        result_html = df.to_html(classes='data-table', index=False)
        return {'success': True, 'html': result_html, 'rows': len(df)}
    except Exception as e:
        return {'error': str(e)}, 400

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
