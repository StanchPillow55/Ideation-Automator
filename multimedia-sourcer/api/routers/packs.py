from fastapi import APIRouter,Depends; from sqlalchemy.orm import Session; from db import SessionLocal; from models import SlidePack
router=APIRouter()

def get_db():
    db=SessionLocal()
    try:
        yield db
    finally:
        db.close()

@router.get("/packs")
def list_packs(db:Session=Depends(get_db)):
    ps=db.query(SlidePack).order_by(SlidePack.created_at.desc()).limit(50).all()
    return [{"artifact_id":p.pack_id,"pack_id":p.pack_id,"title":p.title,"thesis":p.thesis,"exports":p.exports,"created_at":p.created_at.isoformat()} for p in ps]

@router.get("/artifacts")
def list_artifacts(db:Session=Depends(get_db)):
    return list_packs(db)

@router.get("/artifacts/{artifact_id}")
def get_artifact(artifact_id:str,db:Session=Depends(get_db)):
    p=db.get(SlidePack,artifact_id)
    if not p:
        from fastapi import HTTPException
        raise HTTPException(status_code=404,detail="Artifact not found")
    return {"artifact_id":p.pack_id,"pack_id":p.pack_id,"title":p.title,"thesis":p.thesis,"sections":p.sections,"references":p.references,"exports":p.exports,"created_at":p.created_at.isoformat()}
