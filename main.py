from fastapi import FastAPI, File, UploadFile, Form, HTTPException, Depends
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import create_engine, Column, Integer, String, Text, LargeBinary, DateTime
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker, Session
from pydantic import BaseModel
from typing import Optional, List
import os
from datetime import datetime
import base64

# Database Configuration
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./forms.db")
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql://", 1)

engine = create_engine(DATABASE_URL)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

# Database Model
class FormSubmission(Base):
    __tablename__ = "form_submissions"
    
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), nullable=False)
    phone = Column(String(20), nullable=False)
    field = Column(String(100), nullable=False)
    email = Column(String(100), nullable=False)
    message = Column(Text, nullable=True)
    resume_filename = Column(String(255), nullable=True)
    resume_data = Column(LargeBinary, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

Base.metadata.create_all(bind=engine)

# Pydantic Response Models
class FormResponse(BaseModel):
    id: int
    name: str
    phone: str
    field: str
    email: str
    message: Optional[str]
    resume_filename: Optional[str]
    has_resume: bool
    created_at: datetime
    
    class Config:
        from_attributes = True

class SubmissionResponse(BaseModel):
    message: str
    id: int
    submitted_at: datetime

# FastAPI App
app = FastAPI(
    title="Form Submission API",
    description="Backend API for form submissions with file uploads",
    version="1.0.0"
)

# CORS Configuration
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Configure this for production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Database Dependency
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

# API Endpoints
@app.get("/", tags=["Health"])
async def health_check():
    return {"status": "API is running", "timestamp": datetime.utcnow()}

@app.post("/api/submit", response_model=SubmissionResponse, tags=["Forms"])
async def submit_form(
    name: str = Form(..., description="Full name"),
    phone: str = Form(..., description="Phone number"),
    field: str = Form(..., description="Professional field"),
    email: str = Form(..., description="Email address"),
    message: Optional[str] = Form(None, description="Optional message"),
    resume: Optional[UploadFile] = File(None, description="Resume file (PDF, DOC, DOCX)")
):
    """Submit a new form with optional resume file"""
    
    db = SessionLocal()
    try:
        # Handle file upload
        resume_data = None
        resume_filename = None
        
        if resume:
            # Validate file type
            allowed_types = ['application/pdf', 'application/msword', 
                           'application/vnd.openxmlformats-officedocument.wordprocessingml.document']
            
            if resume.content_type not in allowed_types:
                raise HTTPException(status_code=400, detail="Only PDF, DOC, and DOCX files are allowed")
            
            # Read file data
            resume_data = await resume.read()
            resume_filename = resume.filename
            
            # File size limit (5MB)
            if len(resume_data) > 5 * 1024 * 1024:
                raise HTTPException(status_code=400, detail="File size must be less than 5MB")
        
        # Create form submission
        form_submission = FormSubmission(
            name=name,
            phone=phone,
            field=field,
            email=email,
            message=message,
            resume_filename=resume_filename,
            resume_data=resume_data
        )
        
        db.add(form_submission)
        db.commit()
        db.refresh(form_submission)
        
        return SubmissionResponse(
            message="Form submitted successfully",
            id=form_submission.id,
            submitted_at=form_submission.created_at
        )
        
    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Error submitting form: {str(e)}")
    finally:
        db.close()

@app.get("/api/forms", response_model=List[FormResponse], tags=["Forms"])
async def get_all_forms(db: Session = Depends(get_db)):
    """Get all form submissions (without file data)"""
    
    try:
        forms = db.query(FormSubmission).order_by(FormSubmission.created_at.desc()).all()
        
        return [
            FormResponse(
                id=form.id,
                name=form.name,
                phone=form.phone,
                field=form.field,
                email=form.email,
                message=form.message,
                resume_filename=form.resume_filename,
                has_resume=form.resume_data is not None,
                created_at=form.created_at
            ) for form in forms
        ]
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error fetching forms: {str(e)}")

@app.get("/api/forms/{form_id}/download", tags=["Forms"])
async def download_resume(form_id: int, db: Session = Depends(get_db)):
    """Download resume file for a specific form submission"""
    
    try:
        form = db.query(FormSubmission).filter(FormSubmission.id == form_id).first()
        
        if not form:
            raise HTTPException(status_code=404, detail="Form not found")
        
        if not form.resume_data:
            raise HTTPException(status_code=404, detail="No resume file found")
        
        # Return file as base64 encoded data
        file_b64 = base64.b64encode(form.resume_data).decode('utf-8')
        
        return {
            "filename": form.resume_filename,
            "file_data": file_b64,
            "content_type": "application/octet-stream"
        }
        
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error downloading file: {str(e)}")

# Optional: Get single form by ID
@app.get("/api/forms/{form_id}", response_model=FormResponse, tags=["Forms"])
async def get_form_by_id(form_id: int, db: Session = Depends(get_db)):
    """Get a specific form submission by ID"""
    
    try:
        form = db.query(FormSubmission).filter(FormSubmission.id == form_id).first()
        
        if not form:
            raise HTTPException(status_code=404, detail="Form not found")
        
        return FormResponse(
            id=form.id,
            name=form.name,
            phone=form.phone,
            field=form.field,
            email=form.email,
            message=form.message,
            resume_filename=form.resume_filename,
            has_resume=form.resume_data is not None,
            created_at=form.created_at
        )
        
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error fetching form: {str(e)}")

if __name__ == "__main__":
    import uvicorn
    port = int(os.environ.get("PORT", 8000))
    uvicorn.run(app, host="0.0.0.0", port=port)