import sqlite3
from datetime import datetime

def fix_migration_history():
    try:
        conn = sqlite3.connect('db.sqlite3')
        cursor = conn.cursor()
        
        needed = [
            ('payments', '0001_initial'),
            ('blog_generator', '0001_initial'),
            ('seo_results', '0001_initial'),
            ('seo_results', '0002_websitepage_wordpress_post_id'),
            ('support', '0001_initial'),
            ('support', '0002_feedback'),
        ]
        
        for app, name in needed:
            cursor.execute("SELECT id FROM django_migrations WHERE app=? AND name=?", (app, name))
            if not cursor.fetchone():
                cursor.execute(
                    "INSERT INTO django_migrations (app, name, applied) VALUES (?, ?, ?)",
                    (app, name, datetime.now())
                )
                print(f"Applied: {app}.{name}")
            else:
                print(f"Already exists: {app}.{name}")
                
        conn.commit()
        conn.close()
        print("Migration history sync complete.")
    except Exception as e:
        print(f"Error: {e}")

if __name__ == "__main__":
    fix_migration_history()
