#!/usr/bin/env python
import sqlite3
import os

# Connect to the database
db_path = os.path.join(os.path.dirname(__file__), 'db.sqlite3')
conn = sqlite3.connect(db_path)
cursor = conn.cursor()

try:
    # Check if the column already exists
    cursor.execute("PRAGMA table_info(auto_implementation_history)")
    columns = [col[1] for col in cursor.fetchall()]
    
    if 'backup_id' in columns:
        print("Column 'backup_id' already exists")
    else:
        # Add the column
        cursor.execute("ALTER TABLE auto_implementation_history ADD COLUMN backup_id BIGINT NULL")
        conn.commit()
        print("Successfully added 'backup_id' column to auto_implementation_history table")
        
        # Verify the column was added
        cursor.execute("PRAGMA table_info(auto_implementation_history)")
        columns = [col[1] for col in cursor.fetchall()]
        print(f"Updated columns: {columns}")
        
except Exception as e:
    print(f"Error: {e}")
    conn.rollback()
finally:
    conn.close()
