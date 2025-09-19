from fastapi import FastAPI, HTTPException, UploadFile, File, Form
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
import sqlite3
import base64
import os
from datetime import datetime
from typing import Optional
import uvicorn

app = FastAPI(title="Form API", description="Simple Form API for contact submissions")

# Enable CORS for all domains (adjust as needed for production)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Database setup
DATABASE_URL = "forms.db"


def init_db():
    """Initialize the database with forms table"""
    conn = sqlite3.connect(DATABASE_URL)
    cursor = conn.cursor()

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS forms (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            phone TEXT NOT NULL,
            field TEXT NOT NULL,
            email TEXT NOT NULL,
            message TEXT,
            resume_data TEXT,
            resume_filename TEXT,
            resume_content_type TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    conn.commit()
    conn.close()


# Initialize database on startup
init_db()


@app.get("/")
async def root():
    """Root endpoint"""
    return {"message": "Form API is running!", "status": "healthy"}


@app.post("/submit-form")
async def submit_form(
        name: str = Form(...),
        phone: str = Form(...),
        field: str = Form(...),
        email: str = Form(...),
        message: str = Form(...),
        resume: Optional[UploadFile] = File(None)
):
    """Submit a new form with optional resume file"""

    try:
        # Handle resume file if provided
        resume_data = None
        resume_filename = None
        resume_content_type = None

        if resume:
            # Read file content and encode as base64
            file_content = await resume.read()
            resume_data = base64.b64encode(file_content).decode('utf-8')
            resume_filename = resume.filename
            resume_content_type = resume.content_type

            # Basic file size check (5MB limit for free tier)
            if len(file_content) > 5 * 1024 * 1024:
                raise HTTPException(status_code=413, detail="File too large. Maximum size is 5MB.")

        # Save to database
        conn = sqlite3.connect(DATABASE_URL)
        cursor = conn.cursor()

        cursor.execute('''
            INSERT INTO forms (name, phone, field, email, message, resume_data, resume_filename, resume_content_type)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ''', (name, phone, field, email, message, resume_data, resume_filename, resume_content_type))

        form_id = cursor.lastrowid
        conn.commit()
        conn.close()

        return {
            "message": "Form submitted successfully!",
            "form_id": form_id,
            "status": "success"
        }

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error submitting form: {str(e)}")


@app.get("/forms")
async def get_all_forms():
    """Get all submitted forms"""

    try:
        conn = sqlite3.connect(DATABASE_URL)
        conn.row_factory = sqlite3.Row  # This enables column access by name
        cursor = conn.cursor()

        cursor.execute('''
            SELECT id, name, phone, field, email, message, resume_filename, 
                   resume_content_type, created_at
            FROM forms
            ORDER BY created_at DESC
        ''')

        forms = []
        for row in cursor.fetchall():
            form_dict = dict(row)
            forms.append(form_dict)

        conn.close()

        return {
            "forms": forms,
            "count": len(forms),
            "status": "success"
        }

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error fetching forms: {str(e)}")


@app.get("/forms/{form_id}")
async def get_form_by_id(form_id: int):
    """Get a specific form by ID"""

    try:
        conn = sqlite3.connect(DATABASE_URL)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        cursor.execute('''
            SELECT * FROM forms WHERE id = ?
        ''', (form_id,))

        row = cursor.fetchone()
        conn.close()

        if not row:
            raise HTTPException(status_code=404, detail="Form not found")

        form_dict = dict(row)

        # Don't include resume_data in the response by default (too large)
        # But indicate if resume exists
        form_dict['has_resume'] = bool(form_dict.get('resume_data'))
        if 'resume_data' in form_dict:
            del form_dict['resume_data']

        return {
            "form": form_dict,
            "status": "success"
        }

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error fetching form: {str(e)}")


@app.get("/forms/{form_id}/resume")
async def download_resume(form_id: int):
    """Download resume file for a specific form"""

    try:
        conn = sqlite3.connect(DATABASE_URL)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        cursor.execute('''
            SELECT resume_data, resume_filename, resume_content_type 
            FROM forms WHERE id = ?
        ''', (form_id,))

        row = cursor.fetchone()
        conn.close()

        if not row or not row['resume_data']:
            raise HTTPException(status_code=404, detail="Resume not found for this form")

        # Decode base64 data
        file_data = base64.b64decode(row['resume_data'])

        return JSONResponse(
            content={
                "filename": row['resume_filename'],
                "content_type": row['resume_content_type'],
                "data": row['resume_data'],  # base64 encoded
                "status": "success"
            }
        )

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error downloading resume: {str(e)}")


@app.delete("/forms/{form_id}")
async def delete_form(form_id: int):
    """Delete a specific form"""

    try:
        conn = sqlite3.connect(DATABASE_URL)
        cursor = conn.cursor()

        cursor.execute('DELETE FROM forms WHERE id = ?', (form_id,))

        if cursor.rowcount == 0:
            conn.close()
            raise HTTPException(status_code=404, detail="Form not found")

        conn.commit()
        conn.close()

        return {
            "message": f"Form {form_id} deleted successfully",
            "status": "success"
        }

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error deleting form: {str(e)}")


@app.get("/health")
async def health_check():
    """Health check endpoint for monitoring"""
    return {"status": "healthy", "timestamp": datetime.now().isoformat()}


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8000))
    uvicorn.run("main:app", host="0.0.0.0", port=port)